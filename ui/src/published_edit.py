"""Source-bound edits of an already published logical donation."""
from contextlib import ExitStack, nullcontext
from copy import copy
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import re
from tempfile import TemporaryDirectory

from openpyxl import Workbook
from openpyxl.utils import quote_sheetname

from src.account_config import load_account_config
from src.annual_excel_summary import write_summary
from src.attachment_saver import MONTH_NAMES
from src.delta_reconcile import _confirmed_distinct, _snapshot, check_report_access
from src.delta_sync import _publication_catalog, all_rows, managed_rows, read_state
from src.manual_exclusion import apply_workbook_exclusions, excluded_publications
from src.organization_cache import OrganizationCache
from src.private_runtime import atomic_json, new_bytes, operational_lock, safe_path
from src.receipt_deduplication import _identity, _possibly_same, receipt_amount
from src.receipt_metadata_extractor import IDENTIFIER_REVIEW_NOTES, _is_valid_corporate_registration_number, _valid_receipt_number
from src.receipt_summary import _MONTH_SHEET_NAMES, _cell_value, _extract_row
from src.report_layout import COLUMN_HEADERS_HE, PDF_AUDIT, SOURCE_SHEET, _report_field_columns, apply_full_report
from src.sync_state import digest, document_paths, donation_date, effective_metadata
from src.sync_workbook import (INDEX, SOURCES, _column, classify_receipts, copy_cell_style, enrich_candidates,
                               headers, load, metadata, refresh_published_rows, replace_verified,
                               receipt_source_evidence, stamp_published_locations, write_index, write_sources, write_totals)
from src.user_scope import annual_report

FIELDS = ('receipt_number', 'amount', 'receipt_date', 'organization_name', 'registration_number',
          'tax_report_number', 'donor_name', 'donor_id')


def values(meta):
    result = {field: getattr(meta, field) for field in FIELDS}
    amount = receipt_amount(result['amount'])
    if amount is not None:
        result['amount'] = format(amount.normalize(), 'f')
    return result


def _validate(current, fields):
    if not isinstance(fields, dict) or not fields or not set(fields) <= set(FIELDS):
        raise ValueError('Invalid receipt fields')
    changed = {}
    for field, value in fields.items():
        if not isinstance(value, str) or len(value) > 256 or any(ord(char) < 32 for char in value):
            raise ValueError('Invalid receipt fields')
        value = value.strip()
        if field == 'amount':
            try:
                amount = Decimal(value)
                if not amount.is_finite() or not 0 < amount <= Decimal('999999999999.99') or amount != amount.quantize(Decimal('.01')):
                    raise ValueError('Invalid donation amount')
                value = format(amount.normalize(), 'f')
            except InvalidOperation:
                raise ValueError('Invalid donation amount') from None
        if field == 'receipt_date':
            try:
                date = datetime.strptime(value, '%Y-%m-%d' if '-' in value else '%d/%m/%Y').date()
                value = date.strftime('%d/%m/%Y')
                if not donation_date(replace(current, receipt_date=value)):
                    raise ValueError()
            except ValueError:
                raise ValueError('Invalid donation date') from None
        if field == 'registration_number' and value and not _is_valid_corporate_registration_number(value):
            raise ValueError('Invalid registration number')
        if field == 'donor_id' and value and not re.fullmatch(r'[0-9]{9}', value):
            raise ValueError('Invalid donor identifier')
        if field in ('receipt_number', 'tax_report_number') and value and not re.fullmatch(r'[A-Za-z0-9]+(?:[-/_.][A-Za-z0-9]+)*', value):
            raise ValueError('Invalid receipt number')
        if value != values(current)[field]:
            changed[field] = value
    trial = replace(current, **changed)
    if not changed:
        raise ValueError('No receipt changes')
    if not (trial.organization_name or trial.registration_number):
        raise ValueError('Missing organization')
    if {'receipt_number','registration_number','donor_id','tax_report_number'} & changed.keys() and trial.receipt_number and not _valid_receipt_number(trial.receipt_number, {
            trial.registration_number, trial.donor_id, trial.tax_report_number}):
        raise ValueError('Invalid receipt number')
    if {'registration_number','donor_id'} & changed.keys() and trial.registration_number and trial.registration_number == trial.donor_id:
        raise ValueError('Invalid donor identifier')
    return changed, trial


