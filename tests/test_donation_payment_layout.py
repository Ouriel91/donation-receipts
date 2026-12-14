"""Synthetic PDF layout and offline publication tests for numbered donations."""

from contextlib import closing
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pymupdf
import pytest

from src.combined_report import _contributors, all_rows, managed_rows, run_combined
from src.delta_sync import run_delta
from src.donation_payment_layout import extract_payment_layout
from src.manual_receipts import _inspect, run_manual
from src.organization_cache import OrganizationCache
from src.receipt_metadata_extractor import ReceiptMetadata, resolve_identifier_evidence
from src.receipt_summary import _extract_row
from src.section46_live import LiveSection46
from src.sync import run_annual_full
from src.sync_state import digest
from src.sync_workbook import load, metadata
from src.user_scope import UserScope, annual_report

SERIAL = '71/935824/4'
RECEIPT_DATE = '17/04/2020'
ORG = '580000001'
AMOUNT = '123.45'
PDF_BYTES = b'%PDF-1.7\nsynthetic test source'


@pytest.fixture
def template(tmp_path, monkeypatch):
    source = tmp_path / 'synthetic.pdf'
    source.write_bytes(PDF_BYTES)

    def setup(*, annual=AMOUNT, installments='1', serial=True, heading=True, year='2020',
              row_offset=0, second_row=None, trailer=''):
        def row(y, tokens):
            return [(x, y, x + width, y + 20, token, 0, 0, i)
                    for i, (token, x, width) in enumerate(tokens)]

        identifier = [('NO', 90, 12), ('71/', 105, 14), ('935824', 121, 25), ('/4', 149, 10)]
        title = [('מס׳', 180, 16), ('תרומה', 201, 30)]
        header = [('תשלום', 40, 31), ('סכום', 74, 25), ('תשלומים', 110, 48),
                  ('לשנה', 167, 28), ('כ', 198, 5), ('"', 205, 4), ('סה', 210, 14),
                  ('המס', 234, 17), ('שנת', 254, 17)]
        values = [(AMOUNT, 59, 25), (installments, 133, 7), (annual, 187, 24), (year, 243, 20)]
        words = row(35, (identifier if serial else []) + (title if heading else []))
        words += row(65, [('44/817362/8', 60, 43), ('תורם', 121, 25), ('מספר', 150, 26)])
        words += row(100, header) + row(116, values[:-1]) + row(116 + row_offset, values[-1:])
        if second_row is not None:
            words += row(second_row, values)

        class Page:
            def get_text(self, kind):
                return words if kind == 'words' else {'blocks': []}

        class Document(list):
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                pass

        monkeypatch.setattr(pymupdf, 'open', lambda *_: Document([Page()]))
        text = (
            f"עמותה לדוגמה\nמספר עמותה: {ORG}\nתאריך: {RECEIPT_DATE}\n"
            "מספר תורם: 44/817362/8\n"
            + ("תרומה מס׳\n" if heading else '')
            + ('935824\nNO 71/\n/4\n' if serial else '')
            + f'סכום תשלום\nתשלומים\nסה״כ לשנה\nשנת המס\n{AMOUNT}\n{installments}\n{annual}\n{year}\n{trailer}'
        )
        monkeypatch.setattr('src.receipt_summary.extract_text_from_pdf', lambda _: text)
        monkeypatch.setattr('src.receipt_summary.extract_text_from_pdf_pymupdf', lambda _: text)

    return source, setup


def test_extracts_payment_and_complete_slash_identifier_in_both_workflows(template):
    path, setup = template
    setup()
    primary = _extract_row(path, 'example', None, 2020)
    manual, reason = _inspect(path, path.read_bytes(), 2020)
    assert reason is None
    for record in (primary, manual):
        assert (record.receipt_number, record.receipt_date, record.registration_number, record.amount) == (
            SERIAL, RECEIPT_DATE, ORG, AMOUNT)
        assert record.payment_total_verified
        assert not record.full_source_serial


