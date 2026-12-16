"""Evidence for two older donation receipt layouts with ambiguous payment dates."""

from dataclasses import dataclass
from decimal import Decimal
import re

from src.receipt_metadata_extractor import _calendar_date, _IDENTIFIER_MARKS, _OTHER_DOCUMENT_HEADING
from src.pdf_donation_validator import donation_text_evidence


_DATE = r'([0-9]{2})/([0-9]{2})/([0-9]{4})'
_COMPACT_DATE = re.compile(rf'(?<![0-9/]){_DATE}(?![0-9/])')
_AMOUNT = r'(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)'
_CENTS = rf'{_AMOUNT}\.[0-9]{{2}}'
_SPACE = r'[ \t]*'
_TOTAL = r'ס(?:ה)?["״]כ'
_COMPACT_HEADER = re.compile(
    rf'^[ \t]*(?:([0-9]+)[ \t]+#[ \t]+קבלה{_SPACE}{_DATE}[ \t]*:[ \t]*תאריך הפקה|'
    rf'{_DATE}[ \t]*:[ \t]*תאריך הפקה[ \t]+(?:מקור[ \t]*-|-[ \t]*מקור)'
    rf'[ \t]*([0-9]+)[ \t]+#[ \t]+קבלה)[ \t]*$',
    re.MULTILINE,
)
_COMPACT_TABLE = re.compile(rf'#[ \t]*תיאור מוצר(?:[ \t]*|\n){_TOTAL}[ \t]+כמות')
_COMPACT_TOTAL = re.compile(
    rf'^[ \t]*{_TOTAL}{_SPACE}(?:\n[ \t]*)?ש["״]ח{_SPACE}({_AMOUNT}(?:\.[0-9]{{2}})?)[ \t]*$',
    re.MULTILINE,
)
_REGISTRATION = re.compile(r'^[ \t]*(58[0-9]{7})[ \t]*:[ \t]*ע["״]ר[ \t]*$', re.MULTILINE)
_SERIAL = r'([0-9]{2}/[0-9]{6})'
_RIVHIT_HEADING = re.compile(rf'^[ \t]*{_SERIAL} *:פרטי תשלום: קבל[הת] תרומה +מספר[ \t]*$', re.MULTILINE)
_RIVHIT_ORIGINAL = re.compile(rf'^[ \t]*מקור *{_SERIAL} *:מספר(?:[ \t]+|\n[ \t]*)קבל[הת] תרומה[ \t]*$', re.MULTILINE)
_RIVHIT_DUE = re.compile(rf'^[ \t]*(?:({_CENTS}) *:{_TOTAL} לתשלום|({_CENTS})\n[ \t]*:{_TOTAL} לתשלום)[ \t]*$', re.MULTILINE)
_RIVHIT_PAID = re.compile(rf'^[ \t]*({_CENTS})(?: *:|\n[ \t]*:){_TOTAL}[ \t]*$', re.MULTILINE)
_RIVHIT_DATE = re.compile(rf'^[ \t]*{_DATE} *:תאריך(?!\S)', re.MULTILINE)
_RIVHIT_CHARGE = re.compile(rf'^[ \t]*{_DATE}(?:[ \t]+|\n[ \t]*)[0-9]{{2}}:[0-9]{{2}}:[0-9]{{2}}(?!\S)', re.MULTILINE)
_RIVHIT_ILS = re.compile(r'^[ \t]*שקל חדש(?!\S)', re.MULTILINE)
_RIVHIT_PAYEE = re.compile(r'^[ \t]*58[0-9]{7} +מספר מוסד(?:[ \t]+|\n[ \t]*)([א-ת][א-ת \-״"\']+)[ \t]*$', re.MULTILINE)
_RIVHIT_ADDRESSEE = re.compile(
    rf'^[ \t]*(?:58[0-9]{{7}} *מספר +[א-ת]+[ \t]*)?[0-9]+ *:מספרכם *:לכבוד[ \t]*\n'
    rf'[ \t]*[0-9/]{{10}} *:תאריך[ \t]*\n[ \t]*([א-ת]+(?: +[א-ת]+)+)[ \t]*$',
    re.MULTILINE,
)


@dataclass(frozen=True)
class LegacyReceipt:
    number: str
    donated: str
    amount: Decimal
    organization: str = ''
    donor: str = ''


def _amount(value):
    return Decimal(value.replace(',', ''))


def _compact_receipt(text):
    headers = list(_COMPACT_HEADER.finditer(text))
    table = _COMPACT_TABLE.search(text)
    if not headers or not table:
        return None
    totals = _COMPACT_TOTAL.findall(text, table.end())
    if len(headers) != 1 or len(totals) != 1 or table.start() < headers[0].end():
        return False
    header = headers[0]
    number, *parts = header.groups()
    donated = _calendar_date(*(parts[:3] if number else parts[3:6]))
    amount = _amount(totals[0])
    dates = {_calendar_date(*parts) for parts in _COMPACT_DATE.findall(text)}
    if not donated or dates != {donated} or amount <= 0:
        return False
    registration = _REGISTRATION.search(text, 0, header.start())
    preceding = text[:registration.start()].splitlines() if registration else []
    issuer = next((line.strip() for line in preceding if re.search(r'ע[״"]ר', line)), '')
    return LegacyReceipt(number or parts[-1], donated, amount, issuer)


def _rivhit_receipt(text):
    payment = list(_RIVHIT_HEADING.finditer(text))
    original = list(_RIVHIT_ORIGINAL.finditer(text))
    if not payment or not original:
        return None
    if len(payment) != 1 or len(original) != 1 or payment[0][1] != original[0][1]:
        return False
    if payment[0].end() >= original[0].start():
        return False
    block = text[payment[0].end():original[0].start()]
    paid = {_amount(value) for value in _RIVHIT_PAID.findall(block)}
    due = {_amount(a or b) for a, b in _RIVHIT_DUE.findall(text[:payment[0].start()])}
    dates = {_calendar_date(*parts) for parts in _RIVHIT_DATE.findall(text[original[0].end():])}
    charges = {_calendar_date(*parts) for parts in _RIVHIT_CHARGE.findall(block)}
    if (len(paid) != 1 or paid != due or min(paid) <= 0 or not _RIVHIT_ILS.search(block)
            or len(dates) != 1 or None in dates or dates != charges):
        return False
    payee = _RIVHIT_PAYEE.search(text)
    donor = _RIVHIT_ADDRESSEE.search(text[original[0].end():])
    return LegacyReceipt(original[0][1], next(iter(dates)), next(iter(paid)),
                         payee[1].strip() if payee else '', donor[1].strip() if donor else '')


def legacy_receipt(*texts):
    """Return complete, agreeing receipt evidence, False for conflicting readers."""
    texts = tuple(_IDENTIFIER_MARKS.sub('', text) for text in texts)
    results = []
    for text in texts:
        if not donation_text_evidence(text)[0]:
            continue
        results.extend(result for reader in (_compact_receipt, _rivhit_receipt)
                       if (result := reader(text)) is not None)
    proven = [result for result in results if result]
    if not proven:
        return False if results else None
    if (False in results or any(_OTHER_DOCUMENT_HEADING.search(text) for text in texts)
            or len({(r.number, r.donated, r.amount) for r in proven}) != 1):
        return False
    result = proven[0]
    organizations = {r.organization for r in proven if r.organization}
    donors = {r.donor for r in proven if r.donor}
    return LegacyReceipt(result.number, result.donated, result.amount,
                         next(iter(organizations)) if len(organizations) == 1 else '',
                         next(iter(donors)) if len(donors) == 1 else '')

