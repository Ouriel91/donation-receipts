"""Synthetic source and dispatcher regressions for published receipt corrections."""
from pathlib import Path
from decimal import Decimal

import pymupdf
import pytest

from test_review_phase3 import scope, NUMBER, NAME, evidence
import web_ui
# Import consumers before patching the shared extractor so lazy imports cannot
# retain a previous test's source-specific mock.
from src import historical_review, published_edit, sync_state, delta_sync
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


def test_delta_published_recheck_edit(scope, monkeypatch):
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    from tests.test_sync import mail
    from src.delta_sync import run_delta, read_state
    monkeypatch.setattr('src.delta_sync.LiveSection46.prepare', lambda *a, **kw: None)
    provider = MagicMock()
    provider.account_dir = scope.account('box')
    incoming = scope.project / 'synthetic.pdf'
    receipt(incoming, 'סה"כ ₪500.00', date='17/02/2026')
    mail(provider, incoming.read_bytes(), 'first', date='2026-02-17')
    args = dict(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts,
                reports_dir=scope.reports, manifest_path=scope.manifest, account='box',
                root=scope.runtime, public_registry=scope.registry, user=scope.user,
                identity_scope=scope.identity_scope('box'), now=datetime(2026, 2, 18, tzinfo=timezone.utc), year=2026)
    run_delta(**args)
    run_combined(scope, 2026)
    queued, = read_state(scope.runtime / 'delta-box.json', 'box')['documents'].values()
    assert queued['stage'] == 'published_recheck'
    view = web_ui.snapshot(2026)
    row, = view['rows']
    request = dict(id=row['id'], year=2026, revision=view['revision'])
    from src.private_runtime import atomic_json
    queue_path = scope.runtime / 'delta-box.json'
    queue_before = queue_path.read_bytes()
    for stage in ('extracted', 'validated', 'review', 'review_not_donation', 'legacy_published'):
        queue = read_state(queue_path, 'box')
        next(iter(queue['documents'].values()))['stage'] = stage
        atomic_json(queue_path, queue)
        with pytest.raises(web_ui.Notice):
            web_ui.dispatch('receipt-edit-preview', request)
    queue_path.write_bytes(queue_before)
    offer = web_ui.dispatch('receipt-edit-preview', request)
    fields = {'receipt_number': 'A-73105'}
    proposed = web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields=fields))
    web_ui.dispatch('receipt-edit-save', dict(request, token=offer['token'], fields=fields, approval=proposed['approval']))
    assert publish_year(scope, monkeypatch, 2026)['rows'][0]['receipt'] == 'A-73105'
    run_delta(**args)
    run_combined(scope, 2026)
    assert web_ui.snapshot(2026)['rows'][0]['receipt'] == 'A-73105'