@pytest.mark.parametrize(('change', 'receipt_present'), [
    ({'annual': '456.78'}, True),
    ({'annual': '456.78', 'trailer': 'סה"כ ₪ 456.78'}, True),
    ({'installments': '3'}, True),
    ({'serial': False}, False),
    ({'heading': False}, False),
    ({'year': '2021'}, True),
    ({'annual': '123'}, True),
    ({'row_offset': 12}, True),
    ({'second_row': 133}, True),
    ({'second_row': 170}, True),
    ({'trailer': 'קבלה מספר: 59123'}, False),
])
def test_unsupported_layouts_preserve_review(template, change, receipt_present):
    path, setup = template
    setup(**change)
    primary = _extract_row(path, 'example', None, 2020)
    manual, reason = _inspect(path, path.read_bytes(), 2020)
    assert primary.receipt_number == (SERIAL if receipt_present else '')
    assert not primary.payment_total_verified
    assert primary.amount == ''
    assert manual.amount == ''
    assert reason is not None


def test_missing_layout_id_keeps_separate_legacy_receipt_evidence(template, monkeypatch):
    path, setup = template
    setup(serial=False, trailer='קבלה מספר: 59123\nסה"כ ₪ 456.78')
    primary = _extract_row(path, 'example', None, 2020)
    assert (primary.receipt_number, primary.amount) == ('59123', '456.78')

    def reader_failure(*args):
        raise IndexError('optional reader')

    monkeypatch.setattr('src.receipt_summary.extract_payment_layout', reader_failure)
    recovered = _extract_row(path, 'example', None, 2020)
    assert (recovered.receipt_number, recovered.amount) == (primary.receipt_number, primary.amount)


def test_institution_serial_keeps_its_own_verified_payment():
    text = ('מספר מוסד: 74\nקבלת תרומה72/003456:מספר\n'
            '72/003456: פרטי תשלום: קבלת תרומה מספר\n₪\n:סה״כ89.23')
    baseline = ReceiptMetadata()
    resolve_identifier_evidence(baseline, text)
    candidate = ReceiptMetadata()
    resolve_identifier_evidence(candidate, text, payment_layout=({SERIAL}, Decimal(AMOUNT)))
    assert (candidate.full_source_serial, candidate.receipt_number, candidate.amount) == ('72/003456', '003456', '89.23')
    assert candidate == baseline


@pytest.mark.parametrize('existing', [
    {'logical_id': 'published-id'},
    {'historical_review_ids': ['prior-id']},
    {'donation_amount_override': '12.34'},
    {'verified_identifier_updates': {'receipt_number': {'value': 'prior-id'}}},
])
def test_saved_payment_recovery_preserves_existing_ownership(template, tmp_path, existing):
    from src.sync_state import stage_saved_table_amounts

    _, setup = template
    setup()
    source = tmp_path / 'receipts/example/2020/04_April/synthetic.pdf'
    source.parent.mkdir(parents=True)
    source.write_bytes(PDF_BYTES)
    entry = {'metadata': asdict(ReceiptMetadata(receipt_date=RECEIPT_DATE, registration_number=ORG)),
             'paths': ['2020/04_April/synthetic.pdf'], 'table_amount_revision': 1,
             'publication_pending': 'invalid_donation_amount', **existing}
    state = {'documents': {digest(PDF_BYTES): entry}}
    stage_saved_table_amounts(state, tmp_path / 'receipts', 'example', None, {2020})
    assert entry['metadata']['amount'] == entry['metadata']['receipt_number'] == ''
    assert all(entry[key] == value for key, value in existing.items())


def test_saved_payment_with_conflicting_existing_receipt_stays_pending(template, tmp_path):
    from src.sync_state import stage_saved_table_amounts

    _, setup = template
    setup()
    source = tmp_path / 'receipts/example/2020/04_April/synthetic.pdf'
    source.parent.mkdir(parents=True)
    source.write_bytes(PDF_BYTES)
    queued = {'metadata': asdict(ReceiptMetadata(receipt_date=RECEIPT_DATE, registration_number=ORG)),
              'paths': ['2020/04_April/synthetic.pdf'], 'table_amount_revision': 1,
              'publication_pending': 'invalid_donation_amount'}
    published = {'metadata': asdict(ReceiptMetadata(receipt_number=SERIAL, receipt_date=RECEIPT_DATE,
                                                   registration_number=ORG, amount='23.45')),
                 'logical_id': 'published-id', 'table_amount_revision': 1}
    state = {'documents': {digest(PDF_BYTES): queued, 'other': published}}
    stage_saved_table_amounts(state, tmp_path / 'receipts', 'example', None, {2020})
    assert queued['metadata']['amount'] == queued['metadata']['receipt_number'] == ''
    assert published['logical_id'] == 'published-id'


