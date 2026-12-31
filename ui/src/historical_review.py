"""Offline historical review. Only reconcile() publishes selected rows."""
from collections import Counter
import json
from src.annual_excel_summary import APPROVED, _column
from src.association_correction import _name_key, source_association_proposal
from src.delta_sync import all_rows
from src.organization_cache import OrganizationCache
from src.receipt_deduplication import _identity
from src.receipt_metadata_extractor import IDENTIFIER_REVIEW_NOTES
from src.receipt_summary import _extract_row
from src.report_layout import _report_field_columns
from src.sync_state import digest, document_paths, effective_metadata
from src.sync_workbook import COLUMN_HEADERS_HE, INDEX, metadata, receipt_source_evidence
from src.user_scope import annual_report


def installation(scope, selected_year=None):
    from src.product import _accounts, _known_years
    from src.delta_reconcile import reconcile
    accounts = _accounts(scope)
    from src.combined_report import _catalog, source_expected
    from src.sync_state import donation_date, read_run_state
    reports = read_run_state(scope.runtime)['reports']
    years = set(_known_years(scope, accounts))
    catalogs = {a: _catalog(scope, a) for a in [*accounts, 'manual']}
    for catalog in catalogs.values():
        for item in catalog['documents'].values():
            if item.get('logical_id') and item.get('metadata'):
                date = donation_date(effective_metadata(item))
                if date:
                    years.add(date.year)
    for relative in reports:
        parts = relative.split('/')
        if len(parts) == 3 and parts[1].isdigit() and 1900 <= int(parts[1]) <= 9998:
            years.add(int(parts[1]))
    groups = []
    for year in sorted(years):
        if selected_year is not None and year != selected_year:
            continue
        for account in [*accounts, 'manual']:
            try:
                if not annual_report(scope.reports, account, year).is_file():
                    if source_expected(scope, account, year, reports, catalogs[account]):
                        groups.append(dict(account=account, year=year, counts={'incomplete': 1}, rows=[]))
                    continue
                groups.append(reconcile(scope, account, year, historical=[], quality=selected_year is not None))
            except Exception as exc:
                groups.append(dict(account=account, year=year, counts={'incomplete': 1}, rows=[],
                                   block=correction_error(exc)))
    return groups