@pytest.mark.parametrize('decision', ['fill-archive', 'fill-distinct'])
@pytest.mark.parametrize('complete_number', [False, True])
@pytest.mark.parametrize('persistent_error', [None, '1', '2', ''], ids=['recovered', 'unchanged', 'changed', 'missing'])
def test_corrected_duplicate_review(scope, monkeypatch, decision, complete_number, persistent_error):
    folder = scope.receipts / 'box' / '2023' / '02_February'
    first, second = folder / 'first.pdf', folder / 'second.pdf'
    receipt(first, 'סה"כ ₪500.00', 'מסמך ראשון')
    receipt(second, 'סה"כ ₪500.00', 'מסמך שני')
    def old_read(path, *args, **kwargs):
        meta = _extract_row(path, *args, **kwargs)
        if path == first:
            meta.amount = '1'
            meta.explicit_amount_verified = meta.payment_total_verified = False
            if complete_number:
                meta.receipt_number = ''
        return meta
    with monkeypatch.context() as old:
        old.setattr('src.sync_state._extract_row', old_read)
        view = publish_year(scope, old)
    assert view['total'] == 501
    if persistent_error is not None:
        def fresh_read(path, *args, **kwargs):
            meta = old_read(path, *args, **kwargs)
            if path == first:
                meta.amount = persistent_error
            return meta
        for module in ('receipt_summary', 'published_edit', 'historical_review', 'sync_state', 'delta_sync'):
            monkeypatch.setattr(f'src.{module}._extract_row', fresh_read)
    row = next(r for r in view['rows'] if r['money'] == 1)
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    fields = {'amount': '500'}
    if complete_number:
        fields['receipt_number'] = '73105'
    payload = dict(request, token=offer['token'], fields=fields, verifiedFields=list(fields) if complete_number and persistent_error is None else [])
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    assert proposal['possibleDuplicates']
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    view = web_ui.snapshot(2023)
    assert view['total'] == 1000
    assert any(r[1] == 'possible_duplicate' for r in view['review'])
    req = dict(account='box', year=2023, focus=row['sources'][0][1], candidateOnly=True)
    plan = web_ui.dispatch('duplicate-preview', req)
    pair, = plan.get('candidates', [])
    assert pair['survivor'][-1] == '500'
    assert pair['origin'] == 'manual_confirmation'
    if persistent_error is not None:
        source = next(e for e in pair['evidence'] if e['extracted']['amount'] == persistent_error)
        assert source['differences']['amount'] == {'extracted':persistent_error, 'confirmed':'500'}
        assert source['amount_confirmed'] and not source['amount_verified']
    from src.user_scope import annual_report
    from src.delta_sync import _publication_catalog, managed_rows, run_delta
    from src.sync_state import receipt_corrections
    from src.sync_workbook import load, metadata
    from contextlib import closing
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    book_path = annual_report(scope.reports, 'box', 2023)
    before = book_path.read_bytes()
    originals = {path: path.read_bytes() for path in (first, second)}
    approval = web_ui.dispatch('duplicate-preview', dict(req, candidate=pair['token'], decision=decision))
    assert web_ui.snapshot(2023)['total'] == 1000 and book_path.read_bytes() == before
    first.write_bytes(originals[first] + b'changed')
    with pytest.raises(web_ui.Notice):
        web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision=decision, approval=approval['approval']))
    assert book_path.read_bytes() == before
    first.write_bytes(originals[first])
    web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision=decision, approval=approval['approval']))
    expected = 500 if decision == 'fill-archive' else 1000
    provider = MagicMock()
    provider.account_dir = scope.account('box')
    provider.fetch_emails.return_value = []
    for _ in range(2):
        after = publish_year(scope, monkeypatch)
        assert after['total'] == expected
        run_delta(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts, reports_dir=scope.reports,
                  manifest_path=scope.manifest, account='box', root=scope.runtime, public_registry=scope.registry,
                  user=scope.user, identity_scope=scope.identity_scope('box'), now=datetime(2026,12,31,tzinfo=timezone.utc), year=2023)
        run_combined(scope, 2023)
        after = web_ui.snapshot(2023)
        assert after['total'] == expected and not any(r[1] == 'possible_duplicate' for r in after['review'])
        with closing(load(book_path)) as wb:
            entries, rows = managed_rows(wb)
            assert sum(Decimal(metadata(*location).amount) for location in rows.values()) == expected
            assert sum(len(entry['documents']) for entry in entries.values()) == 2
        catalog = _publication_catalog(scope.runtime, 'box')[1]
        from src.sync_state import digest
        corrected = catalog['documents'][digest(originals[first])]
        assert receipt_corrections(corrected)['amount']['after'] == '500'
        resolution = [event for event in corrected['review_history'] if event.get('origin') == 'manual_confirmation']
        assert len(resolution) == 1 and resolution[0]['action'] == ('fill-archive' if decision == 'fill-archive' else 'distinct')
        if persistent_error is not None:
            assert receipt_corrections(corrected)['amount']['origin'] == 'manual_entry'
    assert all(path.read_bytes() == raw for path, raw in originals.items())
    if complete_number:
        web_ui.dispatch('import-proof', evidence())
        view = web_ui.snapshot(2023)
        assert view['approved'] == view['creditInfo']['basis'] == expected
        package = web_ui.dispatch('package', dict(year=2023, revision=view['revision'], selection=[r['id'] for r in view['rows']]))
        assert package['total'] == expected and package['count'] == (1 if decision == 'fill-archive' else 2)


