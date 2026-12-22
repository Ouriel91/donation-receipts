"""Forward-only Gmail discovery. Private queue != atomic Excel publication ledger."""
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import io
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

import openpyxl

from src.annual_excel_summary import summary_name, write_summary
from src.account_config import load_account_config
from src.gmail_runner import run_gmail
from src.manifest import load_manifest
from src.organization_cache import OrganizationCache
from src.private_runtime import atomic_json, operational_lock, registry_root, safe_path
from src.receipt_deduplication import (Donation, _identity, _possibly_same,
                                       consolidate_receipts, receipt_amount)
from src.receipt_summary import _extract_row, _finalize_row
from src.section46_live import LiveSection46
from src.sync_state import SyncError, digest, document_paths, effective_metadata, identity, provider_retryable
from src.sync_workbook import (ID_HEADER, INDEX, LIVE_HEADERS, donation_sheets, enrich_candidates,
                               headers, load, metadata, rebind_published_locations, replace_verified,
                               signature, stamp_published_locations,
                               write_index, write_sources, write_totals, archived_duplicate, same_historical_review, validate_historical_archives, refresh_published_rows)

OVERLAP = timedelta(hours=48)


def discovery_error_reason(exc):
    """Allowlisted reason only: never provider response, IDs or exception text."""
    from googleapiclient.errors import HttpError
    from google.auth.exceptions import RefreshError
    if isinstance(exc, HttpError):
        return 'http_' + str(exc.resp.status) if type(exc.resp.status) is int else 'http_error'
    if isinstance(exc, RefreshError):
        return 'authentication_required'
    if provider_retryable(exc):
        return 'network_failure'
    if isinstance(exc, ValueError):
        return 'invalid_provider_or_state'
    return 'provider_or_storage_failure'


def discovery_counts(state):
    progress = state.get('discovery', {})
    ids = progress.get('ids', {})
    return {'pages': progress.get('pages', 0), 'discovered': len(ids),
            'descriptors_completed': sum(value is not None for value in ids.values()),
            'listing_complete': bool(progress.get('listed')), 'resumable': bool(progress),
            'unavailable_messages': sum(isinstance(v, dict) and bool(v.get('discovery_unavailable')) for v in ids.values())}


def read_state(path, account):
    state = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {
        'version': 1, 'account': account, 'checkpoint': None, 'messages': {}, 'documents': {}}
    if (state.get('version') != 1 or state.get('account') != account
            or not isinstance(state.get('messages'), dict) or not isinstance(state.get('documents'), dict)):
        raise SyncError('invalid_delta_state', 'Restore private delta state before retry')
    stages = {'downloaded', 'extracted', 'validated', 'enriched', 'published', 'published_recheck', 'review', 'review_existing', 'review_not_donation', 'review_deferred_year', 'legacy_published', 'legacy_handoff'}
    if (any(not isinstance(d, dict) or d.get('stage') not in stages for d in state['documents'].values())
            or any(not isinstance(m, dict) or m.get('stage') not in {'discovered', 'ingested', 'legacy_processed', 'unavailable'}
                   for m in state['messages'].values())):
        raise SyncError('invalid_delta_state', 'Invalid durable processing stage')
    if state.get('checkpoint') is not None:
        stamp = datetime.fromisoformat(state['checkpoint'])
        if stamp.utcoffset() is None:
            raise SyncError('invalid_delta_checkpoint', 'Checkpoint must include timezone')
    return state


def record_coverage(state, start, end):
    """Merge completed half-open epoch intervals for this attachment query."""
    if type(start) is not int or type(end) is not int or start >= end:
        raise SyncError('invalid_coverage', 'Invalid attachment discovery interval')
    spans = sorted([*coverage_intervals(state), [start, end]])
    merged = []
    for left, right in spans:
        if merged and left <= merged[-1][1]:
            merged[-1][1] = max(right, merged[-1][1])
        else:
            merged.append([left, right])
    state['attachment_coverage'] = merged


def coverage_intervals(state):
    spans = state.get('attachment_coverage', [])
    if not isinstance(spans, list) or any(
        not isinstance(span, list) or len(span) != 2
        or any(type(value) is not int for value in span) or span[0] >= span[1]
        for span in spans
    ):
        raise SyncError('invalid_coverage', 'Invalid attachment discovery intervals')
    return spans


def discovery_window(state, now, operating_timezone, initial_floor=None):
    local = now.astimezone(ZoneInfo(operating_timezone))
    if initial_floor is None:
        initial_floor = state.get('discovery_floor')
    if initial_floor is not None:
        try:
            floor = datetime.fromisoformat(initial_floor)
            if floor.utcoffset() is None or floor > now:
                raise ValueError
        except (TypeError, ValueError):
            raise SyncError('invalid_discovery_floor', 'Use an ISO timestamp with timezone at or before run start') from None
    else:
        # Maintain the standalone command's historical first-use default.
        floor = datetime(local.year, 1, 1, tzinfo=local.tzinfo)
    cutoff = int(now.timestamp())
    point = int(floor.timestamp())
    if state['checkpoint']:
        checkpoint = datetime.fromisoformat(state['checkpoint'])
        if checkpoint > now:
            raise SyncError('future_delta_checkpoint', 'Check system clock before retry')
        if initial_floor is None:
            matching = [left for left, right in coverage_intervals(state)
                        if left <= int(checkpoint.timestamp()) < right]
            if not matching:
                raise SyncError('discovery_floor_required',
                                'Legacy checkpoint has no validated coverage; supply --discovery-floor')
            floor = datetime.fromtimestamp(min(matching), timezone.utc)
            point = int(floor.timestamp())
    elif initial_floor is None and state.get('annual_completed') and not coverage_intervals(state):
        raise SyncError('discovery_floor_required',
                        'Legacy annual sync has no validated forward coverage; supply --discovery-floor')
    for left, right in sorted(coverage_intervals(state)):
        if right > cutoff + 1:
            raise SyncError('future_delta_coverage', 'Check system clock before retry')
        if left <= point < right:
            point = min(right, cutoff)
    start = (max(floor, datetime.fromtimestamp(point - 1, timezone.utc) - OVERLAP)
             if point > int(floor.timestamp()) else floor)
    query = f'has:attachment after:{int(start.timestamp()) - 1} before:{cutoff + 1}'
    return start, query


def parsed_date(meta, now):
    try:
        value = datetime.strptime(meta.receipt_date, '%d/%m/%Y').date()
        return value if 1900 <= value.year and value <= now.date() + timedelta(days=1) else None
    except ValueError:
        return None


class QueuedProvider:
    """Reuse production ingestion; queued message is durable before download."""
    def __init__(self, provider, message, item=None, receipts_dir=None, persist=None):
        self.provider, self.message, self.account_dir = provider, message, provider.account_dir
        self.item, self.receipts_dir, self.persist = item, receipts_dir, persist

    def fetch_emails(self):
        return [self.message]

    def download_attachment(self, message_id, attachment_id):
        saved = (self.item or {}).get('attachments', {}).get(attachment_id)
        if saved:
            try:
                base = safe_path(Path(self.receipts_dir) / self.account_dir.name)
                source = safe_path(base / saved['path'])
            except (ValueError, OSError) as exc:
                raise SyncError('invalid_attachment_source', 'Unsafe saved attachment') from exc
            if not source.is_relative_to(base):
                raise SyncError('invalid_attachment_source', 'Unsafe saved attachment')
            if source.is_file():
                try:
                    raw = source.read_bytes()
                except OSError as exc:
                    raise SyncError('saved_attachment_io', 'Cannot read validated saved attachment') from exc
                if digest(raw) != saved['sha256']:
                    raise SyncError('document_changed', 'Saved attachment changed')
                return raw
        return self.provider.download_attachment(message_id, attachment_id)

    def attachment_saved(self, attachment_id, source, content):
        self.item.setdefault('attachments', {})[attachment_id] = {
            'path': source.relative_to(Path(self.receipts_dir)/self.account_dir.name).as_posix(),
            'sha256': digest(content)}
        self.persist()


