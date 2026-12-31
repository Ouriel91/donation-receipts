"""Synthetic source and dispatcher regressions for published receipt corrections."""
from pathlib import Path
from decimal import Decimal

import pymupdf
import pytest

from test_review_phase3 import scope, NUMBER, NAME, evidence
import web_ui
from src.hebrew_text_normalizer import normalize_hebrew_text
from src.pdf_text_extractor import extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes
from src.receipt_metadata_extractor import extract_metadata
from src.receipt_summary import _extract_row
from src.combined_report import run_combined
from src.sync import publish


def pdf(path, *lines):
    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as document:
        page = document.new_page()
        writer = pymupdf.TextWriter(page.rect)
        for index, line in enumerate(lines):
            writer.append((30, 50 + index * 25), line)
        writer.write_text(page)
        document.save(path)


def receipt(path, *lines, number='73105', date='17/02/2023'):
    pdf(path, NAME, f'ע.ר. {NUMBER}', f"תרומה - מס' קבלה : {number}",
        f'תאריך {date}', *lines)


@pytest.mark.parametrize('quantity,total', [(1, 500), (2, 760)])
@pytest.mark.parametrize('visual', [False, True])
def test_quantity_total_readers(tmp_path, quantity, total, visual):
    lines = [f'סה"כ {quantity} פריטים', f'סכום התרומה {total}.00 ש"ח']
    if visual:
        lines = [f'{quantity} םיטירפ כ"הס', f'{total}.00 ח"ש המורתה םוכס']
    path = tmp_path / 'sample.pdf'
    receipt(path, *lines)
    for reader in (extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes):
        text = reader(path.read_bytes())
        meta = extract_metadata(normalize_hebrew_text(text), path, text)
        assert Decimal(meta.amount) == total
    assert Decimal(_extract_row(path, 'box', None, 2023).amount) == total


def publish_year(scope, monkeypatch, year=2023):
    monkeypatch.setattr('src.sync.LiveSection46.prepare', lambda *a, **kw: None)
    publish(scope.receipts, scope.reports, scope.accounts, 'box', year, scope.runtime,
            full_report=True, public_registry=scope.registry, user=scope.user,
            identity_scope=scope.identity_scope('box'))
    run_combined(scope, year)
    web_ui.invalidate_views()
    return web_ui.snapshot(year)


@pytest.mark.parametrize('decision', ['fill-archive', 'fill-distinct'])
def test_asymmetric_source_pair(scope, monkeypatch, decision):
    folder = scope.receipts / 'box' / '2023' / '02_February'
    missing, known = folder / 'missing.pdf', folder / 'known.pdf'
    receipt(missing, 'סה"כ ₪500.00', 'מסמך ראשון')
    receipt(known, 'סה"כ ₪500.00', 'מסמך שני')
    def older_read(path, *args, **kwargs):
        result = _extract_row(path, *args, **kwargs)
        if path == missing:
            result.receipt_number = ''
        return result
    with monkeypatch.context() as older:
        older.setattr('src.sync_state._extract_row', older_read)
        view = publish_year(scope, older)
    assert sorted(row['receipt'] for row in view['rows']) == ['', '73105']
    selected = next(row for row in view['rows'] if not row['receipt'])
    req = dict(account='box', year=2023, focus=selected['sources'][0][1])
    plan = web_ui.dispatch('duplicate-preview', req)
    pair, = plan.get('candidates', [])
    focused = web_ui.dispatch('duplicate-preview', dict(req, candidateOnly=True))
    assert focused['removed'] == 0 and focused['candidates'] == [pair]
    assert pair['number'] == '73105'
    assert len(pair['hashes']) == 2
    alerts = [r for r in view['review'] if r[1] == 'possible_duplicate']
    assert alerts and selected['id'] in alerts[0][-1]['ids']
    request = dict(id=selected['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    proposed = web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields={'receipt_number':'73105'}))
    assert proposed['comparison']['number'] == pair['number'] and proposed['comparison']['hashes'] == pair['hashes']
    approval = web_ui.dispatch('duplicate-preview', dict(req, candidate=pair['token'], decision=decision))
    from src.user_scope import annual_report
    report = annual_report(scope.reports, 'box', 2023)
    original = report.read_bytes()
    raw = missing.read_bytes()
    missing.write_bytes(raw + b'changed')
    with pytest.raises(web_ui.Notice):
        web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision=decision, approval=approval['approval']))
    assert report.read_bytes() == original
    missing.write_bytes(raw)
    web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision=decision, approval=approval['approval']))
    refreshed = web_ui.snapshot(2023)
    assert len(refreshed['rows']) == (1 if decision == 'fill-archive' else 2)
    assert not any(r[1] == 'possible_duplicate' for r in refreshed['review'])
    assert all(r['receipt'] == '73105' for r in refreshed['rows'])
    assert len(publish_year(scope, monkeypatch)['rows']) == len(refreshed['rows'])


