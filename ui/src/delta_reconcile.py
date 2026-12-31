"""Offline, explicitly approved repair of managed Delta publications."""
import argparse
from contextlib import ExitStack, nullcontext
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


def _review_pairs(wb, rows, entries, state, queue, base, year, fingerprint, focus):
    """Return isolated, source-bound incomplete pairs for human comparison only."""
    from collections import defaultdict, Counter
    from src.delta_sync import all_rows
    from src.receipt_deduplication import _identity, _consistent_optional_fields, consolidate_receipts
    from src.receipt_summary import _extract_row
    from src.receipt_metadata_extractor import IDENTIFIER_REVIEW_NOTES
    from src.report_layout import _report_field_columns
    from src.sync_state import document_paths, effective_metadata
    from src.sync_workbook import COLUMN_HEADERS_HE, receipt_source_evidence

    coords = {(ws.title, n): key for key, (ws, n) in rows.items()}
    active = all_rows(wb)
    records = [(Path(str(i)), metadata(*pair)) for i, pair in enumerate(active.values())]
    keys = [coords.get(coord) for coord in active]
    groups = defaultdict(list)
    for group in consolidate_receipts(records):
        if group.suspected_group:
            groups[group.suspected_group].extend(keys[int(path.name)] for path in group.sources)
    ownership = Counter(doc for entry in entries.values() for doc in entry['documents'])

    def evidence(key):
        entry = entries[key]
        ws, n = rows[key]
        published = metadata(ws, n)
        core = _identity(published)
        if (core[1] or not core[0] or not core[2] or core[2].year != year or not core[3]
                or published.tax_report_number or len(entry['documents']) != 1
                or not entry.get('owned_source_fields') or entry.get('historical_review')
                or entry.get('historical_manual_conflicts') or entry.get('identifier_approvals')
                or entry.get('reviewed_oc_pair') or entry.get('historical_publication_ids')):
            return
        cols = _report_field_columns(ws)
        for field in ('registration_number','receipt_number','receipt_date','amount','tax_report_number','donor_id'):
            if field not in cols:
                return
            cell = ws.cell(n, cols[field])
            if (cell.comment or cell.data_type in ('f','b','e')
                    or not cell.value and entry.get('managed', {}).get(COLUMN_HEADERS_HE[field])):
                return
        sha, = entry['documents']
        item = state['documents'].get(sha, {})
        queued = queue['documents'].get(sha)
        if (ownership[sha] != 1 or not item.get('metadata') or item.get('logical_id') != key
                or queued and queued.get('stage') != 'published'):
            return
        for source in (item, queued or {}):
            if (source.get('review_decision') or source.get('verified_identifier_updates')
                    or source.get('donation_amount_override') is not None
                    or source.get('donation_date_override') is not None):
                return
        paths = document_paths(base.parent, base.name, state, [sha])
        if len(paths) != 1 or paths[0].suffix.lower() != '.pdf':
            return
        fresh = _extract_row(paths[0], base.name, None, year)
        proof = receipt_source_evidence(paths[0], fresh)
        number = fresh.receipt_number
        if (proof['sha256'] != sha or proof['multiple_amounts']
                or proof['receipt_numbers'] != ([number] if number else [])
                or any(note in fresh.notes for note in IDENTIFIER_REVIEW_NOTES.values())
                or 'תאריך מתוך שם הקובץ' in fresh.notes):
            return
        for meta in (fresh, effective_metadata(item)):
            expected = (core[0], number or None, *core[2:]) if meta is fresh else core
            if (_identity(meta) != expected or meta.tax_report_number or meta.donor_id != published.donor_id):
                return
        if number and (not isinstance(entry.get('managed'), dict)
                       or ws.cell(n, cols['receipt_number']).value not in (None, '')
                       or any(source.get('metadata', {}).get('receipt_number')
                              for source in (item, queued or {}))):
            return
        return sha, fresh

    order = {ws.title: i for i, ws in enumerate(wb)}
    reserved = {proof[role] for proof in state.get('reviewed_oc_pairs', {}).values()
                for role in ('original', 'copy')}
    for pair in groups.values():
        if (len(pair) != 2 or None in pair or reserved.intersection(pair)
                or focus is not None and focus not in pair):
            continue
        pair.sort(key=lambda key: (order[rows[key][0].title], rows[key][1]))
        sources = [evidence(key) for key in pair]
        if not all(sources) or not _consistent_optional_fields([meta for _, meta in sources]):
            continue
        hashes = [sha for sha, _ in sources]
        numbers = {meta.receipt_number for _, meta in sources}
        if len(numbers) != 1 or len(set(hashes)) != 2:
            continue
        number = numbers.pop()
        token = digest(json.dumps([fingerprint, pair, hashes, number]).encode())
        yield token, pair, hashes, number


