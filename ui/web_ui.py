"""Single workstation adapter for the Donation Receipts CLI engine."""
import base64
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time
import webbrowser
from zoneinfo import ZoneInfo

import openpyxl

from src.account_config import load_account_config
from src.annual_excel_summary import APPROVED, _column
from src.combined_report import run_combined, _PROVENANCE
from src.delta_sync import read_state
from src.logger import RunDiagnostics
from src.manual_receipts import run_manual, _state
from src.manual_exclusion import MARKER
from src.potential_receipts import _SHEET
from src.private_runtime import safe_path, new_bytes, operational_lock, file_lock
from src.product import run_product, _accounts, connected, connected_accounts, discovery_signature
from src.providers.gmail_provider import GmailProvider
from src.receipt_summary import _MONTH_SHEET_NAMES
from src.attachment_saver import MONTH_NAMES
from src.sync import run_annual_full
from src.sync_workbook import INDEX, ID_HEADER, ARCHIVE, headers
from src.user_scope import UserScope, annual_report, identifier, mailbox

ROOT = Path(__file__).absolute().parent
from src import installation as location, registry_sync, review_publication as publication
from src.private_runtime import atomic_bytes
scope = None
instance = secrets.token_hex(32)
key = secrets.token_hex(32)
gate = threading.Lock()
job = {'busy': False, 'log': [], 'result': ''}
ticket = None
VERSION = 'v0.1.2-beta'
PORT = 8765
HOST = f'127.0.0.1:{PORT}'
ORIGIN = 'http://' + HOST


def installation_info():
    return dict(version=VERSION, app=str(ROOT), port=PORT,
                data=str(scope.project) if scope else None)


def project_id(conf):
    value = conf.get('project_id') if isinstance(conf, dict) else None
    return value if isinstance(value, str) and re.fullmatch('[a-z0-9-]{1,63}', value) else None


def account_project(folder):
    try:
        return project_id(json.loads(safe_path(folder/'credentials.json').read_bytes())['installed'])
    except (OSError, ValueError, TypeError, KeyError):
        return None


class Notice(Exception):
    pass


class DispatcherBusy(Notice):
    pass


def accounts():
    return _accounts(scope)


def year_of(data):
    year = int(data['year'])
    if not 1900 <= year <= 9998:
        raise Notice('שנת מס לא תקינה')
    return year


def files(year):
    result = {a: annual_report(scope.reports, a, year) for a in ['combined', 'manual', *accounts()]}
    result['.potential'] = safe_path(scope.reports / 'manual' / str(year) / f'potential_receipts_{year}.xlsx')
    return {a: p for a, p in result.items() if p.is_file()}


from collections import defaultdict
from io import BytesIO
from tempfile import TemporaryDirectory
from urllib.parse import quote
from src.private_runtime import atomic_json
from src.combined_report import _catalog, _read, _source_version, source_expected
from src.manual_exclusion import excluded_publications
from src.sync_state import digest, read_run_state, refresh_selected_identifiers, review_identifiers
from src.organization_cache import OrganizationCache
from src.section46_live import LiveSection46, ENDPOINT
from src.organization_enrichment import dated_section46
from src.potential_receipts import _report_state, _write_report, _STATUSES

registry_version = None
registry_data = None


class RegistryUnavailable(Notice):
    pass


def registry_error(reason):
    return {
        'http_403': 'המקור הממשלתי סירב לבקשה (403). נסו ייבוא CSV מהאתר הרשמי.',
        'http_error': 'שגיאת HTTP באתר הממשלתי. נסו שוב מאוחר יותר או ייבאו CSV.',
        'network_or_input_unavailable': 'הורדת המאגר לא הושלמה. בדקו חיבור לרשת או ייבאו CSV.',
        'source_invalid': 'לא ניתן לאמת את המקור, ההפניה או שלמות הנתונים. נסו שוב מאוחר יותר.',
        'csv_invalid_or_abnormal_change': 'הקובץ פגום, חלקי או שונה באופן חריג. בחרו את קובץ העמותות המלא והמקורי.',
        'registry_identity_loss': 'מזהים שהיו במאגר חסרים בעדכון ולא ניתן לאמת את השינוי. המאגר הקודם נשמר. נסו שוב מול המקור הרשמי.',
        'operation_busy': 'מתבצע עדכון אחר. נסו שוב בסיומו.',
        'cache_invalid': 'המאגר המקומי אינו קריא. כדי לשמור על ראיות מס קיימות, בדקו הרשאות ושחזרו מגיבוי.',
        'state_invalid': 'אין אפשרות לאמת את היסטוריית העדכון. נסו עדכון מאגר.',
        'state_publication_failed': 'הנתונים נבדקו אך רישום מועד העדכון נכשל. נסו שוב.'
    }.get(reason, 'שמירת המאגר נכשלה. בדקו מקום פנוי והרשאות כתיבה.')


def registry():
    global registry_data, registry_version
    p = scope.registry
    version = (p, p.stat().st_mtime_ns if p.exists() else None)
    if registry_version != version:
        registry_data = OrganizationCache(p)
        registry_version = version
    return registry_data


def household(changes=None):
    path = safe_path(scope.runtime/'workspace.json')
    if changes is not None:
        fields = {k: changes[k].strip() for k in ('name','owner')}
        if any(not value or len(value)>48 or not value.isprintable() for value in fields.values()):
            raise Notice('הזינו שם למרחב ושם לתצוגה של בעל המרחב, עד 48 תווים לכל שם')
        # This optional display association never participates in Gmail access,
        # account selection, or report ownership. Preserve older name-only edits.
        current = household()
        previous = current.get('primaryAccount', '')
        selected = changes.get('primaryAccount', previous)
        if not isinstance(selected, str) or (selected and selected not in accounts()):
            raise Notice('בחרו תיבה מתוך רשימת החשבונות במרחב')
        if selected and selected != previous and not profile(selected)['verified']:
            raise Notice('לפני הבחירה יש לאמת את כתובת התיבה מול Google')
        if selected:
            fields['primaryAccount'] = selected
        atomic_json(path, fields)
    if path.exists():
        return json.loads(path.read_bytes())
    return dict(name='הבית שלי', owner='משתמש Windows הנוכחי')


def profile(a, changes=None):
    folder = scope.require_account(a)
    path = safe_path(folder/'display.json')
    info = json.loads(path.read_bytes()) if path.exists() else {}
    if changes:
        info.update(changes)
        atomic_json(path, info)
    address = (folder/'mailbox.txt').read_text(encoding='utf8').strip()
    token = folder/'token.json'
    status = 'נדרש אימות'
    if token.exists():
        status = 'נשמרה הרשאה • נדרש אימות כתובת'
        try:
            auth = json.loads(token.read_bytes())
            expiry = datetime.fromisoformat(auth['expiry'])
            if expiry <= datetime.now(expiry.tzinfo):
                status = 'חידוש אוטומטי בחיבור הבא' if auth.get('refresh_token') else 'נדרש חיבור מחדש'
            elif info.get('verified') == address:
                status = 'מחובר עד ' + expiry.astimezone().strftime('%d/%m/%Y %H:%M')
        except (ValueError, KeyError, TypeError):
            status = 'נדרש אימות מחדש'
    config = load_account_config(scope.accounts, a)
    name = info.get('name') or (config.display_name if config else '')
    if not isinstance(name, str) or name.casefold() in (a.casefold(), 'local', 'primary', 'spouse'):
        name = ''
    return dict(name=name or address, address=address, status=status,
                project=account_project(folder), connected=connected(folder),
                verified=info.get('verified') == address and token.exists())


def pdf_path(path):
    p = safe_path(path)
    if not p.is_relative_to(scope.receipts) or p.suffix.lower() != '.pdf' or not p.is_file():
        raise Notice('קובץ המקור חסר או מחוץ לתיקיית הקבלות')
    return p


# Annual individual thresholds and nominal contribution limits. See TAX_RULES.md.
CREDIT_RULES = {
    2020: (190, 9_322_000), 2021: (190, 9_294_000), 2022: (190, 9_517_000),
    2023: (200, 10_019_808), 2024: (207, 10_354_816),
    2025: (207, 10_354_816), 2026: (207, 10_354_816),
}