def ingest(state, path, provider, receipts_dir, manifest_path, config, now, *, allow_downloads=True, reusable=None):
    from googleapiclient.errors import HttpError

    stats = Counter()
    for key, item in state['messages'].items():
        if not allow_downloads or item['stage'] != 'discovered':
            continue
        if (item.get('reason') in {'ingestion_retry', 'message_not_found', 'message_unavailable',
                                   'provider_retry', 'legacy_source_recovery', 'unreadable_pdf'}
                or item['message'].get('discovery_unavailable')):
            reason = 'message_not_found' if item['message'].get('discovery_unavailable') else item.get('reason')
            if not callable(getattr(type(provider), 'fetch_message', None)):
                if reason == 'message_not_found':
                    item['reason'] = reason
                    atomic_json(path, state)
                    continue
            else:
                try:
                    fresh = provider.fetch_message(key)
                except Exception as exc:
                    if isinstance(exc, HttpError) and exc.resp.status in {404, 410}:
                        item['reason'] = 'message_unavailable' if exc.resp.status == 410 else 'message_not_found'
                        if exc.resp.status == 410:
                            item['stage'] = 'unavailable'
                    elif provider_retryable(exc):
                        item['reason'] = 'provider_retry'
                    else:
                        raise
                    atomic_json(path, state)
                    continue
                if fresh.get('message_id') != key:
                    raise SyncError('message_identity_changed', 'Refreshed Gmail identity changed')
                item['message'] = fresh
                atomic_json(path, state)
        # Persist provenance before the runner can write the manifest. A crash
        # before queue acknowledgement must resume ordinary Delta ingestion.
        if not item.get('ingest_started'):
            item['ingest_started'] = True
            atomic_json(path, state)
        result = run_gmail(QueuedProvider(provider, item['message'], item, receipts_dir, lambda: atomic_json(path, state)), receipts_dir,
                           manifest_path, False, reprocess=True, resumable=True, pdf_only=True, retain_unreadable=reusable is not None)[0]
        for value in result.get('planned_paths', []):
            source = safe_path(value)
            key = digest(source.read_bytes())
            entry = state['documents'].setdefault(key, {
                'paths': [], 'logical_id': None, 'stage': 'downloaded'})
            if item.get('legacy_recovery') and entry['stage'] == 'downloaded':
                entry['legacy_recovery'] = True
            relative = source.relative_to(safe_path(Path(receipts_dir) / state['account'])).as_posix()
            if relative not in entry['paths']:
                entry['paths'].append(relative)
            item.setdefault('documents', [])
            if key not in item['documents']:
                item['documents'].append(key)
        for key in item.get('documents', []):
            entry = state['documents'][key]
            if entry['stage'] != 'downloaded':
                continue
            for value in item.get('known_saved_sources', []):
                source = safe_path(value)
                if source.is_relative_to(safe_path(Path(receipts_dir)/state['account'])) and source.is_file() and digest(source.read_bytes()) == key:
                    entry.update(stage='legacy_published', legacy_source_evidence={'source_sha256':key})
                    break
        item['ingestion_result'] = result['status']
        if result.get('retry_required'):
            item['reason'] = 'ingestion_retry' if reusable is None else ('provider_retry' if result.get('provider_retries') else
                              'unreadable_pdf' if result.get('unreadable_pdfs') else 'ingestion_retry')
        if not result.get('retry_required'):
            item.pop('reason', None)
            item['stage'] = 'ingested'  # Does NOT mean published.
            if item.get('legacy_recovery') and item.get('documents'):
                item['reason'] = 'legacy_publication_handoff'
        atomic_json(path, state)
    from src.manifest import load_attachment_origins
    origins = load_attachment_origins(manifest_path, state['account'])
    for sha, entry in state['documents'].items():
        if sha in origins:
            entry['attachment_origins'] = origins[sha]
    for entry in state['documents'].values():
        if 'metadata' in entry or entry['stage'] == 'legacy_published':
            continue
        base = safe_path(Path(receipts_dir) / state['account'])
        paths = [safe_path(base / relative) for relative in entry['paths']]
        if any(not candidate.is_relative_to(base) for candidate in paths):
            raise SyncError('document_outside_account', 'Queued source is outside the account')
        source = next((candidate for candidate in paths if candidate.is_file()), None)
        if source is None:
            entry.update(stage='review', reason='document_source_unavailable')
            atomic_json(path, state)
            continue
        key = digest(source.read_bytes())
        if state['documents'].get(key) is not entry:
            raise SyncError('document_changed', 'Queued original PDF changed')
        cached = (reusable or {}).get('documents', {}).get(key)
        if (cached and cached.get('table_amount_revision') == 1
                and cached.get('tax_layout_revision') == 1
                and source in document_paths(receipts_dir, state['account'], reusable, [key])):
            extracted = cached['metadata']
            stats['extractions_reused'] += 1
        else:
            stats['extractions_performed'] += 1
            extracted = asdict(_extract_row(source, state['account'], config, now.year))
        entry.update(metadata=extracted, stage='legacy_handoff' if entry.get('legacy_recovery') else 'extracted')
        if reusable is None or 'לא ניתן לקרוא את הקובץ' not in extracted.get('notes', ''):
            entry['table_amount_revision'] = 1
            if reusable is not None:
                entry['tax_layout_revision'] = 1
        entry.pop('reason', None)
        atomic_json(path, state)
    return stats


def managed_rows(wb):
    """Read only actual ledger identities; historical baseline receives no IDs."""
    entries, rows = {}, {}
    if INDEX in wb.sheetnames:
        index = wb[INDEX]
        if index['A1'].value != 'Donation ID' or index['B1'].value != 'Publication v1':
            raise SyncError('invalid_publication_index', 'Publication index invalid')
        for key, payload in index.iter_rows(min_row=2, max_col=2, values_only=True):
            if key is None and payload is None:
                continue
            if not key or key in entries:
                raise SyncError('invalid_publication_index', 'Duplicate publication identity')
            entries[key] = json.loads(payload)
    rebind_published_locations(wb, entries)
    for ws in donation_sheets(wb):
        col = headers(ws).get(ID_HEADER)
        if col:
            for row in range(2, ws.max_row + 1):
                if archived_duplicate(ws, row):
                    continue
                key = ws.cell(row, col).value
                if key:
                    if key not in entries or key in rows:
                        raise SyncError('invalid_publication_index', 'Unindexed or duplicate donation identity')
                    rows[key] = (ws, row)
    if set(rows) != set(entries):
        raise SyncError('removed_published_row', 'Managed donation missing; restore locally')
    validate_historical_archives(wb, entries)
    return entries, rows


def all_rows(wb):
    # Ephemeral coordinates for totals, NEVER persisted as donation identities.
    return {(ws.title, row): (ws, row) for ws in donation_sheets(wb)
            for row in range(2, ws.max_row + 1)
            if not archived_duplicate(ws, row)
            and any(ws.cell(row, col).value is not None for col in headers(ws).values())}