def validate_edit(scope, account, year, published, value):
    import re
    from src.receipt_metadata_extractor import _valid_receipt_number
    from src.combined_report import _read
    from src.product import _accounts
    from src.receipt_deduplication import _identity, _possibly_same

    excluded = {published.registration_number, published.tax_report_number, published.donor_id}
    if (not isinstance(value, str) or not 1 <= len(value) <= 64 or value == published.receipt_number
            or not re.fullmatch(r'[A-Za-z0-9]+(?:[-/_.][A-Za-z0-9]+)*', value)
            or not _valid_receipt_number(value, excluded)):
        raise ValueError('Invalid receipt number')
    published.receipt_number = value
    for other in [*_accounts(scope), 'manual']:
        if other != account and any(_possibly_same(_identity(published), _identity(row.meta))
                                    for row in _read(scope, other, year)[0] if not row.distinct):
            raise ValueError('Cross-account review')


def check_report_access(scope, year, path):
    marker = safe_path(scope.runtime / 'delta-repair-pending.json')
    combined = annual_report(scope.reports, 'combined', year)
    legacy = safe_path(combined.with_name(f'donation_summary_{year}.xlsx'))
    if marker.exists():
        raise ValueError('Repair pending')
    if pending(scope):
        raise ValueError('Publication pending')
    if any(book.with_name('~$' + name).exists()
                             for book in (path, combined, legacy) for name in (book.name, book.name[2:])):
        raise ValueError('Workbook locked - close Excel')
    if not path.is_file():
        raise ValueError('Account workbook missing')
    return combined, legacy, marker