def _copy_row(wb, source, row, title, entry):
    """Keep source/managed values and styles. Generated display cells are rebuilt."""
    if title not in wb:
        target = wb.create_sheet(title)
        target.sheet_view.rightToLeft = True
        target.freeze_panes = 'A2'
        for name, dimension in source.column_dimensions.items():
            target.column_dimensions[name].width = dimension.width
            target.column_dimensions[name].hidden = dimension.hidden
    else:
        target = wb[title]
    dest_row = target.max_row + 1 if target['A1'].value is not None else 2
    source_fields = {col: field for field, col in _report_field_columns(source).items()}
    for label, col in headers(source).items():
        original = source.cell(row, col)
        if original.data_type == 'f':
            raise ValueError('Protected move')
        header = source.cell(1, col)
        semantic = _report_field_columns(target).get(source_fields.get(col))
        if semantic is not None:
            dest_col = semantic
            dest_label = target.cell(1, dest_col).value
            if label != dest_label and label in entry['managed']:
                entry['managed'][dest_label] = entry['managed'].pop(label)
        elif target['A1'].value is None or label not in headers(target):
            dest_col = col if target['A1'].value is None else _column(target, label)
            h = target.cell(1, dest_col, label)
            copy_cell_style(header, h)
        else:
            dest_col = headers(target)[label]
        dest = target.cell(dest_row, dest_col, original.value)
        dest.data_type = original.data_type
        copy_cell_style(original, dest)
        dest.comment = copy(original.comment)
        if original.hyperlink and not str(original.hyperlink.target or '').startswith('#'):
            dest.hyperlink = copy(original.hyperlink)
        elif label == SOURCES:
            dest.value = None
    return target, dest_row


def _move_row(old, new, key, entry, rows, target_rows, title):
    source, row = rows[key]
    target, dest_row = _copy_row(new, source, row, title, entry)
    # The old report remains a valid indexed workbook. Clear the relocated row
    # in place so unrelated row numbers, comments and Excel links stay stable.
    for cell in source[row]:
        cell.value = None
        cell.hyperlink = None
        cell.comment = None
    source.row_dimensions[row].hidden = True
    if SOURCE_SHEET in old:
        for cells in old[SOURCE_SHEET].iter_rows(min_row=2):
            ref = cells[0].hyperlink
            link = (ref.target or ref.location) if ref else None
            if link and link.lstrip('#') == f'{quote_sheetname(source.title)}!A{row}':
                if new is old:
                    cells[0].value = f'{title}!{dest_row}'
                    cells[0].hyperlink = f'#{quote_sheetname(title)}!A{dest_row}'
                else:
                    for cell in cells:
                        cell.value = None
                        cell.hyperlink = None
                        cell.comment = None
    if SOURCES in old and new is not old:
        for cells in old[SOURCES].iter_rows(min_row=2):
            if cells[0].value == key:
                for cell in cells:
                    cell.value = None
                    cell.hyperlink = None
                    cell.comment = None
    if PDF_AUDIT in old and new is old:
        # Monthly audit pointers are coordinate-bound. Keep their recorded
        # evidence with the moved logical row.
        from openpyxl.utils.cell import coordinate_from_string
        for location, in old[PDF_AUDIT].iter_rows(min_row=2, max_col=1):
            if not isinstance(location.value, str) or '!' not in location.value:
                continue
            sheet, coordinate = location.value.rsplit('!', 1)
            column, number = coordinate_from_string(coordinate)
            if sheet == source.title and number == row:
                location.value = f'{title}!{column}{dest_row}'
    rows.pop(key)
    target_rows[key] = target, dest_row
    return target, dest_row


