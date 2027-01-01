"""Read-only local diagnostic for the installed UI."""
import contextlib
import io
import json
import logging
from pathlib import Path
import re
import warnings

LABELS = set("תרומה לתרומה קבלה קבלת מס מספר מקור העתק עותק חשבונית זיכוי דיווח אישור תאריך סכום".split())
LABELS |= {word[::-1] for word in LABELS}
CONTROL = re.compile(r'[\u061c\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]')
TOKEN = re.compile(r"[א-ת]+|\d+|.", re.S)


def masked(line, aliases):
    def replace(match):
        part = match.group()
        if part in LABELS or CONTROL.fullmatch(part) or part.isspace() or part in "׳״‘’ʼ′'\"“”\x60-־‐‑‒–—−:：#().,/%+_":
            return part
        if part.isdecimal():
            return '<N%d/%d>' % (aliases.setdefault(part, len(aliases)+1), len(part))
        return '*'
    return TOKEN.sub(replace, line)


def window(text, aliases):
    lines = text.splitlines(keepends=True)
    indexes = set()
    for i in range(len(lines)):
        compact = re.sub('[^א-ת]', '', ''.join(lines[i:i+5]))
        if any(anchor in compact for anchor in ('קבל', 'לבק', 'תרומ', 'מורת')):
            indexes.update(range(max(i-1, 0), min(i+7, len(lines))))
    return [[i+1, masked(lines[i], aliases)] for i in sorted(indexes or range(min(len(lines), 12)))]


def inspect_pdf(path):
    from src.pdf_text_extractor import extract_text_from_pdf_bytes, extract_text_from_pdf_pymupdf_bytes
    from src.hebrew_text_normalizer import normalize_hebrew_text
    from src.receipt_metadata_extractor import extract_metadata, receipt_numbers_in_text
    content = path.read_bytes()
    aliases = {}
    report = {}
    for name, reader in [('pypdf', extract_text_from_pdf_bytes), ('PyMuPDF', extract_text_from_pdf_pymupdf_bytes)]:
        result = report[name] = {}
        try:
            raw = reader(content)
            normalized = normalize_hebrew_text(raw)
            for key, text in [('raw', raw), ('normalized', normalized)]:
                result[key] = window(text, aliases)
                result[key+'_explicit'] = [masked(v, aliases) for v in sorted(receipt_numbers_in_text(text))]
            meta = extract_metadata(normalized, Path('sample.pdf'), raw)
            for field in ('receipt_number', 'registration_number', 'donor_id', 'tax_report_number'):
                result[field] = masked(str(getattr(meta, field) or ''), aliases)
        except Exception:
            result['error'] = True
    return report


if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    warnings.simplefilter('ignore')
    try:
        from getpass import getpass
        path = Path(getpass('Local PDF path (hidden): ').strip().strip('"'))
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            result = inspect_pdf(path)
        print(json.dumps(result, ensure_ascii=True, indent=2))
    except Exception:
        print('Inspection unavailable')