def test_healthy_amount_correction(scope, monkeypatch):
    path = scope.receipts / 'box' / '2023' / '02_February' / 'sample.pdf'
    receipt(path, 'סה"כ 1 פריטים', 'סכום התרומה 500.00 ש"ח')
    def old_amount(source, *args, **kwargs):
        result = _extract_row(source, *args, **kwargs)
        result.amount = '1'
        result.payment_total_verified = result.explicit_amount_verified = False
        return result
    with monkeypatch.context() as old:
        old.setattr('src.sync_state._extract_row', old_amount)
        view = publish_year(scope, old)
    row, = view['rows']
    assert row['money'] == 1
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    from src.user_scope import annual_report
    account_book = annual_report(scope.reports, 'box', 2023)
    original_book = account_book.read_bytes()
    original_pdf = path.read_bytes()
    from src.historical_review import installation
    group, = installation(scope)
    assert group['counts']['verified_total_differs'] == 1
    assert account_book.read_bytes() == original_book and path.read_bytes() == original_pdf
    offer = web_ui.dispatch('receipt-edit-preview', request)
    assert offer['current']['amount'] == '1' and offer['sources'][0]['fields']['amount'] == '500'
    assert offer['editable']
    proposed = web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields={'amount':'500'}))
    assert account_book.read_bytes() == original_book  # Cancel before confirmation.
    path.write_bytes(original_pdf + b'changed')
    with pytest.raises(web_ui.Notice):
        web_ui.dispatch('receipt-edit-save', dict(request, token=offer['token'], fields={'amount':'500'}, approval=proposed['approval']))
    assert account_book.read_bytes() == original_book
    path.write_bytes(original_pdf)
    result = web_ui.dispatch('receipt-edit-save', dict(request, token=offer['token'], fields={'amount':'500'}, approval=proposed['approval']))
    assert result['snapshot']
    refreshed = web_ui.snapshot(2023)
    assert refreshed['total'] == 500
    assert refreshed['rows'][0]['manualFields'] == ['amount']
    assert publish_year(scope, monkeypatch)['total'] == 500
    row, = web_ui.snapshot(2023)['rows']
    request = dict(id=row['id'], year=2023, revision=web_ui.snapshot(2023)['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    proposal = web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields={'receipt_number':'A-73105'}))
    web_ui.dispatch('receipt-edit-save', dict(request, token=offer['token'], fields={'receipt_number':'A-73105'}, approval=proposal['approval']))
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    from src.delta_sync import run_delta
    provider = MagicMock()
    provider.account_dir = scope.account('box')
    provider.fetch_emails.return_value = []
    for _ in range(2):
        run_delta(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts, reports_dir=scope.reports,
                  manifest_path=scope.manifest, account='box', root=scope.runtime, public_registry=scope.registry,
                  user=scope.user, identity_scope=scope.identity_scope('box'), now=datetime(2026,12,31,tzinfo=timezone.utc), year=2023)
        run_combined(scope, 2023)
        assert publish_year(scope, monkeypatch)['total'] == 500
        row, = web_ui.snapshot(2023)['rows']
        assert row['receipt'] == 'A-73105' and row['manualFields'] == ['amount','receipt_number']
    assert path.read_bytes() == original_pdf


@pytest.mark.parametrize('day,expected_year', [('2023-03-17', 2023), ('2024-01-17', 2024)])
def test_date_and_org_edit(scope, monkeypatch, day, expected_year):
    path = scope.receipts / 'box' / '2023' / '02_February' / 'sample.pdf'
    receipt(path, 'סה"כ ₪150.00')
    view = publish_year(scope, monkeypatch)
    row, = view['rows']
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    fields = {'receipt_date':day, 'organization_name':'ארגון אחר', 'registration_number':'580123450'}
    proposed = web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields=fields))
    assert proposed['targetYear'] == expected_year
    result = web_ui.dispatch('receipt-edit-save', dict(request, token=offer['token'], fields=fields, approval=proposed['approval']))
    assert result['targetYear'] == expected_year
    if expected_year != 2023:
        assert web_ui.snapshot(2023)['total'] == 0
    after = web_ui.snapshot(expected_year)
    row, = after['rows']
    assert row['iso'] == day and row['number'] == '580123450'
    assert row['manualFields'] == ['organization_name', 'receipt_date', 'registration_number']
    assert not row['eligible']
    assert publish_year(scope, monkeypatch, expected_year)['total'] == 150