def targeted_history_conflict(wb, managed, candidate):
    owned = {(ws.title, row) for ws, row in managed.values()}
    for coord, (ws, row) in all_rows(wb).items():
        if coord not in owned and _possibly_same(_identity(candidate), _identity(metadata(ws, row))):
            # Similarity, even a complete metadata match, is NOT physical identity.
            # No source scan, fabricated legacy IDs, merging or dropping history.
            return True
    return False


def candidate_identity_uncertain(wb, managed, candidate):
    """Withhold annual additions lacking reliable identity exclusion evidence.

    Matching/consolidation still belongs to receipt_deduplication. Missing identity
    is not evidence that a receipt is new, especially around corrected old rows.
    """
    key=_identity(candidate)
    if any(value is None for value in key):
        return True
    owned={(ws.title,row) for ws,row in managed.values()}
    for coord,(ws,row) in all_rows(wb).items():
        if coord in owned:
            continue
        old=_identity(metadata(ws,row))
        if old[0]==key[0] and old[1] is None:
            return True
        if old[0] is None and old[1] in (None,key[1]):
            return True
    return False


def publish_pending(state, state_path, receipts_dir, reports_dir, root, config, allowed, now, baseline_year=None, public_registry=None, identity_scope=None, report_stamps=None):
    counts = Counter(published=0, reports_updated=0, review=0, api_requests=0)
    from src.sync_state import stage_saved_table_amounts, stage_saved_tax_layout
    stage_saved_table_amounts(state, receipts_dir, state['account'], config, allowed)
    stage_saved_tax_layout(state, receipts_dir, state['account'], config, allowed)
    records = [(Path(key), effective_metadata(entry)) for key, entry in sorted(state['documents'].items())
               if 'metadata' in entry and entry['stage'] not in {'review_existing','review_not_donation','legacy_handoff'}
               and not (entry['stage']=='review_deferred_year' and parsed_date(effective_metadata(entry),now)
                        and parsed_date(effective_metadata(entry),now).year not in allowed)]
    distinct=[(path,meta) for path,meta in records if state['documents'][str(path)].get('review_decision',{}).get('action')=='distinct']
    normal=[(path,meta) for path,meta in records if state['documents'][str(path)].get('review_decision',{}).get('action')!='distinct']
    groups = consolidate_receipts(normal) + [Donation(meta,(path,)) for path,meta in distinct]
    books = {}
    live = None
    try:
        if baseline_year is not None:
            output = safe_path(Path(reports_dir)/state['account']/str(baseline_year)/f'donation_summary_{baseline_year}.xlsx')
            if not output.is_file():
                raise SyncError('baseline_workbook_missing', 'Existing annual workbook required')
            if any(output.with_name(name).exists() for name in ('~$'+output.name, '~$'+output.name[2:])):
                raise SyncError('workbook_open', 'Close Excel before annual baseline')
            wb = load(output)
            from src.annual_baseline import check_layout
            check_layout(wb)
            original = signature(wb)
            entries, rows = managed_rows(wb)
            from src.sync_review import check_existing
            for entry in state['documents'].values():
                if entry['stage']=='review_existing' and entry['review_decision']['proof']['tax_year']==baseline_year:
                    check_existing(entry,wb)
            books[baseline_year] = dict(wb=wb, path=output, before=output.read_bytes(), original=original,
                entries=entries, rows=rows, additions={}, assignments={}, rechecks={})
        for group in groups:
            keys = [str(p) for p in group.sources]
            docs = [state['documents'][key] for key in keys]
            if all(d.get('stage') == 'published' for d in docs):
                continue
            date = parsed_date(group.metadata, now)
            reason = ('invalid_donation_date' if date is None else
                      'unauthorized_tax_year' if date.year not in allowed else
                      'invalid_donation_amount' if receipt_amount(group.metadata.amount) is None else
                      'candidate_duplicate_review' if group.suspected_group is not None else None)
            if reason:
                for doc in docs:
                    if doc.get('stage', '').startswith('published'):
                        doc['recheck_deferred_reason'] = reason
                        counts['deferred_rechecks'] += 1
                    else:
                        doc.update(stage='review', reason=reason)
                        counts['review'] += 1
                continue
            year = date.year
            if year not in books:
                output = safe_path(Path(reports_dir) / state['account'] / str(year) / f'donation_summary_{year}.xlsx')
                if any(output.with_name(name).exists() for name in
                       ('~$' + output.name, '~$' + output.name[2:])):
                    raise SyncError('workbook_open', 'Close Excel before retry; pending work retained')
                before = output.read_bytes() if output.exists() else None
                wb = load(output) if before else openpyxl.Workbook()
                if not before:
                    wb.remove(wb.active)
                original = signature(wb)
                entries, rows = managed_rows(wb)
                books[year] = dict(wb=wb, path=output, before=before, original=original,
                                   entries=entries, rows=rows, additions={}, assignments={}, rechecks={})
            book = books[year]
            matched = {key for key, entry in book['entries'].items() if set(entry['documents']).intersection(keys)}
            known = {doc['logical_id'] for doc in docs if doc.get('logical_id')}
            if len(matched | known) > 1:
                if matched and known <= matched and same_historical_review(book['entries'], matched):
                    # Existing explicitly unresolved multi-row source association:
                    # preserve both publications and queue a review, never select
                    # one arbitrarily or insert another donation on Delta resume.
                    for doc in docs:
                        doc.update(stage='review', reason='historical_duplicate_candidate',
                                   logical_id=None, historical_review_ids=sorted(matched))
                    counts['review'] += len(docs)
                    continue
                if matched or any(d.get('stage','').startswith('published') for d in docs):
                    raise SyncError('conflicting_publications', 'Candidate references multiple publications')
                # Pending sidecar IDs are NOT successful workbook publications.
                # Retain an unresolved candidate instead of blocking old rows.
                for doc in docs:doc.update(stage='review',reason='candidate_duplicate_review')
                counts['review'] += 1
                continue
            donation_id = next(iter(matched | known), identity(identity_scope or state['account'], keys))
            if donation_id not in book['entries']:
                if known and any(doc.get('stage', '').startswith('published') for doc in docs):
                    raise SyncError('removed_published_row', 'Previously published donation absent')
                explicitly_distinct=all(doc.get('review_decision',{}).get('action')=='distinct' for doc in docs)
                historical_conflict=targeted_history_conflict(book['wb'], book['rows'], group.metadata)
                needs_strict_check=baseline_year is not None or any(d.get('needs_identity_review') for d in docs)
                identity_uncertain=needs_strict_check and candidate_identity_uncertain(book['wb'],book['rows'],group.metadata)
                if not explicitly_distinct and (historical_conflict or identity_uncertain):
                    for doc in docs:
                        doc.update(stage='review', reason='historical_duplicate_candidate')
                        if identity_uncertain:doc['needs_identity_review']=True
                    counts['review'] += 1
                    continue
                paths = document_paths(receipts_dir, state['account'], state, keys)
                if not paths:
                    for doc in docs:
                        doc.update(stage='review', reason='document_source_unavailable')
                    counts['review'] += 1
                    continue
                from src.sync_workbook import preferred_group_paths
                preferred = preferred_group_paths(paths, state['account'], state, group.metadata)
                meta = _finalize_row(group.metadata, config, year)
                if preferred != paths:
                    meta.file_name = preferred[0].name
                book['additions'][donation_id] = Donation(meta, preferred)
            else:
                book['rechecks'][donation_id] = book['rows'][donation_id]
            book['assignments'][donation_id] = keys
            for doc in docs:
                doc.update(logical_id=donation_id, stage='validated')
        # Open only authorized existing publications with a staged source repair.
        for item in state['documents'].values():
            if not (item.get('table_amount_candidate') or item.get('tax_layout_candidate')) or not item.get('logical_id') or not item.get('metadata'):
                continue
            date = parsed_date(effective_metadata(item), now)
            if date is None or date.year not in allowed or date.year in books:
                continue
            output = safe_path(Path(reports_dir) / state['account'] / str(date.year) / f'donation_summary_{date.year}.xlsx')
            if not output.is_file():
                continue
            if any(output.with_name(name).exists() for name in ('~$'+output.name, '~$'+output.name[2:])):
                raise SyncError('workbook_open', 'Close Excel before retry; pending work retained')
            wb = load(output)
            original = signature(wb)
            entries, rows = managed_rows(wb)
            if item['logical_id'] not in entries:
                wb.close()
                continue
            books[date.year] = dict(wb=wb, path=output, before=output.read_bytes(), original=original,
                entries=entries, rows=rows, additions={}, assignments={}, rechecks={})
        # Persist candidates and review BEFORE API/publication; validated != published.
        atomic_json(state_path, state)
        if baseline_year is not None or any(b['assignments'] for b in books.values()):
            live = LiveSection46(root / 'section46-live.json', OrganizationCache(public_registry or root / 'organizations.json'))
            dates = defaultdict(set)
            for book in books.values():
                metas = [item.metadata for item in book['additions'].values()]
                metas += [metadata(ws, row) for ws, row in book['rechecks'].values()]
                if book is books.get(baseline_year):
                    metas += [metadata(ws, row) for ws, row in all_rows(book['wb']).values()]
                for meta in metas:
                    date = parsed_date(meta, now)
                    if date and re.fullmatch(r'[0-9]{9}', meta.registration_number):
                        dates[meta.registration_number].add(date)
            for number, donated_dates in dates.items():
                evidence = [live.registry.lookup_tax(number, date) for date in donated_dates]
                covered = all(e['section46_status'] != 'unknown' and not e['stale'] and not e['conflict'] for e in evidence)
                live.prepare(number, identity_only=covered)
        for year, book in sorted(books.items()):
            from src.sync_workbook import apply_verified_table_amounts, apply_verified_tax_layout
            repaired = apply_verified_table_amounts(book['entries'], book['rows'], state,
                                                   Path(receipts_dir) / state['account'], year)
            tax_repaired = apply_verified_tax_layout(book['entries'], book['rows'], state,
                                                    Path(receipts_dir) / state['account'], year)
            if not book['assignments'] and year != baseline_year and not repaired and not tax_repaired:
                continue
            counts['amount_repairs'] += repaired
            counts['tax_layout_repairs'] += tax_repaired
            if live is None:
                live = LiveSection46(root / 'section46-live.json', OrganizationCache(public_registry or root / 'organizations.json'))
            wb, entries = book['wb'], book['entries']
            if year == baseline_year:
                audit=wb['Sync review decisions'] if 'Sync review decisions' in wb.sheetnames else wb.create_sheet('Sync review decisions')
                if audit['A1'].value is None:
                    for col,label in enumerate(['Document SHA256','Decision JSON'],1):audit.cell(1,col,label)
                existing={(r[0],r[1]) for r in audit.iter_rows(min_row=2,values_only=True)}
                for key,entry in state['documents'].items():
                    for decision in entry.get('review_history',[]):
                        value=json.dumps(decision,sort_keys=True,ensure_ascii=True)
                        if (key,value) not in existing:
                            audit.append([key,value]);existing.add((key,value))
                from src.annual_baseline import enrich_existing
                with TemporaryDirectory(prefix='donation-annual-') as folder:
                    baseline_entries = enrich_existing(wb, all_rows(wb), root, live, config, Path(folder), digest(book['before']))
                for key, (ws, row) in book['rows'].items():
                    entries[key]['managed'].update(baseline_entries[(ws.title, row)]['managed'])
            # New/pending rows retain stable publication identity.
            changed_rows = dict(book['rechecks'])
            with TemporaryDirectory(prefix='donation-delta-') as folder:
                enrich_candidates(wb, entries, changed_rows, book['additions'], root, live, config,
                                  Path(folder), digest(book['before']) if book['before'] else None)
            book['rows'].update(changed_rows)
            for key, doc_keys in book['assignments'].items():
                ws, row = book['rows'][key]
                for doc in doc_keys:
                    state['documents'][doc].update(stage='enriched',
                        identity_status='official_registry' if live.registry.official_identity(
                            metadata(ws, row).registration_number) else 'unverified',
                        section46_status=ws.cell(row, headers(ws)[LIVE_HEADERS[0]]).value)
            atomic_json(state_path, state)
            for key, docs in book['assignments'].items():
                entries[key]['documents'] = sorted(set(entries[key]['documents']) | set(docs))
            from src.sync_workbook import apply_group_copy_preference
            # Only newly assigned/rechecked Delta publications, not unrelated historical rows.
            assigned_rows = {key: book['rows'][key] for key in book['assignments']}
            preferred_rows = apply_group_copy_preference(entries, assigned_rows, state, Path(receipts_dir) / state['account'])
            from src.report_layout import _pdf_audit, _report_field_columns, _write_pdf_link
            for key in preferred_rows:
                ws, row = book['rows'][key]
                cell = ws.cell(row, _report_field_columns(ws)['file_name'])
                current = cell.hyperlink.target if cell.hyperlink else None
                prior = _pdf_audit(wb).get(f'{ws.title}!{cell.coordinate}', (None, {}))[1]
                sources = document_paths(receipts_dir, state['account'], state, entries[key]['documents'])
                preferred = document_paths(receipts_dir, state['account'], state, [entries[key]['representative_document']])
                if (preferred and cell.comment is None and cell.data_type != 'f'
                        and current and (current == prior.get('target') or key in book['additions'])
                        and any(current in (path.resolve().as_uri(), str(path.resolve())) for path in sources)):
                    _write_pdf_link(wb, cell, key, (preferred[0], 'verified', 'dedup_representative'),
                                    book['rows'], entries, counts)
            write_sources(wb, entries, book['rows'], state, receipts_dir, state['account'])
            if baseline_year is not None or state.get('annual_completed'):
                from src.annual_baseline import normalize_months, check_layout
                check_layout(wb)
                normalize_months(wb)
            archive = None
            if year == baseline_year and 'סיכום' in wb.sheetnames:
                archive = wb.copy_worksheet(wb['סיכום'])
                archive.title = 'סיכום לפני baseline'
            write_totals(wb, all_rows(wb), INDEX in wb.sheetnames, preserve_formulas=bool(repaired or tax_repaired))
            if archive is not None:
                from src.sync_workbook import summary_cells
                if any(summary_cells(ws) == summary_cells(archive) for ws in wb if ws is not archive):
                    wb.remove(archive)
                else:
                    archive.sheet_state = 'hidden'
            refresh_published_rows(entries, book['rows'], state, config, year)
            write_index(wb, entries)
            if summary_name(year) in wb:
                stamp_published_locations(wb, entries, book['rows'])
                write_summary(wb, year, book['rows'])
            content = signature(wb)
            changed = content != book['original']
            if changed:
                if (repaired or tax_repaired or baseline_year is not None or state.get('annual_completed')
                        or INDEX in wb and wb[INDEX]['D1'].value == 'Full report layout v1'):
                    replace_verified(book['path'], book['before'], wb,
                        backup_dir=root/'report-backups'/state['account']/str(year))
                else:
                    replace_verified(book['path'], book['before'], wb)
                counts['reports_updated'] += 1
            if report_stamps is not None and book['path'].is_file():
                from src.sync_workbook import interactive_signature
                name = book['path'].relative_to(safe_path(reports_dir)).as_posix()
                report_stamps[name] = {
                    'workbook_sha256': digest(book['path'].read_bytes()),
                    'content_digest': digest(repr((content, interactive_signature(wb))).encode()),
                    'digest_version': 1, 'changed': changed,
                }
            # Workbook ledger was committed atomically FIRST. A crash before
            # this acknowledgement recovers by matched document hashes above.
            counts['published'] += len(book['additions'])
            for key, docs in book['assignments'].items():
                ws, row = book['rows'][key]
                status = ws.cell(row, headers(ws)[LIVE_HEADERS[0]]).value
                for doc in docs:
                    state['documents'][doc].update(stage='published' if (status in ('מאושר', 'אין אישור מוכח לתאריך')
                                                   and state['documents'][doc].get('identity_status') == 'official_registry')
                                                   else 'published_recheck', section46_status=status)
                    state['documents'][doc].pop('reason', None)
                    state['documents'][doc].pop('publication_pending', None)
                    state['documents'][doc].pop('recheck_deferred_reason', None)
            atomic_json(state_path, state)
        if live:
            counts.update(live.counts)
        return dict(counts)
    finally:
        for book in books.values():
            book['wb'].close()


