"""Publish explicit local review decisions under the caller's household lock."""
from contextlib import closing
from datetime import date, datetime, timezone
import json
import re
from uuid import uuid4

from src.combined_report import _read, run_combined
from src.delta_sync import _publication_catalog, _publish_scoped_delta, read_state, managed_rows
from src.manual_receipts import _manual_reports, run_manual
from src.organization_cache import OrganizationCache
from src.organization_enrichment import dated_section46
from src.private_runtime import atomic_json, safe_path
from src.product import _accounts
from src.receipt_deduplication import receipt_amount
from src.section46_live import LiveSection46
from src.sync_state import REVIEW_STATUS, SyncError, donation_date, review_identifiers, track_run
from src.sync_workbook import load, metadata, donation_sheets, headers, ID_HEADER, LIVE_HEADERS
from src.annual_excel_summary import _column
from src.report_layout import _report_field_columns
from src.user_scope import annual_report


def evidence_targets(scope, number, periods):
    """Use actual indexed publications, never a browser-provided list of files."""
    targets = []
    for account in [*_accounts(scope), 'manual']:
        for folder in safe_path(scope.reports/account).glob('*'):
            if not re.fullmatch('[0-9]{4}', folder.name) or not 1900 <= int(folder.name) <= 9998:
                continue
            year = int(folder.name)
            if not annual_report(scope.reports, account, year).is_file():
                continue
            rows, _ = _read(scope, account, year)
            for row in rows:
                day = donation_date(row.meta).isoformat()
                if row.meta.registration_number == number and any(a <= day <= b for a,b in periods):
                    targets.append(dict(account=account, year=year, publication=row.publication,
                                        number=number, day=day, hashes=sorted(row.hashes)))
    return targets


def affected_manual_reviews(scope, sha):
    # Manual reports can include an unresolved intake sheet in another year.
    years = []
    for year,path in _manual_reports(scope.reports):
        with closing(load(path)) as wb:
            title = 'בדיקת מסמכים ידניים'
            if title in wb and any(cell.value==sha for cell in wb[title]['A']):
                years.append(year)
    return years


def _journal(scope):
    return safe_path(scope.runtime/'review-publication.json')


def pending(scope):
    path = _journal(scope)
    if not path.exists():
        return None
    item = json.loads(path.read_bytes())
    return item if item.get('state') in ('saving','publishing') else None


def _saved(scope, item):
    target = item['targets'][0]
    account = target['account']
    if item['action'] == 'live':
        live = LiveSection46(scope.runtime/'section46-live.json', OrganizationCache(scope.registry))
        return item['proof'] in live.state['organizations'].get(target['number'],{}).get('evidence',[])
    if item['action'] == 'proof':
        return item['proof'] in OrganizationCache(scope.registry)._tax_evidence.get(target['number'], [])
    filename = target['state_file']
    if filename not in ('manual-intake.json', f'delta-{account}.json', f'sync-{account}.json'):
        raise ValueError('Unexpected review file')
    state = json.loads(safe_path(scope.runtime/filename).read_bytes())
    entry = state['documents'][target['sha']]
    if item['action'] == 'correct':
        proof = entry.get('verified_identifier_updates',{}).get('registration_number',{})
        return proof.get('value') == target['number'] and proof.get('evidence') == item['issuer']
    if item['action'] == 'dismiss':
        return entry.get('stage') == 'review_not_donation'
    return (entry.get('review_decision',{}).get('action') == 'correct-fields'
            and entry.get('donation_date_override') == target['day']
            and entry.get('donation_amount_override') == target['amount'])


def commit(scope, owner, action, targets, save, **audit):
    """Journal before the decision. Recovery checks the actual durable decision."""
    if pending(scope):
        raise SyncError('review_pending', 'Finish pending publication first')
    if not targets:
        raise SyncError('review_no_target', 'No verified matching source')
    item = dict(id=uuid4().hex, state='saving', action=action, targets=targets,
                at=datetime.now(timezone.utc).isoformat(), **audit)
    atomic_json(_journal(scope), item)
    try:
        save()
    except Exception as original:
        try:
            if not _saved(scope, item):
                atomic_json(_journal(scope), dict(item,state='not_saved'))
        except Exception as recovery:
            # Keep the saving intent until the source is available again.
            original.add_note('Decision verification unavailable: ' + type(recovery).__name__)
        raise
    return resume(scope, owner)


def _stage_historical_approval(scope, account, year, targets, owner):
    """Use the existing one-time approval path for legacy, unowned unknowns."""
    cache = OrganizationCache(scope.registry)
    offline = LiveSection46(scope.runtime/'section46-live.json', cache, allowed_requests=set())
    catalog = json.loads(safe_path(scope.runtime/f'sync-{account}.json').read_bytes())
    existing = catalog.get('historical_section46', {})
    approvals = []
    with closing(load(annual_report(scope.reports, account, year))) as wb:
        entries, rows = managed_rows(wb)
        for target in targets:
            key = target['publication']
            if key in existing or key not in rows or LIVE_HEADERS[0] in entries[key].get('managed', {}):
                continue
            sheet, row = rows[key]
            col = _report_field_columns(sheet).get('section46_status')
            if not col:
                continue
            cell = sheet.cell(row, col)
            if cell.value != REVIEW_STATUS or cell.comment or cell.data_type == 'f':
                continue
            number, day = target['number'], target['day']
            if dated_section46(cache, offline, number, date.fromisoformat(day))[1] == 'approved':
                approvals.append((key, REVIEW_STATUS, number, day))
    if approvals:
        review_identifiers(scope.receipts, account, scope.runtime, year, eligibility=approvals,
                           reports_dir=scope.reports, public_registry=scope.registry, lock_owner=owner)