@pytest.mark.parametrize('visual', [False, True])
@pytest.mark.parametrize('qualifier', ['מצטבר ', 'מתחילת השנה ', 'שנה קודמת '])
def test_current_and_cumulative_totals(tmp_path, visual, qualifier):
    lines = ['סכום התרומה 100.00 ש"ח', f'סה"כ תרומות {qualifier}1200.00 ש"ח']
    if visual:
        lines = ['100.00 ח"ש המורתה םוכס', f'1200.00 ח"ש {qualifier[::-1].strip()} תומורת כ"הס']
    path = tmp_path / 'sample.pdf'
    receipt(path, *lines)
    for reader in (extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes):
        text = reader(path.read_bytes())
        meta = extract_metadata(normalize_hebrew_text(text), path, text)
        assert Decimal(meta.amount) == 100
        assert meta.explicit_amount_verified


@pytest.mark.parametrize('excluded', [False, True])
def test_cross_account_manual_exclusion(scope, monkeypatch, excluded):
    from src.manual_receipts import run_manual
    from src.manual_exclusion import record_exclusion
    from src.sync_state import digest
    path = scope.receipts / 'box' / '2023' / '02_February' / 'first.pdf'
    receipt(path, 'סה"כ ₪1.00', number='73106')
    publish_year(scope, monkeypatch)
    manual = scope.receipts / 'manual' / 'inbox' / 'second.pdf'
    receipt(manual, 'סה"כ ₪500.00')
    sha = digest(manual.read_bytes())
    run_manual(scope, 2023)
    if excluded:
        record_exclusion(scope, 2023, sha, True, 'Synthetic exclusion')
    run_combined(scope, 2023)
    web_ui.invalidate_views()
    view = web_ui.snapshot(2023)
    row = next(r for r in view['rows'] if r['source'] == 'box')
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'amount':'500', 'receipt_number':'73105'})
    if excluded:
        assert web_ui.dispatch('receipt-edit-propose', payload)['possibleDuplicates'] == []
    else:
        with pytest.raises(web_ui.Notice):
            web_ui.dispatch('receipt-edit-propose', payload)


def test_cross_year_known_combined_blocker(scope, monkeypatch):
    from src.user_scope import annual_report
    from openpyxl import Workbook
    path = scope.receipts / 'box' / '2023' / '02_February' / 'first.pdf'
    receipt(path, 'סה"כ ₪150.00')
    view = publish_year(scope, monkeypatch)
    target = annual_report(scope.reports, 'combined', 2024)
    target.parent.mkdir(parents=True, exist_ok=True)
    from contextlib import closing
    with closing(Workbook()) as book:
        book.save(target)
    source = annual_report(scope.reports, 'box', 2023)
    catalog = scope.runtime / 'sync-box.json'
    before = [p.read_bytes() for p in (source, catalog, target)]
    row, = view['rows']
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'receipt_date': '2024-01-17'})
    with pytest.raises(web_ui.Notice):
        proposal = web_ui.dispatch('receipt-edit-propose', payload)
        web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    assert [p.read_bytes() for p in (source, catalog, target)] == before
    assert not (scope.runtime / 'delta-repair-pending.json').exists()


def test_cross_account_confirmed_distinct(scope, monkeypatch):
    test_asymmetric_source_pair(scope, monkeypatch, 'fill-distinct')
    scope.configure('second', 'second@example.invalid')
    path = scope.receipts / 'second' / '2023' / '02_February' / 'sample.pdf'
    receipt(path, 'סה"כ ₪1.00', number='73106')
    publish(scope.receipts, scope.reports, scope.accounts, 'second', 2023, scope.runtime,
            full_report=True, public_registry=scope.registry, user=scope.user,
            identity_scope=scope.identity_scope('second'))
    run_combined(scope, 2023)
    web_ui.invalidate_views()
    view = web_ui.snapshot(2023)
    row = next(r for r in view['rows'] if r['source'] == 'second')
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'amount':'500', 'receipt_number':'73105'})
    with pytest.raises(web_ui.Notice):
        web_ui.dispatch('receipt-edit-propose', payload)
    assert web_ui.snapshot(2023)['total'] == 1001