def correction_error(exc):
    messages = {
        'Workbook locked - close Excel': 'סגרו את דוח החשבון ואת הדוח המאוחד ב־Excel ונסו שוב.',
        'Publication pending': 'פרסום תיקון ממתין. במרכז הבדיקה בחרו ״המשך פרסום מקומי״.',
        'Repair pending': 'פרסום תיקון נקטע. יש לשחזר את הגיבוי המלא לפי delta-repair-pending.json לפני המשך העבודה.',
        'Preview changed': 'התצוגה התיישנה. רעננו ופתחו את הקבלה מחדש.',
        'Workbook changed while opening': 'הדוח השתנה. רעננו את התצוגה.',
        'invalid_catalog': 'קטלוג המקורות אינו תקין. בדקו את גיבוי הקטלוג.',
        'invalid_delta_state': 'תור העיבוד אינו תקין. בדקו את גיבוי התור.',
        'queue_mismatch': 'התור אינו תואם לדוח.',
        'catalog_mismatch': 'הקטלוג אינו תואם לדוח.',
        'prior_review': 'המספר מוגן בעקבות החלטה קודמת.',
        'historical_approval': 'המספר מוגן באישור היסטורי.',
        'manual_override': 'תיקון סכום או תאריך מוגן.',
        'protected_cells': 'ערכים מוגנים או שורה שאינה בניהול היישום.',
        'source_path_or_hash': 'קובץ המקור חסר, השתנה או משויך לכמה נתיבים.',
        'ownership_mismatch': 'לא ניתן לשייך את קובץ המקור לקבלה באופן חד־משמעי.',
        'unreadable_pdf': 'לא ניתן לקרוא את קובץ המקור.',
        'missing_source': 'לא ניתן לאמת את קובץ המקור.',
        'ambiguous': 'נמצאו מספרי קבלה סותרים במקור.',
        'Protected decision': 'המספר מוגן או שאין אימות מספיק במקור.',
        'Group review required': 'נדרשת בדיקת קבוצת מקורות בדוחות וייצוא.',
        'Resolve pending decisions first': 'השלימו החלטות ממתינות במרכז הבדיקה.',
        'Cross-account review': 'חשד לכפילות בין חשבונות. בדקו את המקורות בנפרד.',
        'Invalid receipt number': 'נדרש מספר קבלה חדש ותקין כפי שמופיע במקור',
        'Account workbook missing': 'דוח החשבון חסר.',
        'Donation year mismatch': 'שנת התרומה אינה תואמת לדוח.',
        'Protected original/copy evidence': 'קיימים סימני מקור/העתק מוגנים או סותרים. נדרש בירור לפי מסלול מקור/העתק בדוחות.',
        'Protected publication': 'הקבלה קשורה לאישור היסטורי, לשיוך מקור מוגן או לשורה שאינה מנוהלת. פתחו את המקורות ואת דוח החשבון לבירור.',
        'Protected move': 'לא ניתן להעביר שורה עם ארכיון היסטורי או נוסחאות מוגנות. בדקו את דוח החשבון לפני שינוי החודש או השנה.',
        'Protected eligibility evidence': 'ראיות הזכאות בדוח מוגנות. נדרש בירור במסך העמותות לפני שינוי העמותה או התאריך.',
        'Protected reporting evidence': 'שדה הדיווח בדוח מוגן. בדקו את אישור הדיווח לפני שינוי.',
        'Invalid verified correction': 'הערך אינו תואם לחילוץ המאומת מכל המקורות. בדקו את המסמך או בחרו הזנה ידנית.',
        'Invalid receipt fields': 'הזינו ערכים תקינים בשדות הניתנים לעריכה.',
        'Invalid donation date': 'הזינו תאריך תרומה תקין שאינו בעתיד.',
        'Invalid donation amount': 'הזינו סכום חיובי עם עד שתי ספרות אחרי הנקודה.',
        'Invalid donation date or amount': 'נדרשים תאריך וסכום תקינים.',
        'Invalid registration number': 'הזינו מספר עמותה תקין.',
        'Invalid donor identifier': 'הזינו מספר מזהה תורם תקין.',
        'Missing organization': 'יש להזין שם עמותה או מספר עמותה.',
        'No receipt changes': 'לא שונו פרטים בקבלה.',
        'Unverified publication move': 'לא ניתן לאמת את המעבר בין דוחות השנים. יש לבדוק את הגיבוי המשויך.',
        'inconsistent': 'פרטי המסמך אינם תואמים לפרטי התרומה שפורסמו.',
        'source_identity_mismatch': 'פרטי הארגון, התאריך או הסכום במסמך שונים מהדוח. פתחו עריכת קבלה לבירור.',
        'multiple_amounts': 'נמצאו כמה סכומים במסמך. בדקו את סכום התרומה במקור.',

    }
    code = 'Workbook locked - close Excel' if isinstance(exc, PermissionError) else getattr(exc, 'code', str(exc))
    return messages.get(code, 'לא ניתן לאמת את השורות. בדקו את המקורות והחלטות הבדיקה.')


def _protected(entry, ws, n, item, queued, account, current=""):
    if (item.get('publication_pending') or account == 'manual' and not queued
            or queued and queued.get('publication_pending')
            or queued and queued.get('stage') not in ({'extracted'} if account == 'manual' else {'published', 'published_recheck'})):
        return 'Resolve pending decisions first'
    if any(entry.get(k) for k in ('historical_review', 'historical_manual_conflicts',
                                  'identifier_approvals', 'reviewed_oc_pair', 'historical_publication_ids')):
        return 'historical_approval'
    if not entry.get('owned_source_fields') or not isinstance(entry.get('managed'), dict):
        return 'protected_cells'
    for source, mismatch in ((item, 'catalog_mismatch'), (queued or {}, 'queue_mismatch')):
        if source.get('donation_amount_override') is not None or source.get('donation_date_override') is not None:
            return 'manual_override'
        if source.get('review_decision') or source.get('review_history'):
            return 'prior_review'
        if source.get('verified_identifier_updates') or source.get('identifier_approval_history'):
            return 'historical_approval'
        if source and ((source.get('metadata') or {}).get('receipt_number') or '') != current:
            return mismatch
    cols = _report_field_columns(ws)
    for field in ('registration_number','receipt_number','receipt_date','amount','tax_report_number','donor_id'):
        if field not in cols:
            return 'protected_cells'
        cell = ws.cell(n, cols[field])
        if (cell.comment or cell.data_type in ('f','b','e')
                or not cell.value and entry['managed'].get(COLUMN_HEADERS_HE[field])):
            return 'protected_cells'
    if current and str(entry['managed'].get(COLUMN_HEADERS_HE['receipt_number'], current)) != current:
        return 'protected_cells'
    if str(ws.cell(n, cols['receipt_number']).value or '') != current:
        return 'protected_cells'
    return None