def approved_credit(year, total):
    if year not in CREDIT_RULES:
        return None
    minimum, ceiling = CREDIT_RULES[year]
    if total <= minimum:
        return 0
    from decimal import ROUND_HALF_UP
    return float((Decimal(min(total,ceiling))*Decimal('0.35')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def reporting_text(raw):
    # Preserve text identifiers exactly. Excel numbers have at most 15 reliable digits.
    if type(raw) in (int, float):
        if 0 < raw < 10**15 and raw == int(raw):
            return str(int(raw))
        return 'מספר לא מדויק לבדיקה'
    return str(raw or '').strip()


def credit_details(year, rows):
    # The caller has already verified the combined index and provenance.
    # A printed number is an indicator only. Never assert a live registry match.
    from collections import Counter
    keys = [str(row['tax']).strip() for row in rows]
    # Check collisions across the entire report, even across approval statuses.
    counts = Counter(k.lstrip('0') for k in keys)
    identities = Counter(row['id'] for row in rows)
    basis = Decimal(0)
    withoutIndicator = 0
    for row, key in zip(rows, keys):
        marker = bool(re.fullmatch(r'[0-9]+',key) and key.strip('0'))
        row['digital'] = ('missing' if not key else 'indicator' if marker and counts[key.lstrip('0')]==1 else 'check')
        if not row['eligible'] or identities[row['id']] != 1:
            continue
        # Portal decisions remain independent
        # from the hypothetical Section 46 base.
        if year >= 2026 and row['digital']!='indicator':
            withoutIndicator += 1
        basis += Decimal(str(row['money']))
    rule = CREDIT_RULES.get(year)
    return dict(year=year, rule=rule, basis=float(basis), withoutIndicator=withoutIndicator, estimate=approved_credit(year,basis))


def check_publication(year, revision, *, published_only=False):
    # The receipt table is a published snapshot. Actions that rely on current
    # source evidence validate the live source versions before making changes.
    if safe_path(scope.runtime / 'delta-repair-pending.json').is_file():
        raise Notice('פרסום תיקון נקטע. יש לשחזר את הגיבוי התואם לפי delta-repair-pending.json.')
    pending = publication.pending(scope)
    if pending and (year in pending.get('manual_years',[]) or any(t['year']==year for t in pending['targets'])):
        raise Notice('יש להשלים פרסום תיקון במרכז הבדיקה לפני הגשה')
    report = files(year)['combined']
    stamp = read_run_state(scope.runtime)['reports'][report.relative_to(scope.reports).as_posix()]
    intent = safe_path(scope.runtime/f'combined-{year}-intent.json')
    if intent.exists():
        proposed = json.loads(intent.read_bytes())['report']
        if any(proposed.get(k)!=stamp.get(k) for k in ('workbook_sha256','consumed_sources')):
            raise Notice('פרסום הדוח טרם הושלם. עדכנו את הדוח המאוחד')
    if not revision == digest(report.read_bytes()) == stamp['workbook_sha256']:
        raise Notice('הדוח השתנה. עדכנו את הדוח המאוחד ובחרו מחדש')
    sources = {account: annual_report(scope.reports, account, year) for account in [*accounts(), 'manual']}
    consumed = stamp['consumed_sources']
    if published_only:
        versions = {p.relative_to(scope.reports).as_posix(): digest(p.read_bytes()) if p.is_file() else None
                    for p in sources.values()}
        if versions != {name: entry['workbook_sha256'] for name, entry in consumed.items()}:
            raise Notice('דוחות המקור השתנו. עדכנו את הדוח המאוחד')
        return
    versions = {}
    for a, p in sources.items():
        catalog = _catalog(scope, a)
        rows, review = _read(scope, a, year, catalog)
        excluded = excluded_publications(catalog, year) if a == 'manual' and p.exists() else set()
        versions[p.relative_to(scope.reports).as_posix()] = _source_version(p, catalog, rows, review, excluded)
    if versions != consumed:
        raise Notice('מקורות הדוח השתנו. עדכנו את הדוח המאוחד לפני ההגשה')


# Older releases wrote flat folders. Keep their names and contents immutable.
_FLAT = re.compile(r'([0-9]{4})-([0-9]{8}-[0-9]{6})-[0-9a-f]{10}')
_ANNUAL = re.compile(r'הגשה ([0-9]{4}) - ([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}-[0-9]{2}-[0-9]{2}) - [0-9a-f]{10}')


def export_record(name):
    """Resolve a package by its exact generated name, never a client path."""
    from src.private_runtime import bounded_read
    current = _ANNUAL.fullmatch(name)
    match = current or _FLAT.fullmatch(name)
    if not match:
        raise ValueError('Unknown export')
    year, stamp = match.groups()
    created = datetime.strptime(stamp, '%Y-%m-%d %H-%M-%S' if current else '%Y%m%d-%H%M%S')
    parent = scope.exports/year if current else scope.exports
    folder = safe_path(parent/name)
    if not safe_path(folder/f'combined-{year}.xlsx').is_file():
        raise ValueError('Missing annual report')
    try:
        summary = safe_path(scope.runtime/'submission-audit'/name/'summary.json')
        if not current and not summary.exists():
            summary = safe_path(folder/'summary.json')
        info = json.loads(bounded_read(summary, 16_000_000))
        count = info['selected']
        total = float(info['total'])
        if info['year'] != int(year) or type(count) is not int or count < 1 or not 0 < total < float('inf'):
            raise ValueError('Invalid export summary')
    except (ValueError, KeyError, OSError, TypeError, OverflowError, RecursionError):
        # Preserve access to an intact workbook when its private audit is unavailable.
        count = total = None
    return folder, dict(name=name, year=int(year), created=created.isoformat(), count=count, total=total)


def export_history():
    base = scope.exports
    result = []
    if not base.exists():
        return result

    def add(name):
        try:
            result.append(export_record(name)[1])
        except (ValueError, KeyError, OSError, TypeError, OverflowError, RecursionError):
            # Missing or damaged packages must not hide the rest of the history.
            pass

    for entry in base.iterdir():
        if _FLAT.fullmatch(entry.name):
            add(entry.name)
        elif re.fullmatch('[0-9]{4}', entry.name):
            try:
                for folder in safe_path(entry).iterdir():
                    match = _ANNUAL.fullmatch(folder.name)
                    if match and match[1] == entry.name:
                        add(folder.name)
            except (OSError, ValueError):
                continue
    return sorted(result, key=lambda r: (r['created'], r['name']), reverse=True)


def package_readme(year, created, count, total, excluded, unselected, evidence):
    lines = [
        f'תיק תרומות לשנת המס {year}',
        f'נוצר בתאריך {created:%d/%m/%Y} בשעה {created:%H:%M:%S}',
        '',
        f'להגשה: {count} קבלות שנבחרו בסך {total:,.2f} ש״ח.',
        f'לבירור בלבד - לא להגשה: {excluded} קבלות שלא אושרו.',
        f'קבלות מאושרות שלא נבחרו: {unselected}. קובצי המקור שלהן לא הועתקו.',
        f'בדוח combined-{year}.xlsx מופיעות כל תרומות השנה. עמודת ״בחירה״ מציינת מה נכלל בהגשה.',
        'לחצו על הקישור בשורת התרומה לפתיחת הקבלה. בהעברה למחשב אחר שמרו על מבנה התיקיות.',
    ]
    if evidence:
        lines.append('בקובץ ״אישורי סעיף 46״ מופיעים מקורות האישור והתקופות המתועדות.')
    lines.extend(['', 'לפני מסירה בדקו למי שייכת כל קבלה. צרפו רק את הקבצים הדרושים מתוך ״להגשה״.'])
    return '\r\n'.join(lines).encode('utf-8-sig')




def receipt_filename(directory, row, sha):
    org = re.sub(r'[^א-תa-zA-Z0-9 ._-]', '_', row['org'])[:42].strip(' .')
    prefix = row['iso'] + ' '
    suffix = f" {row['money']} ILS {sha[:16]}.pdf"
    # Windows MAX_PATH includes the terminating NUL. Count UTF-16 units.
    used = len(str(directory/(prefix+suffix)).encode('utf-16-le')) // 2
    if used >= 259:
        raise Notice('הנתיב לתיק ההגשה ארוך מדי לפתיחת הקבלות ב־Windows')
    return prefix + org[:259-used].rstrip(' .') + suffix


def export_proofs(cache, live, number, day):
    # Preserve complete evidence privately, export only intervals used on the selected date.
    donated = date.fromisoformat(day)
    tax = cache.lookup_tax(number, donated)
    if tax['conflict'] or tax['section46_status'] == 'denied':
        return []
    if tax['section46_status'] == 'approved' and not tax['stale']:
        return [(proof, period) for proof in tax['provenance']
                for period in proof['approval_periods'] if period[0] <= day <= period[1]]
    for entry in reversed(live.state['organizations'].get(number, {}).get('evidence', [])):
        message = entry['message']
        if (isinstance(message, dict) and live.fresh(entry, number)
                and message['start_date'] <= day <= message['end_date']):
            period = [message['start_date'], message['end_date']]
            return [(dict(source_url=ENDPOINT, retrieved_at=entry['retrieved_at'],
                          approval_periods=[period]), period)]
    return []


def make_package(data):
    year = year_of(data)
    view = snapshot(year)
    if view['warning'] or view['revision'] != data['revision']:
        raise Notice('המסמכים השתנו. עדכנו את הדוח ובחרו מחדש')
    chosen = set(data['selection'])
    eligible = {r['id'] for r in view['rows'] if r['eligible']}
    if not chosen or not chosen <= eligible or len(chosen) != len(data['selection']):
        raise Notice('בחרו קבלות מאושרות פעם אחת בלבד')
    base = safe_path(scope.exports / str(year))
    base.mkdir(parents=True, exist_ok=True)
    created = datetime.now()
    target = safe_path(base/f"הגשה {year} - {created:%Y-%m-%d %H-%M-%S} - {secrets.token_hex(5)}")
    if target.exists():
        raise Notice('שם התיק כבר קיים. נסו שוב ליצירת תיק חדש')
    mapping, evidence, used = [], {}, set()
    intervals = {}
    cache = registry()
    live = LiveSection46(scope.runtime/'section46-live.json', cache)
    total = Decimal(0)
    with TemporaryDirectory(dir=base) as temp, closing(openpyxl.Workbook()) as wb:
        root = Path(temp)/'package'
        accepted, pending = 'להגשה', 'לבירור בלבד - לא להגשה'
        for folder in [accepted, pending]:
            (root/folder).mkdir(parents=True)
        sheet = wb.active
        sheet.title = f'תרומות {year}'
        sheet.sheet_view.rightToLeft = True
        sheet.freeze_panes = 'A2'
        sheet.append(['עמותה','מספר עמותה','קבלה','תאריך','סכום','מקור','סעיף 46','מספר דיווח','קובץ','בחירה'])
        for col, width in zip('ABCDEFGHIJ', [36,18,20,18,16,25,35,25,22,22]):
            sheet.column_dimensions[col].width = width
        for r in view['rows']:
            selected = r['id'] in chosen
            folder = accepted if selected else pending if not r['eligible'] else None
            label = folder or 'לא נבחרה'
            sheet.append([r[k] for k in ('org','number','receipt','day','money','source','status','tax')] + ['',label])
            for cell in sheet[sheet.max_row]:
                if isinstance(cell.value, str):
                    cell.data_type = 's'
            if not folder:
                continue
            path, sha = receipt_source(year, r['id'])
            if sha in used:
                raise Notice('אותו מסמך מופיע יותר מפעם אחת. בדקו את הדוח')
            used.add(sha)
            dest = root/folder/receipt_filename(target/folder, r, sha)
            raw = path.read_bytes()
            if not raw.startswith(b'%PDF-') or digest(raw) != sha:
                raise Notice('קובץ המקור השתנה')
            new_bytes(dest, raw)
            if digest(dest.read_bytes()) != sha or digest(path.read_bytes()) != sha:
                raise Notice('אימות העתק הקבלה נכשל')
            relative = dest.relative_to(root).as_posix()
            link = sheet.cell(sheet.max_row, 9, 'פתיחת קבלה')
            link.value = 'פתיחת קבלה • '+sha[:16]
            link.hyperlink = relative
            link.style = 'Hyperlink'
            mapping.append(dict(donation=r['id'], sources=r['sources'], sha256=sha, file=relative, selected=selected))
            if selected:
                total += Decimal(str(r['money']))
                number = r['number']
                proofs = export_proofs(cache, live, number, r['iso'])
                if not proofs:
                    raise Notice('אין ראיה תקפה למועד התרומה. רעננו את הדוח לפני ההגשה.')
                for item, period in proofs:
                    records = evidence.setdefault(number, [])
                    if item not in records:
                        records.append(item)
                    intervals.setdefault((number, records.index(item)), set()).add(tuple(period))
        sheet.append(['סך הכול להגשה',None,None,None,float(total)])
        wb.save(root/f'combined-{year}.xlsx')
        summary = dict(year=year, selected=len(chosen), total=str(total), excluded=len(mapping)-len(chosen),
                       unselected=len(eligible-chosen), report_sha256=data['revision'], mapping=mapping)
        audit = safe_path(scope.runtime/'submission-audit'/target.name)
        new_bytes(audit/'summary.json', json.dumps(summary, indent=2, ensure_ascii=False).encode())
        new_bytes(root/'README.txt', package_readme(year, created, len(chosen), total,
                  summary['excluded'], summary['unselected'], bool(evidence)))
        if evidence:
            new_bytes(audit/'section46.json', json.dumps(evidence, indent=2, ensure_ascii=False).encode())
            lines = ['סעיף 46 • תיעוד תקופות האישור לפי מקור']
            for number, records in evidence.items():
                for index, item in enumerate(records):
                    lines.extend(['',f'מספר עמותה {number}',f"מקור {item['source_url']}",
                                  f"נבדק בתאריך {item['retrieved_at'][:10]}"])
                    for start,end in sorted(intervals[number, index]):
                        lines.append(f'אישור מ־{start} עד {end}')
            new_bytes(root/'אישורי סעיף 46.txt', '\n'.join(lines).encode('utf-8-sig'))
        check_publication(year, data['revision'])
        root.rename(target)
    return dict(path=str(target), count=len(chosen), total=float(total), excluded=summary['excluded'])


def receipt_source(year, uid):
    with closing(openpyxl.load_workbook(BytesIO(files(year)['combined'].read_bytes()))) as wb:
        hashes = set()
        for key, account, source, values in wb[_PROVENANCE].iter_rows(min_row=2,max_col=4,values_only=True):
            if key == uid:
                hashes.update(values.split(','))
        for folder in MONTH_NAMES.values():
            ws = wb[_MONTH_SHEET_NAMES[folder]]
            col = headers(ws)[ID_HEADER]
            for row in range(2, ws.max_row+1):
                if ws.cell(row,col).value == uid:
                    path = pdf_path(ws.cell(row, _column(ws,'file_name')).hyperlink.target)
                    sha = digest(path.read_bytes())
                    if sha in hashes:
                        return path, sha
    raise Notice('לא ניתן לאמת את הקבלה מול המקור')


def potential_source(ws, row, metadata):
    # Older single-mailbox workbooks record the owner on the hidden sheet.
    source = ws.cell(row,9).value if metadata['D1'].value else metadata['A3'].value
    return source if isinstance(source,str) else ''


def manual_labels():
    path = safe_path(scope.runtime/'manual-donors.json')
    return json.loads(path.read_bytes()) if path.is_file() else {}


def manual_batch(data):
    # Donor labels are owner-supplied notes, never identity or deduplication evidence.
    label = data.get('donor','')
    if not isinstance(label,str) or len(label)>80 or (label and not label.isprintable()):
        raise Notice('שם התורם צריך להכיל עד 80 תווים בשורה אחת')
    label = label.strip()
    labels = manual_labels()
    batch = {}
    for item in data['pdfs']:
        raw = base64.b64decode(item,validate=True)
        if not raw.startswith(b'%PDF-'):
            raise Notice('נדרש קובץ PDF תקין')
        sha = digest(raw)
        if label and labels.get(sha) not in (None,label):
            raise Notice('לקבלה כבר נשמר שם תורם אחר. בדקו את המקור לפני העלאה נוספת')
        batch[sha] = raw
    inbox = safe_path(scope.receipts/'manual'/'inbox')
    for raw in batch.values():
        new_bytes(inbox/(secrets.token_hex(12)+'.pdf'),raw)
    if label:
        labels.update(dict.fromkeys(batch,label))
        atomic_json(scope.runtime/'manual-donors.json', labels)


def bound_mailboxes(metadata):
    if metadata['D1'].value is None:
        return {metadata['A3'].value:{metadata['A1'].value}}
    bindings = defaultdict(set)
    for address,_,account in metadata.iter_rows(max_col=3,values_only=True):
        bindings[account].add(address)
    return bindings


def potential_update(data):
    path = files(year_of(data))['.potential']
    before = path.read_bytes()
    with closing(openpyxl.load_workbook(BytesIO(before))) as wb:
        metadata = _report_state(wb)
        ws = wb[_SHEET]
        row = int(data['row'])
        if (not 2 <= row <= ws.max_row or data['status'] not in _STATUSES
                or digest(before) != data['revision'] or not ws.cell(row,8).value
                or data.get('account') not in accounts()
                or potential_source(ws,row,metadata) != data['account']):
            raise Notice('הרשימה השתנתה. רעננו לפני שמירה')
        account = data['account']
        address = profile(account)['address']
        if bound_mailboxes(metadata).get(account) != {address}:
            raise Notice('כתובת המקור אינה תואמת לתיבה שנשמרה. בדקו את החשבון')
        ws.cell(row,7).value = data['status']
        new_bytes(scope.runtime/'potential-history'/(secrets.token_hex(12)+'.xlsx'), before)
        _write_report(path, wb, before)
        # Refresh only the decision owner's recovery copy. Do not promote
        # unrelated external edits or advance any mailbox checkpoint.
        from src.sync_state import track_run
        from src.sync_workbook import signature
        from src.potential_receipts import _queue_keys
        year = year_of(data)
        key = path.relative_to(scope.reports).as_posix()
        prior = read_run_state(scope.runtime)['reports'].get(key,{})
        raw = path.read_bytes()
        checkpoint = safe_path(scope.runtime/f'potential-{account}-{year}.json')
        if checkpoint.is_file():
            queue = json.loads(checkpoint.read_bytes())
            if (queue.get('account')==account and queue.get('year')==year
                    and queue.get('owner')==digest(address.encode())
                    and set(queue['rows']) <= _queue_keys(ws,account)):
                backup = safe_path(scope.runtime/'report-backups'/'potential'/str(year)/f'{account}-{path.name}')
                backup.parent.mkdir(parents=True,exist_ok=True)
                atomic_bytes(backup,raw)
        if prior.get('workbook_sha256')==digest(before):
            with track_run(scope.runtime,'potential_treatment',[account,year]) as (_,reports):
                reports[key] = dict(workbook_sha256=digest(raw),content_digest=digest(repr(signature(wb)).encode()),
                                    digest_version=1, changed=True)


def snapshot(year, review_paths=None, *, published_only=False):
    paths = files(year)
    try:
        cache = registry()
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        raise RegistryUnavailable(registry_error('cache_invalid')) from None
    registry_info = registry_sync.registry_status(scope.registry.parent, cache._registry)
    if registry_info['error']:
        registry_info['error'] = registry_error(registry_info['error'])
    live = LiveSection46(scope.runtime/'section46-live.json', cache)
    people = {a: profile(a) for a in accounts()}
    review, potential, rows = [], [], []
    donors = manual_labels()
    months = [0] * 12
    total = approved = Decimal(0)
    seen = set()
    warning = None
    trusted = False
    revision = updated = potential_version = None
    runs = read_run_state(scope.runtime)
    def pending(account, reason, ref, path=None, sha=None, editable=False):
        handle = None
        if path:
            handle = digest(str(path).encode())
            if review_paths is not None:
                review_paths[handle] = path, sha
        review.append([account, reason, ref, handle, sha if editable else None, None,
                       donors.get(sha,'') if account=='manual' else ''])

    contributors = {}
    waiting = publication.pending(scope)
    repair_pending = safe_path(scope.runtime / 'delta-repair-pending.json').is_file()
    if repair_pending:
        pending('combined', 'repair_pending', str(year))
    if waiting:
        for target in waiting['targets']:
            pending(target['account'], 'review_publication_pending', str(target['year']))
    for a in ['manual', *people]:
        queue = (_state(safe_path(scope.runtime/'manual-intake.json')) if a == 'manual'
                 else read_state(safe_path(scope.runtime/f'delta-{a}.json'), a))
        for sha, entry in queue['documents'].items():
            if entry.get('stage') in ('review','review_deferred_year'):
                path = next((scope.receipts/a/p for p in entry.get('paths',[]) if (scope.receipts/a/p).is_file()), None)
                pending(a, entry.get('reason') or 'review_required', sha[:12], path, sha, entry['stage']=='review')
                review[-1].append(review_defaults(entry))
        queued = {sha for sha,e in queue['documents'].items() if e.get('stage') in ('review','review_deferred_year')}
        catalog = safe_path(scope.runtime/f'sync-{a}.json')
        queued.update(sha for sha,e in queue['documents'].items()
                      if e.get('stage') in ('review_existing','review_not_donation','extracted')
                      and e.get('review_decision'))
        extra = [(sha,e) for sha,e in queue.get('duplicates',{}).items() if e['stage']=='review']
        if catalog.exists():
            extra.extend((sha,e) for sha,e in json.loads(catalog.read_bytes())['documents'].items()
                         if sha not in queued
                         and e.get('review_decision',{}).get('action') not in ('not-donation','existing')
                         and (e.get('publication_pending') or e.get('fresh_review_reason')))
        for sha,entry in extra:
            path = next((scope.receipts/a/p for p in entry.get('paths',[]) if (scope.receipts/a/p).is_file()), None)
            reason = entry.get('publication_pending') or entry.get('fresh_review_reason') or entry.get('reason')
            editable = (a!='manual' and reason in FIELD_REASONS and not entry.get('logical_id')
                        and not entry.get('review_decision') and sha not in queue['documents'])
            pending(a, reason, sha[:12], path, sha, editable)
            if editable:
                review[-1].append(review_defaults(entry))
            if sha in queue.get('duplicates',{}) and reason=='duplicate_manual_receipt':
                review[-1][5] = sha
    if '.potential' in paths:
        raw = paths['.potential'].read_bytes()
        potential_version = digest(raw)
        with closing(openpyxl.load_workbook(BytesIO(raw))) as wb:
            metadata = _report_state(wb)
            bindings = bound_mailboxes(metadata)
            for n, values in enumerate(wb[_SHEET].iter_rows(min_row=2,max_col=9,values_only=True),2):
                if not any(values):
                    continue
                status = values[6] or _STATUSES[0]
                a = potential_source(wb[_SHEET],n,metadata)
                url = ''
                # Bind links to the authorized address recorded by the workbook.
                addresses = bindings.get(a,set())
                if a in people and addresses == {people[a]['address']} and re.fullmatch('[0-9a-f]+', str(values[7])):
                    url = 'https://mail.google.com/mail/u/?authuser=' + quote(people[a]['address'],safe='') + '#all/' + str(values[7])
                potential.append([str(values[0] or ''),str(values[2] or ''),status,n,url,status in (*_STATUSES[3:],'טופל','כבר קיים במערכת'),a])
    if 'combined' in paths:
        report = paths['combined']
        raw = report.read_bytes()
        revision = digest(raw)
        stamp = runs['reports'].get(report.relative_to(scope.reports).as_posix(),{})
        updated = stamp.get('last_change')
        try:
            check_publication(year, revision, published_only=published_only)
            trusted = True
        except Exception:
            trusted = False
            warning = ('פרסום תיקון נקטע. יש לשחזר את הגיבוי התואם לפי delta-repair-pending.json.' if repair_pending else
                       'הדוח אינו תואם למקורות העדכניים. עדכנו את דוח המקור ואת הדוח המאוחד לפני הסתמכות על הסכומים')
        with closing(openpyxl.load_workbook(BytesIO(raw))) as wb:
            ids = {x[0] for x in wb[INDEX].iter_rows(min_row=2,max_col=1,values_only=True) if x[0]}
            sources = defaultdict(list)
            disputed = set()
            for cells in wb[_PROVENANCE].iter_rows(min_row=2,max_col=9):
                uid, a, pub, hashes, _, account, key, reason, pdf = [c.value for c in cells]
                if uid:
                    contributors[a] = True
                    sources[uid].append((a,pub,hashes))
                # Older workbooks recorded a placeholder for every absent source.
                # Resolve it against current source evidence once, above.
                if reason == 'source_report_missing' and not key and not pdf and not cells[8].hyperlink and (
                        account in people or account == 'manual'):
                    continue
                if reason:
                    disputed.add((account,key))
                    link = cells[8].hyperlink
                    pending(account,reason,pdf or '',link.target if link else None)
            from src.receipt_deduplication import _identity, _possibly_same
            from src.sync_workbook import metadata as row_metadata
            from src.sync_state import receipt_corrections
            from src.receipt_deduplication import receipt_amount
            distinct, entered, source_metadata = {}, {}, {}
            for account in [*people, 'manual']:
                for sha, item in _catalog(scope, account)['documents'].items():
                    if item.get('review_decision', {}).get('action') == 'distinct':
                        distinct[account, sha] = item['review_decision']
                    entered[account, sha] = receipt_corrections(item)
                    source_metadata[account, sha] = item.get('metadata', {})
            identities = []
            duplicate_review = {}
            def separate(first, second):
                records = [distinct.get((a, sha), {}) for uid in (first, second)
                           for a, _, hashes in sources[uid] for sha in hashes.split(',')]
                publications = {p for uid in (first, second) for _, p, _ in sources[uid]}
                return any(r and not r.get('publications') for r in records) or (
                    len(records) == 2 and records[0] == records[1] and
                    set(records[0].get('publications', [])) == publications)
            for month, folder in MONTH_NAMES.items():
                ws = wb[_MONTH_SHEET_NAMES[folder]]
                cols = headers(ws)
                fields = {k:_column(ws,k) for k in ('amount','organization_name','receipt_date','section46_status',
                                                     'registration_number','receipt_number','tax_report_number')}
                for n in range(2,ws.max_row+1):
                    def value(col):
                        return ws.cell(n,col).value if col else None
                    def field(k):
                        return str(value(fields[k]) or '')
                    uid = value(cols[ID_HEADER])
                    if not uid or uid not in ids or value(cols.get(ARCHIVE)) or value(cols.get(MARKER)):
                        continue
                    if uid in seen or not sources[uid]:
                        raise Notice('מזהה תרומה חסר או כפול. בדקו את הדוח המאוחד')
                    seen.add(uid)
                    current_meta = row_metadata(ws, n)
                    core = _identity(current_meta)
                    source = sources[uid]
                    account, _, hashes = source[0]
                    review_account = (account if len(source) == 1 and account in [*people, 'manual']
                                      and re.fullmatch('[a-f0-9]{64}', hashes) else None)
                    ref = f'{ws.title} {n}'
                    for other, other_ref, other_account, other_id in identities:
                        if not _possibly_same(core, other) or separate(uid, other_id):
                            continue
                        pair = dict(ids=[other_id, uid], account=review_account if review_account == other_account else None,
                                    publications=[p for i in (other_id, uid) for _, p, _ in sources[i]])
                        duplicate_review.setdefault(uid, pair)
                        duplicate_review.setdefault(other_id, pair)
                        if core == other and None not in core:
                            warning = warning or 'חשד לכפילות בדוח. בדקו את המקורות לפני הסתמכות על הסכומים.'
                        pending(account, 'possible_duplicate', f'{other_ref} / {ref}')
                        review[-1].extend([None, pair])
                    identities.append((core, ref, review_account, uid))
                    money = value(fields['amount'])
                    day = field('receipt_date')
                    try:
                        donated = date.fromisoformat(day[:10])
                    except ValueError:
                        donated = datetime.strptime(day,'%d/%m/%Y').date()
                    number, org = field('registration_number'),field('organization_name')
                    status = field('section46_status')
                    proof, decision, identity = [], 'unknown', None
                    organization_mismatch = False
                    if re.fullmatch('[0-9]{9}',number):
                        identity = cache.official_identity(number)
                        if identity:
                            official = identity['official_name']
                            from src.association_correction import _name_key
                            variants = [org[::-1], ' '.join(w[::-1] for w in org.split())]
                            if not org or (_name_key(org) != _name_key(official) and
                                           any(_name_key(x) == _name_key(official) for x in variants)):
                                org = official
                            organization_mismatch = _name_key(org) != _name_key(official)
                        proof = list(cache._tax_evidence.get(number,[]))
                        for entry in live.state['organizations'].get(number,{}).get('evidence',[]):
                            m = entry['message']
                            if isinstance(m,dict):
                                proof.append(dict(source_url=ENDPOINT,approval_periods=[[m['start_date'],m['end_date']]],
                                                  retrieved_at=entry['retrieved_at']))
                        decision = dated_section46(cache,live,number,donated)[1]
                    from src.receipt_metadata_extractor import _is_valid_corporate_registration_number
                    kind = ('invalid' if not _is_valid_corporate_registration_number(number)
                            else 'unidentified' if not identity else decision)
                    eligible = (trusted and status == APPROVED and kind == 'approved' and donated.year == year
                                and not any((a,p) in disputed for a,p,h in sources[uid]))
                    if type(money) not in (int,float) or money <= 0:
                        pending('combined','invalid_donation_amount',day)
                        money, eligible = None, False
                    else:
                        total += Decimal(str(money))
                        months[month-1] += money
                        if eligible:
                            approved += Decimal(str(money))
                    manual_fields = set()
                    reporting_corrections = []
                    for a, _, hashes in sources[uid]:
                        for sha in hashes.split(','):
                            for key, event in entered.get((a, sha), {}).items():
                                val = org if key == 'organization_name' else getattr(current_meta, key, '')
                                if key in ('donor_id','donor_name') and not val:
                                    val = source_metadata.get((a, sha), {}).get(key, '')
                                if key in ('donor_id','donor_name','organization_name'):
                                    reporting_corrections.append([sha,key,event.get('after'),event.get('reviewed_at')])
                                same = receipt_amount(val) == receipt_amount(event['after']) if key == 'amount' else val == event['after']
                                if event.get('origin') == 'manual_entry' and same:
                                    manual_fields.add(key)
                    rows.append(dict(id=uid,manualReceipt='receipt_number' in manual_fields,manualFields=sorted(manual_fields),reportingCorrection=digest(json.dumps(sorted(reporting_corrections)).encode()) if reporting_corrections else None,eligibility=kind,org=org or 'ללא שם',
                                     organizationMismatch=organization_mismatch,number=number,receipt=field('receipt_number'),
                                     day=donated.strftime('%d/%m/%Y'),iso=donated.isoformat(),month=month,
                                     money=money,status=status if status!=APPROVED or eligible else 'נדרש אימות מחדש',
                                     eligible=eligible,source=', '.join(a for a,p,h in sources[uid]),sources=sources[uid],
                                     donor=', '.join(sorted({donors[sha] for a,p,h in sources[uid] if a=='manual'
                                                             for sha in h.split(',') if sha in donors})),
                                     tax=reporting_text(value(fields['tax_report_number'])),proof=proof))
            for row in rows:
                row['duplicateReview'] = row['id'] in duplicate_review
                row['duplicatePair'] = duplicate_review.get(row['id'])
    coverage = []
    for a in dict.fromkeys([*people, 'manual', *contributors]):
        if a in paths:
            continue
        expected = a in contributors or source_expected(scope, a, year, runs['reports'], _catalog(scope, a))
        coverage.append(dict(account=a, year=year, expected=expected))
        if expected:
            pending(a, 'source_report_missing', str(year))
    if len({row['id'] for row in rows}) != len(rows):
        warning = 'קיימות זהויות כפולות. בדקו את המקורות ועדכנו את הדוח המאוחד לפני השימוש בסכומים.'
    estimate = credit_details(year, rows)
    if year >= 2026:
        from src import reporting
        try:
            reporting.annotate(rows, reporting.load(scope, year))
        except (ValueError, TypeError, KeyError, AttributeError, OSError):
            reporting.annotate(rows, {})
            estimate['historyError'] = True
        estimate.update(reporting.summary(rows))
    if warning or not revision:
        estimate['estimate'] = None
    binding = dict(publishedSnapshotMatches=trusted) if published_only else dict(publicationTrusted=trusted)
    return dict(**binding, sourceCoverage=coverage, publicationPending=bool(waiting),repairPending=repair_pending,registry=registry_info, storageWarning=scope.project == ROOT and location.legacy_risk(),
                workspace=household(),accounts=list(people),people=people, files=list(paths),
                fileDates={a:datetime.fromtimestamp(p.stat().st_mtime).strftime('%d/%m/%Y %H:%M') for a,p in paths.items()},
                months=months, total=float(total),
                warning=warning, approved=None if warning else float(approved),
                credit=None if warning or not revision else estimate['estimate'], creditInfo=estimate, rows=rows[::-1], review=review,
                potential=potential, potentialVersion=potential_version, revision=revision, updated=updated,
                scanned=any(r.get('last_success') and r['workflow']=='primary_full' and r['scope'][-1]==year
                            for r in runs['runs'].values()), installation=installation_info(), locations=dict(receipts=str(scope.receipts),reports=str(scope.reports),exports=str(scope.exports)))


FIELD_REASONS = {'unverified_donation_date','invalid_donation_date','invalid_donation_amount',
                 'ambiguous_donation_amount','missing_or_ambiguous_date_or_amount'}


def review_defaults(entry):
    from src.sync_state import donation_date, effective_metadata
    from src.receipt_deduplication import receipt_amount
    if not entry.get('metadata'):
        return {}
    meta = effective_metadata(entry)
    day, amount = donation_date(meta), receipt_amount(meta.amount)
    return dict(day=day.isoformat() if day else '', amount=format(amount,'f') if amount else '')


def review_fields(data, year, owner):
    from src.manual_receipts import _apply_review
    from src.sync_review import apply_decisions
    a, sha = data['account'], data['sha']
    if a not in [*accounts(),'manual'] or not re.fullmatch('[0-9a-f]{64}',sha):
        raise Notice('מקור לא תקין')
    manual = a=='manual'
    path = safe_path(scope.runtime/('manual-intake.json' if manual else f'delta-{a}.json'))
    state = _state(path) if manual else read_state(path,a)
    catalog_path = safe_path(scope.runtime/f'sync-{a}.json')
    if sha not in state['documents'] and not manual:
        path = catalog_path
        state = _state(path)
        item = state['documents'][sha]
        reason = item.get('publication_pending') or item.get('fresh_review_reason')
        if reason not in FIELD_REASONS or item.get('logical_id') or item.get('review_decision'):
            raise Notice('המסמך אינו ממתין להשלמת שדות')
        item.update(stage='review',reason=reason)
    entry = state['documents'][sha]
    if entry['stage']!='review' or entry.get('reason') != data['reason']:
        raise Notice('מצב המסמך השתנה. רעננו את הרשימה')
    before = path.read_bytes()
    decision = dict(document_sha256=sha,action='not-donation')
    target = dict(account=a,sha=sha,year=year,state_file=path.name)
    if data.get('date') or data.get('amount'):
        data = {**{'date':review_defaults(entry).get('day'), 'amount':review_defaults(entry).get('amount')}, **data}
        if not data.get('date') or not data.get('amount'):
            raise Notice('נדרשים תאריך וסכום מלאים')
        if entry.get('reason') not in FIELD_REASONS or data.get('dismiss'):
            raise Notice('סיבת הבדיקה אינה מאפשרת שינוי סכום או תאריך')
        donated = date.fromisoformat(data['date'])
        if not 1900 <= donated.year <= 9998 or not re.fullmatch(r'[0-9]{1,12}(?:\.[0-9]{1,2})?',data['amount']):
            raise Notice('בדקו את התאריך ואת הסכום עד שתי ספרות אחרי הנקודה')
        year = donated.year
        decision.update(action='correct-fields',date=donated.strftime('%d/%m/%Y'),amount=data['amount'])
        target.update(year=year,day=decision['date'],amount=decision['amount'])
    elif data.get('dismiss') is not True:
        raise Notice('נדרש אישור מפורש')
    audit = scope.runtime/'review-backups'/(secrets.token_hex(12)+'.json')
    new_bytes(audit,before)
    def save():
        if manual:
            request = audit.with_suffix('.decision.json')
            new_bytes(request,json.dumps([decision]).encode())
            _apply_review(scope,scope.receipts/'manual',year,state,path,_state(catalog_path),catalog_path,request)
        else:
            apply_decisions(state,[decision],annual_report(scope.reports,a,year),scope.receipts,a,year)
            if path == catalog_path:
                entry.pop('publication_pending',None)
                entry.pop('fresh_review_reason',None)
            if before != path.read_bytes():
                raise Notice('המסמך השתנה. רעננו את הרשימה')
            atomic_json(path,state)
    years = publication.affected_manual_reviews(scope,sha) if manual else []
    return publication.commit(scope,owner,'fields' if 'day' in target else 'dismiss',[target],save,manual_years=years)


def historical_review(action, data, owner):
    from datetime import timezone
    from src.section46 import normalize_evidence
    from src.organization_cache import _unique_object
    from urllib.parse import urlsplit

    number = data.get('number','')
    if not re.fullmatch('[0-9]{9}',number):
        raise Notice('נדרש מספר עמותה מלא')
    cache = OrganizationCache(scope.registry)
    identity = cache.official_identity(number)
    if not identity:
        raise Notice('זהות העמותה לא אומתה. עדכנו את המאגר ובדקו את המספר')
    day = date.fromisoformat(data['day'])
    if day.year != year_of(data) or not publication.evidence_targets(scope,number,[(day.isoformat(),day.isoformat())]):
        raise Notice('העמותה והתאריך אינם תואמים לקבלה בדוח המקור')
    if publication.pending(scope):
        raise Notice('השלימו תחילה את הפרסום הממתין במרכז הבדיקה')
    if action == 'check-date':
        live = LiveSection46(scope.runtime/'section46-live.json',cache,allowed_requests={number})
        tax = cache.lookup_tax(number,day)
        if tax['conflict'] or tax['section46_status'] != 'unknown':
            raise Notice('קיימות ראיות מקומיות לתאריך. בדקו את פירוט התקופות והסתירות')
        live.prepare(number, defer_result=True)
        values, decision, _ = dated_section46(cache,live,number,day)
        if decision != 'approved':
            atomic_json(live.path, live.state)
            return dict(detail=values[0])
        proof = next(e for e in reversed(live.state['organizations'][number]['evidence'])
                     if isinstance(e['message'],dict) and live.fresh(e,number)
                     and e['message']['start_date'] <= day.isoformat() <= e['message']['end_date'])
        periods = [(proof['message']['start_date'],proof['message']['end_date'])]
        targets = publication.evidence_targets(scope,number,periods)
        return publication.commit(scope,owner,'live',targets,
                                  lambda: atomic_json(live.path, live.state),proof=proof)
    try:
        raw = data['proofText']
        if not isinstance(raw,str) or len(raw)>100000:
            raise ValueError()
        e = normalize_evidence(json.loads(raw,object_pairs_hook=_unique_object),
                               registration_number=number,tax_file_number=data['taxFile'],
                               now=datetime.now(timezone.utc))
        host = urlsplit(e['source_url']).hostname
        document = base64.b64decode(data['document'],validate=True)
        if (not document or len(document)>20*1024*1024 or digest(document)!=e['evidence_sha256']
                or e['verification']!='operator_attested_official_intervals'
                or host not in ('www.gov.il','gov.il','taxes.gov.il') and not host.endswith('.taxes.gov.il')
                or datetime.now(timezone.utc)-datetime.fromisoformat(e['retrieved_at']) >= cache._tax_ttl):
            raise ValueError()
    except (TypeError,KeyError,ValueError,OverflowError,AttributeError):
        raise Notice('בדקו את כתובת המקור הממשלתי, המסמך, שני המספרים, מועד הקבלה והתקופות') from None
    periods = e['approval_periods'] + e['denial_periods']
    if not any(start<=day.isoformat()<=end for start,end in periods):
        raise Notice('הראיה אינה מכסה את יום התרומה. הזכאות לא השתנתה')
    for other, proofs in cache._tax_evidence.items():
        for prior in proofs:
            if (other==number) != (prior['tax_file_number']==e['tax_file_number']):
                raise Notice('השיוך בין העמותה לתיק המס סותר ראיה קיימת')
    targets = publication.evidence_targets(scope,number,periods)
    conflict = any(
        start <= prior_end and prior_start <= end
        for prior in cache._tax_evidence.get(number, [])
        for incoming, stored in [('approval_periods','denial_periods'), ('denial_periods','approval_periods')]
        for start, end in e[incoming] for prior_start, prior_end in prior[stored])
    if e['denial_periods']:
        live = LiveSection46(scope.runtime/'section46-live.json', cache)
        conflict |= any(isinstance(entry['message'], dict) and live.fresh(entry,number)
                        and start <= entry['message']['end_date'] and entry['message']['start_date'] <= end
                        for entry in live.state['organizations'].get(number,{}).get('evidence',[])
                        for start,end in e['denial_periods'])
    if action == 'evidence':
        return dict(name=identity['official_name'],proof=e,count=len(targets),conflict=conflict)
    if conflict and data.get('confirmConflict') is not True:
        raise Notice('ראיות סותרות עלולות להעביר קבלות מאושרות לבירור. בדקו שוב את התקופות ואשרו במפורש.')
    if data.get('attested') is not True:
        raise Notice('נדרש אישור שבדקתם את שיוך תיק המס ואת התקופות מול המסמך הרשמי')
    return publication.commit(scope,owner,'proof',targets,
                              lambda:cache.store_tax_evidence(e),proof=e)


def tools_action(action, data):
    year = year_of(data)
    if action in ('review-fields','correct') and publication.pending(scope):
        raise Notice('השלימו את הפרסום הממתין במרכז הבדיקה')
    if action in ('review-fields','publish-review'):
        with operational_lock(scope.runtime) as owner:
            if action == 'publish-review':
                return publication.resume(scope,owner)
            return review_fields(data,year,owner)
    if action=='duplicate':
        from src.manual_receipts import resolve_manual_duplicate
        sha=data['sha']
        resolve_manual_duplicate(scope,year,sha+':duplicate',sha,'אישור הבעלים לאחר השוואת קבלה זהה')
        return {}
    if action == 'retry':
        available = {sha:e for sha,e in _state(scope.runtime/'manual-intake.json')['documents'].items()
                     if e['stage']=='review' and e.get('reason')=='missing_or_ambiguous_date_or_amount'}
        sha, = [k for k in available if k.startswith(data['ref']) and len(data['ref'])==12]
        run_manual(scope,year,retry_review=True,retry_documents=[sha])
        if run_combined(scope,year).get('combined_pending'):
            raise Notice('האיחוד טרם הושלם')
        return {}
    if action == 'search':
        q = data['query'].strip()
        records = (registry()._registry or {}).get('records',{})
        from src.association_correction import _name_key
        from itertools import islice
        words = _name_key(q)
        if not words:
            return []
        return list(islice(([n,name] for n,name in records.items()
                            if q in n or q in name or all(w in _name_key(name) for w in words)),25))
    if action == 'proposal' or action == 'correct':
        a = data['account']
        if a not in [*accounts(),'manual']:
            raise ValueError()
        sha = data['sha']
        selected = data.get('selected')
        if selected is not None and not re.fullmatch('[0-9]{9}',selected):
            raise Notice('בחרו מספר מלא מהמאגר')
        def inspect(preview,owner=None):
            entry, = refresh_selected_identifiers(scope.receipts,scope.reports,scope.accounts,a,scope.runtime,
                                                  year,[sha],preview=preview,public_registry=scope.registry,lock_owner=owner,selected_issuer=selected)
            p = entry['proposals'].get('registration_number')
            return p
        p = inspect(True)
        if not p:
            if not selected and action=='proposal':
                return dict(search=True)
            raise Notice('אין התאמה מספקת בין המקור, פרטי הקבלה והעמותה שנבחרה. המספר נשמר ללא שינוי')
        fingerprint = digest(json.dumps(p,sort_keys=True).encode())
        if action == 'proposal':
            return dict(before=p['evidence']['original'],value=p['value'],name=p['evidence']['registry']['official_name'],
                        issuer=p['evidence']['issuer_header'],fingerprint=fingerprint)
        with operational_lock(scope.runtime) as owner:
            if data.get('fingerprint') != fingerprint or data['value'] != p['value'] or p != inspect(False,owner):
                raise Notice('ההצעה השתנתה. בדקו מחדש')
            def save():
                review_identifiers(scope.receipts,a,scope.runtime,year,
                                   [(sha,'registration_number',p['value'],p['published_before'])],
                                   reports_dir=scope.reports,public_registry=scope.registry,lock_owner=owner)
            target = dict(account=a,year=year,sha=sha,number=p['value'],state_file=f'sync-{a}.json')
            return publication.commit(scope,owner,'correct',[target],save,issuer=p['evidence'])
    with operational_lock(scope.runtime) as owner:
        if action == 'workspace':
            return household(data)
        if action == 'package':
            return make_package(data)
        if action == 'folder':
            path = {'receipts':scope.receipts,'reports':scope.reports,'exports':scope.exports}.get(data['kind'])
            if data['kind']=='package':
                try:
                    path, _ = export_record(data['name'])
                except (ValueError, KeyError, OSError, TypeError):
                    raise Notice('התיק אינו זמין. רעננו את רשימת התיקים')
            if not path or not safe_path(path).is_dir():
                raise Notice('התיקייה עדיין לא נוצרה')
            os.startfile(str(path))
        elif action == 'treat':
            potential_update(data)
        elif action in ('rename','disconnect'):
            a = identifier(data['account'])
            path = scope.require_account(a)
            if action == 'rename':
                profile(a,dict(name=data['name'].strip()[:60]))
            else:
                safe_path(path/'token.json').unlink(missing_ok=True)
                profile(a,dict(verified=None))
        elif action in ('evidence','import-proof','check-date'):
            return historical_review(action,data,owner)
        else:
            raise Notice('פעולה לא מוכרת')
    return {}


def onboard(data):
    name = identifier(data['account'])
    address = mailbox(data['address'].strip())
    if name == 'potential':
        raise Notice('שם חשבון שמור')
    payload = data.get('credentials')
    conf = payload.get('installed') if isinstance(payload, dict) else None
    if not project_id(conf) or not isinstance(conf.get('client_id'), str):
        raise Notice('בחרו קובץ JSON מקורי של לקוח Desktop עם מזהה פרויקט. הורידו אותו שוב דרך Personal Mode')
    if not (re.fullmatch(r'[A-Za-z0-9_-]+\.apps\.googleusercontent\.com', conf.get('client_id',''))
            and isinstance(conf.get('client_secret'), str) and conf['client_secret']
            and conf.get('auth_uri') in ('https://accounts.google.com/o/oauth2/auth','https://accounts.google.com/o/oauth2/v2/auth')
            and conf.get('token_uri') == 'https://oauth2.googleapis.com/token'):
        raise Notice('נדרש קובץ JSON מסוג Desktop שהורד מגוגל')
    with operational_lock(scope.runtime):
        existing = next((a for a in accounts() if profile(a)['address']==address),None)
        if existing:
            if (scope.account(existing)/'token.json').exists() or data.get('replace') != existing:
                raise Notice('הכתובת כבר שמורה. נתקו לפני החלפת קובץ החיבור')
            name = existing
        for other in accounts():
            if other == existing:
                continue
            path = scope.account(other) / 'credentials.json'
            if account_project(path.parent) == project_id(conf):
                raise Notice('הפרויקט כבר משויך לתיבה אחרת. צרו פרויקט אישי נפרד והורידו JSON חדש')
            if path.exists() and json.loads(path.read_bytes())['installed']['client_id'] == conf['client_id']:
                raise Notice('הלקוח כבר בשימוש. לכל חשבון נדרש לקוח נפרד')
        path = scope.account(name)
        if existing:
            atomic_json(path/'credentials.json',{'installed':conf})
            profile(name,dict(verified=None))
            return
        if (path/'credentials.json').exists() or (path/'token.json').exists():
            raise Notice('שם החשבון תפוס. אין החלפה של פרטי גישה קיימים')
        scope.configure(name, address)
        new_bytes(path/'credentials.json', json.dumps({'installed': conf}).encode())


def mailbox_label(a):
    person = profile(a)
    return ' • '.join(dict.fromkeys([person['name'], person['address']]))


def preview(data):
    if data['mode']=='delta':
        account = None if data['account']=='*' else identifier(data['account'])
        targets = [account] if account else connected_accounts(scope)
        floor = data.get('floor') or None
        if floor:
            if not account or not data.get('backfill'):
                raise Notice('להרחבת הכיסוי בחרו תיבה אחת בהגדרות המתקדמות')
            scope.require_account(account)
            config = load_account_config(scope.accounts, account)
            tz = ZoneInfo(config.operating_timezone if config else 'Asia/Jerusalem')
            floor = datetime.combine(date.fromisoformat(floor), datetime.min.time(), tz).isoformat()
        kwargs = dict(account=account, initial_floor=floor)
        inspected = run_product(scope, GmailProvider, plan=True, **kwargs)
        if floor and not inspected['accounts'][0]['extended']:
            raise Notice('בחרו תאריך מוקדם מתחילת הכיסוי, או נקו את התאריך לעדכון רגיל')
        kwargs['expected'] = discovery_signature(scope, targets, inspected)
        lines = []
        for source, item in zip(targets, inspected['accounts'], strict=True):
            p = item['primary']
            zone = ZoneInfo(p['operating_timezone'])
            def stamp(value):
                return datetime.fromisoformat(value).astimezone(zone).strftime('%d/%m/%Y %H:%M')
            label = 'הרחבת כיסוי' if floor else ('עדכון ראשון' if item['initializing'] else 'המשך עדכון')
            if item['resuming']:
                label += ' • השלמת חיפוש שנקטע'
            lines.append(f"{mailbox_label(source)} • {label}\n"
                         f"חיפוש קבצים מ־{stamp(p['search_start'])} עד {stamp(item['end'])} ({zone.key})\n"
                         f"תחילת כיסוי: {stamp(item['floor'])} • ממתינות: {p['pending_messages']}")
        return kwargs, '\n\n'.join(lines)+'\nחפיפה רגילה עד 48 שעות. מועד הסיום מתעדכן בהפעלה.'
    if data['account'] == '*' and data['mode']=='full':
        targets = connected_accounts(scope)
        plans = [preview(dict(data,account=a))[1] for a in targets]
        if not plans:
            raise Notice('חברו תחילה חשבון')
        return dict(year=year_of(data),annual_targets=targets), '\n'.join(plans)
    account = identifier(data['account'])
    scope.require_account(account)
    year = year_of(data)
    if data['mode'] == 'full':
        if not connected(scope.account(account)):
            raise Notice('נדרש אימות מול Google במסך חשבונות Gmail')
        plan = run_annual_full(scope, account, year, GmailProvider, plan=True)
        text = f"סריקה מלאה • {mailbox_label(account)} • {year} לפי מועד קבלת הדואר. תאריכים ממתינים: {plan.get('pending_date',0)}."
        details = plan.get('years',{}).get(str(year),{})
        text += f" בדוח הקיים: {details.get('historical_rows',0)}. מועמדות מקומיות חדשות: {details.get('new_donations',0)}."
        return dict(year=year, account=account, annual_targets=[account]), text
    raise ValueError()


AUTH_MESSAGES = {
    'authentication_required': 'נדרש חיבור מחדש. פתחו חשבונות Gmail ובחרו אימות מול Google.',
    'mailbox_mismatch': 'נבחר חשבון Google שגוי. בחרו אימות מחדש ובחרו את כתובת התיבה הרשומה. האסימון הקודם נשמר.'
}


def explain(exc):
    if getattr(exc, 'code', '') in ('schedule_binding', 'schedule_error'):
        return 'התזמון לא עודכן. בדקו הרשאות במתזמן המשימות של Windows ואת מיקום הנתונים.'
    if getattr(exc, 'code', '') == 'review_pending':
        return 'פרסום התיקון ממתין. אם המקור או ההחלטה השתנו, בדקו אותם מול הגיבוי לפני ניסיון נוסף. אין למחוק את יומן התיקון.'
    from src.providers.gmail_auth import auth_code
    code = auth_code(exc) or auth_code(exc.__cause__)
    if code:
        return AUTH_MESSAGES[code]
    if isinstance(exc, Notice):
        return str(exc)
    if isinstance(exc, BlockingIOError):
        return 'פעולה אחרת מתבצעת. נסו שוב בסיומה'
    if isinstance(exc, PermissionError):
        return 'סגרו קובצי Excel פתוחים ובדקו הרשאות כתיבה'
    cause = exc.__cause__ or exc
    status = getattr(getattr(cause,'resp',None),'status',None)
    detail = str(cause).lower()
    if type(cause).__name__ == 'WSGITimeoutError':
        return 'הזמן לאישור מול Google הסתיים. לחצו שוב על אימות'
    if 'does not match' in detail or 'profile_mismatch' in detail:
        return 'הכתובת שונה. בחרו בניתוק וחברו מחדש את חשבון Google שיצר את קובץ ההגדרות'
    if status == 429 or 'quota' in detail or 'ratelimit' in detail:
        return 'מכסת Google נוצלה. המתינו ונסו שוב מאוחר יותר'
    if 'service_disabled' in detail or 'accessnotconfigured' in detail or 'disabled' in detail or 'has not been used' in detail:
        return 'הפעילו את Gmail API בפרויקט שיצר את הקובץ. פתחו את קישור הפרויקט ליד כתובת התיבה, לחצו Enable והמתינו מספר דקות לפני אימות חוזר'
    if type(cause).__name__ == 'InvalidClientError' or 'invalid_client' in detail:
        return 'לקוח OAuth אינו תקף. בדקו את לקוח Desktop בפרויקט והורידו ממנו JSON חדש'
    if type(cause).__name__ == 'AccessDeniedError':
        return 'ההרשאה לא ניתנה. נסו אימות חוזר ואשרו קריאת Gmail בחשבון בעל התיבה'
    if status in (401,403) or type(cause).__name__ in ('RefreshError','AccessDeniedError','InvalidGrantError'):
        return 'ההרשאה נדחתה או פגה. נתקו וחברו מחדש דרך אימות מול Google'
    if isinstance(cause,(ConnectionError,TimeoutError)) or type(cause).__name__ in ('TransportError','ServerNotFoundError','gaierror'):
        return 'אין חיבור לשירות. בדקו את האינטרנט ונסו שוב'
    code = getattr(exc, 'code', type(exc).__name__)
    if hasattr(exc, 'summary'):
        code = next((v['reason'] for v in exc.summary.get('stages',{}).values() if 'reason' in v), code)
    messages = {'review_pending':'הטיפול ממתין לפרסום. בדקו את המקור וסגרו קובצי Excel לפני ניסיון חוזר במרכז הבדיקה.',
        'review_no_target':'לא נמצאה קבלה מאומתת בטווח התאריכים עבור מספר עמותה זה.',
        'review_amount_invalid':'נדרש סכום חיובי לפי הקבלה.',
        'review_future_date':'אין להזין תאריך תרומה עתידי.',
        'missing_registry':'לפני הסריקה עברו לחשבונות Gmail ולחצו על עדכון מאגר',
        'authorization_required':'אין חיבור פעיל. בחרו אימות מול Google בחשבונות Gmail',
        'stale_preview':'החשבונות או טווח החיפוש השתנו. הציגו תכנית חדשה',
        'invalid_discovery_floor':'תאריך ההתחלה אינו תקין או נמצא בעתיד',
        'future_delta_checkpoint':'נקודת השמירה בעתיד. בדקו את שעון המחשב',
        'FileNotFoundError':'קובץ נדרש חסר. בדקו את הגדרות החשבון וההתקנה',
        'delta_pending_review_or_retry':'נותרו קבלות לבדיקה. פתחו את מרכז הבדיקה לפני ניסיון חוזר',
        'HttpError':'בדקו שהפעלתם Gmail API ושאישרתם גישה לקריאה',
        'ValueError':'בדקו את שם החשבון, הכתובת והתאמת חשבון גוגל. אם נוצר דוח, בדקו את תקינותו',
        'unauthorized_tax_year':'נמצאו קבלות לשנה אחרת. יש לבדוק את שנת המס'}
    if code in ('gmail_profile_mismatch','mailbox_mismatch'):
        return 'הכתובת שנבחרה ב־Google שונה מהכתובת השמורה'
    return messages.get(code, 'הפעולה לא הושלמה. בדקו חיבור, הרשאות וקובצי דוח')


def stage_progress(targets):
    labels = [mailbox_label(a) for a in targets]
    def update(step):
        matched = re.fullmatch(r'account_(\d+)_(.+)',step)
        if matched:
            index = int(matched[1])
            queue = matched[2].startswith('potential_')
            phase = 'בדיקת הודעות לטיפול • '+matched[2][-4:] if queue else 'סריקת קבצים מצורפים'
            mailbox = f'{index}/{len(labels)} • {labels[index-1]}'
        else:
            phase = 'קליטה ידנית' if step=='manual' else 'עדכון דוח מאוחד • '+step.split('_')[-1]
            mailbox = ''
        job.update(mailbox=mailbox, stage=phase, phase='', detail='', retry='')
        log(phase)
    return update


def log(line):
    job['lastEvent'] = time.strftime('%H:%M:%S')
    job['log'] = (job['log'] + [time.strftime('%H:%M:%S') + '  ' + line])[-60:]


class Progress:
    def write(self, line):
        match = re.match(r'^\[([A-Z_]+)\] ([a-z_]+)', line)
        if match:
            counts = dict(re.findall(r'([a-z_]+)=(\d+)',line))
            if match[2]=='retry':
                job['retry'] = 'ניסיון חוזר מול Gmail • המתנה של '+counts.get('delay_seconds','?')+' שניות'
                log(job['retry'])
                return
            job['retry'] = ''
            if match[1]=='DOWNLOAD' and 'new_files' in counts:
                job['detail'] = 'קבצים חדשים בריצה: '+counts['new_files']
            elif 'details_completed' in counts:
                job['detail'] = counts['details_completed']+' מתוך '+counts.get('messages_total','?')+' הודעות'
            elif 'messages_scanned' in counts:
                job['detail'] = 'הודעות שנבדקו: '+counts['messages_scanned']
            elif 'messages_found' in counts:
                job['detail'] = 'הודעות שנמצאו: '+counts['messages_found']
            job['phase'] = {'CONFIG':'הכנת הסריקה','GMAIL':'חיפוש הודעות','EXTRACTION':'קריאת קבלות',
                            'DEDUP':'בדיקת כפילויות','SECTION46':'בדיקת סעיף 46','EXCEL':'עדכון הדוחות',
                            'PUBLISH':'שמירת הדוח','DOWNLOAD':'הורדת מסמכים','WORKBOOK':'בדיקת דוחות','REGISTRY':'בדיקת פרטי העמותות'}.get(match[1],'עיבוד קבלות')
            log(' • '.join(match.groups()))
    def flush(self):
        pass


def combined_status(result):
    return ('partial' if result.get('combined_pending') else
            'success_with_pending' if result.get('combined_review') else 'success')


def work(action, data):
    from src.automation import stage_info
    started = time.monotonic()

    def report(name, info):
        item = stage_info(name, info, targets)
        job['stages'] = [v for v in job.get('stages', []) if v['name'] != name] + [item]

    targets = []
    try:
        if action == 'execute':
            class CheckedProvider(GmailProvider):
                def _service(self):
                    if self._verified_service is None:
                        service = super()._service()
                        profile(self.account_dir.name,dict(verified=profile(self.account_dir.name)['address']))
                        return service
                    return self._verified_service
            log('סריקת Gmail, בדיקת קבלות והפקת דוחות')
            with RunDiagnostics(stream=Progress(), log_dir=scope.runtime/'logs'):
                targets = data.get('annual_targets') or [row[0] for row in data.get('expected',[])]
                result = run_product(scope, CheckedProvider, on_step=stage_progress(targets), on_result=report, **data)
            job['outcome'] = result['status']
            targets = data.get('annual_targets') or [row[0] for row in data.get('expected',[])]
            failed = [mailbox_label(a) + ' — ' + AUTH_MESSAGES[v['reason']]
                      for i,a in enumerate(targets,1) for k,v in result['stages'].items()
                      if k.startswith(f'account_{i}_') and v.get('reason') in AUTH_MESSAGES]
            job['summary'] = 'סריקת Gmail • פירוט לפי תיבה ושלב ביומן הפעילות'
            log('מצב ריצה • ' + result['status'])
            for step, info in result.get('stages', {}).items():
                if info.get('status') != 'success':
                    part = re.fullmatch(r'account_(\d+)_(primary|potential_[0-9]{4})', step)
                    if part:
                        step = mailbox_label(targets[int(part[1])-1]) + (' • קבצים' if part[2]=='primary' else ' • הודעות לטיפול')
                    log(step + ' • ' + info.get('status', '') + ' ' + str(info.get('reason','')))
            if result['status'] == 'success_with_pending':
                job['result'] = 'הפעולה הושלמה עם פריטים לבדיקה'
            elif result['status'] == 'partial':
                job['result'] = 'כשל חלקי • חלק מהשלבים לא הושלמו'
            if failed:
                job['result'] = 'נדרש אימות מול Google עבור ' + ', '.join(failed)
        elif action == 'verify':
            log('ממתינים לאישור בדפדפן ולבדיקת כתובת החשבון')
            path = scope.require_account(identifier(data['account']))
            with operational_lock(scope.runtime):
                from src.providers.gmail_auth import verified_service
                def progress(label):
                    job['phase'] = label
                    log(label)
                verified_service(path, interactive=True, check_search=True, progress=progress)
                progress('האסימון נשמר • עדכון מצב התיבה')
                actual = (path/'mailbox.txt').read_text(encoding='utf8').strip()
                profile(data['account'],dict(verified=actual))
            log('כתובת Gmail אומתה ובדיקת החיפוש הצליחה. לא הורדו הודעות או קבצים')
        elif action == 'recheck':
            year = year_of(data)
            a = data['account']
            if a not in [*accounts(),'manual']:
                raise ValueError()
            log('בדיקה מחדש של קבלות שמורות מול תאריכי התרומה')
            if a == 'manual':
                run_manual(scope,year)
            else:
                run_annual_full(scope,a,year,None,resume_pending=True,refresh_base=True,allowed_years=[year])
            if run_combined(scope,year).get('combined_pending'):
                raise Notice('האיחוד ממתין למקורות. בדקו את הדוחות')
        elif action in ('registry', 'registry-csv'):
            job['phase'] = 'בדיקת קובץ העמותות' if action == 'registry-csv' else 'עדכון מאגר העמותות הממשלתי'
            log(job['phase'])
            with operational_lock(scope.runtime):
                result = registry_sync.refresh(scope.registry.parent, force=True,
                                               manual_csv=data if action == 'registry-csv' else None)
            if result['status'] == 'unavailable':
                raise Notice(registry_error(result['reason']))
            job['summary'] = (f"נקראו {result['rows_read']:,} רשומות • אומתו {result['verified']:,} עמותות "
                              f"• בהסגר {result['quarantined']:,}")
            if result.get('confirmed_removals'):
                job['summary'] += f" • {result['confirmed_removals']} מזהים קודמים אינם מופיעים בשתי בדיקות המאגר הרשמי"
            log(job['summary'])
        else:
            year = year_of(data)
            with operational_lock(scope.runtime) as owner:
                if action == 'manual':
                    manual_batch(data)
                    log('עיבוד תיבת הקבלות הידניות')
                    counts = run_manual(scope, year, lock_owner=owner, all_affected=True)
                    report('manual', dict(counts, status='success_with_pending' if counts.get('manual_review') else 'success'))
                    for other in counts['affected_years']:
                        if other == year:
                            continue
                        combined = run_combined(scope,other,lock_owner=owner)
                        report(f'combined_{other}', dict(combined, status=combined_status(combined)))
                        if combined.get('combined_pending'):
                            raise Notice(f'דוח {other} ממתין להשלמת מקורות')
                    job['summary'] = (f"נקלטו {counts['manual_ingested']} • כפילויות {counts['manual_duplicates']} "
                                      f"• לבדיקה {counts['manual_review']} • שנים: " +
                                      ', '.join(map(str,counts['affected_years'])))
                    log(f"נקלטו {counts.get('manual_ingested',0)} • לבדיקה {counts.get('manual_review',0)}")
                log('איחוד דוחות והסרת כפילויות')
                result = run_combined(scope, year, lock_owner=owner)
                report(f'combined_{year}', dict(result, status=combined_status(result)))
                if action == 'combined':
                    job['summary'] = 'איחוד דוחות שנתיים קיימים • ללא סריקת Gmail'
                if result.get('combined_pending'):
                    raise Notice('הדוח המאוחד ממתין להשלמת מקורות. בדקו את דוחות החשבונות')
                log(f"קבלות מאוחדות: {result.get('combined_donations',0)}")
        job['result'] = job['result'] or 'הפעולה הושלמה'
    except Exception as exc:
        job['result'] = explain(exc)
        if action == 'verify':
            if isinstance(exc, OSError) and job['phase'].startswith('4/4'):
                job['result'] = 'בדקו מקום פנוי והרשאות כתיבה בתיקיית הנתונים ונסו שוב'
            job['result'] = job['phase'] + ' — ' + job['result']
    finally:
        job['seconds'] = int(time.monotonic()-started)
        log(job['result'])
        job['busy'] = False
        invalidate_views()
        gate.release()


# A running job may replace reports. Reuse the last displayed snapshot while
# it runs. No cached view is used by publication, decisions or exports.
_last_view = {}


def invalidate_views():
    # Rotate rather than clear: a late read can finish only into its old generation.
    global _last_view
    _last_view = {}


def read_only(action, data):
    year = year_of(data)
    if action == 'view':
        key = (scope.project,scope.user,year)
        cache = _last_view
        previous = cache.get(key)
        if job['busy'] and previous:
            return previous
        try:
            result = snapshot(year, published_only=True)
        except RegistryUnavailable as exc:
            return dict(registryFailure=str(exc), installation=installation_info())
        except Exception as exc:
            if previous and job['busy']:
                return previous
            raise Notice('לא ניתן להציג את הדוח. ' + explain(exc))
        if len(cache)>=6:
            cache.clear()
        cache[key] = result
        return result
    if action == 'excel':
        return safe_path(files(year)[data['report']]).read_bytes()
    if action == 'export-history':
        return export_history()
    if action == 'pdf':
        if data.get('sha'):
            from src.sync_state import document_paths
            a,sha = data['account'],data['sha']
            if a not in [*accounts(),'manual'] or not re.fullmatch('[a-f0-9]{64}',sha):
                raise Notice('מקור לא תקין')
            paths = document_paths(scope.receipts,a,_catalog(scope,a),[sha])
            if not paths:
                raise Notice('הקובץ המקורי חסר או השתנה')
            path = pdf_path(paths[0])
        elif data.get('review'):
            refs = {}
            snapshot(year,refs)
            path, sha = refs[data['review']]
            path = pdf_path(path)
        else:
            path, sha = receipt_source(year,data['id'])
        raw = path.read_bytes()
        if not raw.startswith(b'%PDF-') or (sha and sha != digest(raw)):
            raise Notice('קובץ המקור השתנה')
        return raw


def correction_notice(exc):
    from src.historical_review import correction_error
    if (scope.runtime / 'delta-repair-pending.json').exists():
        exc = ValueError('Repair pending')
    elif not isinstance(exc, (ValueError, OSError)):
        raise exc
    return Notice(correction_error(exc))


def dispatch(action, data):
    global ticket, scope
    if action == 'status':
        if scope is not None and not job['busy']:
            from src.automation import active, history, public_run
            try:
                if (scope.runtime/'.automatic.lock').exists():
                    previous = history(scope)
                    if previous.get('status') == 'running' and active(scope):
                        run = public_run(previous, accounts())
                        return dict(busy=True, automatic=True, started=run['start'][11:19],
                                    stages=run['stages'], log=[], run=run['start'])
            except (ValueError, TypeError, OSError, KeyError, AttributeError):
                pass
        return job.copy()
    if scope is not None and action == 'schedule' and data.get('mode', 'status') == 'status':
        from src.automation import task
        import subprocess as process
        from src.sync_state import SyncError
        try:
            return task(scope)
        except (process.TimeoutExpired, ValueError, SyncError, OSError):
            raise Notice('לא ניתן לקרוא את התזמון. בדקו את מתזמן המשימות של Windows ורעננו את העמוד.') from None
    if scope is not None and action in ('view','excel','pdf','export-history'):
        return read_only(action,data)
    if not gate.acquire(False):
        raise DispatcherBusy('מתבצעת פעולה אחרת')
    handed = False
    try:
        if scope is None:
            if action == 'view':
                return dict(setup=True, installation=installation_info(), suggested=str(location.DEFAULT))
            if action != 'configure':
                raise Notice('בחרו תחילה תיקייה לנתונים')
            try:
                scope = UserScope.open('local', location.configure(data['path']))
            except location.LocationError as exc:
                raise Notice(str(exc))
            except Exception:
                raise Notice('לא ניתן ליצור תיקייה פרטית בנתיב הזה. בדקו הרשאות ובחרו שם חדש')
            return {}
        if action in ('receipt-edit-preview', 'receipt-edit-propose', 'receipt-edit-save'):
            if safe_path(scope.runtime / 'delta-repair-pending.json').is_file():
                raise correction_notice(ValueError('Repair pending'))
            from src.published_edit import edit_receipt
            from src.delta_reconcile import reconcile
            year = year_of(data)
            view = snapshot(year, published_only=True)
            if not view['publishedSnapshotMatches'] or view['revision'] != data.get('revision'):
                raise Notice('התצוגה התיישנה. רעננו ופתחו את הקבלה מחדש.')
            matches = [r for r in view['rows'] if r['id'] == data.get('id')]
            if len(matches) != 1 or len(matches[0]['sources']) != 1:
                raise Notice('קבלה זו מאחדת מקורות מחשבונות שונים. בדקו כל PDF ואת דוחות החשבונות לפני שינוי.')
            account, publication_id, hashes = matches[0]['sources'][0]
            hashes = hashes.split(',')
            if account not in [*accounts(), 'manual'] or not hashes or not all(re.fullmatch('[a-f0-9]{64}', sha) for sha in hashes):
                raise Notice('נדרשים מקורות מאומתים לעריכה.')
            args = (scope, account, year, publication_id, hashes, data['revision'])
            kwargs = dict(token=data.get('token'), fields=data.get('fields'), verified_fields=data.get('verifiedFields'))
            try:
                if action == 'receipt-edit-propose' or action == 'receipt-edit-save' and isinstance(data.get('fields'), dict) and set(data['fields']) == {'receipt_number'}:
                    proposal = edit_receipt(*args, 'receipt-edit-propose', **kwargs)
                    # A source-verified number recovery that matches another
                    # publication must be resolved with explicit pair consent.
                    if proposal['possibleDuplicates'] and set(proposal['changed']) == {'receipt_number'} and proposal['targetYear'] == year:
                        number = proposal['changed']['receipt_number']
                        pairs = reconcile(scope, account, year, focus=publication_id, proposed=number, candidate_only=True).get('candidates', []) if number else []
                        matching = [pair for pair in pairs if pair.get('number') == proposal['changed']['receipt_number']]
                        if matching:
                            if action == 'receipt-edit-save':
                                raise ValueError('Group review required')
                            return dict(proposal, comparison=matching[0], account=account, focus=publication_id, proposed=number)
                    if action == 'receipt-edit-propose':
                        return proposal
                return edit_receipt(*args, action, **kwargs, approval=data.get('approval'))
            except Exception as exc:
                raise correction_notice(exc) from None
        if action in ('number-preview', 'number-save'):
            from src.delta_reconcile import reconcile
            year = year_of(data)
            is_number_preview = action == 'number-preview'
            view = snapshot(year, published_only=is_number_preview)
            verified = view['publishedSnapshotMatches'] if is_number_preview else view['publicationTrusted']
            if not verified or not view['revision'] or view['revision'] != data.get('revision'):
                check_publication(year, data.get('revision'), published_only=is_number_preview)
                raise Notice('התצוגה התיישנה. רעננו ופתחו את הקבלה מחדש.')
            matches = [r for r in view['rows'] if r['id'] == data.get('id')]
            if len(matches) != 1 or len(matches[0]['sources']) != 1:
                raise Notice('לא ניתן לערוך קבלה מאוחדת או לא מזוהה')
            row = matches[0]
            account, publication_id, sha = row['sources'][0]
            if not re.fullmatch('[a-f0-9]{64}', sha) or account not in [*accounts(), 'manual']:
                raise Notice('נדרש מקור יחיד ומאומת')
            edit = dict(publication=publication_id, sha=sha, current=row['receipt'],
                        revision=data['revision'], value=data.get('value'))
            try:
                return reconcile(scope, account, year, edit=edit,
                                 historical=[] if is_number_preview else [data.get('token')])
            except Exception as exc:
                raise correction_notice(exc) from None
        if action in ('duplicate-preview', 'duplicate-approve'):
            from src.delta_reconcile import reconcile
            account = data.get('account')
            if account not in [*accounts(), 'manual']:
                raise Notice('בחרו חשבון פעיל')
            approval = None
            if action == 'duplicate-approve':
                approval = data.get('approval')
                if not isinstance(approval, str) or not re.fullmatch('[0-9a-f]{64}', approval):
                    raise Notice('נדרשת תצוגה מקדימה חדשה')
            try:
                return reconcile(scope, account, year_of(data), approval,
                                 candidate=data.get('candidate'), decision=data.get('decision'),
                                 focus=data.get('focus'), proposed=data.get('proposed'), candidate_only=data.get('candidateOnly') is True)
            except Exception as exc:
                raise correction_notice(exc) from None
        if action == 'finding':
            from src.reporting import record
            with operational_lock(scope.runtime):
                year = year_of(data)
                try:
                    record(scope, year, snapshot(year), data)
                except (KeyError, ValueError):
                    raise Notice('העדכון לא נשמר. רעננו את הדוח ובדקו את מצב הדיווח לפני שמירה חוזרת.') from None
                invalidate_views()
                return {}
        if action == 'schedule':
            from src.automation import task
            mode = data.get('mode', 'status')
            if mode == 'enable' and (data.get('confirm') is not True or not data.get('time')):
                raise Notice('אשרו תחילה את שעת הסריקה ואת בחירת כל החשבונות המחוברים.')
            scope.runtime.mkdir(parents=True, exist_ok=True)
            with file_lock(scope.runtime/'.automatic.lock'), operational_lock(scope.runtime):
                if mode == 'enable':
                    accounts_now = connected_accounts(scope)
                    if not accounts_now or accounts_now != data.get('accounts'):
                        raise Notice('רשימת התיבות השתנתה. רעננו ואשרו מחדש.')
                    current = task(scope)
                    plan = {'accounts':[]} if current['enabled'] else run_product(scope, GmailProvider, plan=True)
                    if any(a['initializing'] or a['extended'] for a in plan['accounts']):
                        raise Notice('נדרשת סריקה עם תצוגה מקדימה לפני הפעלת התזמון. עברו לסריקת Gmail.')
                return task(scope, mode, data.get('time', '09:00'))
        previous, ticket = ticket, None
        if action == 'add':
            onboard(data)
            return {}
        if action == 'plan':
            if data['mode']=='delta':
                with operational_lock(scope.runtime):
                    kwargs, text = preview(data)
            else:
                kwargs, text = preview(data)
            ticket = (secrets.token_hex(16), time.monotonic(), kwargs)
            return dict(token=ticket[0], text=text)
        if action == 'execute':
            if not previous or previous[0]!=data.get('token') or time.monotonic()-previous[1]>300:
                raise Notice('יש להציג תכנית עדכנית לפני ההפעלה')
            data = previous[2]
        elif action not in ('manual','combined','verify','registry','registry-csv','recheck'):
            return tools_action(action,data)
        if action == 'manual' and (not isinstance(data.get('pdfs'),list) or not 1 <= len(data['pdfs']) <= 100):
            raise Notice('בחרו בין קובץ אחד למאה קבצים')
        if action == 'registry-csv' and not isinstance(data, bytes):
            raise Notice('בחרו קובץ CSV מקורי')
        job.update(busy=True, stages=[], seconds=None, outcome=None, verifying=data.get('account') if action == 'verify' else None,
                   run=secrets.token_hex(12), started=time.strftime('%H:%M:%S'),
                   stage='', detail='', retry='', mailbox='', lastEvent='', phase='תחילת הפעולה', log=[], result='', summary='')
        threading.Thread(target=work,args=(action,data),daemon=False).start()
        handed = True
        return job.copy()
    finally:
        if not handed:
            if action not in ('plan','folder','search','proposal','evidence','number-preview','duplicate-preview','receipt-edit-preview','receipt-edit-propose'):
                invalidate_views()
            gate.release()


class Request(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass

    def reply(self, obj, status=200, mime='application/json'):
        raw = obj if isinstance(obj,bytes) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control','no-store')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'")
        self.send_header('Content-Length',str(len(raw)))
        self.end_headers()
        try:
            self.wfile.write(raw)
        except ConnectionError:
            pass

    def do_GET(self):
        if self.headers.get('Host') == HOST:
            if self.path == '/health':
                return self.reply(instance)
            if self.path in ('/help/accounts.png','/help/scan.png','/help/submit.png'):
                return self.reply(safe_path(ROOT/self.path[1:]).read_bytes(),mime='image/png')
        if self.headers.get('Host') != HOST or self.path not in ('/', '/ui.js', '/icon.svg'):
            return self.reply({},404)
        if self.path == '/icon.svg':
            return self.reply((ROOT/'icon.svg').read_bytes(),mime='image/svg+xml')
        if self.path == '/':
            return self.reply((ROOT/'ui.html').read_bytes(),mime='text/html; charset=utf-8')
        self.reply((ROOT/'ui.js').read_bytes(),mime='text/javascript; charset=utf-8')

    def do_POST(self):
        upload = self.path == '/registry-csv'
        content_type = 'application/octet-stream' if upload else 'application/json'
        if (self.headers.get('Host') != HOST or self.headers.get('Origin') != ORIGIN or
                self.headers.get('X-Local') != key or self.headers.get('Content-Type')!=content_type):
            return self.reply({},403)
        try:
            size = int(self.headers['Content-Length'])
            if upload:
                if not 0 < size <= registry_sync.MAX_CSV_BYTES:
                    raise Notice('בחרו CSV עד 100 מגה בייט')
                raw = self.rfile.read(size)
                if len(raw) != size:
                    raise Notice('הקובץ לא התקבל במלואו')
                result = dispatch('registry-csv', raw)
            else:
                if not 0 < size <= 42_000_000:
                    raise Notice('בחרו קבצים עד 30 מגה בייט יחד')
                result = dispatch(self.path[1:],json.loads(self.rfile.read(size)))
        except DispatcherBusy as exc:
            return self.reply({'error':str(exc)}, 400)
        except Exception as exc:
            return self.reply({'error':explain(exc)},400)
        self.reply(result,mime='application/octet-stream' if isinstance(result,bytes) else 'application/json')


def healthy():
    from http.client import HTTPConnection
    conn = HTTPConnection('127.0.0.1', PORT, timeout=1)
    try:
        value = safe_path(location.SETTINGS/'instance').read_text('ascii')
        if not re.fullmatch('[a-f0-9]{64}',value):
            return False
        conn.request('GET','/health')
        response = conn.getresponse()
        return response.status == 200 and response.read(256) == json.dumps(value).encode()
    except Exception:
        return False
    finally:
        conn.close()


def show():
    print(ORIGIN,flush=True)
    if '--no-browser' not in sys.argv:
        launch = safe_path(location.SETTINGS/'launch').read_text('ascii')
        if not re.fullmatch('[a-f0-9]{64}',launch):
            raise Notice('פתחו מחדש את היישום דרך start.cmd')
        webbrowser.open(ORIGIN+'#'+launch)


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False
    allow_reuse_address = False
    def server_bind(self):
        import socket
        self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        super().server_bind()


def select_port():
    global PORT, HOST, ORIGIN
    config = safe_path(ROOT/'port.txt')
    try:
        value = config.read_text('utf-8-sig').strip() if config.exists() else '8765'
    except (OSError, UnicodeError):
        raise Notice('לא ניתן לקרוא את port.txt. שמרו אותו כקובץ טקסט UTF-8 עם מספר פורט יחיד') from None
    if not re.fullmatch('[0-9]{4,5}', value) or not 1024 <= int(value) <= 65535:
        raise Notice('כתבו ב־port.txt מספר יחיד בין 1024 ל־65535, למשל 8766')
    PORT = int(value)
    HOST = f'127.0.0.1:{PORT}'
    ORIGIN = 'http://' + HOST


def serve():
    from contextlib import ExitStack
    global scope
    os.chdir(ROOT)
    select_port()
    for suffix in ('PRIVATE_ROOT','REGISTRY_ROOT','PREVIOUS_ROOT'):
        os.environ.pop('DONATION_RECEIPTS_'+suffix,None)
    safe_path(location.SETTINGS).mkdir(parents=True,exist_ok=True)
    with ExitStack() as stack:
        try:
            stack.enter_context(file_lock(location.SETTINGS/'ui.lock'))
        except BlockingIOError:
            for _ in range(4):
                if healthy():
                    show()
                    return
                time.sleep(.25)
            raise Notice('התקנה זו כבר פועלת אך אינה מגיבה בפורט שהוגדר. בדקו אם שיניתם את port.txt בזמן העבודה. המתינו ונסו שוב. אין לסגור סריקה פעילה')
        base = location.resolve()
        if base:
            scope = UserScope.open('local',base)
            scope.require()
            if base == ROOT:
                scope.runtime.mkdir(parents=True,exist_ok=True)
                stack.enter_context(file_lock(scope.runtime/'.web.lock'))
        try:
            server = stack.enter_context(LocalServer(('127.0.0.1',PORT),Request))
        except OSError:
            raise Notice(f'פורט {PORT} תפוס או חסום. בחרו פורט פנוי אחר בקובץ port.txt ליד start.cmd בתיקייה {ROOT} והפעילו שוב. אין צורך לסגור התקנה אחרת')
        atomic_bytes(location.SETTINGS/'launch',key.encode('ascii'))
        atomic_bytes(location.SETTINGS/'instance', instance.encode('ascii'))
        show()
        try:
            server.serve_forever()
        finally:
            # Hold the instance lock until every in-flight worker has finished.
            server.server_close()
            with gate:
                pass


if __name__ == '__main__':
    try:
        serve()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(str(exc) if isinstance(exc,(Notice,location.LocationError)) else
              'לא ניתן לפתוח את היישום. בדקו את תיקיית הנתונים וההרשאות. אם פעולה אחרת מתבצעת, המתינו לסיומה')
        sys.exit(1)
