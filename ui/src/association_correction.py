"""Registry-backed proposals for a visibly malformed association number."""

import re

from src.organization_cache import OrganizationCache
from src.legacy_receipt_layout import legacy_receipt
from src.pdf_text_extractor import PdfExtractionError, extract_text_from_pdf, extract_text_from_pdf_pymupdf


_ISSUER_NUMBER = re.compile(
    r'^[ \t]*(?P<line>(?:[0-9]{10}[ \t]+עמותה|עמותה[ \t]+[0-9]{10})|'
    r'עמותה[ \t]+[^\n()]{1,180}[ \t]*\([ \t]*מספר[ \t]+[0-9]{10}[ \t]*\))[ \t]*$'
)
_LEGAL_SUFFIX = re.compile(r'[ \t]*\([ \t]*ע[~"״׳\']?ר[ \t]*\)[ \t]*$')


def _name_key(name):
    return re.findall(r'[א-תA-Za-z0-9]+', _LEGAL_SUFFIX.sub('', name.casefold()))


_LABEL = r'(?:מס(?:פר|[׳\x27])?\s*עמותה|עמותה|ע[."״\x27]?ר\.?)'
_LABELED = re.compile(rf'(?:{_LABEL}\s*[:\-]?\s*[0-9]{{9,10}}|[0-9]{{9,10}}\s*[:\-]?\s*{_LABEL})')


def _issuer_key(name):
    words = _name_key(name)
    return words[:-2] if words[-2:] == ['ע','ר'] else words


def malformed_association_proposal(texts, cache, *, selected=None):
    """Require a unique one-digit deletion in the official registry and a matching issuer header."""
    sources = {}
    for text in texts:
        lines = [line.strip() for line in text.splitlines() if line.strip()][:12]
        for index, line in enumerate(lines):
            line = re.sub(r'[\u200e\u200f\u202a-\u202e]', '', line)
            if not (_ISSUER_NUMBER.fullmatch(line) or _LABELED.fullmatch(line)):
                continue
            raw = re.search(r'[0-9]{9,10}', line)[0]
            issuer = line.split('(', 1)[0].removeprefix('עמותה ').strip() if '(' in line else (
                lines[index - 1] if index else ''
            )
            sources.setdefault(raw, set()).add(issuer)
    if len(sources) != 1:
        return None
    raw, names = next(iter(sources.items()))
    if len(raw) == 9:
        if selected != raw:
            return None
        candidates = {raw}
    else:
        candidates = {raw[:i] + raw[i + 1:] for i in range(len(raw))}
    identities = [identity for number in sorted(candidates) if number.startswith('58')
                  if (identity := cache.official_identity(number))]
    if selected is None and len(identities) != 1:
        return None
    # Even manual selection requires agreement with a unique issuer name.
    matching = []
    for identity in identities:
        words = _issuer_key(identity['official_name'])
        if len(words) >= 2 and all(_issuer_key(n) in (words,words[::-1]) for n in names):
            matching.append(identity)
    if len(matching) != 1 or (selected is not None and matching[0]['registration_number'] != selected):
        return None
    result = {'original':raw, 'issuer_header':min(names), 'registry':matching[0]}
    if selected is not None:
        result['selected'] = selected
    return result


def source_association_proposal(path, registry, *, selected=None):
    texts = []
    for read in (extract_text_from_pdf, extract_text_from_pdf_pymupdf):
        try:
            texts.append(read(path))
        except PdfExtractionError:
            continue
    evidence = malformed_association_proposal(texts, OrganizationCache(registry), selected=selected)
    if evidence and (receipt := legacy_receipt(*texts)):
        evidence['receipt'] = {
            'number': receipt.number, 'date': receipt.donated, 'amount': format(receipt.amount, 'f'),
        }
    return evidence