def _inspect(scope, account, year, state, queue, entry, key, owners, ws, n, cache):
    meta = metadata(ws, n)
    reg, _, date, amount = core = _identity(meta)
    issues = []
    result = dict(publication=key, sheet=ws.title, row=n, issues=issues, org=meta.organization_name,
                  date=meta.receipt_date, amount=meta.amount)
    if reg and not reg.isascii():
        reg = None
    identity = cache.official_identity(reg) if reg else None
    if not reg:
        issues.append('invalid_registration' if meta.registration_number.strip() else 'missing_registration')
    elif not identity:
        issues.append('unlisted' if cache._registry else 'registry_unavailable')
    if not meta.organization_name.strip():
        issues.append('missing_name')
    elif identity and _name_key(identity['official_name']) != _name_key(meta.organization_name):
        issues.append('name_mismatch')
    status = _column(ws, 'section46_status')
    result['section46_review'] = not status or ws.cell(n, status).value != APPROVED
    docs = entry.get('documents', [])
    protected = len(docs) != 1
    evidence = []
    for sha in docs:
        item = state['documents'].get(sha, {})
        queued = queue['documents'].get(sha)
        if owners[sha] != 1 or item.get('logical_id') != key or not item.get('metadata'):
            result['detail'] = 'ownership_mismatch'
            continue
        paths = document_paths(scope.receipts, account, state, [sha])
        if len(paths) != 1 or paths[0].suffix.lower() != '.pdf':
            result['detail'] = 'source_path_or_hash'
            continue
        path = paths[0]
        if account == 'manual':
            from src.manual_receipts import _inspect as inspect_manual
            fresh, error = inspect_manual(path, path.read_bytes(), year, source_name='sample.pdf')
        else:
            fresh = _extract_row(path, account, None, year, source_name='sample.pdf')
            error = None
        proof = receipt_source_evidence(path, fresh)
        if (proof['sha256'] != sha or 'לא ניתן לקרוא את הקובץ' in fresh.notes
                or error in ('invalid_pdf', 'unsupported_document', 'annual_reference_document')):
            result['detail'] = 'unreadable_pdf'
            continue
        evidence.append((fresh, proof, effective_metadata(item), error))
        if not fresh.registration_number and not fresh.organization_name:
            issues.append('issuer_unverified')
        if fresh.registration_number and fresh.registration_number != meta.registration_number:
            issues.append('identity_conflict' if reg else 'pdf_registration')
        if len(docs) == 1:
            result['sha'] = sha
            if queued and (queued.get('logical_id') not in (None, key)
                           or queued.get('metadata') and _identity(effective_metadata(queued)) != core):
                result['detail'] = 'queue_mismatch'
            elif _identity(effective_metadata(item)) != core:
                result['detail'] = 'catalog_mismatch'
            protected = result.get('detail') or _protected(entry, ws, n, item, queued, account, meta.receipt_number)
            if protected:
                result['block'] = protected
            if (not protected and _identity(effective_metadata(item)) == core and date and date.year == year
                    and amount and not proof['multiple_amounts'] and len(proof['receipt_numbers']) <= 1
                    and error != 'ambiguous_receipt_identity'
                    and IDENTIFIER_REVIEW_NOTES['receipt_number'] not in fresh.notes):
                result['editable'] = True
            if (not reg and cache._registry and meta.receipt_number and
                    'registration_number' not in item.get('verified_identifier_updates', {})):
                selected = _identity(fresh)[0]
                proposal = source_association_proposal(path, scope.registry, selected=selected)
                if (proposal and proposal['original'] == proposal['registry']['registration_number']
                        and digest(path.read_bytes()) == sha):
                    result['issuer'] = proposal['registry']['registration_number']
                result['review_issuer'] = True
    from src.receipt_deduplication import receipt_amount
    totals = {receipt_amount(fresh.amount) for fresh, _, _, _ in evidence if fresh.payment_total_verified or fresh.explicit_amount_verified}
    if len(totals) == 1 and None not in totals and receipt_amount(meta.amount) not in totals:
        result['amount_issue'] = 'verified_total_differs'
    else:
        from src.receipt_metadata_extractor import QUANTITY_AMOUNT_REVIEW
        if any(QUANTITY_AMOUNT_REVIEW in fresh.notes for fresh, _, _, _ in evidence):
            result['amount_issue'] = 'quantity_like_amount'
        elif any(proof['multiple_amounts'] or not fresh.amount for fresh, proof, _, _ in evidence):
            result['amount_issue'] = 'amount_evidence_uncertain'
    if not docs or len(evidence) != len(docs):
        issues.append('missing_source')
    numbers = {v for _, proof, _, _ in evidence for v in proof['receipt_numbers']}
    if len(numbers) == 1 and len(evidence) == 1 and evidence[0][0].receipt_number in numbers:
        result['suggestion'] = next(iter(numbers))
    from src.receipt_metadata_extractor import _valid_receipt_number
    if meta.receipt_number.strip() and (numbers and numbers != {meta.receipt_number.strip()}
            or not _valid_receipt_number(meta.receipt_number, {reg, meta.donor_id, meta.tax_report_number})):
        result['identifier_conflict'] = True
    if not meta.receipt_number.strip():
        reason = 'inconsistent'
        if protected and docs:
            reason = 'protected'
        elif len(numbers) > 1 or any(error == 'ambiguous_receipt_identity' or
                IDENTIFIER_REVIEW_NOTES['receipt_number'] in fresh.notes for fresh, _, _, error in evidence):
            reason = 'ambiguous'
        elif len(evidence) == 1 and len(docs) == 1:
            fresh, proof, saved, error = evidence[0]
            number = fresh.receipt_number
            if (not error and number and numbers == {number} and not proof['multiple_amounts']
                    and reg and date and date.year == year and amount
                    and _identity(saved) == core and _identity(fresh) == (reg, number, date, amount)
                    and fresh.donor_id == saved.donor_id == meta.donor_id
                    and fresh.tax_report_number == saved.tax_report_number == meta.tax_report_number
                    and number not in (reg, meta.donor_id, meta.tax_report_number)
                    and not any(note in fresh.notes for note in IDENTIFIER_REVIEW_NOTES.values())
                    and 'תאריך מתוך שם הקובץ' not in fresh.notes):
                reason = 'recoverable'
                result['number'] = number
        if reason == 'inconsistent':
            result.setdefault('detail', 'missing_source' if not evidence else
                              'no_explicit_number' if not numbers else
                              'multiple_amounts' if proof['multiple_amounts'] else
                              'catalog_mismatch' if _identity(saved) != core else
                              'source_identity_mismatch' if _identity(fresh) != (reg, number, date, amount)
                              else 'additional_evidence_mismatch')
        result['reason'] = reason
    return result


