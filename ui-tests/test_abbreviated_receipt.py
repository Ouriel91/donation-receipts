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


def test_private_heading_diagnostic(tmp_path):
    import InspectHeading as diag
    import json
    aliases = {}
    assert diag.masked("תרומה\u200f - מס׳ קבלה : 0007\r\n", aliases) == (
        "תרומה\u200f - מס׳ קבלה : <N1/4>\r\n")
    path = tmp_path / 'private-example.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        page.draw_rect((10, 10, 460, 75), fill=(0, 0, 1))
        writer = pymupdf.TextWriter(page.rect)
        writer.append((30, 50), "תרומה - מס' קבלה : 0007")
        writer.append((30, 95), 'SyntheticPerson 987654')
        writer.write_text(page, color=(1, 1, 1))
        doc.save(path)
    report = diag.inspect_pdf(path)
    assert set(report) == {'pypdf', 'PyMuPDF'}
    for data in report.values():
        assert data['raw'] and data['normalized']
        assert data['receipt_number'] == '<N1/4>'
    assert not any(value in json.dumps(report, ensure_ascii=False)
                   for value in ('private-example', 'SyntheticPerson', '987654', '0007'))


MARCH = ("123456 :   תרומה - מס' קבלה", "123456 :   המורת - סמ' הלבק",
         "123456 :  מס' קבלה-   תרומה", "123456 :  סמ' הלבק-   המורת")


def surrounded(title):
    return "\n".join(("עמותה לדוגמה", "ע.ר. 580123456", title, "תאריך 15/03/2025",
                      "ת.ז. 123456789", "סכום התרומה 200.00 ₪", "אישור דיווח: 876543"))


@pytest.mark.parametrize('title', MARCH)
def test_march(title):
    check(surrounded(title), '123456')
    check(surrounded(title.replace('123456', '001234')), '001234')


def test_march_engines(tmp_path, monkeypatch):
    from src import receipt_summary as summary
    from src.sync_workbook import receipt_source_evidence
    path = tmp_path / 'sample.pdf'
    path.write_bytes(b'synthetic')
    for left, right, expected in [(MARCH[0], MARCH[2], '123456'), ('', MARCH[2], '123456'),
                                  (MARCH[0], '', '123456'), (MARCH[0], MARCH[2].replace('123456','001234'), '')]:
        monkeypatch.setattr(summary, 'extract_text_from_pdf', lambda p: surrounded(left))
        monkeypatch.setattr(summary, 'extract_text_from_pdf_pymupdf', lambda p: surrounded(right))
        meta = summary._extract_row(path, 'primary', None, 2025)
        assert meta.receipt_number == expected
        assert receipt_source_evidence(path, meta)['receipt_numbers'] == (
            [expected] if expected else ['001234', '123456'])


@pytest.mark.parametrize('title', MARCH)
def test_actual_march_pdf(tmp_path, title):
    from src.receipt_summary import _extract_row
    from src.sync_workbook import receipt_source_evidence
    path = tmp_path / 'sample.pdf'
    with pymupdf.open() as doc:
        page = doc.new_page()
        writer = pymupdf.TextWriter(page.rect)
        for i, line in enumerate(surrounded(title).splitlines()):
            writer.append((30, 50 + i * 25), line)
        writer.write_text(page)
        doc.save(path)
    for engine in (extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes):
        check(engine(path.read_bytes()), '123456')
    meta = _extract_row(path, 'primary', None, 2025)
    assert meta.receipt_number == '123456'
    assert receipt_source_evidence(path, meta)['receipt_numbers'] == ['123456']


def test_engine_error_never_authorizes_filename(tmp_path, monkeypatch):
    from src import receipt_summary as summary
    from src.sync_workbook import receipt_source_evidence
    path = tmp_path / 'קבלה מס 987654.pdf'
    path.write_bytes(b'synthetic')

    def failed(_):
        raise summary.PdfExtractionError('synthetic')

    monkeypatch.setattr(summary, 'extract_text_from_pdf', failed)
    for text, expected in [(surrounded(MARCH[2]), '123456'), (surrounded(''), ''), ('', '')]:
        monkeypatch.setattr(summary, 'extract_text_from_pdf_pymupdf', lambda _: text)
        meta = summary._extract_row(path, 'primary', None, 2025)
        assert meta.receipt_number == expected and meta.file_name == path.name
        assert receipt_source_evidence(path, meta)['receipt_numbers'] == ([expected] if expected else [])