def _revalidate(scope, wb, key, entry, ws, row, state, config, changed):
    from src.organization_enrichment import LIVE_HEADERS, HEADERS
    from src.section46_live import LiveSection46
    # Reclassify only with existing cached evidence. Never retain an approval
    # displayed against a different organization or date.
    if {'organization_name', 'registration_number', 'receipt_date'} & changed.keys():
        labels = set(HEADERS) | set(LIVE_HEADERS) | {COLUMN_HEADERS_HE['tax_provenance'],
                  COLUMN_HEADERS_HE['organization_identity_provenance'], 'שם רשמי (מרשם)'}
        for label in labels:
            col = headers(ws).get(label)
            if col is None:
                continue
            cell = ws.cell(row, col)
            if cell.comment or cell.data_type == 'f' or (cell.value not in (None, '') and
                    label in entry['managed'] and entry['managed'][label] != cell.value):
                raise ValueError('Protected eligibility evidence')
            cell.value = None
            entry['managed'][label] = None
        entry.pop('historical_section46_applied', None)
        cache = OrganizationCache(scope.registry)
        live = LiveSection46(scope.runtime / 'section46-live.json', cache)
        live.allowed_requests = set()
        live.seen.add(metadata(ws, row).registration_number)
        with TemporaryDirectory(dir=scope.runtime) as stage:
            from pathlib import Path
            enrich_candidates(wb, {key: entry}, {key: (ws, row)}, {}, scope.runtime, live,
                              config, Path(stage), source_state=state)
        classify_receipts(wb, {key: entry}, {key: (ws, row)}, cache, live)
    tax = _report_field_columns(ws).get('tax_reporting_status')
    if tax and {'receipt_number', 'receipt_date', 'amount', 'registration_number', 'tax_report_number', 'donor_id', 'donor_name'} & changed.keys():
        cell = ws.cell(row, tax)
        if cell.comment or cell.data_type == 'f':
            raise ValueError('Protected reporting evidence')
        cell.value = 'לא ידוע'