@pytest.mark.parametrize('amounts', [(AMOUNT, '456.78'), ('456.78', AMOUNT), (AMOUNT, AMOUNT)])
def test_saved_payment_candidates_compare_fresh_peer_values_before_updating(tmp_path, monkeypatch, amounts):
    from src.sync_state import stage_saved_table_amounts

    base = tmp_path / 'example/2020/04_April'
    base.mkdir(parents=True)
    pending = {}
    by_name = {}
    for index, amount in enumerate(amounts):
        source = base / f'synthetic-{index}.pdf'
        raw = PDF_BYTES + bytes([index])
        source.write_bytes(raw)
        pending[digest(raw)] = {'metadata': asdict(ReceiptMetadata(receipt_date=RECEIPT_DATE,
                                                                    registration_number=ORG)),
                                'paths': [f'2020/04_April/{source.name}'], 'table_amount_revision': 1,
                                'publication_pending': 'invalid_donation_amount'}
        by_name[source.name] = ReceiptMetadata(receipt_number=SERIAL, receipt_date=RECEIPT_DATE,
                                              registration_number=ORG, amount=amount, payment_total_verified=True)
    monkeypatch.setattr('src.sync_state._extract_row', lambda path, *_: by_name[path.name])
    stage_saved_table_amounts({'documents': pending}, tmp_path, 'example', None, {2020})
    expected = (AMOUNT, AMOUNT) if amounts[0] == amounts[1] else ('', '')
    assert tuple(item['metadata']['amount'] for item in pending.values()) == expected


def test_saved_payment_rejects_a_source_changed_during_extraction(tmp_path, monkeypatch):
    from src.sync_state import stage_saved_table_amounts

    source = tmp_path / 'example/2020/04_April/synthetic.pdf'
    source.parent.mkdir(parents=True)
    source.write_bytes(PDF_BYTES)
    entry = {'metadata': asdict(ReceiptMetadata(receipt_date=RECEIPT_DATE, registration_number=ORG)),
             'paths': ['2020/04_April/synthetic.pdf'], 'table_amount_revision': 1,
             'publication_pending': 'invalid_donation_amount'}

    def changed(path, *_):
        path.write_bytes(PDF_BYTES + b'replaced')
        return ReceiptMetadata(receipt_number=SERIAL, receipt_date=RECEIPT_DATE, registration_number=ORG,
                               amount=AMOUNT, payment_total_verified=True)

    monkeypatch.setattr('src.sync_state._extract_row', changed)
    stage_saved_table_amounts({'documents': {digest(PDF_BYTES): entry}}, tmp_path, 'example', None, {2020})
    assert entry['metadata']['amount'] == entry['metadata']['receipt_number'] == ''


def test_layout_reads_a_generated_pdf_with_split_serial(tmp_path):
    font = next((path for path in (
        Path(os.getenv('WINDIR', 'C:/Windows')) / 'Fonts/arial.ttf',
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
    ) if path.is_file()), None)
    if font is None:
        pytest.skip('No Hebrew font available for generated PDF')
    path = tmp_path / 'placed-words.pdf'
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_font(fontname='reviewfont', fontfile=str(font))
        tokens = [
            (50, 40, 'NO'), (67, 40, '71/'), (86, 40, '935824'), (129, 40, '/4'),
            (180, 40, '׳סמ'), (205, 40, 'המורת'),
            (40, 100, 'םולשת'), (75, 100, 'םוכס'), (115, 100, 'םימולשת'),
            (173, 100, 'הנשל'), (205, 100, 'כ״הס'), (240, 100, 'סמה'), (268, 100, 'תנש'),
            (53, 115, AMOUNT), (132, 115, '1'), (183, 115, AMOUNT), (252, 115, '2020'),
        ]
        for x, y, value in tokens:
            page.insert_text((x, y), value, fontsize=11, fontname='reviewfont')
        document.save(path)
    assert extract_payment_layout(path, 2020) == ({SERIAL}, Decimal(AMOUNT))