@pytest.mark.parametrize('lines', [
    ['סה"כ תרומות מצטבר 1200.00 ש"ח'],
    ['סה"כ', 'תרומות מצטבר', '1200.00 ש"ח'],
    ['סכום התרומה 100.00 ש"ח', 'סה"כ ₪200.00', 'סה"כ תרומות 1200.00 ש"ח'],
    ['סכום התרומה 100.00 ש"ח', 'סה"כ תרומות 1200.00 ש"ח'],
])
def test_cumulative_without_unambiguous_current_total(tmp_path, lines):
    path = tmp_path / 'sample.pdf'
    receipt(path, *lines)
    for reader in (extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes):
        text = reader(path.read_bytes())
        meta = extract_metadata(normalize_hebrew_text(text), path, text)
        assert not meta.amount and not meta.explicit_amount_verified
    assert not _extract_row(path, 'box', None, 2023).amount


def test_delta_recheck_corrected_duplicate(scope, monkeypatch):
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    from tests.test_sync import mail
    from src.delta_sync import run_delta, read_state
    from src.sync_state import digest
    monkeypatch.setattr('src.delta_sync.LiveSection46.prepare', lambda *a, **kw: None)
    provider = MagicMock()
    provider.account_dir = scope.account('box')
    first, second = scope.project / 'first.pdf', scope.project / 'second.pdf'
    receipt(first, 'סה"כ ₪500.00', 'מסמך ראשון', date='17/02/2026')
    receipt(second, 'סה"כ ₪500.00', 'מסמך שני', date='17/02/2026')
    first_sha = digest(first.read_bytes())
    def old_read(path, *args, **kwargs):
        meta = _extract_row(path, *args, **kwargs)
        if digest(path.read_bytes()) == first_sha:
            meta.receipt_number = ''
            meta.amount = '1'
            meta.explicit_amount_verified = meta.payment_total_verified = False
        return meta
    args = dict(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts,
                reports_dir=scope.reports, manifest_path=scope.manifest, account='box',
                root=scope.runtime, public_registry=scope.registry, user=scope.user,
                identity_scope=scope.identity_scope('box'), now=datetime(2026, 2, 18, tzinfo=timezone.utc), year=2026)
    with monkeypatch.context() as old:
        old.setattr('src.delta_sync._extract_row', old_read)
        old.setattr('src.sync_state._extract_row', old_read)
        for index, path in enumerate((first, second)):
            mail(provider, path.read_bytes(), str(index), date='2026-02-17')
            run_delta(**args)
    run_combined(scope, 2026)
    queue_path = scope.runtime / 'delta-box.json'
    assert set(d['stage'] for d in read_state(queue_path, 'box')['documents'].values()) == {'published_recheck'}
    view = web_ui.snapshot(2026)
    assert view['total'] == 501
    row = next(r for r in view['rows'] if not r['receipt'])
    request = dict(id=row['id'], year=2026, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'amount':'500', 'receipt_number':'73105'})
    proposed = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposed['approval']))
    req = dict(account='box', year=2026, focus=row['sources'][0][1], candidateOnly=True)
    pair, = web_ui.dispatch('duplicate-preview', req)['candidates']
    approval = web_ui.dispatch('duplicate-preview', dict(req, candidate=pair['token'], decision='fill-archive'))
    web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision='fill-archive', approval=approval['approval']))
    assert publish_year(scope, monkeypatch, 2026)['total'] == 500
    run_delta(**args)
    run_combined(scope, 2026)
    assert web_ui.snapshot(2026)['total'] == 500
    docs = read_state(queue_path, 'box')['documents']
    assert len({d['logical_id'] for d in docs.values()}) == 1
    assert docs[first_sha]['donation_amount_override'] == '500'


