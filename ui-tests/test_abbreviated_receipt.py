import sys
from pathlib import Path

import pymupdf
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ui'))
from src import receipt_metadata_extractor as reader
from src.hebrew_text_normalizer import normalize_hebrew_text
from src.pdf_text_extractor import extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes


def check(text, number):
    assert reader._find_receipt_number_in_text(text) == number
    assert reader.receipt_numbers_in_text(text) == {number}
    assert reader.extract_metadata(normalize_hebrew_text(text), Path('sample.pdf'), text).receipt_number == number


@pytest.mark.parametrize('mark', ["'", '׳', '’'])
@pytest.mark.parametrize('visual', [False, True])
def test_heading(mark, visual):
    text = f"0017 : הלבק {mark}סמ - המורת" if visual else f"תרומה - מס{mark} קבלה : 0017"
    check(text, '0017')
    check(text.replace(' - ', '-').replace(' : ', ':').replace('0017', '7'), '7')
    with pymupdf.open() as doc:
        page = doc.new_page()
        writer = pymupdf.TextWriter(page.rect)
        writer.append((30, 50), text)
        writer.write_text(page)
        content = doc.tobytes()
    for engine in (extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes):
        check(engine(content), '0017')


@pytest.mark.parametrize('value', ['12/03/2025','12.03.2025','100.50','50 ₪','1,000','5' * 9,
                                   'ת.ז. 1234','הקצאה 1234','דיווח 1234','חשבונית 1234','אסמכתא 1234'])
def test_distractors(value):
    text = "תרומה - מס' קבלה : " + value
    assert not reader.receipt_numbers_in_text(text)
    assert not reader.extract_metadata(normalize_hebrew_text(text), Path('sample.pdf'), text).receipt_number


def test_conflict():
    text = "תרומה - מס' קבלה : 0017\nקבלה מספר: 7823"
    assert reader.receipt_numbers_in_text(text) == {'0017','7823'}
    meta = reader.extract_metadata(normalize_hebrew_text(text), Path('sample.pdf'), text)
    assert not meta.receipt_number
    assert reader.IDENTIFIER_REVIEW_NOTES['receipt_number'] in meta.notes


def test_context_and_exclusions():
    title = "תרומה - מס' קבלה : 0017"
    check("\u200f" + title + "\nהקצאה 6789\nאסמכתא 3344\nאישור דיווח: 9988", "0017")
    excluded = {'12345678'}
    other = title.replace('0017', '12345678')
    assert not reader._find_receipt_number_in_text(other, excluded)
    assert not reader.receipt_numbers_in_text(other, excluded)