def legacy_publication_proven(entry, root, receipts_dir, reports_dir, account):
    from src.annual_baseline import stored_source
    from src.sync_state import donation_date
    from src.user_scope import annual_report

    saved = entry.get('saved_files', [])
    catalog_path = safe_path(root / f'sync-{account}.json')
    if not saved or not catalog_path.is_file():
        return False
    catalog = json.loads(catalog_path.read_bytes())
    if catalog.get('version') != 1 or not isinstance(catalog.get('documents'), dict):
        raise SyncError('invalid_catalog', 'Cannot verify legacy publication')
    for value in saved:
        source = safe_path(stored_source(value, Path.cwd()))
        base = safe_path(Path(receipts_dir) / account)
        if not source or not source.is_relative_to(base) or not source.is_file():
            return False
        sha = digest(source.read_bytes())
        item = catalog['documents'].get(sha)
        if not item or source not in document_paths(receipts_dir, account, catalog, [sha]):
            return False
        date = donation_date(effective_metadata(item))
        if date is None:
            return False
        output = annual_report(reports_dir, account, date.year)
        if not output.is_file():
            return False
        wb = load(output)
        try:
            entries, rows = managed_rows(wb)
            if not any(sha in entries[key]['documents'] for key in rows if key in entries):
                return False
        finally:
            wb.close()
    return True