def edit_receipt(scope, account, year, publication, hashes, revision, action, *, token=None, fields=None, approval=None, verified_fields=None):
    """Preview, validate a proposed edit, or publish under the existing recovery lock."""
    from src.combined_report import _read, preflight_combined_move, run_combined
    from src.product import _accounts
    from src.review_publication import pending
    path = annual_report(scope.reports, account, year)
    commit = action == 'receipt-edit-save'
    with (operational_lock(scope.runtime) if commit else nullcontext()) as owner, ExitStack() as stack:
        combined, legacy, marker = check_report_access(scope, year, path)
        catalog_path, state = _publication_catalog(scope.runtime, account)
        queue_path = safe_path(scope.runtime / ('manual-intake.json' if account == 'manual' else f'delta-{account}.json'))
        def queue_read():
            if account == 'manual':
                from src.manual_receipts import _state
                return _state(queue_path)
            return read_state(queue_path, account)
        queue = queue_read()
        before = path.read_bytes()
        wb = load(path)
        stack.callback(wb.close)
        entries, rows = managed_rows(wb)
        if publication not in entries or set(all_rows(wb)) != {(ws.title, n) for ws, n in rows.values()}:
            raise ValueError('Protected publication')
        if account != 'manual' and wb[INDEX]['D1'].value != 'Full report layout v1':
            raise ValueError('Protected publication')
        entry = entries[publication]
        ws, row = rows[publication]
        current = metadata(ws, row)
        current_values = values(current)
        if (not entry.get('owned_source_fields') or not isinstance(entry.get('managed'), dict)
                or not hashes or len(set(hashes)) != len(hashes) or sorted(entry['documents']) != sorted(hashes)
                or any(entry.get(k) for k in ('historical_review', 'historical_manual_conflicts', 'reviewed_oc_pair', 'identifier_approvals'))
                or publication in {p[r] for p in state.get('reviewed_oc_pairs', {}).values() for r in ('original', 'copy')}
                or publication in excluded_publications(state, year)):
            raise ValueError('Protected publication')
        sources, items = [], []
        columns = _report_field_columns(ws)
        editable = []
        for field in FIELDS:
            cell = ws.cell(row, columns[field]) if field in columns else None
            if cell is not None and not cell.comment and cell.data_type not in ('f','b','e'):
                label = ws.cell(1, cell.column).value
                if label not in entry['managed'] or entry['managed'][label] == cell.value:
                    editable.append(field)
        for sha in hashes:
            item = state['documents'].get(sha, {})
            queued = queue['documents'].get(sha)
            if (sum(sha in e['documents'] for e in entries.values()) != 1 or item.get('logical_id') != publication
                    or not item.get('metadata') or item.get('publication_pending')
                    or item.get('review_decision', {}).get('action') in ('existing', 'not-donation')
                    or account == 'manual' and not queued
                    or queued and (queued.get('publication_pending') or queued.get('stage') not in ({'extracted'} if account == 'manual' else {'published', 'published_recheck'})
                                   or queued.get('logical_id') not in (None, publication))):
                raise ValueError('ownership_mismatch')
            saved = effective_metadata(item)
            if (_identity(saved) != _identity(current) or saved.tax_report_number != current.tax_report_number
                    or saved.donor_id != current.donor_id):
                raise ValueError('catalog_mismatch')
            if queued and queued.get('metadata'):
                queued_meta = effective_metadata(queued)
                if (_identity(queued_meta) != _identity(saved) or queued_meta.donor_id != saved.donor_id
                        or queued_meta.tax_report_number != saved.tax_report_number):
                    raise ValueError('queue_mismatch')
            for source in (item, queued or {}):
                for protected in source.get('verified_identifier_updates', {}):
                    if protected in editable:
                        editable.remove(protected)
            paths = document_paths(scope.receipts, account, state, [sha])
            if len(paths) != 1 or paths[0].suffix.lower() != '.pdf':
                raise ValueError('source_path_or_hash')
            fresh = _extract_row(paths[0], account, None, year, source_name='sample.pdf')
            if 'לא ניתן לקרוא את הקובץ' in fresh.notes or digest(paths[0].read_bytes()) != sha:
                raise ValueError('unreadable_pdf')
            verified = []
            if fresh.payment_total_verified or fresh.explicit_amount_verified:
                verified.append('amount')
            if fresh.receipt_number and not any(note in fresh.notes for note in IDENTIFIER_REVIEW_NOTES.values()):
                source_proof = receipt_source_evidence(paths[0], fresh)
                if (source_proof['sha256'] == sha and source_proof['receipt_numbers'] == [fresh.receipt_number]
                        and not source_proof['multiple_amounts']):
                    verified.append('receipt_number')
            sources.append(dict(sha=sha, fields=values(fresh), verified=verified))
            items.append((sha, item, queued, fresh))
        if not editable:
            raise ValueError('protected_cells')

        def watched(years):
            return list(dict.fromkeys([catalog_path, queue_path, scope.registry, scope.accounts / account / 'config.json',
                scope.runtime / 'product-run-state.json', *[p for y in sorted(years) for p in (
                    *[annual_report(scope.reports, a, y) for a in [*_accounts(scope), 'manual', 'combined']],
                    annual_report(scope.reports, 'combined', y).with_name(f'donation_summary_{y}.xlsx'),
                    scope.runtime / f'combined-{y}-intent.json', scope.runtime / f'reporting-{y}.json')]]))

        def versions(paths):
            return [digest(p.read_bytes()) if p.exists() else None for p in map(safe_path, paths)]
        primary_paths = watched({year})
        primary_stamps = versions(primary_paths)
        if (digest(before) != digest(path.read_bytes()) or digest(combined.read_bytes()) != revision
                or _publication_catalog(scope.runtime, account)[1] != state or queue_read() != queue):
            raise ValueError('Preview changed')
        proof = digest(json.dumps([account, publication, hashes, current_values, sources, editable, primary_stamps], sort_keys=True).encode())
        if action == 'receipt-edit-preview':
            return dict(token=proof, current=current_values, sources=sources, editable=editable)
        if token != proof:
            raise ValueError('Preview changed')
        changed, trial = _validate(current, fields)
        if verified_fields is None:
            verified_fields = []
        if not isinstance(verified_fields, list) or any(not isinstance(key,str) or key not in changed for key in verified_fields):
            raise ValueError('Invalid verified correction')
        for key in verified_fields:
            if any(key not in source['verified'] or source['fields'][key] != changed[key] for source in sources):
                raise ValueError('Invalid verified correction')
            if key == 'receipt_number' and any(_identity(fresh) != _identity(trial) or fresh.donor_id != trial.donor_id
                                               or fresh.tax_report_number != trial.tax_report_number for _,_,_,fresh in items):
                raise ValueError('Invalid verified correction')
        if not changed.keys() <= set(editable):
            raise ValueError('protected_cells')
        target_date = donation_date(trial)
        if target_date is None or receipt_amount(trial.amount) is None:
            raise ValueError('Invalid donation date or amount')
        target_year = target_date.year
        if target_year != year and entry.get('historical_aliases'):
            raise ValueError('Protected move')
        paths = watched({year, target_year})
        stamps = versions(paths)
        target_path = annual_report(scope.reports, account, target_year)
        target_wb, target_entries, target_rows = wb, entries, rows
        target_before = before
        if target_year != year:
            check_report_access(scope, target_year, target_path, allow_missing=True)
            preflight_combined_move(scope, account, publication, year, target_year)
            if target_path.exists():
                target_before = target_path.read_bytes()
                target_wb = load(target_path)
                target_entries, target_rows = managed_rows(target_wb)
                if (account != 'manual' and INDEX in target_wb and target_wb[INDEX]['D1'].value != 'Full report layout v1'
                        or publication in target_entries or INDEX not in target_wb or
                        set(all_rows(target_wb)) != {(s.title, n) for s,n in target_rows.values()}):
                    raise ValueError('Protected move')
            else:
                target_before = None
                target_wb = Workbook()
                target_wb.remove(target_wb.active)
                target_entries, target_rows = {}, {}
            stack.callback(target_wb.close)
        potential = []
        for other_account in [*_accounts(scope), 'manual']:
            if other_account != account:
                # Use the same accepted source records, exclusions and distinct
                # decisions as COMBINED and historical correction checks.
                accepted, _ = _read(scope, other_account, target_year)
                if any(_possibly_same(_identity(trial), _identity(other.meta))
                       for other in accepted if not other.distinct):
                    raise ValueError('Cross-account review')
                # An unverifiable source must not make a matching indexed row
                # disappear from the correction preflight.
                other_path = annual_report(scope.reports, other_account, target_year)
                if other_path.exists():
                    other_state = _publication_catalog(scope.runtime, other_account)[1]
                    skipped = {other.publication for other in accepted}
                    if other_account == 'manual':
                        skipped.update(excluded_publications(other_state, target_year))
                    other_book = load(other_path)
                    stack.callback(other_book.close)
                    _, other_rows = managed_rows(other_book)
                    if any(_possibly_same(_identity(trial), _identity(metadata(*pair)))
                           for other, pair in other_rows.items() if other not in skipped):
                        raise ValueError('Cross-account review')
                continue
            excluded = excluded_publications(state, target_year) if account == 'manual' else set()
            for other, pair in target_rows.items():
                if (other == publication or other in excluded
                        or _confirmed_distinct([publication, other], target_entries, state)):
                    continue
                if _possibly_same(_identity(trial), _identity(metadata(*pair))):
                    potential.append(other)
        plan = digest(json.dumps([proof, changed, sorted(verified_fields), target_year, potential, stamps], sort_keys=True).encode())
        if action == 'receipt-edit-propose':
            return dict(approval=plan, changed=changed, current=current_values, targetYear=target_year,
                        possibleDuplicates=potential)
        if approval != plan or stamps != versions(paths) or marker.exists() or pending(scope):
            raise ValueError('Preview changed')
        reviewed_at = datetime.now(timezone.utc).isoformat()
        for sha, item, queued, fresh in items:
            for source in (item, queued):
                if source is None:
                    continue
                for field, value in changed.items():
                    # Existing amount/date override fields are honored by FULL,
                    # Delta, MANUAL intake and the effective source metadata.
                    if field == 'amount':
                        source['donation_amount_override'] = value
                        source.pop('table_amount_candidate', None)
                    elif field == 'receipt_date':
                        source['donation_date_override'] = value
                    else:
                        source['metadata'][field] = value
                        if field == 'tax_report_number':
                            source.pop('tax_layout_candidate', None)
                            source['metadata']['tax_layout_verified'] = False
                            source['metadata']['tax_confirmation_candidate'] = ''
                    source.get('identifier_refresh', {}).get('proposals', {}).pop(field, None)
                    source.setdefault('review_history', []).append(dict(action='field_correction', field=field,
                        origin='verified_extraction' if field in verified_fields else 'manual_entry', before=current_values[field], after=value, extracted=values(fresh)[field],
                        source_sha256=sha, publication=publication, reviewed_at=reviewed_at,
                        year=year, target_year=target_year))
        for field, value in changed.items():
            cell = ws.cell(row, columns[field])
            cell.value = _cell_value(field, trial)
            if isinstance(cell.value, str):
                cell.data_type = 's'
            entry['managed'][ws.cell(1, cell.column).value] = cell.value
        title = _MONTH_SHEET_NAMES[MONTH_NAMES[target_date.month]]
        if target_wb is not wb or ws.title != title:
            ws, row = _move_row(wb, target_wb, publication, entry, rows, target_rows, title)
            if target_wb is not wb:
                target_entries[publication] = entries.pop(publication)
        config = load_account_config(scope.accounts, account)
        _revalidate(scope, target_wb, publication, entry, ws, row, state, config, changed)

        def finish(book, book_entries, book_rows, book_path, book_year, selected):
            write_sources(book, book_entries, book_rows, state, scope.receipts, account)
            active = apply_workbook_exclusions(book_rows, excluded_publications(state, book_year)) if account == 'manual' else book_rows
            write_totals(book, active, INDEX in book, preserve_formulas=True)
            apply_full_report(book, book_rows, book_entries, state, scope.receipts, account, scope.runtime,
                              workbook_path=book_path, selected_ids=set(selected), finalize=False, scoped=True,
                              config=config, registry=OrganizationCache(scope.registry))
            refresh_published_rows(book_entries, {k: book_rows[k] for k in selected}, state, config, book_year)
            write_index(book, book_entries)
            if account != 'manual':
                book[INDEX]['D1'] = 'Full report layout v1'
            stamp_published_locations(book, book_entries, book_rows)
            write_summary(book, book_year, active)

        if target_wb is not wb:
            finish(wb, entries, rows, path, year, ())
        finish(target_wb, target_entries, target_rows, target_path, target_year, (publication,))
        recovery_paths = [catalog_path, queue_path, scope.runtime / 'product-run-state.json']
        for affected in {year, target_year}:
            combined_path = annual_report(scope.reports, 'combined', affected)
            recovery_paths.extend([annual_report(scope.reports, account, affected), combined_path,
                combined_path.with_name(f'donation_summary_{affected}.xlsx'), scope.runtime / f'combined-{affected}-intent.json'])
        backup = _snapshot(scope, recovery_paths, plan)
        if (stamps != versions(paths) or marker.exists() or pending(scope)
                or any(len(document_paths(scope.receipts, account, state, [sha])) != 1 for sha in hashes)):
            raise ValueError('Preview changed')
        new_bytes(marker, json.dumps({'snapshot': backup}).encode())
        if target_wb is not wb:
            replace_verified(path, before, wb, backup_dir=scope.runtime / 'report-backups' / account / str(year))
        replace_verified(target_path, target_before, target_wb, backup_dir=scope.runtime / 'report-backups' / account / str(target_year))
        atomic_json(catalog_path, state)
        if queue_path.exists():
            atomic_json(queue_path, queue)
        if target_year != year:
            # Both source workbooks are verified before the old COMBINED report
            # is allowed to retire its contributor. The recovery set covers both.
            result = run_combined(scope, target_year, lock_owner=owner)
            if result.get('combined_pending'):
                raise ValueError('Repair pending')
            result = run_combined(scope, year, lock_owner=owner, moved=(account, publication, target_year, hashes))
        else:
            result = run_combined(scope, year, lock_owner=owner)
        if result.get('combined_pending'):
            raise ValueError('Repair pending')
        marker.unlink()
        return dict(snapshot=backup, targetYear=target_year, combined=result,
                    possibleDuplicates=potential, account=account, focus=publication)
