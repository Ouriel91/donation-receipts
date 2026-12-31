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


def _review_pairs(wb, rows, entries, state, queue, base, year, fingerprint, focus, proposed=None, blocks=None):
    """Return isolated, source-bound incomplete pairs for human comparison only."""
    from collections import defaultdict, Counter
    from src.delta_sync import all_rows
    from src.receipt_deduplication import _identity, _consistent_optional_fields, consolidate_receipts, receipt_amount
    from src.receipt_summary import _extract_row
    from src.receipt_metadata_extractor import IDENTIFIER_REVIEW_NOTES
    from src.report_layout import _report_field_columns
    from src.sync_state import document_paths, effective_metadata, receipt_corrections
    from src.sync_workbook import COLUMN_HEADERS_HE, receipt_source_evidence

    coords = {(ws.title, n): key for key, (ws, n) in rows.items()}
    active = all_rows(wb)
    keys = [coords.get(coord) for coord in active]
    records = [(Path(str(i)), metadata(*pair)) for i, pair in enumerate(active.values())]
    if proposed is not None:
        records[keys.index(focus)][1].receipt_number = proposed
    groups = defaultdict(list)
    for i, group in enumerate(consolidate_receipts(records)):
        if group.suspected_group:
            groups[('suspected', group.suspected_group)].extend(keys[int(path.name)] for path in group.sources)
        elif focus is not None and len(group.sources) == 2:
            groups[('matched', i)].extend(keys[int(path.name)] for path in group.sources)
    ownership = Counter(doc for entry in entries.values() for doc in entry['documents'])

    def reject(reason):
        if blocks is not None:
            blocks.append(reason)
        return None

    def evidence(key):
        entry = entries[key]
        ws, n = rows[key]
        published = metadata(ws, n)
        core = _identity(published)
        if (not core[0] or not core[2] or core[2].year != year or not core[3]
                or published.tax_report_number or len(entry['documents']) != 1
                or not entry.get('owned_source_fields') or entry.get('historical_review')
                or entry.get('historical_manual_conflicts') or entry.get('identifier_approvals')
                or entry.get('reviewed_oc_pair') or entry.get('historical_publication_ids')):
            return reject('Protected decision' if not published.tax_report_number else 'Protected reporting evidence')
        cols = _report_field_columns(ws)
        for field in ('registration_number','receipt_number','receipt_date','amount','tax_report_number','donor_id','donor_name','organization_name'):
            if field not in cols:
                return reject('protected_cells')
            cell = ws.cell(n, cols[field])
            if (cell.comment or cell.data_type in ('f','b','e')
                    or ws.cell(1, cell.column).value in entry.get('managed', {})
                    and cell.value != entry['managed'][ws.cell(1, cell.column).value]):
                return reject('protected_cells')
        sha, = entry['documents']
        item = state['documents'].get(sha, {})
        queued = queue['documents'].get(sha)
        if (ownership[sha] != 1 or not item.get('metadata') or item.get('logical_id') != key
                or item.get('publication_pending') or base.name == 'manual' and not queued
                or queued and (queued.get('publication_pending') or queued.get('logical_id') not in (None, key))
                or queued and queued.get('stage') not in ({'extracted'} if base.name == 'manual' else {'published', 'published_recheck'})):
            return reject('ownership_mismatch')
        corrected = False
        for source in (item, queued or {}):
            if source.get('review_decision') or source.get('verified_identifier_updates') or source.get('identifier_approval_history'):
                return reject('prior_review')
            overrides = {field for field, name in (('amount', 'donation_amount_override'),
                         ('receipt_date', 'donation_date_override')) if source.get(name) is not None}
            history = source.get('review_history', [])
            if not history and not overrides:
                continue
            # Only a focused human comparison may resolve prior field corrections.
            # Each correction must be bound to this exact source and publication.
            corrections = receipt_corrections(source)
            if (focus is None or not overrides <= corrections.keys() or not corrections
                    or any(event.get('action') != 'field_correction' or event.get('source_sha256') != sha
                           or event.get('publication') != key or event.get('field') not in ('amount', 'receipt_date', 'receipt_number')
                           or event.get('origin') not in ('manual_entry', 'verified_extraction') for event in history)):
                return reject('prior_review')
            if any((receipt_amount(event['after']) != receipt_amount(published.amount) if field == 'amount'
                    else event.get('after') != getattr(published, field)) for field, event in corrections.items()):
                return reject('prior_review')
            corrected = True
        paths = document_paths(base.parent, base.name, state, [sha])
        if len(paths) != 1 or paths[0].suffix.lower() != '.pdf':
            return reject('source_path_or_hash')
        if base.name == 'manual':
            from src.manual_receipts import _inspect as inspect_manual
            fresh, error = inspect_manual(paths[0], paths[0].read_bytes(), year, source_name='sample.pdf')
            if error:
                return reject('Protected decision')
        else:
            fresh = _extract_row(paths[0], base.name, None, year, source_name='sample.pdf')
        proof = receipt_source_evidence(paths[0], fresh)
        number = fresh.receipt_number
        if (proof['sha256'] != sha or (core[1] and core[1] != number and not (key == focus and proposed == number))
                or key == focus and proposed is not None and proposed != number or proof['multiple_amounts']
                or proof['receipt_numbers'] != ([number] if number else [])
                or any(note in fresh.notes for note in IDENTIFIER_REVIEW_NOTES.values())
                or 'תאריך מתוך שם הקובץ' in fresh.notes):
            return reject('source_identity_mismatch' if not proof['multiple_amounts'] else 'multiple_amounts')
        for meta in (fresh, effective_metadata(item)):
            expected = (core[0], number or None, *core[2:]) if meta is fresh else core
            if (_identity(meta) != expected or meta.tax_report_number or meta.donor_id != published.donor_id):
                return reject('source_identity_mismatch')
        if (not isinstance(entry.get('managed'), dict)
                or str(entry['managed'].get(COLUMN_HEADERS_HE['receipt_number'], published.receipt_number) or '') != published.receipt_number):
            return reject('protected_cells')
        if queued and queued.get('metadata') and (_identity(effective_metadata(queued)) != core
                or effective_metadata(queued).donor_id != published.donor_id
                or effective_metadata(queued).tax_report_number != published.tax_report_number):
            return reject('queue_mismatch')
        if corrected:
            if queued and receipt_corrections(queued) != receipt_corrections(item):
                return reject('queue_mismatch')
            if not (fresh.payment_total_verified or fresh.explicit_amount_verified):
                return reject('source_identity_mismatch')
        from src.sync_workbook import _oc_source_names
        return sha, fresh, _oc_source_names(paths[0], base.name, item), corrected

    order = {ws.title: i for i, ws in enumerate(wb)}
    reserved = {proof[role] for proof in state.get('reviewed_oc_pairs', {}).values()
                for role in ('original', 'copy')}
    for pair in groups.values():
        if focus is not None and focus not in pair:
            continue
        if len(pair) != 2 or None in pair or reserved.intersection(pair):
            reject('Group review required')
            continue
        pair.sort(key=lambda key: (order[rows[key][0].title], rows[key][1]))
        sources = [evidence(key) for key in pair]
        if not all(sources):
            continue
        corrected = any(changed for _, _, _, changed in sources)
        if corrected:
            # Both documents must independently prove the same effective
            # donation. Registry-enriched names may differ from PDF spelling,
            # but donor information and tax reporting evidence stay protected.
            if (len({_identity(meta) for _, meta, _, _ in sources}) != 1
                    or any(not (meta.payment_total_verified or meta.explicit_amount_verified) for _, meta, _, _ in sources)):
                reject('source_identity_mismatch')
                continue
            donor_names = {' '.join(meta.donor_name.split()) for _, meta, _, _ in sources}
            for key in pair:
                donor_names.add(' '.join(metadata(*rows[key]).donor_name.split()))
                sha, = entries[key]['documents']
                for source in (state['documents'][sha], queue['documents'].get(sha)):
                    if source and source.get('metadata'):
                        donor_names.add(' '.join(effective_metadata(source).donor_name.split()))
            if len(donor_names) != 1:
                reject('source_identity_mismatch')
                continue
            tax_cells = [ws.cell(n, tax) for key in pair for ws, n in [rows[key]]
                         if (tax := _report_field_columns(ws).get('tax_reporting_status'))]
            if any(cell.comment or cell.data_type == 'f' or cell.value not in (None, '', 'לא ידוע') for cell in tax_cells):
                reject('Protected reporting evidence')
                continue
        if (not _consistent_optional_fields([meta for _, meta, _, _ in sources])
                or not _consistent_optional_fields([metadata(*rows[key]) for key in pair])):
            reject('source_identity_mismatch')
            continue
        hashes = [sha for sha, _, _, _ in sources]
        numbers = {meta.receipt_number for _, meta, _, _ in sources}
        from src.sync_workbook import _reissue_name_check
        if _reissue_name_check([names for _, _, names, _ in sources],
                               [(Path(sha), meta) for sha, meta, _, _ in sources]) != 'PLAIN':
            reject('Protected original/copy evidence')
            continue
        if len(numbers) != 1 or len(set(hashes)) != 2:
            reject('source_identity_mismatch')
            continue
        number = numbers.pop()
        token = digest(json.dumps([fingerprint, pair, hashes, number]).encode())
        yield token, pair, hashes, number, corrected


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


