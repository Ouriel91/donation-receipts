"""Offline, explicitly approved repair of managed Delta publications."""
import argparse
from contextlib import ExitStack
import json
from uuid import uuid4
from pathlib import Path

from src.account_config import load_account_config
from src.annual_excel_summary import write_summary
from src.combined_report import run_combined
from src.delta_sync import managed_rows, _publication_catalog, read_state
from src.organization_cache import OrganizationCache
from src.private_runtime import atomic_json, new_bytes, operational_lock, safe_path
from src.report_layout import apply_full_report
from src.review_publication import pending
from src.sync_state import digest, donation_date
from src.sync_workbook import (INDEX, filter_verified_pdf_rows, load, metadata, replace_verified,
                               refresh_published_rows, stamp_published_locations, write_index, write_sources, write_totals)
from src.user_scope import UserScope, annual_report, identifier


def _snapshot(scope, paths, token):
    """Create and verify a private, append-only recovery set before any writes."""
    folder = safe_path(scope.runtime / 'report-backups' / 'delta' / uuid4().hex)
    files = {}
    for path in paths:
        path = safe_path(path)
        relative = path.relative_to(scope.project)
        files[relative.as_posix()] = None
        if path.exists():
            raw = path.read_bytes()
            target = folder / relative
            new_bytes(target, raw)
            if target.read_bytes() != raw:
                raise ValueError('Recovery copy verification failed')
            files[relative.as_posix()] = digest(raw)
    new_bytes(folder / 'snapshot.json', json.dumps({'approval': token, 'files': files}).encode())
    return folder.name


def reconcile(scope, account, year, approve=None):
    account = identifier(account)
    scope.require_account(account)
    if not 1900 <= year <= 9998:
        raise ValueError('Invalid year')
    path = annual_report(scope.reports, account, year)
    with operational_lock(scope.runtime) as owner, ExitStack() as stack:
        marker = safe_path(scope.runtime / 'delta-repair-pending.json')
        combined = annual_report(scope.reports, 'combined', year)
        legacy = safe_path(combined.with_name(f'donation_summary_{year}.xlsx'))
        if pending(scope) or any(book.with_name('~$' + name).exists()
                                 for book in (path, combined, legacy) for name in (book.name, book.name[2:])):
            raise ValueError('Complete pending review and close Excel first')
        if not path.is_file():
            raise ValueError('Account workbook missing')
        before = path.read_bytes()
        wb = load(path)
        stack.callback(wb.close)
        if path.read_bytes() != before:
            raise ValueError('Workbook changed while opening')
        if INDEX not in wb or wb[INDEX]['D1'].value != 'Full report layout v1':
            raise ValueError('Expected a managed product workbook')
        catalog_path, state = _publication_catalog(scope.runtime, account)
        queue_path = safe_path(scope.runtime / f'delta-{account}.json')
        queue = read_state(queue_path, account)
        entries, rows = managed_rows(wb)
        original_amounts = {key: metadata(*pair).amount for key, pair in rows.items()}
        previous = {key: (ws.title, row) for key, (ws, row) in rows.items()}
        dependencies = [combined, legacy, scope.registry, scope.accounts / account / 'config.json']
        inputs = [digest(before), state, queue, account, year,
                  [digest(file.read_bytes()) if file.exists() else None for file in map(safe_path, dependencies)]]
        fingerprint = digest(json.dumps(inputs, sort_keys=True).encode())
        removed = filter_verified_pdf_rows(wb, entries, rows, state, scope.receipts / account, year=year)
        if not removed:
            if approve:
                raise ValueError('Preview changed')
            return {'removed': 0}
        changes = []
        amounts = []
        retained = set()
        for key, entry in entries.items():
            for old in entry.get('historical_publication_ids', []):
                if old in previous and old not in rows:
                    changes.append((previous[old], previous[key]))
                    amounts.append(original_amounts[old])
                    retained.add(key)
        if len(changes) != removed:
            raise ValueError('Unresolved archive ownership')
        for key in retained:
            date = donation_date(metadata(*rows[key]))
            if date is None or date.year != year:
                raise ValueError('Donation year mismatch')
            for sha in entries[key]['documents']:
                item = queue['documents'].get(sha)
                if item:
                    if item.get('review_decision') or not item['stage'].startswith('published'):
                        raise ValueError('Resolve pending decisions first')
                    item['logical_id'] = key
        token = digest(json.dumps([fingerprint, changes, entries], sort_keys=True).encode())
        if approve is None:
            return {'removed': removed, 'archive_to_survivor': changes, 'approval': token,
                    'amounts': amounts}
        if approve != token:
            raise ValueError('Preview changed')
        write_sources(wb, entries, rows, state, scope.receipts, account)
        write_totals(wb, rows, True, preserve_formulas=True)
        config = load_account_config(scope.accounts, account)
        apply_full_report(wb, rows, entries, state, scope.receipts, account, scope.runtime,
                          workbook_path=path, selected_ids=retained, scoped=True,
                          config=config, registry=OrganizationCache(scope.registry))
        refresh_published_rows(entries, {key: rows[key] for key in retained}, state, config, year)
        write_index(wb, entries)
        stamp_published_locations(wb, entries, rows)
        write_summary(wb, year, rows)
        backup = _snapshot(scope, [path, catalog_path, queue_path, combined, legacy,
                                   scope.runtime / 'product-run-state.json',
                                   scope.runtime / f'combined-{year}-intent.json'], token)
        new_bytes(marker, json.dumps({'snapshot': backup}).encode())
        replace_verified(path, before, wb, backup_dir=scope.runtime / 'report-backups' / account / str(year))
        atomic_json(catalog_path, state)
        if queue_path.exists():
            atomic_json(queue_path, queue)
        result = run_combined(scope, year, lock_owner=owner)
        if result.get('combined_pending'):
            raise ValueError('COMBINED pending. Restore the matched snapshot')
        marker.unlink()
        return {'removed': removed, 'combined': result, 'snapshot': backup}