def _source(scope, account, year, selected, owner):
    if account == 'manual':
        run_manual(scope, year, lock_owner=owner, review_targets=selected)
        return
    path = safe_path(scope.runtime/f'delta-{account}.json')
    state = read_state(path, account)
    with track_run(scope.runtime, 'review_publication', [account,year]) as (_, stamps):
        _publish_scoped_delta(state, path, scope.receipts, scope.reports, scope.accounts,
                              scope.runtime, account, year, {year}, scope.registry, scope.user,
                              scope.identity_scope(account), stamps, _publication_catalog(scope.runtime, account),
                              review_targets=selected)


def _verify(scope, account, year, targets, action):
    rows, _ = _read(scope, account, year)
    cache = OrganizationCache(scope.registry)
    live = LiveSection46(scope.runtime/'section46-live.json', cache, allowed_requests=set())
    for target in targets:
        matches = [r for r in rows if (target.get('sha') in r.hashes if 'sha' in target
                                       else r.publication == target['publication']
                                       and sorted(r.hashes) == target['hashes'])]
        if len(matches) != 1:
            raise SyncError('review_pending','Source publication not proven')
        row, = matches
        if action == 'fields':
            if (donation_date(row.meta).strftime('%d/%m/%Y') != target['day']
                    or receipt_amount(row.meta.amount) != receipt_amount(target['amount'])):
                raise SyncError('review_pending','Check original amount and date')
        else:
            if row.meta.registration_number != target['number']:
                raise SyncError('review_pending','Check protected identifier')
            if action in ('proof','live'):
                donated = date.fromisoformat(target['day'])
                expected = dated_section46(cache, live, target['number'], donated)[0][0]
                if donation_date(row.meta) != donated or row.status != expected:
                    raise SyncError('review_pending','Check protected evidence status')
        target['published_id'] = row.publication
        target['verified_status'] = row.status


def _verify_combined(scope, year, targets, action):
    from src.combined_report import _contributors
    path = annual_report(scope.reports,'combined',year)
    contributors = _contributors(path)
    with closing(load(path)) as wb:
        rows = {}
        for sheet in donation_sheets(wb):
            column = headers(sheet).get(ID_HEADER)
            if not column:
                continue
            for row in range(2,sheet.max_row+1):
                key = sheet.cell(row,column).value
                if key:
                    if key in rows:
                        raise SyncError('review_pending','Duplicate combined identity')
                    rows[key] = sheet,row
        for target in targets:
            key = target['account'], target['published_id']
            uid, hashes = contributors.get(key,(None,set()))
            required = {target['sha']} if 'sha' in target else set(target['hashes'])
            if uid not in rows or not required <= hashes:
                raise SyncError('review_pending','Missing combined source')
            sheet,row = rows[uid]
            meta = metadata(sheet,row)
            if action=='fields':
                valid = (meta.receipt_date == target['day'] and
                         receipt_amount(meta.amount)==receipt_amount(target['amount']))
            else:
                valid = meta.registration_number==target['number']
                if action in ('live','proof'):
                    status = sheet.cell(row,_column(sheet,'section46_status')).value
                    valid = valid and donation_date(meta).isoformat()==target['day'] and status==target['verified_status']
            if not valid:
                raise SyncError('review_pending','Combined values need reconciliation')


def resume(scope, owner):
    item = pending(scope)
    if not item:
        return dict(pending=False)
    if not _saved(scope, item):
        if item['state'] == 'saving':
            atomic_json(_journal(scope), dict(item,state='not_saved'))
            return dict(pending=False, notSaved=True)
        raise SyncError('review_pending','Decision changed')
    item['state'] = 'publishing'
    atomic_json(_journal(scope), item)
    action = item['action']
    grouped = {}
    for target in item['targets']:
        account, year = target['account'], target['year']
        if account not in [*_accounts(scope),'manual'] or not 1900 <= year <= 9998:
            raise ValueError('Invalid review target')
        grouped.setdefault((account,year), []).append(target)
    for (account,year), targets in grouped.items():
        if action == 'dismiss' and account != 'manual':
            continue
        selected = {t['sha'] for t in targets if 'sha' in t}
        if action in ('proof', 'live'):
            _stage_historical_approval(scope, account, year, targets, owner)
        _source(scope, account, year, selected, owner)
        if action != 'dismiss':
            _verify(scope, account, year, targets, action)
    affected = {year for account,year in grouped if action != 'dismiss' or account=='manual'}
    for year in item.get('manual_years',[]):
        if ('manual',year) not in grouped:
            _source(scope,'manual',year,set(),owner)
            affected.add(year)
    years = sorted(affected)
    for year in years:
        if run_combined(scope, year, lock_owner=owner).get('combined_pending'):
            raise SyncError('review_pending','Combined publication waiting for sources')
        targets = [t for t in item['targets'] if t['year']==year]
        if targets and action != 'dismiss':
            _verify_combined(scope,year,targets,action)
    done = dict(item,state='published',finished=datetime.now(timezone.utc).isoformat())
    safe_path(scope.runtime/'review-backups').mkdir(exist_ok=True)
    atomic_json(safe_path(scope.runtime/'review-backups'/f"publication-{item['id']}.json"), done)
    atomic_json(_journal(scope), done)
    return dict(pending=False, years=years)
