from contextlib import closing

import pytest

from src import receipt_summary
from src.delta_sync import managed_rows
from src.hebrew_text_normalizer import normalize_hebrew_text
from src.manual_receipts import _inspect, run_manual
from src.receipt_metadata_extractor import (extract_metadata, has_receipt_heading,
                                           receipt_numbers_in_text)
from src.sync_state import digest
from src.sync_workbook import load, metadata
from src.user_scope import annual_report
from tests.test_manual_lifecycle import setup
from tests.test_manual_review_quality import readers
from tests.test_sync import env, total


SERIAL = '00583'
TITLES = ('לתרומה קבלה', 'קבלה לתרומה')
BODY = 'עמותה סינטטית\nעמותה רשומה: 580000019\n17/02/2021\n'
AMOUNT = '\nסה"כ ₪ 47.25'
TAX = 'פרטי התרומה דווחו לרשות המסים – אישור מספר:'


@pytest.mark.parametrize('title', TITLES)
@pytest.mark.parametrize('space', ['\u00a0', ' \t'])
@pytest.mark.parametrize('reverse', [False, True])
def test_complete_number_first_title(tmp_path, title, space, reverse):
    line = space.join((SERIAL, *title.split()))
    if reverse:
        line = normalize_hebrew_text(line)
    text = BODY + line + AMOUNT
    assert has_receipt_heading(line)
    assert receipt_numbers_in_text(text) == {SERIAL}
    meta = extract_metadata(normalize_hebrew_text(text), tmp_path / 'synthetic.pdf', raw_text=text)
    assert meta.receipt_number == SERIAL


@pytest.mark.parametrize('line', [
    '00583\nקבלה לתרומה', '12/02/2021 קבלה לתרומה', '47.25 קבלה לתרומה',
    '2021 קבלה לתרומה', '580000019 קבלה לתרומה',
    'מספר תורם 00583 קבלה לתרומה', '00583 קבלה לתרומה סיכום',
    'Invoice\n00583 קבלה לתרומה', 'Tax Invoice\n00583 קבלה לתרומה',
    'חשבונית\n00583 קבלה לתרומה',
])
def test_unrelated_or_unqualified_numbers_do_not_become_receipt_evidence(line):
    text = BODY + line + AMOUNT
    assert not has_receipt_heading(text)
    assert not receipt_numbers_in_text(text)


def test_number_first_title_in_filename_is_not_a_fallback(tmp_path):
    meta = extract_metadata(BODY + AMOUNT, tmp_path / '00583 קבלה לתרומה.pdf')
    assert not meta.receipt_number


@pytest.mark.parametrize('title', TITLES)
def test_wrapped_tax_label_does_not_claim_the_title_number(tmp_path, title):
    text = BODY + TAX + '\n' + SERIAL + ' ' + title + AMOUNT
    meta = extract_metadata(normalize_hebrew_text(text), tmp_path / 'synthetic.pdf', raw_text=text)
    assert (meta.receipt_number, meta.tax_report_number) == (SERIAL, '')


def test_explicit_tax_confirmation_remains_separate(tmp_path):
    text = BODY + SERIAL + ' ' + TITLES[0] + AMOUNT + '\n' + TAX + ' 672'
    meta = extract_metadata(normalize_hebrew_text(text), tmp_path / 'synthetic.pdf', raw_text=text)
    assert (meta.receipt_number, meta.tax_report_number) == (SERIAL, '672')
    assert receipt_numbers_in_text(text) == {SERIAL}


@pytest.mark.parametrize(('first', 'second', 'expected'), [
    ('00583 לתרומה קבלה', '00793 קבלה לתרומה', 'ambiguous_receipt_identity'),
    ('00583 לתרומה קבלה', 'קבלה מספר: 00793', 'ambiguous_receipt_identity'),
    ('Invoice\n00583 לתרומה קבלה', 'Invoice\n00583 קבלה לתרומה', 'unsupported_document'),
    ('Annual donation summary\n00583 לתרומה קבלה', '00583 קבלה לתרומה', 'annual_reference_document'),
])
def test_manual_keeps_existing_review_gates(monkeypatch, tmp_path, first, second, expected):
    monkeypatch.setattr(receipt_summary, 'extract_text_from_pdf', lambda _: BODY + first + AMOUNT)
    monkeypatch.setattr(receipt_summary, 'extract_text_from_pdf_pymupdf', lambda _: BODY + second)
    path = tmp_path / 'fictional.pdf'
    raw = b'%PDF-1.4 fictional review input'
    path.write_bytes(raw)
    assert _inspect(path, raw, 2021)[1] == expected


def test_existing_unsupported_review_promotes_once(env, monkeypatch):
    scope, inbox = setup(env, monkeypatch)
    raw = b'%PDF-1.4 fictional historical donation'
    sha = digest(raw)
    (inbox / 'fictional.pdf').write_bytes(raw)
    lines = ['\u00a0'.join((SERIAL, *title.split())) for title in TITLES]
    # Reproduce the previous grammar while creating the existing queue entry.
    with monkeypatch.context() as old:
        old.setattr('src.receipt_metadata_extractor._number_first_donation_receipts', lambda *_: set())
        readers(old, BODY + lines[0] + AMOUNT)
        assert run_manual(scope, 2021)['manual_review'] == 1
    monkeypatch.setattr(receipt_summary, 'extract_text_from_pdf', lambda _: BODY + lines[0] + AMOUNT)
    monkeypatch.setattr(receipt_summary, 'extract_text_from_pdf_pymupdf', lambda _: BODY + lines[1])
    recovered = run_manual(scope, 2021, retry_review=True)
    assert recovered['manual_review_promoted'] == 1
    assert recovered['published'] == 1 and recovered['manual_review'] == 0
    assert (inbox.parent / '2021' / '02_February' / f'{sha}.pdf').read_bytes() == raw
    repeated = run_manual(scope, 2021, retry_review=True)
    assert repeated['manual_review_promoted'] == repeated['published'] == 0
    with closing(load(annual_report(scope.reports, 'manual', 2021))) as workbook:
        entries, rows = managed_rows(workbook)
        publication, = entries
        assert entries[publication]['documents'] == [sha]
        assert metadata(*rows[publication]).receipt_number == SERIAL
        assert total(workbook) == 47.25