def check_report_access(scope, year, path, *, allow_missing=False):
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
    if not allow_missing and not path.is_file():
        raise ValueError('Account workbook missing')
    return combined, legacy, marker


def reconcile(scope, account, year, approve=None, *, candidate=None, decision=None,
              historical=None, edit=None, focus=None, quality=False, proposed=None, candidate_only=False):
    preview = historical == []
    if account != 'manual':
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

        if proposed is not None and (focus is None or not isinstance(proposed, str) or not proposed):
            raise ValueError('Preview changed')

        def describe(key):
            meta = metadata(*rows[key])
            return [*previous[key], meta.organization_name, meta.registration_number,
                    meta.receipt_number or '—', meta.receipt_date, meta.amount]

        original_amounts = {key: metadata(*pair).amount for key, pair in rows.items()}
        original_numbers = {key: metadata(*pair).receipt_number for key, pair in rows.items()}
        original_sources = {sha: key for key, entry in entries.items() for sha in entry['documents']}
        dependencies = [combined, legacy, scope.registry, scope.accounts / account / 'config.json',
                        scope.runtime / f'reporting-{year}.json']
        inputs = [digest(before), state, queue, account, year,
                  [digest(file.read_bytes()) if file.exists() else None for file in map(safe_path, dependencies)]]
        fingerprint = digest(json.dumps(inputs if proposed is None else [*inputs, proposed], sort_keys=True).encode())
        base = scope.receipts / account
        selected = None
        candidates = []
        pair_block = None
        pair_blocks = []
        correction = manual_edit = None
        corrected_pair = False
        verify_versions = historical is not None or focus is not None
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
        for handle, pair, hashes, number, corrected in (() if historical is not None else
                _review_pairs(wb, rows, entries, state, queue, base, year, fingerprint, focus, proposed, pair_blocks if focus else None)):
            if corrected:
                from src.combined_report import _contributors, _read
                from src.reporting import load as reporting_history
                decisions = reporting_history(scope, year)
                contributors = _contributors(combined)
                if any(decisions.get(contributors.get((account, key), (None,))[0]) for key in pair):
                    pair_block = 'Protected reporting evidence'
                    if candidate == handle:
                        raise ValueError(pair_block)
                    continue
                from src.product import _accounts
                from src.receipt_deduplication import _identity, _possibly_same
                other_identities = [_identity(other.meta) for a in [*_accounts(scope), 'manual'] if a != account
                                    for other in _read(scope, a, year)[0] if not other.distinct]
                if any(_possibly_same(_identity(metadata(*rows[key])), other) for other in other_identities for key in pair):
                    pair_block = 'Cross-account review'
                    if candidate == handle:
                        raise ValueError(pair_block)
                    continue
            if number and focus is not None:
                # The inline fill keeps the verified-number protections for both
                # sources, including cross-account matches and reviewed cells.
                from src.historical_review import inspect_book
                group, offers = inspect_book(scope, account, year, wb, entries, rows, state, queue,
                                             fingerprint, tuple(pair))
                if set(offers.values()) != {(key, number) for key in pair if not metadata(*rows[key]).receipt_number}:
                    if any(row.get('reason') == 'cross_account_review' for row in group['rows']):
                        pair_block = 'Cross-account review'
                    else:
                        pair_block = next((row['block'] for row in group['rows'] if row.get('block')),
                                          'Protected decision')
                    if candidate == handle:
                        raise ValueError(pair_block)
                    continue
            candidates.append(dict(token=handle, rows=[describe(k) for k in pair], hashes=hashes,
                                   publications=pair))
            if number:
                candidates[-1]['number'] = number
            if corrected:
                candidates[-1]['survivor'] = describe(pair[0])
            if candidate == handle:
                correction = number
                corrected_pair = corrected
                selected = pair
        if candidate_only and candidates and focus is not None and candidate is None and decision is None and approve is None:
            # A comparison of the selected PDFs needs no account-wide archive
            # preflight until the owner chooses an action.
            return dict(removed=0, candidates=candidates)
        if candidate is not None or decision is not None:
            if corrected_pair and correction and decision not in ('fill-archive', 'fill-distinct'):
                raise ValueError('Preview changed')
            if not selected or decision not in (('fill', 'fill-archive', 'fill-distinct', 'distinct') if correction else ('distinct', 'duplicate')):
                raise ValueError('Preview changed')
        removed = 0
        archive_filled = bool(correction and decision == 'fill-archive')
        if correction and decision != 'distinct':
            from src.report_layout import _report_field_columns
            from src.sync_workbook import COLUMN_HEADERS_HE
            removed = 0
            for key in selected:
                value = correction[key] if historical is not None else correction
                ws, n = rows[key]
                if historical is None and metadata(ws, n).receipt_number == value:
                    continue
                ws.cell(n, _report_field_columns(ws)['receipt_number']).value = value
                entries[key]['managed'][COLUMN_HEADERS_HE['receipt_number']] = value
                sha, = entries[key]['documents']
                for catalog in (state, queue):
                    source = catalog['documents'].get(sha)
                    if source and source.get('metadata'):
                        source['metadata']['receipt_number'] = value
        if not correction or archive_filled:
            if focus is not None:
                identities = {k: (describe(k), list(entries[k]['documents'])) for k in rows}
            # A verified correction with an amount/date override is deliberately
            # excluded from automatic matching. Only this approved pair can use
            # the existing explicit archive path.
            manual_archive = corrected_pair and archive_filled and any(
                state['documents'][sha].get(field) is not None for key in selected
                for sha in entries[key]['documents'] for field in ('donation_amount_override', 'donation_date_override'))
            confirmed = selected if decision == 'duplicate' or manual_archive else None
            removed = filter_verified_pdf_rows(wb, entries, rows, state, base, year=year,
                                               confirmed_pair=confirmed, focus=focus)
            if selected:
                if (removed != int(decision in ('duplicate', 'fill-archive')) or selected[0] not in rows
                        or (selected[1] in rows) != (decision == 'distinct')):
                    raise ValueError('Preview changed')
            elif not removed:
                if approve:
                    raise ValueError('Preview changed')
                if not candidates and (pair_block or pair_blocks):
                    from src.historical_review import correction_error
                    return dict(removed=0, blocked=correction_error(ValueError(pair_block or pair_blocks[0])))
                return dict(removed=0, candidates=candidates) if candidates else {'removed': 0}
        comparisons = []
        changes = []
        amounts = []
        retained = set(selected) if decision in ('distinct', 'fill', 'fill-distinct') else set()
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
                                   else item['stage'] in {'published', 'published_recheck'})
                    if item.get('review_decision') or not valid_stage:
                        raise ValueError('Resolve pending decisions first')
                    item['logical_id'] = key
        token = digest(json.dumps([fingerprint, changes, entries, candidate, decision, focus], sort_keys=True).encode())
        if historical is None and approve is None:
            result = {'removed': removed, 'archive_to_survivor': changes, 'approval': token,
                      'amounts': amounts, 'comparisons': comparisons}
            if candidates:
                result['candidates'] = candidates
            return result
        if historical is None and approve != token:
            raise ValueError('Preview changed')
        if selected:
            from datetime import datetime, timezone
            record = dict(action='distinct' if decision == 'fill-distinct' else decision, pair=candidate, publications=selected,
                          reviewed_at=datetime.now(timezone.utc).isoformat())
            if manual_edit:
                record.update(origin='manual_entry', field='receipt_number', before=manual_edit['current'], after=manual_edit['value'])
            for key in retained:
                for sha in entries[key]['documents']:
                    for catalog in (state, queue):
                        source = catalog['documents'].get(sha)
                        if source:
                            source.setdefault('review_history', []).append(record)
                            prior = original_sources.get(sha)
                            current_number = source.get('metadata', {}).get('receipt_number', '')
                            if prior in original_numbers and current_number != original_numbers[prior]:
                                source['review_history'].append(dict(action='field_correction', field='receipt_number',
                                    origin='manual_entry' if manual_edit else 'verified_extraction', before=original_numbers[prior],
                                    after=current_number, source_sha256=sha, publication=prior, reviewed_at=record['reviewed_at']))
                            if decision in ('distinct', 'fill-distinct'):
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
                                                               entries[k]['documents'])) != len(entries[k]['documents']) for k in retained):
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