@pytest.mark.parametrize('lines,expected', [
    (['כמות מחיר סה"כ', '1 ₪150.00 ₪150.00', '2 ₪175.00 ₪350.00', 'סה"כ ₪500.00'], '500'),
    (['תומכ ריחמ כ"הס', '1 ₪150.00 ₪150.00', '2 ₪175.00 ₪350.00', '500.00 ₪ כ"הס'], '500'),
    (['סה"כ ₪1.00'], '1'),
    (['סה"כ ₪100.00', 'סה"כ ₪200.00'], ''),
    (['כמות מחיר סה"כ', '1 ₪125.00 ₪125.00', '2 ₪40.00 ₪80.00'], ''),
])
def test_amount_table_evidence(tmp_path, lines, expected):
    path = tmp_path / 'sample.pdf'
    receipt(path, *lines)
    for read in (extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes):
        text = read(path.read_bytes())
        parsed = extract_metadata(normalize_hebrew_text(text), path, text)
        assert (Decimal(parsed.amount) if parsed.amount else '') == (Decimal(expected) if expected else '')
    actual = _extract_row(path, 'box', None, 2023)
    assert (Decimal(actual.amount) if actual.amount else '') == (Decimal(expected) if expected else '')
    assert actual.receipt_number == '73105'


def test_quantity_actual_full_delta_manual(scope, monkeypatch):
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    from tests.test_sync import mail
    from src.delta_sync import run_delta
    from src.manual_receipts import run_manual
    from src.user_scope import annual_report
    scope.configure('second', 'second@example.invalid')
    now = datetime(2027, 1, 1, 10, tzinfo=timezone.utc)
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)
    monkeypatch.setattr('src.sync_state.datetime', Clock)
    monkeypatch.setattr('src.sync.LiveSection46.prepare', lambda *a, **kw: None)
    monkeypatch.setattr('src.delta_sync.LiveSection46.prepare', lambda *a, **kw: None)
    path = scope.receipts / 'box' / '2026' / '12_December' / 'original.pdf'
    receipt(path, 'סה"כ ₪1.00', number='73101', date='31/12/2026')
    publish_year(scope, monkeypatch, 2026)
    assert web_ui.snapshot(2026)['total'] == 1
    assert web_ui.snapshot(2027)['total'] == 0
    provider = MagicMock()
    provider.account_dir = scope.account('box')
    incoming = scope.project / 'synthetic.pdf'
    receipt(incoming, 'סה"כ 2 פריטים', 'סכום התרומה 760.00 ש"ח', number='73102', date='01/01/2027')
    mail(provider, incoming.read_bytes(), 'new', date='2027-01-01')
    args = dict(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts, reports_dir=scope.reports,
                manifest_path=scope.manifest, account='box', root=scope.runtime, public_registry=scope.registry,
                user=scope.user, identity_scope=scope.identity_scope('box'), now=now, year=None)
    run_delta(**args)
    run_combined(scope, 2027)
    assert web_ui.snapshot(2027)['total'] == 760
    late = scope.project / 'late.pdf'
    receipt(late, 'סה"כ ₪90.00', number='73103', date='30/12/2026')
    mail(provider, late.read_bytes(), 'late', date='2027-01-01')
    run_delta(**args)
    run_combined(scope, 2026)
    assert web_ui.snapshot(2026)['total'] == 91
    other = scope.receipts / 'second' / '2027' / '01_January' / 'sample.pdf'
    receipt(other, 'סה"כ ₪15.00', number='73104', date='01/01/2027')
    publish(scope.receipts, scope.reports, scope.accounts, 'second', 2027, scope.runtime,
            full_report=True, public_registry=scope.registry, user=scope.user,
            identity_scope=scope.identity_scope('second'))
    manual = scope.receipts / 'manual' / 'inbox' / 'sample.pdf'
    receipt(manual, 'סה"כ 1 פריטים', 'סכום התרומה 500.00 ש"ח', number='73106', date='01/01/2027')
    run_manual(scope, 2027)
    run_combined(scope, 2027)
    assert web_ui.snapshot(2027)['total'] == 1275
    assert all(annual_report(scope.reports, account, 2027).is_file() for account in ('box','second','manual','combined'))
    assert publish_year(scope, monkeypatch, 2027)['total'] == 1275
    manual_row = next(r for r in web_ui.snapshot(2027)['rows'] if r['source'] == 'manual')
    request = dict(id=manual_row['id'], year=2027, revision=web_ui.snapshot(2027)['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    proposed = web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields={'amount':'480'}))
    web_ui.dispatch('receipt-edit-save', dict(request, token=offer['token'], fields={'amount':'480'}, approval=proposed['approval']))
    run_manual(scope, 2027)
    run_combined(scope, 2027)
    assert web_ui.snapshot(2027)['total'] == 1255
    assert web_ui.snapshot(2026)['total'] == 91


def test_interrupted_edit_recovers_matched_snapshot(scope, monkeypatch):
    import json
    from src.sync_state import digest
    from src.user_scope import annual_report
    path = scope.receipts / 'box' / '2023' / '02_February' / 'sample.pdf'
    receipt(path, 'סה"כ ₪150.00')
    view = publish_year(scope, monkeypatch)
    row, = view['rows']
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    fields = {'amount':'500'}
    proposal = web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields=fields))
    with monkeypatch.context() as interrupted:
        interrupted.setattr('src.combined_report.run_combined', lambda *a, **kw: {'combined_pending':1})
        with pytest.raises(web_ui.Notice, match='גיבוי'):
            web_ui.dispatch('receipt-edit-save', dict(request, token=offer['token'], fields=fields, approval=proposal['approval']))
    marker = scope.runtime / 'delta-repair-pending.json'
    assert marker.is_file() and not web_ui.dispatch('view', {'year':2023})['publishedSnapshotMatches']
    backup = scope.runtime / 'report-backups' / 'delta' / json.loads(marker.read_bytes())['snapshot']
    manifest = json.loads((backup/'snapshot.json').read_bytes())
    for relative, sha in manifest['files'].items():
        restore = scope.project / relative
        if sha is None:
            restore.unlink(missing_ok=True)
        else:
            contents = (backup/relative).read_bytes()
            assert digest(contents) == sha
            restore.write_bytes(contents)
    marker.unlink()
    assert web_ui.snapshot(2023)['total'] == 150
    assert web_ui.dispatch('view', {'year':2023})['publishedSnapshotMatches']


