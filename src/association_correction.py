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


def malformed_association_proposal(texts, cache):
    """Require a unique one-digit deletion in the official registry and a matching issuer header."""
    sources = {}
    for text in texts:
        lines = [line.strip() for line in text.splitlines() if line.strip()][:12]
        for index, line in enumerate(lines):
            if not _ISSUER_NUMBER.fullmatch(line):
                continue
            raw = re.search(r'[0-9]{10}', line)[0]
            issuer = line.split('(', 1)[0].removeprefix('עמותה ').strip() if '(' in line else (
                lines[index - 1] if index else ''
            )
            sources.setdefault(raw, set()).add(issuer)
    if len(sources) != 1:
        return None
    raw, names = next(iter(sources.items()))
    candidates = {raw[:i] + raw[i + 1:] for i in range(len(raw))}
    identities = [identity for number in sorted(candidates) if number.startswith('58')
                  if (identity := cache.official_identity(number))]
    if len(identities) != 1:
        return None
    official = identities[0]
    official_words = _name_key(official['official_name'])
    matches = {name for name in names if _name_key(name) in (official_words, official_words[::-1])}
    if matches != names or len(official_words) < 2:
        return None
    return {'original': raw, 'issuer_header': min(matches), 'registry': official}


def source_association_proposal(path, registry):
    texts = []
    for read in (extract_text_from_pdf, extract_text_from_pdf_pymupdf):
        try:
            texts.append(read(path))
        except PdfExtractionError:
            continue
    evidence = malformed_association_proposal(texts, OrganizationCache(registry))
    if evidence and (receipt := legacy_receipt(*texts)):
        evidence['receipt'] = {
            'number': receipt.number, 'date': receipt.donated, 'amount': format(receipt.amount, 'f'),
        }
    return evidence