def audit_year(scope, year, accounts, snapshot):
    """Read local publications only. Emit counts, never source or donor identifiers."""
    from collections import Counter
    from contextlib import closing
    from itertools import combinations
    from src.combined_report import _catalog, _read
    from src.delta_sync import all_rows
    from src.manual_exclusion import excluded_publications
    from src.receipt_deduplication import _identity, _possibly_same, consolidate_receipts
    from src.sync_workbook import _verified_reissue, _original_copy_pairs

    counts = Counter(verified=0, consolidated=0, suspicious=0, review=0)
    expected = {}
    publications = []
    for account in [*accounts, 'manual']:
        path = annual_report(scope.reports, account, year)
        if not path.is_file():
            continue
        catalog = _catalog(scope, account)
        accepted, rejected = _read(scope, account, year, catalog)
        counts['UNVERIFIED_SOURCE'] += len(rejected)
        counts['suspicious'] += len(rejected)
        for item in accepted:
            expected[account, item.publication] = item.hashes
            publications.append(item)
        with closing(load(path)) as wb:
            entries, rows = managed_rows(wb)
            excluded = excluded_publications(catalog, year) if account == 'manual' else set()
            positions = {(ws.title, n): key for key, (ws, n) in rows.items()}
            records = []
            owners = {}
            for coord, pair in all_rows(wb).items():
                key = positions.get(coord)
                if key in excluded:
                    counts['EXCLUDED'] += 1
                    continue
                index = Path(str(len(records)))
                owners[index] = key
                records.append((index, metadata(*pair)))
                entry = entries.get(key, {})
                if len(entry.get('documents', [])) > 1 or entry.get('historical_publication_ids'):
                    counts['consolidated'] += 1
            counts['MANUAL' if account == 'manual' else 'ACCOUNT_ROWS'] += len(records)
            state = dict(catalog, **catalog['decisions'])
            base = scope.receipts / account
            copies = _original_copy_pairs(rows, entries, state, base)
            conflicts = set()
            for group in consolidate_receipts(records):
                if group.suspected_group:
                    conflicts.add(group.suspected_group)
                    continue
                keys = [owners[key] for key in group.sources]
                if len(keys) < 2:
                    continue
                if any(key not in rows for key in keys):
                    counts['UNMANAGED'] += 1
                    counts['suspicious'] += 1
                    continue
                reasons = []
                preferred = _verified_reissue(keys, rows, entries, state, base, diagnostics=reasons)
                reason = reasons[0] if reasons else 'PROTECTED_OR_UNVERIFIED'
                if len(keys) == 2 and copies.get(keys[0], (None,))[0] == keys[1]:
                    counts['STRICT_OC'] += 1
                    counts['verified'] += 1
                else:
                    counts[reason] += 1
                    counts['verified' if preferred else 'review'] += 1
            counts['CONFLICT_OR_INCOMPLETE'] += len(conflicts)
            counts['review'] += len(conflicts)

    view = snapshot(year)
    visible = {}
    for row in view['rows']:
        for account, key, hashes in row['sources']:
            if (account, key) in visible:
                counts['DUPLICATE_PROVENANCE'] += 1
            visible[account, key] = (row['id'], frozenset(hashes.split(',')))
    counts['UI_ROWS'] = len(view['rows'])
    combined = annual_report(scope.reports, 'combined', year)
    if combined.is_file():
        from src.sync_workbook import ARCHIVE, ID_HEADER, headers
        from src.manual_exclusion import MARKER
        from src.annual_excel_summary import _column
        from web_ui import reporting_text
        from src.receipt_deduplication import receipt_amount
        displayed = {row['id']: (receipt_amount(str(row['money'])), row['tax'])
                     for row in view['rows']}
        with closing(load(combined)) as wb:
            published = {}
            for ws, n in all_rows(wb).values():
                cols = headers(ws)
                if any(cols.get(label) and ws.cell(n, cols[label]).value for label in (ARCHIVE, MARKER)):
                    continue
                col = cols.get(ID_HEADER)
                if col and (uid := ws.cell(n, col).value):
                    meta = metadata(ws, n)
                    tax = _column(ws, 'tax_report_number')
                    published[uid] = (receipt_amount(meta.amount),
                                      reporting_text(ws.cell(n, tax).value if tax else None))
            counts['COMBINED_ROWS'] = len(published)
            counts['UI_MISMATCH'] = sum(published.get(uid) != displayed.get(uid)
                                        for uid in published.keys() | displayed.keys())
    else:
        counts['COMBINED_MISSING'] = 1
    counts['SOURCE_MISMATCH'] = sum(expected.get(key) != visible.get(key, (None, None))[1]
                                    for key in expected.keys() | visible.keys())
    counts['STALE_OR_MISSING'] = int(bool(view['warning']) or not view['revision'])
    counts['UI_REVIEW'] = len(view['review'])
    counts['MISSING_SOURCE_REPORT'] = sum(entry['expected'] for entry in view['sourceCoverage'])
    # Count physical overlaps even if the workbook identities no longer match.
    for left, right in combinations(publications, 2):
        shared = left.hashes & right.hashes
        same = _identity(left.meta) == _identity(right.meta)
        if shared and not same:
            counts['SHA_IDENTITY_CONFLICT'] += 1
            counts['review'] += 1
        if left.account == right.account:
            continue
        if shared or _possibly_same(_identity(left.meta), _identity(right.meta)):
            if left.distinct or right.distinct:
                counts['CROSS_DISTINCT'] += 1
                continue
            ids = [visible.get((item.account, item.publication)) for item in (left, right)]
            if all(ids) and ids[0][0] == ids[1][0]:
                counts['CROSS_CONSOLIDATED'] += 1
            else:
                counts['CROSS_REVIEW'] += 1
                counts['review'] += 1
    return dict(counts)