@pytest.mark.parametrize('compatible', [False, True])
def test_date_correction_duplicate_evidence(scope, monkeypatch, compatible):
    folder = scope.receipts / 'box' / '2023' / '02_February'
    first, second = folder / 'first.pdf', folder / 'second.pdf'
    receipt(first, 'סה"כ ₪500.00', 'מסמך ראשון', date='17/02/2023' if compatible else '19/02/2023')
    receipt(second, 'סה"כ ₪500.00', 'מסמך שני')
    def old_read(path, *args, **kwargs):
        meta = _extract_row(path, *args, **kwargs)
        if path == first:
            meta.receipt_date = '18/02/2023'
        return meta
    with monkeypatch.context() as old:
        old.setattr('src.sync_state._extract_row', old_read)
        view = publish_year(scope, old)
    assert view['total'] == 1000
    row = next(r for r in view['rows'] if r['iso'] == '2023-02-18')
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'receipt_date':'2023-02-17'})
    proposed = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposed['approval']))
    req = dict(account='box', year=2023, focus=row['sources'][0][1], candidateOnly=True)
    plan = web_ui.dispatch('duplicate-preview', req)
    if compatible:
        pair, = plan['candidates']
        approval = web_ui.dispatch('duplicate-preview', dict(req, candidate=pair['token'], decision='fill-archive'))
        web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision='fill-archive', approval=approval['approval']))
        assert publish_year(scope, monkeypatch)['total'] == 500
    else:
        assert not plan.get('candidates') and plan['blocked']
        assert web_ui.snapshot(2023)['total'] == 1000


def test_cross_year_missing_combined_contributor(scope, monkeypatch):
    from src.user_scope import annual_report
    first = scope.receipts / 'box' / '2023' / '02_February' / 'first.pdf'
    receipt(first, 'סה"כ ₪150.00')
    publish_year(scope, monkeypatch)
    scope.configure('second', 'second@example.invalid')
    other = scope.receipts / 'second' / '2024' / '01_January' / 'sample.pdf'
    receipt(other, 'סה"כ ₪500.00', number='73106', date='17/01/2024')
    publish(scope.receipts, scope.reports, scope.accounts, 'second', 2024, scope.runtime,
            full_report=True, public_registry=scope.registry, user=scope.user,
            identity_scope=scope.identity_scope('second'))
    run_combined(scope, 2024)
    annual_report(scope.reports, 'second', 2024).unlink()
    run_combined(scope, 2023)
    web_ui.invalidate_views()
    view = web_ui.snapshot(2023)
    source = annual_report(scope.reports, 'box', 2023)
    catalog = scope.runtime / 'sync-box.json'
    combined = annual_report(scope.reports, 'combined', 2024)
    before = [path.read_bytes() for path in (source, catalog, combined)]
    row, = view['rows']
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    with pytest.raises(web_ui.Notice):
        web_ui.dispatch('receipt-edit-propose', dict(request, token=offer['token'], fields={'receipt_date':'2024-01-17'}))
    assert [path.read_bytes() for path in (source, catalog, combined)] == before
    assert not (scope.runtime / 'delta-repair-pending.json').exists()