def recover_legacy_message(key, item, manifest, state, root, receipts_dir, reports_dir, provider):
    """Resolve proven publications or stage validated sources for Phase 3C."""
    from src.annual_baseline import stored_source

    account = state['account']
    if legacy_publication_proven(manifest, root, receipts_dir, reports_dir, account):
        return {'stage': 'legacy_processed', 'publication_proof': 'validated'}
    saved = manifest.get('saved_files')
    if saved == []:
        # The resumable runner writes this only after completing inspection
        # with no supported saved attachment and no download failures.
        return {'stage': 'legacy_processed', 'ingestion_result': 'no_saved_attachments'}

    catalog_path = safe_path(root / f'sync-{account}.json')
    catalog = json.loads(catalog_path.read_bytes()) if catalog_path.is_file() else {'documents': {}}
    base = safe_path(Path(receipts_dir) / account)
    documents = set(item.get('documents', ()))
    missing = not saved
    for value in saved or ():
        source = safe_path(stored_source(value, Path.cwd()))
        if not source or not source.is_relative_to(base) or not source.is_file():
            missing = True
            continue
        sha = digest(source.read_bytes())
        relative = source.relative_to(base).as_posix()
        cached = catalog['documents'].get(sha)
        for prior_sha, prior in catalog['documents'].items():
            if relative in prior.get('paths', ()) and prior_sha != sha:
                raise SyncError('document_changed', 'Legacy catalog source bytes changed')
        entry = state['documents'].get(sha)
        if entry is None:
            if cached and source in document_paths(receipts_dir, account, catalog, [sha]):
                entry = {**cached, 'paths': [relative], 'stage': 'legacy_handoff'}
            else:
                entry = {'paths': [relative], 'logical_id': None, 'stage': 'downloaded', 'legacy_recovery': True}
            state['documents'][sha] = entry
        elif relative not in entry['paths']:
            entry['paths'].append(relative)
        documents.add(sha)
    if missing and callable(getattr(type(provider), 'fetch_message', None)):
        return {**item, 'stage': 'discovered', 'reason': 'legacy_source_recovery',
                'message': item.get('message', {'message_id': key}),
                'documents': sorted(documents), 'legacy_recovery': True}
    if documents:
        return {**item, 'stage': 'ingested', 'reason': 'legacy_publication_handoff',
                'documents': sorted(documents), 'missing_legacy_sources': missing}
    return {**item, 'stage': 'legacy_processed', 'reason': 'publication_unproven'}


def record_full_discovery(root, account, start, end, messages):
    """Called by Full under the existing operational lock."""
    path = safe_path(root / f'delta-{account}.json')
    state = read_state(path, account)
    for message in messages:
        key = message.get('message_id')
        if not isinstance(key, str) or not key or key == 'unknown':
            raise SyncError('invalid_message_identity', 'Full discovery has no stable Gmail identity')
        if state['messages'].get(key, {}).get('stage') in (None, 'legacy_processed'):
            state['messages'][key] = {'stage': 'discovered', 'message': message, 'documents': []}
    if start is not None and end is not None:
        record_coverage(state, start, end)
    atomic_json(path, state)


