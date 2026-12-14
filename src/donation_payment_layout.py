"""Read a numbered donation heading and the payment table on the same page."""

from decimal import Decimal
from itertools import pairwise
import re

HEADING = re.compile(r"(?:תרומה[ \t]+מס[׳'’]|מס[׳'’]?[ \t]+תרומה)")
RECEIPT_NUMBER = re.compile(r"[0-9]+/[0-9]+/[0-9]+")
MONEY = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\.[0-9]{2}")
_MONEY_OR_INTEGER = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{2})?")
_QUOTES = str.maketrans("", "", "'׳’\"״“”.")
_NUMBER_LABEL = re.compile(r"NO\.?(?P<prefix>[0-9][0-9/]*)?", re.ASCII | re.IGNORECASE)


def _center(word):
    return (word[0] + word[2]) / 2


def _row(words, anchor):
    y = (anchor[1] + anchor[3]) / 2
    return sorted((word for word in words
                   if abs((word[1] + word[3]) / 2 - y) <= min(word[3] - word[1], anchor[3] - anchor[1]) / 3),
                  key=lambda word: word[0])


def _labels(row, *spellings):
    words = [(word, word[4].translate(_QUOTES)) for word in row]
    words = [(word, token) for word, token in words if token]
    matches = []
    for spelling in spellings:
        for start in range(len(words) - len(spelling) + 1):
            selected = words[start:start + len(spelling)]
            tokens = tuple(token for _, token in selected)
            if tokens in (spelling, spelling[::-1]):
                matches.append((selected[0][0][0], selected[-1][0][2]))
    return matches


def _receipt_numbers(words):
    numbers = set()
    for label in words:
        match = _NUMBER_LABEL.fullmatch(label[4])
        if match is None:
            continue
        row = _row(words, label)
        if len(_labels(row, ('תרומה', 'מס'))) != 1:
            continue
        parts = [match['prefix']] if match['prefix'] else []
        right = label[2]
        for token in row[row.index(label) + 1:]:
            if token[0] - right > label[3] - label[1] or not re.fullmatch(r'[0-9/]+', token[4]):
                break
            parts.append(token[4])
            right = token[2]
        number = ' '.join(parts)
        if re.fullmatch(r'[0-9]+ */ *[0-9]+ */ *[0-9]+', number):
            numbers.add(number.replace(' ', ''))
    return numbers


def _table_amounts(words, receipt_year):
    tables = []
    for anchor in words:
        if anchor[4] != 'תשלומים':
            continue
        row = _row(words, anchor)
        headers = [_labels(row, ('סכום', 'תשלום')), [(anchor[0], anchor[2])],
                   _labels(row, ('סהכ', 'לשנה'), ('סה', 'כ', 'לשנה')),
                   _labels(row, ('שנת', 'המס'))]
        if not all(len(label) == 1 for label in headers):
            continue
        columns = [label[0] for label in headers]
        if any(left[1] >= right[0] for left, right in pairwise(columns)):
            continue
        height = anchor[3] - anchor[1]
        row_end = anchor[3] + height
        values = [[] for _ in columns]
        more_payments = False
        for word in words:
            if word[1] <= anchor[1] + height / 2:
                continue
            for index, (left, right) in enumerate(columns):
                if left <= _center(word) <= right:
                    if word[1] <= row_end:
                        values[index].append(word)
                    elif index in (0, 2) and _MONEY_OR_INTEGER.fullmatch(word[4]):
                        # The layout has no explicit end rule. Any later amount
                        # in these columns leaves the payment ambiguous.
                        more_payments = True
        value = None
        if not more_payments and all(len(column) == 1 for column in values):
            cells = [column[0] for column in values]
            payment, installments, annual, tax_year = (cell[4] for cell in cells)
            if (len(_row(cells, cells[0])) == 4
                    and installments == '1' and tax_year == str(receipt_year)
                    and MONEY.fullmatch(payment) and MONEY.fullmatch(annual)):
                payment = Decimal(payment.replace(',', ''))
                if payment > 0 and payment == Decimal(annual.replace(',', '')):
                    value = payment
        tables.append(value)
    return tables


def extract_payment_layout(path, receipt_year):
    """Return receipt IDs and a proven amount, or `None` for other layouts."""
    try:
        import pymupdf
    except ImportError:
        return None
    numbers, amounts = set(), []
    with pymupdf.open(path) as pdf:
        for page in pdf:
            words = page.get_text('words')
            page_numbers = _receipt_numbers(words)
            if page_numbers or any(len(_labels(_row(words, word), ('תרומה', 'מס'))) == 1
                                   for word in words if word[4] == 'תרומה'):
                page_amounts = _table_amounts(words, receipt_year)
                if page_amounts:
                    numbers.update(page_numbers)
                    amounts.extend(page_amounts)
    if not numbers or not amounts:
        return None
    proven = len(numbers) == len(amounts) == 1 and amounts[0] is not None
    return numbers, amounts[0] if proven else None