@pytest.mark.parametrize('field,incorrect,correct', [
    ('organization_name', 'ארגון שגוי', NAME),
    ('registration_number', '580123450', NUMBER),
    ('donor_name', 'שם שגוי', 'תורם לדוגמה'),
])
@pytest.mark.parametrize('conflict', [False, True])
@pytest.mark.parametrize('drift', [False, True], ids=['unchanged', 'missing'])
def test_corrected_fields_pair(scope, monkeypatch, field, incorrect, correct, conflict, drift):
    folder = scope.receipts / 'box' / '2023' / '02_February'
    first, second = folder / 'first.pdf', folder / 'second.pdf'
    for path, label in ((first, 'מסמך ראשון'), (second, 'מסמך שני')):
        receipt(path, 'סה"כ ₪500.00', label)
    # The recorded correction remains valid if a later extraction loses the field.
    after_edit = False
    def extracted(path, *args, **kwargs):
        meta = _extract_row(path, *args, **kwargs)
        setattr(meta, field, ('' if drift and after_edit else incorrect) if path == first else correct)
        if conflict:
            meta.donor_id = '123456789' if path == first else '987654321'
        return meta
    for module in ('receipt_summary', 'published_edit', 'historical_review', 'sync_state', 'delta_sync'):
        monkeypatch.setattr(f'src.{module}._extract_row', extracted)
    view = publish_year(scope, monkeypatch)
    assert view['total'] == 1000
    from src.sync_state import digest
    row = next(r for r in view['rows'] if digest(first.read_bytes()) in r['sources'][0][2])
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    fields = {field:correct}
    # Registration corrections can change the registry-enriched name.
    if field == 'registration_number' and offer['current']['organization_name'] != NAME:
        fields['organization_name'] = NAME
    payload = dict(request, token=offer['token'], fields=fields)
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    after_edit = True
    req = dict(account='box', year=2023, focus=row['sources'][0][1], candidateOnly=True)
    plan = web_ui.dispatch('duplicate-preview', req)
    if conflict:
        assert not plan.get('candidates') and web_ui.snapshot(2023)['total'] == 1000
        return
    pair, = plan['candidates']
    assert pair['origin'] == 'manual_confirmation'
    approval = web_ui.dispatch('duplicate-preview', dict(req, candidate=pair['token'], decision='fill-archive'))
    web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision='fill-archive', approval=approval['approval']))
    assert publish_year(scope, monkeypatch)['total'] == 500
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    from src.delta_sync import run_delta
    provider = MagicMock()
    provider.account_dir = scope.account('box')
    provider.fetch_emails.return_value = []
    run_delta(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts, reports_dir=scope.reports,
              manifest_path=scope.manifest, account='box', root=scope.runtime, public_registry=scope.registry,
              user=scope.user, identity_scope=scope.identity_scope('box'), now=datetime(2026,12,31,tzinfo=timezone.utc), year=2023)
    run_combined(scope, 2023)
    assert web_ui.snapshot(2023)['total'] == 500


@pytest.mark.parametrize('visual', [False, True])
@pytest.mark.parametrize('lines,expected', [
    (['סה"כ תרומות 500 ₪'], 500),
    (['סכום התרומות 500 ₪'], 500),
    # An explicitly annual total alone does not establish a current donation.
    (['סה"כ תרומות שנתיות 500 ₪'], None),
    (['דמי חבר שנתיים', 'סה"כ ₪500.00'], 500),
    (['דמי חבר שנתיים', 'סה״כ ₪835.00'], 835),
    (['תרומה: ₪100.00', 'סה״כ שנתי: ₪1,200.00'], 100),
    (['תרומה: ₪100.00', 'סה״כ תרומות שנתיות: ₪1,200.00'], 100),
    (['תרומות לפעילות', 'סה"כ ₪500.00'], 500),
    (['סכום התרומה 100.00 ש"ח', 'סה"כ תרומות מצטבר 1200.00 ש"ח'], 100),
    (['סכום התרומה 100.00 ש"ח', 'סה"כ תרומות שנתיות 1200.00 ש"ח'], 100),
    (['סה"כ ₪1.00'], 1),
    (['סה"כ 1 פריטים', 'סכום התרומה 500.00 ש"ח'], 500),
    (['תרומה: ₪100.00', 'סה״כ ₪200.00'], None),
])
def test_current_receipt_description(scope, monkeypatch, visual, lines, expected):
    # Reverse the Hebrew words and the extraction order to model visual text.
    if visual:
        import re
        lines = [' '.join(re.sub(r'[א-ת"״]+', lambda m: m[0][::-1], word) for word in reversed(line.split()))
                 for line in lines]
    path = scope.receipts / 'box' / '2023' / '02_February' / 'sample.pdf'
    receipt(path, *lines)
    for reader in (extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes):
        text = reader(path.read_bytes())
        meta = extract_metadata(normalize_hebrew_text(text), path, text)
        if expected is None:
            assert not meta.amount and not meta.explicit_amount_verified
        else:
            assert Decimal(meta.amount) == expected
            assert meta.explicit_amount_verified
    assert publish_year(scope, monkeypatch)['total'] == (expected or 0)
    # Independently ingest a second synthetic receipt through Delta rather than
    # merely refreshing the existing FULL publication.
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    from tests.test_sync import mail
    from src.delta_sync import run_delta
    scope.configure('second', 'second@example.invalid')
    incoming = scope.project / 'incoming.pdf'
    receipt(incoming, *lines, number='73106')
    provider = MagicMock()
    provider.account_dir = scope.account('second')
    mail(provider, incoming.read_bytes(), 'synthetic', date='2023-02-17')
    monkeypatch.setattr('src.delta_sync.LiveSection46.prepare', lambda *a, **kw: None)
    run_delta(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts, reports_dir=scope.reports,
              manifest_path=scope.manifest, account='second', root=scope.runtime, public_registry=scope.registry,
              user=scope.user, identity_scope=scope.identity_scope('second'), now=datetime(2023,2,18,tzinfo=timezone.utc), year=2023)
    run_combined(scope, 2023)
    view = web_ui.snapshot(2023)
    assert view['total'] == 2 * (expected or 0)
    if expected is not None:
        assert {row['source'] for row in view['rows']} == {'box', 'second'}
    else:
        assert not view['rows']