def plan_reconciliation(root, reports_dir, account, queue):
    from src.sync_state import read_run_state

    catalogs = []
    documents = list(queue['documents'].values())
    for filename in (f'sync-{account}.json', 'sync-manual.json', 'manual-intake.json'):
        path = safe_path(root / filename)
        if path.is_file():
            catalog = json.loads(path.read_bytes())
            catalogs.append(catalog)
            documents.extend(catalog.get('documents', {}).values())
    approvals = {
        (f'{sha}:{field}', digest(json.dumps(proof, sort_keys=True).encode()))
        for catalog in [queue, *catalogs] for sha, item in catalog.get('documents', {}).items()
        for field, proof in item.get('verified_identifier_updates', {}).items()
    }
    checks = {
        'pending': sum(item.get('stage') in {'review', 'review_deferred_year', 'downloaded', 'legacy_handoff'}
                       for item in documents),
        'approved_corrections': bool(approvals),
        'recorded_decisions': any(catalog.get('historical_section46') or catalog.get('reviewed_oc_pairs')
                                  or catalog.get('manual_exclusion_history') for catalog in catalogs),
        'section46_recheck_candidates': sum(item.get('stage') == 'published_recheck' for item in documents),
        'standalone_changes': [],
        'untracked_sources': [],
        'combined_candidates': [],
        'untracked_combined': [],
    }
    if reports_dir is not None:
        from src.user_scope import annual_report
        operation = read_run_state(root)
        reports = operation['reports']
        checks['interrupted_runs'] = sorted({run.get('workflow', '') for run in operation['runs'].values()
                                             if run.get('outcome') == 'running'})
        years = set()
        sources = defaultdict(dict)
        applied = set()
        for source in (account, 'manual'):
            base = safe_path(Path(reports_dir) / source)
            if not base.is_dir():
                continue
            for folder in sorted(base.iterdir()):
                if not folder.name.isascii() or not folder.name.isdecimal() or len(folder.name) != 4:
                    continue
                year = int(folder.name)
                path = annual_report(reports_dir, source, year)
                if path.is_file():
                    years.add(year)
                    name = path.relative_to(safe_path(reports_dir)).as_posix()
                    observed = digest(path.read_bytes())
                    sources[year][name] = observed
                    prior = reports.get(name, {})
                    if not prior.get('workbook_sha256'):
                        checks['untracked_sources'].append((source, year))
                    elif prior['workbook_sha256'] != observed:
                        checks['standalone_changes'].append((source, year))
                    if approvals:
                        from zipfile import is_zipfile
                        if is_zipfile(path):
                            wb = load(path)
                            try:
                                entries, _ = managed_rows(wb)
                                for entry in entries.values():
                                    applied.update(entry.get('identifier_approvals', {}).items())
                            finally:
                                wb.close()
        checks['approved_corrections'] = bool(approvals - applied)
        changed = {year for _, year in checks['standalone_changes']}
        for name in reports:
            parts = name.split('/')
            if len(parts) == 3 and parts[0] in (account, 'manual', 'combined') and parts[1].isascii() and parts[1].isdecimal():
                year = int(parts[1])
                if 1900 <= year <= 9998 and annual_report(reports_dir, parts[0], year).name == parts[2]:
                    years.add(year)
        for year in sorted(years):
            path = annual_report(reports_dir, 'combined', year)
            prior = reports.get(path.relative_to(safe_path(reports_dir)).as_posix(), {})
            consumed = prior.get('consumed_sources', {})
            owned = {name: version.get('workbook_sha256') for name, version in consumed.items()
                     if name.split('/')[0] in (account, 'manual') and version.get('workbook_sha256')}
            if not path.is_file() or year in changed:
                checks['combined_candidates'].append(year)
            elif not consumed:
                checks['untracked_combined'].append(year)
            elif owned != sources[year] or prior.get('workbook_sha256') != digest(path.read_bytes()):
                checks['combined_candidates'].append(year)
    return checks


def plan_delta(state_path, account, now, zone, allowed, *, year=None, reports_dir=None,
               baseline_output=None, resume_pending=False, initial_floor=None):
    """Inspect bounded discovery and local queues without writes or network."""
    baseline = baseline_output is not None
    state = read_state(state_path, account)
    if not baseline and state.get('annual_pending_boundary'):
        raise SyncError('annual_baseline_incomplete', 'Resume annual baseline before delta')
    start, query = (None, None) if baseline else discovery_window(state, now, zone, initial_floor)
    details = {}
    if baseline:
        from src.annual_baseline import check_layout, FINAL_HEADERS
        if not baseline_output.is_file():
            raise SyncError('baseline_workbook_missing', 'Existing annual workbook required')
        wb = load(baseline_output)
        try:
            check_layout(wb)
            managed_rows(wb)
            details = {'baseline_rows': len(all_rows(wb)), 'final_columns': FINAL_HEADERS}
        finally:
            wb.close()
        start = datetime(year, 1, 1, tzinfo=ZoneInfo(zone))
        query = f'has:attachment after:{int(start.timestamp())-1} before:{int(now.timestamp())+1}'
    active = state.get('discovery')
    if active and not resume_pending:
        if active.get('workflow') != ('annual_baseline' if baseline else 'delta') or active.get('year') != year:
            raise SyncError('discovery_mode_mismatch', 'Resume the same interrupted sync mode/year')
        query = active['query']
        start = datetime.fromisoformat(active['start'])
    boundary=None
    if resume_pending:
        if active:
            raise SyncError('gmail_discovery_incomplete', 'Resume original sync before queue-only recovery')
        boundary=state.get('annual_pending_boundary') or state.get('checkpoint')
        if boundary is None:
            raise SyncError('missing_discovery_boundary','No persisted completed discovery to resume')
        stamp=datetime.fromisoformat(boundary)
        if stamp.utcoffset() is None or stamp>now:
            raise SyncError('invalid_discovery_boundary','Invalid persisted discovery boundary')
        query=None  # No Gmail query is executed in queue-only recovery.
    reconciliation = plan_reconciliation(state_path.parent, reports_dir, account, state)
    reconciliation['legacy_publication_pending'] = sum(
        item.get('reason') in {'publication_unproven', 'legacy_publication_handoff'} for item in state['messages'].values())
    return state, {'reconciliation': reconciliation, 'plan_only': True, 'initial_discovery': state['checkpoint'] is None and not resume_pending,
                   'checkpoint': state['checkpoint'], 'search_start': start.isoformat(),
                   'query': query, 'operating_timezone': zone, 'overlap_hours': 48,
                   'authorized_years': sorted(allowed),
                   'pending_messages': sum(m['stage'] == 'discovered' for m in state['messages'].values()),
                   'document_stages': dict(Counter(d['stage'] for d in state['documents'].values())),
                   'discovery_progress': discovery_counts(state),
                   'api_requests': 0, 'workflow': 'annual_baseline' if baseline else 'delta',
                   'resume_pending':resume_pending,'gmail_discovery_planned':not resume_pending,'reused_discovery_boundary':boundary,
                   'review_reason_counts':dict(Counter(d.get('reason') if d.get('reason') in {'historical_duplicate_candidate','candidate_duplicate_review','invalid_donation_date','unauthorized_tax_year','invalid_donation_amount','document_source_unavailable'} else 'review_required' for d in state['documents'].values() if d['stage']=='review')),
                   **details}


def _publication_catalog(root, account):
    path = safe_path(root / f'sync-{account}.json')
    catalog = json.loads(path.read_bytes()) if path.is_file() else {'version': 1, 'documents': {}}
    if catalog.get('version') != 1 or not isinstance(catalog.get('documents'), dict):
        raise SyncError('invalid_catalog', 'Invalid publication catalog')
    return path, catalog