def test_verified_extracted_correction_is_distinct_from_manual(scope, monkeypatch):
    path = scope.receipts / 'box' / '2023' / '02_February' / 'sample.pdf'
    receipt(path, 'סה"כ ₪150.00')
    def old_read(source, *args, **kwargs):
        result = _extract_row(source, *args, **kwargs)
        result.receipt_number = ''
        return result
    with monkeypatch.context() as old:
        old.setattr('src.sync_state._extract_row', old_read)
        view = publish_year(scope, old)
    row, = view['rows']
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    assert 'receipt_number' in offer['sources'][0]['verified']
    payload = dict(request, token=offer['token'], fields={'receipt_number':'73105'}, verifiedFields=['receipt_number'])
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    corrected, = web_ui.snapshot(2023)['rows']
    assert corrected['receipt'] == '73105' and not corrected['manualFields']
    from src.delta_sync import _publication_catalog
    from src.sync_state import receipt_corrections
    item, = _publication_catalog(scope.runtime, 'box')[1]['documents'].values()
    assert receipt_corrections(item)['receipt_number']['origin'] == 'verified_extraction'


def test_reporting_revalidated_after_donor_edit(scope, monkeypatch):
    path = scope.receipts / 'box' / '2026' / '02_February' / 'sample.pdf'
    receipt(path, 'סה"כ ₪150.00', 'אישור דיווח: 123456', date='17/02/2026')
    view = publish_year(scope, monkeypatch, 2026)
    row, = view['rows']
    request = dict(id=row['id'], year=2026, revision=view['revision'])
    web_ui.dispatch('finding', dict(request, portal='verified', version=0))
    assert web_ui.snapshot(2026)['rows'][0]['finding']['verified']
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'donor_name':'תורם סינתטי'})
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    corrected, = web_ui.snapshot(2026)['rows']
    assert corrected['finding']['changed'] and not corrected['finding']['verified']
    assert 'donor_name' in corrected['manualFields']