@pytest.mark.parametrize('pair_fill', [False, True])
def test_legacy_number_fill_review(scope, monkeypatch, pair_fill):
    from src.delta_sync import _publication_catalog
    from src.private_runtime import atomic_json
    from src.sync_state import digest
    folder = scope.receipts / 'box' / '2023' / '02_February'
    first, second = folder / 'first.pdf', folder / 'second.pdf'
    receipt(first, 'סה"כ ₪500.00', 'מסמך ראשון')
    receipt(second, 'סה"כ ₪500.00', 'מסמך שני')
    def old_read(path, *args, **kwargs):
        meta = _extract_row(path, *args, **kwargs)
        if path == first:
            meta.receipt_number = ''
        return meta
    with monkeypatch.context() as old:
        old.setattr('src.sync_state._extract_row', old_read)
        view = publish_year(scope, old)
    row = next(r for r in view['rows'] if not r['receipt'])
    req = dict(account='box', year=2023, focus=row['sources'][0][1], candidateOnly=True)
    if pair_fill:
        pair, = web_ui.dispatch('duplicate-preview', req)['candidates']
        payload = dict(req, candidate=pair['token'], decision='fill')
        plan = web_ui.dispatch('duplicate-preview', payload)
        web_ui.dispatch('duplicate-approve', dict(payload, approval=plan['approval']))
    else:
        request = dict(id=row['id'], year=2023, revision=view['revision'])
        offer = web_ui.dispatch('number-preview', request)
        web_ui.dispatch('number-save', dict(request, token=offer['token'], value='73105'))
    catalog_path, catalog = _publication_catalog(scope.runtime, 'box')
    item = catalog['documents'][digest(first.read_bytes())]
    event = next(event for event in item['review_history'] if event['action'] == 'field_correction')
    original = catalog_path.read_bytes()
    event['source_sha256'] = digest(second.read_bytes())
    atomic_json(catalog_path, catalog)
    assert not web_ui.dispatch('duplicate-preview', req).get('candidates')
    catalog_path.write_bytes(original)
    pair, = web_ui.dispatch('duplicate-preview', req)['candidates']
    assert pair['origin'] == 'manual_confirmation'
    payload = dict(req, candidate=pair['token'], decision='fill-archive')
    plan = web_ui.dispatch('duplicate-preview', payload)
    web_ui.dispatch('duplicate-approve', dict(payload, approval=plan['approval']))
    assert publish_year(scope, monkeypatch)['total'] == 500


def test_third_donation_after_distinct_pair(scope, monkeypatch):
    test_asymmetric_source_pair(scope, monkeypatch, 'fill-distinct')
    path = scope.receipts / 'box' / '2023' / '02_February' / 'third.pdf'
    receipt(path, 'סה"כ ₪1.00', number='73106')
    view = publish_year(scope, monkeypatch)
    assert view['total'] == 1001
    row = next(r for r in view['rows'] if r['receipt'] == '73106')
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'amount':'500', 'receipt_number':'73105'})
    proposed = web_ui.dispatch('receipt-edit-propose', payload)
    assert set(proposed['possibleDuplicates']) == {r['sources'][0][1] for r in view['rows'] if r != row}
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposed['approval']))
    after = web_ui.snapshot(2023)
    assert after['total'] == 1500
    assert sum(item[1] == 'possible_duplicate' for item in after['review']) == 2
    req = dict(account='box', year=2023, focus=row['sources'][0][1], candidateOnly=True)
    plan = web_ui.dispatch('duplicate-preview', req)
    assert not plan.get('candidates') and plan['blocked']
    assert publish_year(scope, monkeypatch)['total'] == 1500