def reconcile(scope, account, year, approve=None, *, candidate=None, decision=None,
              historical=None, edit=None, focus=None, quality=False):
    preview = historical == []
    if account != 'manual' or historical is None:
        account = identifier(account)
        scope.require_account(account)
    else:
        scope.require()
    if not 1900 <= year <= 9998:
        raise ValueError('Invalid year')
    path = annual_report(scope.reports, account, year)
    with (nullcontext() if preview else operational_lock(scope.runtime)) as owner, ExitStack() as stack:
        combined, legacy, marker = check_report_access(scope, year, path)
        before = path.read_bytes()
        wb = load(path)
        stack.callback(wb.close)
        if path.read_bytes() != before:
            raise ValueError('Workbook changed while opening')
        if not preview and (INDEX not in wb or account != 'manual' and wb[INDEX]['D1'].value != 'Full report layout v1'):
            raise ValueError('Expected a managed product workbook')
        catalog_path, state = _publication_catalog(scope.runtime, account)
        queue_path = safe_path(scope.runtime / f'delta-{account}.json')
        if account == 'manual':
            from src.manual_receipts import _state
            queue_path = safe_path(scope.runtime / 'manual-intake.json')
            queue = _state(queue_path)
        else:
            queue = read_state(queue_path, account)
        entries, rows = managed_rows(wb)
        previous = {key: (ws.title, row) for key, (ws, row) in rows.items()}
        if focus is not None and (not isinstance(focus, str) or focus not in rows or historical is not None):
            raise ValueError('Preview changed')

        def describe(key):
            meta = metadata(*rows[key])
            return [*previous[key], meta.organization_name, meta.registration_number,
                    meta.receipt_number or '—', meta.receipt_date, meta.amount]

        original_amounts = {key: metadata(*pair).amount for key, pair in rows.items()}
        dependencies = [combined, legacy, scope.registry, scope.accounts / account / 'config.json']
        inputs = [digest(before), state, queue, account, year,
                  [digest(file.read_bytes()) if file.exists() else None for file in map(safe_path, dependencies)]]
        fingerprint = digest(json.dumps(inputs, sort_keys=True).encode())
        base = scope.receipts / account
        selected = None
        candidates = []
        pair_block = None
        correction = manual_edit = None
        verify_versions = historical is not None or focus is not None and decision == 'fill'
        if verify_versions:
            watched = [path, catalog_path, queue_path, *dependencies]
            def versions():
                return [digest(p.read_bytes()) if p.exists() else None for p in map(safe_path, watched)]
            stamps = versions()
            if (stamps[0] != digest(before) or stamps[3:] != inputs[-1]
                    or _publication_catalog(scope.runtime, account)[1] != state
                    or (_state(queue_path) if account == 'manual' else read_state(queue_path, account)) != queue):
                raise ValueError('Preview changed')
        if historical is not None:
            from src.historical_review import correction_error, inspect_book
            group, offers = inspect_book(scope, account, year, wb, entries, rows, state, queue,
                                         fingerprint, (edit['publication'],) if edit else (), quality=quality)
            if stamps != versions() or marker.exists() or pending(scope):
                raise ValueError('Preview changed')
            if edit:
                target = edit['publication']
                row = next((r for r in group['rows'] if r['publication'] == target), None)
                if not row:
                    raise ValueError('Preview changed')
                published = metadata(*rows[target])
                if (inputs[-1][0] != edit['revision'] or published.receipt_number != edit['current']
                        or row.get('sha') != edit['sha'] and (not preview or row.get('sha'))):
                    raise ValueError('Preview changed')
                block = row.get('block')
                if row.get('reason') == 'cross_account_review':
                    block = 'Cross-account review'
                if block or not row.get('edit_token'):
                    block = block or row.get('detail') or row.get('reason') or 'Protected decision'
                    if preview and row.get('sha') == edit['sha']:
                        return dict(suggestion=row.get('suggestion'), warning=correction_error(ValueError(block)))
                    raise ValueError(block)
                if preview:
                    return {k: row.get(k) for k in ('edit_token', 'suggestion', 'detail', 'token')}
                value = edit['value']
                if not (row.get('token') and historical == [row['token']] and value == row['number']):
                    if historical != [row['edit_token']]:
                        raise ValueError('Preview changed')
                    validate_edit(scope, account, year, published, value)
                    offers = {row['edit_token']: (target, value)}
                    manual_edit = edit
            if preview:
                return group
            if not historical or len(set(historical)) != len(historical) or not set(historical) <= offers.keys():
                raise ValueError('Preview changed')
            correction = dict(offers[t] for t in historical)
            selected = list(correction)
            decision = 'fill'
            candidate = digest(json.dumps(historical).encode())
        for handle, pair, hashes, number in (() if historical is not None else
                _review_pairs(wb, rows, entries, state, queue, base, year, fingerprint, focus)):
            if number and focus is not None:
                # The inline fill keeps the verified-number protections for both
                # sources, including cross-account matches and reviewed cells.
                from src.historical_review import inspect_book
                group, offers = inspect_book(scope, account, year, wb, entries, rows, state, queue,
                                             fingerprint, tuple(pair))
                if set(offers.values()) != {(key, number) for key in pair}:
                    if any(row.get('reason') == 'cross_account_review' for row in group['rows']):
                        pair_block = 'Cross-account review'
                    else:
                        pair_block = next((row['block'] for row in group['rows'] if row.get('block')),
                                          'Protected decision')
                    if candidate == handle:
                        raise ValueError(pair_block)
                    continue
            candidates.append(dict(token=handle, rows=[describe(k) for k in pair], hashes=hashes))
            if number:
                candidates[-1]['number'] = number
            if candidate == handle:
                correction = number
                selected = pair
        if candidate is not None or decision is not None:
            if not selected or decision not in (('fill',) if correction else ('distinct', 'duplicate')):
                raise ValueError('Preview changed')
        if correction:
            # Separate publication. Only a later, ordinary duplicate preview can archive.
            from src.report_layout import _report_field_columns
            from src.sync_workbook import COLUMN_HEADERS_HE
            removed = 0
            for key in selected:
                value = correction[key] if historical is not None else correction
                ws, n = rows[key]
                ws.cell(n, _report_field_columns(ws)['receipt_number']).value = value
                entries[key]['managed'][COLUMN_HEADERS_HE['receipt_number']] = value
                sha, = entries[key]['documents']
                for catalog in (state, queue):
                    source = catalog['documents'].get(sha)
                    if source and source.get('metadata'):
                        source['metadata']['receipt_number'] = value
        else:
            if focus is not None:
                identities = {k: (describe(k), list(entries[k]['documents'])) for k in rows}
            removed = filter_verified_pdf_rows(wb, entries, rows, state, base, year=year,
                                               confirmed_pair=selected if decision == 'duplicate' else None, focus=focus)
            if selected:
                if (removed != int(decision == 'duplicate') or selected[0] not in rows
                        or (selected[1] in rows) != (decision == 'distinct')):
                    raise ValueError('Preview changed')
            elif not removed:
                if approve:
                    raise ValueError('Preview changed')
                if pair_block and not candidates:
                    raise ValueError(pair_block)
                return dict(removed=0, candidates=candidates) if candidates else {'removed': 0}
        comparisons = []
        changes = []
        amounts = []
        retained = set(selected) if decision in ('distinct', 'fill') else set()
        for key, entry in entries.items():
            for old in entry.get('historical_publication_ids', []):
                if old in previous and old not in rows:
                    if focus is not None:
                        pair = [identities[key], identities[old]]
                        if removed != 1 or any(len(docs) != 1 for _, docs in pair):
                            raise ValueError('Group review required')
                        comparisons.append(dict(rows=[r for r, _ in pair], hashes=[docs[0] for _, docs in pair]))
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
                    valid_stage = (item.get('stage') == 'extracted' if account == 'manual'
                                   else item['stage'].startswith('published'))
                    if item.get('review_decision') or not valid_stage:
                        raise ValueError('Resolve pending decisions first')
                    item['logical_id'] = key
        token = digest(json.dumps([fingerprint, changes, entries, candidate, decision, focus], sort_keys=True).encode())
        if historical is None and approve is None:
            return {'removed': removed, 'archive_to_survivor': changes, 'approval': token,
                    'amounts': amounts, 'comparisons': comparisons}
        if historical is None and approve != token:
            raise ValueError('Preview changed')
        if selected:
            from datetime import datetime, timezone
            record = dict(action=decision, pair=candidate, publications=selected,
                          reviewed_at=datetime.now(timezone.utc).isoformat())
            if manual_edit:
                record.update(origin='manual_entry', before=manual_edit['current'], after=manual_edit['value'])
            for key in retained:
                for sha in entries[key]['documents']:
                    for catalog in (state, queue):
                        source = catalog['documents'].get(sha)
                        if source:
                            source.setdefault('review_history', []).append(record)
                            if decision == 'distinct':
                                source['review_decision'] = record
        write_sources(wb, entries, rows, state, scope.receipts, account)
        active_rows = rows
        if account == 'manual':
            from src.manual_exclusion import apply_workbook_exclusions, excluded_publications
            active_rows = apply_workbook_exclusions(rows, excluded_publications(state, year))
        write_totals(wb, active_rows, True, preserve_formulas=True)
        config = load_account_config(scope.accounts, account)
        apply_full_report(wb, rows, entries, state, scope.receipts, account, scope.runtime,
                          workbook_path=path, selected_ids=retained, scoped=True,
                          config=config, registry=OrganizationCache(scope.registry))
        refresh_published_rows(entries, {key: rows[key] for key in retained}, state, config, year)
        write_index(wb, entries)
        stamp_published_locations(wb, entries, rows)
        write_summary(wb, year, active_rows)
        backup = _snapshot(scope, [path, catalog_path, queue_path, combined, legacy,
                                   scope.runtime / 'product-run-state.json',
                                   scope.runtime / f'combined-{year}-intent.json'], token)
        if verify_versions:
            from src.sync_state import document_paths
            if stamps != versions() or any(len(document_paths(scope.receipts, account, state,
                                                               entries[k]['documents'])) != 1 for k in selected):
                raise ValueError('Preview changed')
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