def duplicate_keys(active, coords, excluded, entries, state, counts):
    from pathlib import Path
    from src.delta_reconcile import _confirmed_distinct
    from src.receipt_deduplication import consolidate_receipts
    positions = [coord for coord in active if coords.get(coord) not in excluded]
    records = [(Path(str(i)), metadata(*active[c])) for i, c in enumerate(positions)]
    groups = {}
    for i, donation in enumerate(consolidate_receipts(records)):
        group = donation.suspected_group or ('matched', i)
        groups.setdefault(group, []).extend(positions[int(p.name)] for p in donation.sources)
    affected = set()
    for members in groups.values():
        if len(members) > 1 and not _confirmed_distinct([coords.get(c) for c in members], entries, state):
            counts['duplicate_groups'] += 1
            affected.update(members)
    if affected:
        counts['duplicate_rows'] = len(affected)
    return affected


def inspect_book(scope, account, year, wb, entries, rows, state, queue, fingerprint, targets=(), *, quality=False):
    from src.manual_exclusion import excluded_publications
    cache = OrganizationCache(scope.registry)
    owners = Counter(sha for entry in entries.values() for sha in entry['documents'])
    coords = {(ws.title, n): key for key, (ws, n) in rows.items()}
    excluded = excluded_publications(state, year)
    counts = Counter()
    details, offers = [], {}
    active = all_rows(wb)
    managed = (set(active) == set(coords) and INDEX in wb
               and (account == 'manual' or wb[INDEX]['D1'].value == 'Full report layout v1'))
    reserved = {pair[role] for pair in state.get('reviewed_oc_pairs', {}).values()
                for role in ('original', 'copy')}
    duplicates = set() if targets else duplicate_keys(active, coords, excluded, entries, state, counts)
    other_rows = None
    for coord, (ws, n) in active.items():
        key = coords.get(coord)
        if key in excluded or (targets and key not in targets):
            continue
        counts['active'] += 1
        result = _inspect(scope, account, year, state, queue, entries.get(key, {}), key, owners, ws, n, cache)
        if key in reserved:
            result['block'] = 'historical_approval'
        elif not managed:
            result['block'] = 'protected_cells'
        if result.pop('editable', False) and managed and key not in reserved:
            result['edit_token'] = digest(json.dumps([fingerprint, key, result], sort_keys=True).encode())
        reason = result.get('reason')
        if reason:
            counts['missing'] += 1
            if reason == 'recoverable':
                # COMBINED may consolidate across accounts. Never authorize that here.
                from src.combined_report import _read
                from src.product import _accounts
                from src.receipt_deduplication import _possibly_same
                if other_rows is None:
                    other_rows = [_identity(row.meta) for a in [*_accounts(scope), 'manual'] if a != account
                                  for row in _read(scope, a, year)[0] if not row.distinct]
                trial = metadata(ws, n)
                trial.receipt_number = result['number']
                if any(_possibly_same(_identity(trial), other) for other in other_rows):
                    reason = result['reason'] = 'cross_account_review'
                    result.pop('number')
            if reason == 'recoverable' and (not managed or key in reserved):
                reason = result['reason'] = 'protected'
                result.pop('number')
            counts[reason] += 1
            if reason != 'recoverable':
                counts['unresolved'] += 1
            else:
                token = digest(json.dumps([fingerprint, key, result], sort_keys=True).encode())
                result['token'] = token
                offers[token] = key, result['number']
        if result['section46_review']:
            counts['section46_review'] += 1
        if result['issues']:
            counts.update(set(result['issues']))
            if set(result['issues']) - {'missing_source'}:
                counts['organization_review'] += 1
        if result.get('issuer'):
            counts['issuer_proposal'] += 1
        if result.get('detail') and result['detail'] != 'missing_source':
            counts[result['detail']] += 1
        if coord in duplicates:
            result['duplicate'] = True
        if result.get('amount_issue'):
            counts[result['amount_issue']] += 1
        if result.get('identifier_conflict'):
            counts['identifier_conflict'] += 1
        if {'missing_registration','invalid_registration'} & set(result['issues']):
            counts['registration_problem'] += 1
        if {'missing_name','missing_registration','invalid_registration','unlisted'} & set(result['issues']):
            counts['unidentified_organization'] += 1
        if {'identity_conflict','name_mismatch'} & set(result['issues']):
            counts['organization_conflict'] += 1
        if result.get('identifier_conflict') or reason == 'ambiguous':
            counts['ambiguous_or_conflicting'] += 1
        result['actionable'] = bool(reason or result.get('duplicate') or result.get('identifier_conflict')
                                    or set(result['issues']) - {'registry_unavailable', 'issuer_unverified'})
        if result['actionable']:
            counts['actionable'] += 1
        if quality and result.get('block'):
            result['explanation'] = correction_error(ValueError(result['block']))
        if quality or result['actionable'] or result['issues'] or key in targets:
            details.append(result)
    return dict(account=account, year=year, counts=dict(counts), rows=details), offers