@pytest.mark.parametrize('labelled_conflict', [False, True])
def test_manual_number_without_machine_proof(scope, monkeypatch, labelled_conflict):
    from src.sync_workbook import receipt_source_evidence
    from src.sync_state import digest, receipt_corrections
    from src.delta_sync import _publication_catalog, run_delta
    from datetime import datetime, timezone
    from unittest.mock import MagicMock
    folder = scope.receipts / 'box' / '2023' / '02_February'
    first, second = folder / 'first.pdf', folder / 'second.pdf'
    # Both PDFs show a number; the first unlabelled layout is not machine proof.
    if labelled_conflict:
        receipt(first, 'סה"כ ₪500.00', number='73106')
    else:
        pdf(first, NAME, f'ע.ר. {NUMBER}', '73105', 'תאריך 17/02/2023', 'סה"כ ₪500.00')
    receipt(second, 'סה"כ ₪500.00', 'מסמך שני')
    def read(path, *args, **kwargs):
        meta = _extract_row(path, *args, **kwargs)
        if path == first:
            meta.receipt_number = ''
        return meta
    for module in ('receipt_summary', 'published_edit', 'historical_review', 'sync_state', 'delta_sync'):
        monkeypatch.setattr(f'src.{module}._extract_row', read)
    view = publish_year(scope, monkeypatch)
    assert view['total'] == 1000
    assert receipt_source_evidence(first, read(first, 'box', None, 2023))['receipt_numbers'] == (['73106'] if labelled_conflict else [])
    row = next(r for r in view['rows'] if not r['receipt'])
    request = dict(id=row['id'], year=2023, revision=view['revision'])
    offer = web_ui.dispatch('receipt-edit-preview', request)
    payload = dict(request, token=offer['token'], fields={'receipt_number':'73105'})
    proposal = web_ui.dispatch('receipt-edit-propose', payload)
    web_ui.dispatch('receipt-edit-save', dict(payload, approval=proposal['approval']))
    req = dict(account='box', year=2023, focus=row['sources'][0][1], candidateOnly=True)
    plan = web_ui.dispatch('duplicate-preview', req)
    if labelled_conflict:
        assert not plan.get('candidates') and plan['blocked']
        assert web_ui.snapshot(2023)['total'] == 1000
        return
    pair, = plan.get('candidates', [])
    assert pair['origin'] == 'manual_confirmation'
    source = next(e for e in pair['evidence'] if e['extracted']['receipt_number'] == '')
    assert source['receipt_numbers'] == []
    assert source['differences']['receipt_number'] == {'extracted':'', 'confirmed':'73105'}
    originals = {path: path.read_bytes() for path in (first, second)}
    approval = web_ui.dispatch('duplicate-preview', dict(req, candidate=pair['token'], decision='fill-archive'))
    assert web_ui.snapshot(2023)['total'] == 1000
    web_ui.dispatch('duplicate-approve', dict(req, candidate=pair['token'], decision='fill-archive', approval=approval['approval']))
    provider = MagicMock()
    provider.account_dir = scope.account('box')
    provider.fetch_emails.return_value = []
    for _ in range(2):
        assert publish_year(scope, monkeypatch)['total'] == 500
        run_delta(provider=provider, accounts_dir=scope.accounts, receipts_dir=scope.receipts, reports_dir=scope.reports,
                  manifest_path=scope.manifest, account='box', root=scope.runtime, public_registry=scope.registry,
                  user=scope.user, identity_scope=scope.identity_scope('box'), now=datetime(2026,12,31,tzinfo=timezone.utc), year=2023)
        run_combined(scope, 2023)
        assert web_ui.snapshot(2023)['total'] == 500
        catalog = _publication_catalog(scope.runtime, 'box')[1]
        assert receipt_corrections(catalog['documents'][digest(originals[first])])['receipt_number']['origin'] == 'manual_entry'
    assert all(path.read_bytes() == raw for path, raw in originals.items())