def _publish_scoped_delta(state, state_path, receipts_dir, reports_dir, accounts_dir, root,
                          account, year, allowed_years, public_registry, user, identity_scope,
                          report_stamps, prepared, *, review_targets=None):
    from src.sync import publish

    catalog_path, catalog = prepared
    for sha, item in state['documents'].items():
        if review_targets is not None and sha not in review_targets:
            continue
        saved = catalog['documents'].get(sha)
        if saved is None:
            if 'metadata' not in item or item['stage'] in {'review_existing', 'review_not_donation'}:
                continue
            saved = catalog['documents'][sha] = {
                'metadata': dict(item['metadata']), 'logical_id': item.get('logical_id'), 'paths': [],
            }
        saved['paths'] = sorted(set(saved['paths']) | set(item['paths']))
        if item.get('attachment_origins'):
            saved['attachment_origins'] = sorted(set(saved.get('attachment_origins', ())) |
                                                 set(item['attachment_origins']))
        for field in ('table_amount_revision', 'tax_layout_revision'):
            if field not in saved and field in item:
                saved[field] = item[field]
        incoming = item.get('review_decision', {})
        prior = saved.get('review_decision', {})
        old_date, new_date = prior.get('reviewed_at'), incoming.get('reviewed_at')
        newer = bool(old_date and new_date and datetime.fromisoformat(new_date) > datetime.fromisoformat(old_date))
        if incoming and (not prior or newer):
            saved['review_decision'] = incoming
            saved['review_history'] = saved.get('review_history', []) + [
                record for record in item.get('review_history', []) if record not in saved.get('review_history', [])]
        for field in ('donation_date_override', 'donation_amount_override'):
            if field in item and (field not in saved or newer):
                saved[field] = item[field]
    atomic_json(catalog_path, catalog)
    counts = publish(receipts_dir, reports_dir, accounts_dir, account, year, root,
                     allowed_years=allowed_years, public_registry=public_registry, user=user,
                     identity_scope=identity_scope, prepared_catalog=prepared,
                     report_stamps=report_stamps, incremental=True, review_targets=review_targets)
    # Workbook proof, never the catalog assignment, acknowledges publication.
    proven = {}
    from src.user_scope import annual_report
    from src.annual_excel_summary import _column as displayed_column
    for folder in (Path(reports_dir) / account).glob('*'):
        if (not folder.name.isascii() or not folder.name.isdecimal()
                or len(folder.name) != 4 or not 1900 <= int(folder.name) <= 9998):
            continue
        path = annual_report(reports_dir, account, int(folder.name))
        if path.is_file():
            wb = load(path)
            try:
                entries, rows = managed_rows(wb)
                for key, (sheet, row) in rows.items():
                    column = displayed_column(sheet, 'section46_status')
                    status = sheet.cell(row, column).value if column else None
                    for sha in entries[key]['documents']:
                        proven[sha] = status
            finally:
                wb.close()
    for sha, item in state['documents'].items():
        if review_targets is not None and sha not in review_targets:
            continue
        saved = catalog['documents'].get(sha, {})
        if sha in proven and document_paths(receipts_dir, account, catalog, [sha]):
            status = proven[sha]
            item.update(stage='published' if status in {'מאושר', 'אין אישור מוכח לתאריך'}
                        else 'published_recheck', logical_id=saved.get('logical_id'),
                        section46_status=status)
            item.pop('reason', None)
            item.pop('publication_pending', None)
        elif (saved.get('publication_pending') and
              saved.get('review_decision', {}).get('action') not in {'not-donation', 'existing'}):
            reason = saved['publication_pending']
            item.update(stage='review_deferred_year' if reason == 'deferred_tax_year' else 'review', reason=reason)
    if review_targets is not None:
        if review_targets.intersection(state['documents']):
            atomic_json(state_path, state)
        return counts
    for item in state['messages'].values():
        if (item.get('reason') == 'legacy_publication_handoff' and not item.get('missing_legacy_sources')
                and item.get('documents') and all(sha in proven for sha in item['documents'])):
            item.pop('reason', None)
    atomic_json(state_path, state)
    return counts