def audit(scope, snapshot):
    from src.product import _accounts
    from src.combined_report import _catalog
    from src.sync_state import effective_metadata, read_run_state
    accounts = _accounts(scope)
    years = {int(folder.name) for account in [*accounts, 'manual', 'combined']
                    for folder in safe_path(scope.reports / account).glob('[0-9][0-9][0-9][0-9]')
                    if 1900 <= int(folder.name) <= 9998 and safe_path(folder).is_dir()}
    # Include years whose entire report directory has disappeared.
    for relative in read_run_state(scope.runtime)['reports']:
        parts = relative.split('/')
        if len(parts) == 3 and parts[1].isdigit() and 1900 <= int(parts[1]) <= 9998:
            years.add(int(parts[1]))
    for account in [*accounts, 'manual']:
        for item in _catalog(scope, account)['documents'].values():
            if item.get('metadata') and item.get('logical_id'):
                day = donation_date(effective_metadata(item))
                if day:
                    years.add(day.year)
    result = {}
    for year in sorted(years):
        try:
            result[year] = audit_year(scope, year, accounts, snapshot)
        except Exception as exc:
            # Workbook exceptions can include private paths and cell values.
            result[year] = _audit_failure(exc)
    return {'accounts': len(accounts), 'years': result, 'NO_YEARS': int(not years)}


def _audit_failure(exc):
    code = ('ACCESS_ERROR' if isinstance(exc, OSError) else
            'INVALID_DATA' if isinstance(exc, (KeyError, ValueError, TypeError)) else 'CHECK_FAILED')
    return {'AUDIT_INCOMPLETE': 1, code: 1}


def audit_command():
    import web_ui
    from src import installation
    try:
        # Avoid resolve()'s pending setup recovery even during a concurrent setup.
        if installation.CONFIG.exists():
            cfg = json.loads(safe_path(installation.CONFIG).read_bytes())
            root = installation.validate(Path(cfg['root']))
            if safe_path(root / '.installation').read_text('ascii') != installation.ID + cfg['binding']:
                raise ValueError
        elif safe_path(installation.SETTINGS / 'pending.json').exists() or not (root := installation.legacy()):
            raise ValueError
        web_ui.scope = UserScope.open('local', root)
        report = audit(web_ui.scope, web_ui.snapshot)
    except Exception as exc:
        report = _audit_failure(exc)
    print(json.dumps(report))
    return int('AUDIT_INCOMPLETE' in json.dumps(report) or report.get('NO_YEARS', 0))


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['--audit']:
        sys.exit(audit_command())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('account')
    parser.add_argument('year', type=int)
    parser.add_argument('--approve')
    args = parser.parse_args()
    print(json.dumps(reconcile(UserScope.open('local'), args.account, args.year, args.approve),
                     ensure_ascii=False))
