"""Durable weekly CSV refresh; scheduled daily, downloads only when due."""
import argparse
import csv
import hashlib
import io
import re
from urllib.error import HTTPError
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit, urlencode, urljoin
from urllib.request import build_opener, HTTPRedirectHandler

from src.organization_cache import OrganizationCache, _utc, _unique_object
from src.private_runtime import (atomic_json, atomic_bytes, bounded_read,
    operational_lock, registry_root, safe_path)
from src.registry_csv import parse_csv
from src import registry_csv

RESOURCE = 'be5b7935-3922-45d4-9638-08871b17ec95'
METADATA_URL = 'https://data.gov.il/api/3/action/resource_show?id=' + RESOURCE
MAX_CSV_BYTES = 100 * 1024 * 1024


PACKAGE = 'c5ac01fb-c7ef-4e5e-ba81-e9e11c6f7bd9'
STORE = 'https://data.gov.il/api/3/action/datastore_search?'
MIN_RECORDS = 70_000  # The complete register had 76,397 rows in December 2026.
PAGE = 10_000
CSV_FIELDS = {registry_csv.ID, registry_csv.NAME, 'תאריך רישום עמותה', 'סטטוס עמותה',
              'שם עמותה באנגלית', 'מטרות עמותה'}


class SourceError(ValueError):
    pass


def official_url(url):
    if not isinstance(url, str) or re.search(r'[\x00-\x20\\\x7f]', url):
        raise SourceError('Invalid download URL')
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        raise SourceError('Invalid URL') from None
    if (parsed.scheme != 'https' or parsed.hostname not in {'data.gov.il', 'www.data.gov.il', 'e.data.gov.il'}
            or parsed.username is not None or parsed.password is not None or port not in (None, 443)
            or '#' in url or parsed.netloc.endswith(':')):
        raise SourceError('Download URL is not an allowed official source')
    return url


class NoAutomaticRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _open(url):
    # Close each intermediate response without reading an unbounded redirect body.
    opener = build_opener(NoAutomaticRedirects())
    for hop in range(5):
        try:
            return opener.open(official_url(url), timeout=20)
        except HTTPError as exc:
            if exc.code not in (301, 302, 303, 307, 308):
                raise
            with exc:
                targets = exc.headers.get_all('Location', [])
                if hop == 4 or len(targets) != 1 or not targets[0]:
                    raise SourceError('Invalid redirect') from None
                url = official_url(urljoin(url, targets[0]))