def test_offline_recovery_resolves_both_queues_and_combines_exactly_once(template, tmp_path, monkeypatch):
    _, setup = template
    setup()
    private, registry = tmp_path / 'private', tmp_path / 'registry'
    private.mkdir()
    registry.mkdir()
    monkeypatch.setenv('DONATION_RECEIPTS_PRIVATE_ROOT', str(private))
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    scope = UserScope.open('example', tmp_path / 'project')
    scope.create()
    scope.configure('inbox', 'inbox@example.test')
    now = datetime.now(timezone.utc)
    csv = tmp_path / 'registry.csv'
    csv.write_text(f'מספר עמותה,שם עמותה בעברית\n{ORG},עמותה לדוגמה\n', encoding='utf-8-sig')
    OrganizationCache(scope.registry).import_registry(csv)
    response = json.dumps({'Status': 200, 'Message': {'start_date': '2020-01-01', 'end_date': '2030-12-31',
                                                       'as_of_date': now.date().isoformat()}}).encode()
    for module in ('sync', 'delta_sync'):
        monkeypatch.setattr(f'src.{module}.LiveSection46', lambda path, cache: LiveSection46(
            path, cache, clock=lambda: now, transport=lambda _: response))
    mail = Mock(side_effect=AssertionError('Gmail called during local recovery'))
    source = scope.receipts / 'inbox/2020/04_April/synthetic.pdf'
    review = scope.receipts / 'manual/review/synthetic.pdf'
    for path in (source, review):
        path.parent.mkdir(parents=True)
        path.write_bytes(PDF_BYTES)
    sha = digest(PDF_BYTES)
    stale_metadata = asdict(ReceiptMetadata(receipt_date=RECEIPT_DATE, registration_number=ORG,
                                             file_name='synthetic.pdf'))
    entry = {'metadata': stale_metadata, 'logical_id': None,
             'publication_pending': 'invalid_donation_amount', 'table_amount_revision': 1,
             'tax_layout_revision': 1, 'paths': ['2020/04_April/synthetic.pdf']}
    scope.runtime.mkdir(parents=True)

    def save(name, **data):
        (scope.runtime / name).write_text(json.dumps({'version': 1, **data}), encoding='utf-8')

    def state(name):
        return json.loads((scope.runtime / name).read_bytes())

    save('sync-inbox.json', documents={sha: entry})
    save('delta-inbox.json', account='inbox', checkpoint=now.isoformat(), messages={},
         discovery_floor='2020-01-01T00:00:00+00:00', attachment_coverage=[],
         documents={sha: {**entry, 'stage': 'review', 'reason': 'invalid_donation_amount'}})
    save('manual-intake.json', documents={sha: {'metadata': stale_metadata, 'paths': ['review/synthetic.pdf'],
                                               'logical_id': None, 'stage': 'review',
                                               'reason': 'unsupported_document'}})
    assert run_annual_full(scope, 'inbox', 2020, mail, now=now,
                           resume_pending=True, refresh_base=True)['published'] == 1
    delta = run_delta(provider=SimpleNamespace(account_dir=scope.accounts / 'inbox'),
                      receipts_dir=scope.receipts, reports_dir=scope.reports, accounts_dir=scope.accounts,
                      manifest_path=scope.manifest, account='inbox', year=2020, root=scope.runtime,
                      public_registry=scope.registry, user=scope.user, identity_scope=scope.identity_scope('inbox'),
                      baseline=True, resume_pending=True, now=now)
    assert delta['published'] == delta['pending_review'] == 0
    delta_state = state('delta-inbox.json')
    assert delta_state['checkpoint'] == now.isoformat()
    assert delta_state['attachment_coverage'] == []
    assert 'publication_pending' not in delta_state['documents'][sha]
    assert run_manual(scope, 2020, retry_review=True)['manual_review_promoted'] == 1
    assert state('manual-intake.json')['documents'][sha]['stage'] == 'extracted'
    assert run_combined(scope, 2020) == {'combined_donations': 1, 'combined_review': 0}
    combined = annual_report(scope.reports, 'combined', 2020)
    contributors = _contributors(combined)
    assert {account for account, _ in contributors} == {'inbox', 'manual'}
    assert len({publication for publication, _ in contributors.values()}) == 1
    assert all(hashes == {sha} for _, hashes in contributors.values())
    with closing(load(combined)) as workbook:
        assert len(managed_rows(workbook)[1]) == 1
        assert sum(Decimal(metadata(sheet, row).amount) for sheet, row in all_rows(workbook).values()) == Decimal(AMOUNT)
    mail.assert_not_called()