def test_multisource_edit(scope, monkeypatch):
    test_asymmetric_source_pair(scope, monkeypatch, 'fill-archive')
    view = web_ui.snapshot(2023)
    row, = view['rows']
    assert len(row['sources'][0][2].split(',')) == 2
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    assert len(offer['sources']) == 2
    payload = dict(request, token=offer['token'], fields={'amount':'520'})
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    assert publish_year(scope, monkeypatch)['total'] == 520
    assert len(web_ui.snapshot(2023)['rows']) == 1


def test_previous_eligibility_recheck(scope, monkeypatch):
    path = scope.receipts / 'box' / '2023' / '02_February' / 'sample.pdf'
    receipt(path, 'סה"כ ₪150.00')
    publish_year(scope, monkeypatch)
    web_ui.dispatch('import-proof', evidence())
    view = web_ui.snapshot(2023)
    row, = view['rows']
    assert row['eligible']
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    amount = dict(request, token=offer['token'], fields={'amount':'500'})
    proposed = web_ui.dispatch('receipt-edit-propose', amount)
    web_ui.dispatch('receipt-edit-save', dict(amount, approval=proposed['approval']))
    view = web_ui.snapshot(2023)
    row, = view['rows']
    assert row['eligible'] and row['money'] == view['approved'] == view['creditInfo']['basis'] == 500
    package = web_ui.dispatch('package', dict(year=2023, revision=view['revision'], selection=[row['id']]))
    assert package['total'] == 500 and package['count'] == 1
    from openpyxl import load_workbook
    book = load_workbook(Path(package['path']) / 'combined-2023.xlsx')
    try:
        assert book.active.cell(2, 5).value == 500
        assert book.active.cell(3, 5).value == 500
    finally:
        book.close()
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'receipt_date':'2025-01-17'})
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    view = web_ui.snapshot(2025)
    row, = view['rows']
    assert not row['eligible'] and row['eligibility'] == 'unknown'
    assert web_ui.snapshot(2023)['total'] == 0


def test_unrelated_edit_pending_pair(scope, monkeypatch):
    folder = scope.receipts / 'box' / '2023' / '02_February'
    missing, known, other = folder / 'missing.pdf', folder / 'known.pdf', folder / 'other.pdf'
    receipt(missing, 'סה"כ ₪500.00', 'מסמך ראשון')
    receipt(known, 'סה"כ ₪500.00', 'מסמך שני')
    receipt(other, 'סה"כ ₪90.00', number='73107', date='18/02/2023')
    def older_read(path, *args, **kwargs):
        result = _extract_row(path, *args, **kwargs)
        if path == missing:
            result.receipt_number = ''
        return result
    with monkeypatch.context() as old:
        old.setattr('src.sync_state._extract_row', older_read)
        view = publish_year(scope, old)
    row = next(r for r in view['rows'] if r['receipt'] == '73107')
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'amount':'110'})
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    assert not proposal['possibleDuplicates']
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    after = web_ui.snapshot(2023)
    assert after['total'] == 1110 and len(after['rows']) == 3
    assert sum(r[1] == 'possible_duplicate' for r in after['review']) == 1