def _get(url, limit, *, expected_size=None):
    deadline = time.monotonic() + 60
    with _open(url) as response:
        official_url(response.geturl())
        if response.status != 200 or response.headers.get('Content-Range'):
            raise SourceError('Incomplete response')
        lengths = response.headers.get_all('Content-Length', [])
        if len(lengths) > 1 or (lengths and response.headers.get('Transfer-Encoding')):
            raise SourceError('Ambiguous response size')
        length = response.headers.get('Content-Length')
        length = int(length) if length is not None else None
        if length is not None and not 0 <= length <= limit:
            raise ValueError('Invalid response length')
        chunks, total = [], 0
        while True:
            if time.monotonic() > deadline:
                raise TimeoutError('Total download deadline exceeded')
            reader = getattr(response, 'read1', response.read)
            chunk = reader(min(65536, limit + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > limit:
                raise ValueError('Response exceeds byte limit')
        if time.monotonic() > deadline or (length is not None and length != total):
            raise ValueError('Truncated or timed-out response')
        if expected_size is not None and expected_size != total:
            raise ValueError('Official metadata size mismatch')
    return b''.join(chunks)


def _metadata():
    metadata = json.loads(_get(METADATA_URL, 1024 * 1024), object_pairs_hook=_unique_object)
    if not isinstance(metadata, dict) or metadata.get('success') is not True:
        raise ValueError('Invalid official metadata')
    resource = metadata.get('result')
    if (not isinstance(resource, dict) or resource.get('id') != RESOURCE
            or resource.get('package_id') != PACKAGE or resource.get('state') != 'active'
            or str(resource.get('format', '')).lower() != 'csv'):
        raise ValueError('Wrong official resource')
    size = resource.get('size')
    if type(size) is not int or not 0 < size <= MAX_CSV_BYTES:
        raise ValueError('Positive official metadata size required')
    path = urlsplit(official_url(resource.get('url'))).path
    if path not in {f'/dataset/{package}/resource/{RESOURCE}/download/{RESOURCE}.csv'
                    for package in (PACKAGE, 'moj-amutot')}:
        raise SourceError('Unexpected resource path')
    return resource


def _datastore(resource, *, page_size=None):
    """Accept only a complete, stable projection of the same official resource."""
    if (resource.get('datastore_active') is not True
            or resource.get('datastore_contains_all_records_of_source_file') is not True
            or not resource.get('hash') or not resource.get('last_modified')):
        raise SourceError('Unconfirmed datastore')
    page_size = page_size or PAGE
    fields = ['_id', registry_csv.ID, registry_csv.NAME]
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(fields[1:])
    count = last = received = 0
    total = None
    deadline = time.monotonic() + 180
    while total is None or count < total:
        if time.monotonic() > deadline:
            raise TimeoutError()
        query = urlencode(dict(resource_id=RESOURCE, limit=page_size, offset=count,
                               sort='_id asc', fields=','.join(fields)))
        raw = _get(STORE + query, min(12*1024*1024, MAX_CSV_BYTES-received))
        received += len(raw)
        page = json.loads(raw, object_pairs_hook=_unique_object)
        result = page['result']
        if total is None:
            total = result['total']
        rows = result['records']
        if (page.get('success') is not True or result['resource_id'] != RESOURCE
                or result.get('total_was_estimated') is not False
                or type(total) is not int or not MIN_RECORDS <= total <= 200_000
                or result['total'] != total or not isinstance(rows, list)
                or len(rows) != min(page_size, total-count)):
            raise SourceError('Incomplete datastore page')
        for row in rows:
            if set(row) != set(fields) or type(row['_id']) is not int or row['_id'] <= last:
                raise SourceError('Unexpected datastore sequence')
            last = row['_id']
            values = [row[key] for key in fields[1:]]
            if any(value is not None and not isinstance(value, (str, int)) for value in values):
                raise SourceError('Invalid field')
            writer.writerow(values)
        count += len(rows)
    current = _metadata()
    if any(resource.get(k) != current.get(k) for k in
           ('hash', 'last_modified', 'size', 'datastore_active', 'datastore_contains_all_records_of_source_file')):
        raise SourceError('Resource changed during download')
    return output.getvalue().encode('utf-8-sig')


def download_registry():
    resource = _metadata()
    try:
        raw = _get(resource['url'], MAX_CSV_BYTES, expected_size=resource['size'])
    except HTTPError as exc:
        exc.close()
        if exc.code != 403:
            raise
        return _datastore(resource), 'official_api'
    # CKAN's checksum is an additional transfer check. HTTPS establishes origin.
    checksum = resource.get('hash')
    if checksum:
        if not isinstance(checksum, str) or not re.fullmatch('[a-fA-F0-9]{32}|[a-fA-F0-9]{64}', checksum):
            raise SourceError('Unknown checksum format')
        digest = hashlib.md5(raw, usedforsecurity=False) if len(checksum) == 32 else hashlib.sha256(raw)
        if digest.hexdigest() != checksum.lower():
            raise SourceError('CSV checksum mismatch')
    return raw, 'official_download'



def _confirm_turnover(old, candidate, now):
    """Confirm small removals against a complete second official projection.

    Never send local identifiers. Different pagination avoids reusing the same
    page responses and both reads must yield identical verified identities.
    """
    removed = old.keys() - candidate['records'].keys()
    # At most one removal per 5,000 previous verified identities (0.02%).
    if (len(removed) * 5000 > len(old) or
            any(q['registration_number'] in removed for q in candidate['quarantine'])):
        raise SourceError('Unexpected loss of previously verified identities')
    other = parse_csv(_datastore(_metadata(), page_size=max(1, PAGE // 2)), imported_at=now)
    if (other['records'] != candidate['records']
            or other['quarantine'] != candidate['quarantine']):
        raise SourceError('Official reads disagree')
    return len(removed)


def _state(path, now):
    if not path.exists():
        return {}
    state = json.loads(bounded_read(path, 4096), object_pairs_hook=_unique_object)
    if not isinstance(state, dict) or set(state) - {'mode'} != {'last_official_success', 'last_manual_import', 'file_sha256'}:
        raise ValueError('Invalid refresh state')
    for field in ('last_official_success', 'last_manual_import'):
        if state[field] is not None:
            if _utc(datetime.fromisoformat(state[field])) > now:
                raise ValueError('Future refresh state')
    if not isinstance(state['file_sha256'], str) or len(state['file_sha256']) != 64:
        raise ValueError('Invalid refresh digest')
    return state


def registry_status(root, snapshot):
    """Read local metadata only. Never attribute another digest's success to this cache."""
    info = dict(count=0, source=None, updated=None, error=None, quarantined=0)
    if snapshot:
        info.update(count=len(snapshot['records']), updated=snapshot['imported_at'],
                    source='local', quarantined=len(snapshot['quarantine']))
        try:
            state = _state(safe_path(root/'sync-state.json'), datetime.now(timezone.utc))
            if state.get('file_sha256') == snapshot['file_sha256']:
                last = max(filter(None, [state['last_manual_import'], state['last_official_success']]), default=None)
                if last:
                    source = state.get('mode', 'manual_csv' if last == state['last_manual_import'] else 'official_download')
                    if source in ('manual_csv','official_api','official_download'):
                        info.update(updated=last, source=source)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
            info['error'] = 'state_invalid'
    try:
        path = safe_path(root/'last-attempt.json')
        if path.exists():
            attempt = json.loads(bounded_read(path, 8192), object_pairs_hook=_unique_object)
            if isinstance(attempt, dict) and attempt.get('status') == 'unavailable':
                info['error'] = attempt.get('reason') if isinstance(attempt.get('reason'), str) else 'unknown'
    except (ValueError, OSError, RecursionError):
        info['error'] = 'state_invalid'
    return info


def refresh(root=None, *, manual_csv=None, force=False, allow_large_change=False,
            downloader=None, clock=None):
    """All snapshots/cache stay local; failure never advances official due time.

    Manual imports never postpone an official check. Large shrink or
    quarantine changes require an explicit operator flag; no scheduled override.
    """
    root_path, now, imported = None, None, {}
    reason = 'setup_failed'
    try:
        root_path = registry_root(root)
        now = _utc((clock or (lambda: datetime.now(timezone.utc)))())
        with operational_lock(root_path):
            try:
                cache_path = safe_path(root_path / 'organizations.json')
                state_path = safe_path(root_path / 'sync-state.json')
                reason = 'cache_invalid'
                cache = OrganizationCache(cache_path, clock=lambda: now)
                reason = 'state_invalid'
                try:
                    state = _state(state_path, now)
                except (ValueError, TypeError, KeyError, RecursionError, OverflowError, OSError):
                    # A damaged timestamp must never suppress a due check.
                    state = {}
                checked = state.get('last_official_success')
                if (manual_csv is None and not force and checked and cache_path.exists()
                        and cache._registry and cache._registry["file_sha256"] == state["file_sha256"]
                        and (now.date() - _utc(datetime.fromisoformat(checked)).date()).days < 7):
                    return {'status': 'not_due', 'updated': False, 'last_official_success': checked}
                reason = 'network_or_input_unavailable'
                if manual_csv is not None:
                    mode = 'manual_csv'
                    raw = manual_csv if isinstance(manual_csv, bytes) else bounded_read(manual_csv, MAX_CSV_BYTES)
                elif downloader is not None:
                    raw, mode = downloader(), 'official_download'
                else:
                    raw, mode = download_registry()
                if not isinstance(raw, bytes) or len(raw) > MAX_CSV_BYTES:
                    raise ValueError('Invalid CSV download')
                reason = 'csv_invalid_or_abnormal_change'
                # Only the exact SHA-bound previously reviewed bytes get recovery.
                recover = hashlib.sha256(raw).hexdigest() == registry_csv.APPROVED_RECOVERY[0]
                parsed = parse_csv(raw, imported_at=now, recover_malformed=recover)
                old_count = len(cache._registry['records']) if cache._registry else 0
                new_count, rejected = len(parsed['records']), len(parsed['quarantine'])
                unchanged = cache._registry and cache._registry['file_sha256'] == parsed['file_sha256']
                if not recover and mode != 'official_api':
                    header = next(csv.reader([raw[:8192].split(b'\n',1)[0].decode(parsed['encoding'])], strict=True))
                    if (len(header) not in (22, 23) or not CSV_FIELDS.issubset(header)):
                        raise ValueError('Expected complete association CSV')
                removed = 0
                if not recover and new_count < MIN_RECORDS:
                    raise ValueError('Incomplete register')
                if not allow_large_change and not unchanged:
                    if new_count < old_count or rejected > max(10, (new_count + rejected) * .01):
                        raise ValueError('Incomplete or abnormal register')
                    if old_count and not cache._registry['records'].keys() <= parsed['records'].keys():
                        reason = 'registry_identity_loss'
                        if (manual_csv is not None or downloader is not None or recover
                                or new_count <= old_count or mode not in ('official_download','official_api')):
                            raise ValueError('Unconfirmed removal')
                        removed = _confirm_turnover(cache._registry['records'], parsed, now)
                digest = parsed['file_sha256']
                del parsed
                reason = 'snapshot_publication_failed'
                snapshots = safe_path(root_path / 'snapshots')
                snapshots.mkdir(exist_ok=True)
                if removed:
                    previous = safe_path(snapshots / (cache._registry['file_sha256'] + '.registry.json'))
                    if not previous.exists():
                        atomic_json(previous, cache._registry)
                    if json.loads(bounded_read(previous, MAX_CSV_BYTES), object_pairs_hook=_unique_object) != cache._registry:
                        raise ValueError('Previous registry archive differs')
                snapshot = safe_path(snapshots / (digest + '.csv'))
                # Repair an interrupted old snapshot from validated identical bytes.
                snapshot_durable = True
                if not snapshot.exists() or bounded_read(snapshot, MAX_CSV_BYTES) != raw:
                    snapshot_durable = atomic_bytes(snapshot, raw)
                reason = 'cache_import_failed'
                # Network checks can take minutes. Recheck the validated baseline
                # under the same writer lock as the atomic cache replacement.
                with cache._write_lock():
                    current = OrganizationCache(cache_path, clock=lambda: now)
                    if current._registry != cache._registry:
                        raise ValueError('Registry changed during download')
                    imported = current._import_registry_locked(raw, recover_malformed=recover)
                reason = 'state_publication_failed'
                state_durable = atomic_json(state_path, {
                    'last_official_success': state.get('last_official_success') if manual_csv else now.isoformat(),
                    'last_manual_import': now.isoformat() if manual_csv else state.get('last_manual_import'),
                    'file_sha256': digest, 'mode': mode})
                result = {'status': 'success', **imported, 'file_sha256': digest,
                          'mode': mode, 'confirmed_removals': removed,
                          'directory_durable': bool(snapshot_durable and state_durable
                                                    and imported.get('directory_durable', True))}
                try:
                    diagnostic_durable = atomic_json(safe_path(root_path / 'last-attempt.json'), {'at': now.isoformat(), **result})
                    result['diagnostic_saved'] = True
                    result['diagnostic_durable'] = diagnostic_durable
                except Exception:
                    result['diagnostic_saved'] = False
                return result
            except Exception as exc:
                if reason == 'network_or_input_unavailable' and isinstance(exc, (ValueError, KeyError, TypeError)):
                    reason = 'source_invalid'
                if isinstance(exc, HTTPError):
                    reason = 'http_403' if exc.code == 403 else 'http_error'
                    exc.close()
                elif isinstance(exc, SourceError) and reason != 'registry_identity_loss':
                    reason = 'source_invalid'
                result = {'status': 'unavailable', 'updated': imported.get('updated', False), 'reason': reason}
                try:
                    atomic_json(safe_path(root_path / 'last-attempt.json'), {'at': now.isoformat(), **result})
                except Exception:
                    pass
                return result

    except BlockingIOError:
        return {'status': 'unavailable', 'updated': False, 'reason': 'operation_busy'}
    except Exception:  # Network/provider/filesystem boundary: sanitized failures only.
        result = {'status': 'unavailable', 'updated': imported.get('updated', False), 'reason': reason}
        return result


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='backslashreplace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--manual-csv', type=Path)
    parser.add_argument('--force', action='store_true')
    parser.add_argument('--allow-large-change', action='store_true', help='Explicit reviewed shrink/quarantine override')
    args = parser.parse_args(argv)
    result = refresh(args.root, manual_csv=args.manual_csv, force=args.force,
                     allow_large_change=args.allow_large_change)
    labels = {'success': 'הרענון הושלם', 'not_due': 'טרם הגיע מועד הרענון השבועי',
              'unavailable': 'הרענון לא הושלם; בדקו אבחון מקומי. אם הרשת חסומה, אפשר לייבא CSV מקומי'}
    print(labels[result['status']])
    print(json.dumps(result, ensure_ascii=True, sort_keys=True))
    return 1 if result['status'] == 'unavailable' else 0


if __name__ == '__main__':
    raise SystemExit(main())