def run_delta(*, provider, receipts_dir, reports_dir, accounts_dir, manifest_path,
              account, year=None, root=None, plan=False, allowed_years=None, now=None, baseline=False, resume_pending=False, public_registry=None, identity_scope=None, initial_floor=None, user=None, lock_owner=None):
    now = now or datetime.now(timezone.utc)
    if now.utcoffset() is None or not re.fullmatch(r'[A-Za-z0-9_-]+', account):
        raise ValueError('Invalid account or clock')
    if safe_path(provider.account_dir) != safe_path(Path(accounts_dir) / account):
        raise ValueError('Provider account mismatch')
    root = registry_root(root)
    config = load_account_config(accounts_dir, account)
    zone = getattr(config, 'operating_timezone', 'Asia/Jerusalem')
    current = now.astimezone(ZoneInfo(zone)).year
    allowed = set(allowed_years) if allowed_years is not None else ({year} if year else {current - 1, current})
    if (not allowed or any(type(y) is not int or not 1900 <= y <= 9998 for y in allowed)
            or (year is not None and year not in allowed)):
        raise SyncError('invalid_year_authorization', 'Invalid authorized years')
    if baseline and (year is None or allowed != {year}):
        raise SyncError('annual_scope', 'Annual baseline requires exactly one explicit year')
    if resume_pending and not baseline:
        raise SyncError('resume_requires_baseline','Resume pending requires the explicit annual baseline')
    state_path = safe_path(root / f'delta-{account}.json')
    baseline_output = safe_path(Path(reports_dir)/account/str(year)/f'donation_summary_{year}.xlsx') if baseline else None

    def inspect():
        return plan_delta(state_path, account, now, zone, allowed, year=year,
                          baseline_output=baseline_output, resume_pending=resume_pending, reports_dir=reports_dir,
                          initial_floor=initial_floor)

    if plan:
        info = inspect()[1]  # NO lock/file creation, extraction, Gmail or API.
        if user is not None and not baseline and allowed_years is None:
            info['authorized_years'] = None
            info['year_policy'] = 'verified_donation_date'
        return info
    if not safe_path(public_registry or root / 'organizations.json').is_file():
        raise SyncError('missing_registry', 'Existing operational registry required')
    from src.sync_state import track_run
    from contextlib import ExitStack

    with operational_lock(root, owner=lock_owner), redirect_stdout(io.StringIO()), ExitStack() as stack:
        state, info = inspect()
        prior_documents = set(state['documents'])
        prior_messages = set(state['messages'])
        stages, report_stamps = stack.enter_context(track_run(
            root, 'annual_sync' if baseline else 'primary_delta', [account, year],
            coverage=[state_path.name]))
        if not resume_pending:provider._query = info['query']
        discovery_boundary = now.isoformat()
        if resume_pending:
            messages = []
        elif callable(getattr(type(provider), 'fetch_emails_resumable', None)):
            progress = state.setdefault('discovery', {
                'query': info['query'], 'start': info['search_start'], 'boundary': discovery_boundary,
                'workflow': 'annual_baseline' if baseline else 'delta', 'year': year,
                'ids': {}, 'pages': 0, 'listed': False})
            atomic_json(state_path, state)
            discovery_boundary = progress['boundary']
            try:
                messages = provider.fetch_emails_resumable(progress, lambda: atomic_json(state_path, state))
            except Exception as exc:
                from src.providers.gmail_auth import auth_code
                if auth_code(exc):
                    raise SyncError(auth_code(exc), 'Check Gmail connection') from None
                if not provider_retryable(exc):
                    raise
                counts = discovery_counts(state)
                raise SyncError('gmail_discovery_interrupted',
                    'Gmail discovery stopped; pending state retained; rerun same command after resolving reason='
                    + discovery_error_reason(exc) + '; '
                    + ' '.join(f'{k}={v}' for k, v in counts.items())) from None
        else:
            messages = provider.fetch_emails()
        processed_entries = ({e['message_id']: e for e in load_manifest(manifest_path) if e['account'] == account}
                             if not resume_pending else {})
        processed = set(processed_entries)
        known_sources = set()
        if baseline and not resume_pending:
            from src.annual_baseline import linked_sources, stored_source
            wb = load(baseline_output)
            try:
                known_sources = linked_sources(wb, baseline_output)
            finally:
                wb.close()
            # Only candidate-specific legacy messages require looking for link
            # evidence in other existing canonical annual reports. No PDF scan.
            legacy_in_window=[processed_entries[msg['message_id']] for msg in messages if msg.get('message_id') in processed_entries]
            if any(e.get('saved_files') and any(stored_source(v,Path.cwd()) not in known_sources for v in e['saved_files'])
                   for e in legacy_in_window):
                for folder in baseline_output.parent.parent.iterdir():
                    other=folder/f'donation_summary_{folder.name}.xlsx'
                    if folder.name.isdigit() and other.is_file() and other != baseline_output:
                        try:
                            wb=load(other)
                        except Exception:
                            # Unrelated unreadable history is not proof of either
                            # publication or missing PDFs. Candidate remains reviewable.
                            continue
                        try:known_sources.update(linked_sources(wb,other))
                        finally:wb.close()
        for message in messages:
            key = message.get('message_id')
            if not isinstance(key, str) or not key or key == 'unknown':
                raise SyncError('invalid_message_identity', 'Discovery has no stable Gmail identity')
            if baseline and key in processed and (key not in state['messages'] or state['messages'][key]['stage'] == 'legacy_processed'):
                saved = processed_entries[key].get('saved_files', [])
                # Candidate-specific path evidence, no global PDF reconstruction.
                linked = saved and all(stored_source(value, Path.cwd()) in known_sources for value in saved)
                if not linked:
                    state['messages'][key] = {'stage': 'discovered', 'message': message, 'documents': [],
                        'known_saved_sources':[stored_source(v,Path.cwd()) for v in saved if stored_source(v,Path.cwd()) in known_sources]}
            if not baseline and (key not in state['messages'] or state['messages'][key]['stage'] in {'legacy_processed', 'unavailable'}):
                state['messages'][key] = {**state['messages'].get(key, {}),
                                          'stage': 'discovered', 'message': message,
                                          'documents': state['messages'].get(key, {}).get('documents', [])}
            if key in state['messages'] and state['messages'][key]['stage'] == 'discovered':
                state['messages'][key]['message'] = message
            if key not in state['messages']:
                # Existing ingestion record is not proof of financial publication.
                # Preserve baseline; do not re-extract/re-import its original PDFs.
                state['messages'][key] = ({'stage': 'legacy_processed'} if baseline and key in processed else
                                          {'stage': 'discovered', 'message': message, 'documents': []})
        if not baseline and not resume_pending:
            for key, manifest in processed_entries.items():
                item = state['messages'].get(key, {})
                if (not item or item.get('reason') == 'publication_unproven'
                        or item['stage'] == 'legacy_processed' and not (
                            item.get('publication_proof') or item.get('ingestion_result'))
                        or item['stage'] == 'discovered' and not (
                            item.get('legacy_recovery') or item.get('ingest_started') or item.get('attachments'))):
                    state['messages'][key] = recover_legacy_message(
                        key, item, manifest, state, root, receipts_dir, reports_dir, provider)
        if baseline:
            state['annual_pending_boundary'] = info['reused_discovery_boundary'] if resume_pending else discovery_boundary
        else:
            state['checkpoint'] = discovery_boundary
        if not resume_pending:
            left = int(datetime.fromisoformat(info['search_start']).timestamp())
            right = int(datetime.fromisoformat(discovery_boundary).timestamp()) + 1
            if not baseline:
                state.setdefault('discovery_floor', initial_floor or info['search_start'])
                record_coverage(state, left, right)
        state.pop('discovery', None)
        # The queue and watermark are ONE atomic commit. Publication may fail;
        # all undispatched message descriptors survive outside the overlap.
        atomic_json(state_path, state)
        shared_publication = user is not None and not baseline
        prepared = _publication_catalog(root, account) if shared_publication else None
        extraction_stats = ingest(state, state_path, provider, receipts_dir, manifest_path, config, now,
               allow_downloads=not resume_pending, reusable=prepared[1] if prepared else None)
        if shared_publication:
            result = _publish_scoped_delta(state, state_path, receipts_dir, reports_dir, accounts_dir,
                                           root, account, year or current, allowed_years, public_registry,
                                           user, identity_scope, report_stamps, prepared)
        else:
            result = publish_pending(state, state_path, receipts_dir, reports_dir, root, config, allowed, now, baseline_year=year if baseline else None, public_registry=public_registry, identity_scope=identity_scope,
                                 report_stamps=report_stamps)
        if shared_publication:
            result.update(messages_checked=len({m['message_id'] for m in messages}),
                          new_messages=len({m['message_id'] for m in messages} - prior_messages),
                          messages_discovered=len(messages),
                          repeated_messages=sum(message.get('message_id') in prior_messages for message in messages),
                          documents_retained=len(prior_documents),
                          documents_discovered=len(state['documents'].keys() - prior_documents),
                          discovery_start=info['search_start'], discovery_cutoff=discovery_boundary,
                          checkpoint=state['checkpoint'], retryable_messages=sum(
                              item.get('reason') == 'provider_retry' for item in state['messages'].values()),
                          **(extraction_stats or {}))
            allowed_reasons = {'provider_retry', 'message_not_found', 'message_unavailable',
                               'unreadable_pdf', 'ingestion_retry', 'publication_unproven',
                               'legacy_publication_handoff', 'unverified_donation_date',
                               'invalid_donation_amount', 'deferred_tax_year', 'document_source_unavailable'}
            result['pending_reasons'] = dict(Counter(
                item['reason'] if item['reason'] in allowed_reasons else 'review_required'
                for item in (*state['messages'].values(), *state['documents'].values()) if item.get('reason')))
        result['unavailable_messages'] = sum(m.get('reason') in {'message_not_found', 'message_unavailable'} for m in state['messages'].values())
        result['pending_messages'] = sum(m['stage'] == 'discovered' for m in state['messages'].values())
        result['pending_review'] = sum(d['stage'] == 'review' for d in state['documents'].values())
        result['deferred_year_candidates'] = sum(d['stage']=='review_deferred_year' for d in state['documents'].values())
        result['explicit_existing_decisions'] = sum(d['stage']=='review_existing' for d in state['documents'].values())
        result['pending_recheck'] = sum(d['stage'] == 'published_recheck' for d in state['documents'].values())
        result['legacy_publication_pending'] = sum(
            item.get('reason') in {'publication_unproven', 'legacy_publication_handoff'}
            or any(state['documents'].get(key, {}).get('stage') == 'legacy_handoff'
                   for key in item.get('documents', ()))
            for item in state['messages'].values())
        stages['pending'] = sum(result[key] for key in ('pending_messages', 'pending_review',
                                'deferred_year_candidates', 'legacy_publication_pending'))
        if shared_publication:
            stages['pending'] += sum(result.get(key, 0) for key in ('pending_date', 'pending_document', 'pending_year'))
        stages['discovery'] = 'durable'
        stages['publication'] = 'changed' if result['reports_updated'] else 'unchanged'
        result['candidate_reconciliation_complete'] = not stages['pending']
        # Manual review is durable work, not a reason to withhold the enriched
        # authoritative baseline or to fail every later successful delta.
        if not baseline and not shared_publication and (result['pending_messages'] or (result['pending_review'] and not state.get('annual_completed'))):
            raise SyncError('delta_pending_review_or_retry', 'Pending work retained; inspect private state before retry')
        if baseline:
            completed_boundary = state.pop('annual_pending_boundary')
            state['annual_completed'] = {'year': year, 'boundary': completed_boundary,
                                         'report_sha256': digest(baseline_output.read_bytes()),
                                         'deferred_year_candidates': result['deferred_year_candidates'],
                                         'baseline_complete': True,
                                         'candidate_reconciliation_complete': result['candidate_reconciliation_complete'],
                                         'pending_review': result['pending_review'],
                                         'pending_messages': result['pending_messages'],
                                         'pending_recheck': result['pending_recheck']}
            atomic_json(state_path, state)
            result['baseline_complete'] = True
            result['checkpoint'] = state['checkpoint']
            result['discovery_reused']=resume_pending
        return result