def _confirmed_distinct(keys, entries, state):
    if len(keys) != 2 or any(len(entries.get(key, {}).get('documents', [])) != 1 for key in keys):
        return False
    documents = [entries[key]['documents'][0] for key in keys]
    first, second = [state['documents'].get(sha, {}).get('review_decision', {}) for sha in documents]
    return (documents[0] != documents[1] and first == second and first.get('action') == 'distinct'
            and bool(first.get('pair')) and set(first.get('publications', [])) == set(keys))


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
            conflicts = {}
            for group in consolidate_receipts(records):
                if group.suspected_group:
                    conflicts.setdefault(group.suspected_group, []).extend(owners[k] for k in group.sources)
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
            for keys in conflicts.values():
                if _confirmed_distinct(keys, entries, state):
                    counts['CONFIRMED_DISTINCT'] += 1
                else:
                    counts['CONFLICT_OR_INCOMPLETE'] += 1
                    counts['review'] += 1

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


def audit_command(history=False):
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
        if history:
            from src.historical_review import installation as inspect_installation
            groups = inspect_installation(web_ui.scope)
            report = {'groups': []}
            if not groups:
                report['NO_YEARS'] = 1
            from src.product import _accounts
            names = _accounts(web_ui.scope)
            for group in groups:
                label = 'MANUAL' if group['account'] == 'manual' else 'account-' + str(names.index(group['account'])+1)
                report['groups'].append(dict(year=group['year'], account=label, counts=group['counts']))
                if group['counts'].get('incomplete'):
                    report['AUDIT_INCOMPLETE'] = 1
        else:
            report = audit(web_ui.scope, web_ui.snapshot)
    except Exception as exc:
        report = _audit_failure(exc)
    print(json.dumps(report))
    return int('AUDIT_INCOMPLETE' in json.dumps(report) or report.get('NO_YEARS', 0))


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['--historical']:
        import contextlib, io, logging, warnings
        warnings.simplefilter('ignore')
        logging.disable(logging.CRITICAL)
        with contextlib.redirect_stderr(io.StringIO()):
            sys.exit(audit_command(history=True))
    if sys.argv[1:] == ['--audit']:
        sys.exit(audit_command())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('account')
    parser.add_argument('year', type=int)
    parser.add_argument('--approve')
    args = parser.parse_args()
    print(json.dumps(reconcile(UserScope.open('local'), args.account, args.year, args.approve),
                     ensure_ascii=False))
