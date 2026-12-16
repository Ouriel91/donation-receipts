from dataclasses import asdict
from decimal import Decimal
import json
from unittest.mock import Mock

import pytest

from src.association_correction import malformed_association_proposal
from src.legacy_receipt_layout import legacy_receipt
from src.manual_receipts import _inspect, _retry_review
from src.receipt_metadata_extractor import ReceiptMetadata, resolve_identifier_evidence
from src.sync_state import digest, stage_saved_table_amounts


COMPACT = '''לכבוד:
טל שלום
עמותת חסד מדגימה ע״ר
580123456 : ע"ר
מקור
27/09/2024 :תאריך הפקה מקור- 71284 # קבלה
#תיאור מוצר
סה"כ כמות
חברות שנתית | 1.00
סה"כ
ש"ח 835
תודה על תרומתכם
'''
RIVHIT = '''96.70 :סה"כ לתשלום
19/038172 :פרטי תשלום: קבלת תרומה מספר
שקל חדש מספר כרטיס תאריך פרעון
96.70 4321 02/08/2024 התקבל בכרטיס
96.70 :סה"כ
18/07/2024 19:43:18 ABS
580123456 מספר מוסד עמותת חסד מדגימה
מקור 19/038172 :מספר
קבלת תרומה
7853441 :מספרכם:לכבוד
18/07/2024 :תאריך
טל שלום
'''


@pytest.mark.parametrize('text, number, amount, date', [
    (COMPACT, '71284', '835', '27/09/2024'),
    (COMPACT.replace('27/09/2024 :תאריך הפקה מקור- 71284 # קבלה',
                     '71284 # קבלה27/09/2024 :תאריך הפקה'), '71284', '835', '27/09/2024'),
    (RIVHIT, '19/038172', '96.70', '18/07/2024'),
])
def test_legacy_financial_proof(text, number, amount, date):
    proof = legacy_receipt(text)
    assert (proof.number, proof.amount, proof.donated) == (number, Decimal(amount), date)
    assert proof.organization.startswith('עמותת חסד מדגימה')


@pytest.mark.parametrize('text', [
    COMPACT.replace('ש"ח 835', '835'),
    COMPACT.replace('ש"ח 835', 'ש"ח 835\nסה"כ ש"ח 200'),
    COMPACT.replace('27/09/2024', '31/09/2024'),
    COMPACT + '\n15/12/2023 :תאריך תשלום',
    COMPACT.replace('תודה על תרומתכם', 'פריטים למכירה'),
    COMPACT + '\nחשבונית מס\n',
    RIVHIT.replace('96.70 :סה"כ לתשלום', '97.10 :סה"כ לתשלום'),
    RIVHIT.replace('18/07/2024 19:43:18', '19/07/2024 19:43:18'),
    RIVHIT.replace('מקור 19/038172', 'מקור 19/038173'),
    RIVHIT.replace('שקל חדש', 'דולר'),
])
def test_unproven_legacy_receipt_stays_unverified(text):
    assert not legacy_receipt(text)


def test_disagreeing_pdf_readers_hold_the_legacy_receipt():
    assert legacy_receipt(COMPACT, COMPACT.replace('ש"ח 835', 'ש"ח 836')) is False
    assert legacy_receipt(COMPACT, COMPACT + '\nחשבונית מס\n') is False


@pytest.mark.parametrize('heading', [
    "קבלה תרומה מס׳ 75437", "קבלה תרומה מס’ 75437", 'קבלה תרומה מס":75437',
    'מקור - 75437 ’ מס תרומה קבלה', "רוקמ - 75437 ' סמ המורת הלבק",
])
def test_marked_donation_receipt_heading(heading):
    meta = ReceiptMetadata(registration_number='580123456', donor_id='123456789')
    resolve_identifier_evidence(meta, heading + '\nמספר אישור דיווח התרומה לרשות המסים: 39178')
    assert meta.receipt_number == '75437'
    assert meta.tax_report_number == '39178'


@pytest.mark.parametrize('heading', [
    "תרומה מס׳ 75437", "קבלה תרומה מס׳ 580123456",
    "קבלה תרומה מס׳ 123456789", "קבלה תרומה מס׳ 39178",
    "קבלה תרומה מס׳\nסכום: 75437",
])
def test_other_fields_do_not_become_receipt_numbers(heading):
    meta = ReceiptMetadata(registration_number='580123456', donor_id='123456789')
    resolve_identifier_evidence(meta, heading + '\nמספר זהות: 123456789'
                                '\nמספר אישור דיווח התרומה לרשות המסים: 39178')
    assert not meta.receipt_number


class Registry:
    def __init__(self, records):
        self.records = records

    def official_identity(self, number):
        name = self.records.get(number)
        return {'registration_number': number, 'official_name': name} if name else None


@pytest.mark.parametrize('issuer', [
    'עמותה חסד מדגימה (מספר 5801238456)',
    'מדגימה חסד\n5801238456 עמותה',
])
def test_ten_digits_need_unique_registry_and_matching_issuer(issuer):
    cache = Registry({'580123456': 'חסד מדגימה (ע~ר)'})
    proof = malformed_association_proposal([issuer], cache)
    assert proof['original'] == '5801238456'
    assert proof['registry']['registration_number'] == '580123456'


@pytest.mark.parametrize('issuer, names', [
    ('עמותה חסד אחרת (מספר 5801238456)', {'580123456': 'חסד מדגימה'}),
    ('מספר תורם 5801238456', {'580123456': 'חסד מדגימה'}),
    ('עמותה חסד מדגימה (מספר 5801238456)', {}),
    ('עמותה חסד מדגימה (מספר 5801238456)', {'580123456': 'חסד מדגימה', '580123846': 'עמותה אחרת'}),
    ('עמותה חסד מדגימה (מספר 5801238456)\nעמותה חסד אחר (מספר 5801238457)',
     {'580123456': 'חסד מדגימה'}),
    ('עמותה חסד מדגימה (מספר 5801238456)\nעמותה חסד אחר (מספר 5801238456)',
     {'580123456': 'חסד מדגימה'}),
])
def test_ten_digits_stay_uncorrected_without_unambiguous_proof(issuer, names):
    assert malformed_association_proposal([issuer], Registry(names)) is None


def test_manual_uses_receipt_heading_and_transaction_date(tmp_path, monkeypatch):
    from src import receipt_summary

    for attr in ('extract_text_from_pdf', 'extract_text_from_pdf_pymupdf'):
        monkeypatch.setattr(receipt_summary, attr, lambda path: RIVHIT)
    monkeypatch.setattr(receipt_summary, 'extract_tax_layout', lambda path: ())
    source = tmp_path / '08_02_24__7853441.pdf'
    source.write_bytes(b'%PDF- fake')
    meta, reason = _inspect(source, source.read_bytes(), 2024)
    assert reason is None
    assert (meta.receipt_date, meta.amount, meta.receipt_number) == ('18/07/2024', '96.70', '19/038172')
    assert (meta.registration_number, meta.organization_name, meta.donor_name) == (
        '580123456', 'עמותת חסד מדגימה', 'טל שלום')


def test_selected_manual_retry_retains_original_and_is_repeatable(tmp_path, monkeypatch):
    from src import receipt_summary

    for attr in ('extract_text_from_pdf', 'extract_text_from_pdf_pymupdf'):
        monkeypatch.setattr(receipt_summary, attr, lambda path: RIVHIT)
    monkeypatch.setattr(receipt_summary, 'extract_tax_layout', lambda path: ())
    raw = b'%PDF- synthetic'
    key = digest(raw)
    review = tmp_path / 'review' / f'{key}.pdf'
    review.parent.mkdir()
    review.write_bytes(raw)
    record = {'metadata': {'file_name': 'receipt.pdf'}, 'paths': [f'review/{key}.pdf'],
              'reason': 'missing_or_ambiguous_date_or_amount', 'stage': 'review'}
    intake = {'documents': {key: record}}
    index = tmp_path / 'intake.json'
    catalog = {'documents': {}}
    assert _retry_review(tmp_path, 2024, intake, index, catalog, (key,)) == 1
    assert _retry_review(tmp_path, 2024, intake, index, catalog, (key,)) == 0
    assert review.read_bytes() == (tmp_path / record['paths'][0]).read_bytes() == raw


def test_verified_totals_without_an_issuer_are_held(tmp_path, monkeypatch):
    from src import receipt_summary

    for attr in ('extract_text_from_pdf', 'extract_text_from_pdf_pymupdf'):
        monkeypatch.setattr(receipt_summary, attr, lambda path: COMPACT.replace('580123456', '5801234560'))
    monkeypatch.setattr(receipt_summary, 'extract_tax_layout', lambda path: ())
    meta = receipt_summary._extract_row(tmp_path / 'test.pdf', 'primary', None, 2024)
    assert not meta.amount
    assert not meta.receipt_date_verified


@pytest.mark.parametrize('old_number, protected, recovered', [
    ('', False, True), ('71284', False, True), ('71285', False, False), ('', True, False),
])
def test_saved_pdf_recovery_checks_receipt_and_decisions(tmp_path, monkeypatch, old_number, protected, recovered):
    source = tmp_path / 'spouse/2024/09_September/test.pdf'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'%PDF- synthetic')
    sha = digest(source.read_bytes())
    old = ReceiptMetadata(registration_number='580123456', receipt_number=old_number,
                          receipt_date='27/09/2024')
    fresh = ReceiptMetadata(registration_number='580123456', receipt_number='71284',
                            receipt_date='27/09/2024', amount='835', receipt_date_verified=True,
                            payment_total_verified=True)
    entry = {'metadata': asdict(old), 'paths': [source.relative_to(tmp_path/'spouse').as_posix()],
             'publication_pending': 'invalid_donation_amount', 'table_amount_revision': 1}
    if protected:
        entry['review_decision'] = {'action': 'distinct'}
    state = {'documents': {sha: entry}}
    monkeypatch.setattr('src.sync_state._extract_row', lambda *args: fresh)
    stage_saved_table_amounts(state, tmp_path, 'spouse', None, {2024})
    assert entry['metadata']['amount'] == ('835' if recovered else '')


@pytest.mark.parametrize('old_date, recovered', [('02/08/2024', True), ('02/08/2025', False)])
def test_saved_rivhit_receipt_recovers_only_in_the_authorized_year(tmp_path, monkeypatch, old_date, recovered):
    source = tmp_path / 'spouse/2024/08_August/test.pdf'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'%PDF- synthetic')
    sha = digest(source.read_bytes())
    old = ReceiptMetadata(registration_number='580123456', receipt_number='19/038172', receipt_date=old_date)
    fresh = ReceiptMetadata(registration_number='580123456', receipt_number='19/038172',
                            receipt_date='18/07/2024', amount='96.70', receipt_date_verified=True,
                            payment_total_verified=True)
    entry = {'metadata': asdict(old), 'paths': ['2024/08_August/test.pdf'],
             'publication_pending': 'deferred_tax_year', 'table_amount_revision': 1}
    monkeypatch.setattr('src.sync_state._extract_row', lambda *args: fresh)
    stage_saved_table_amounts({'documents': {sha: entry}}, tmp_path, 'spouse', None, {int(old_date[-4:])})
    assert entry['metadata']['receipt_date'] == ('18/07/2024' if recovered else old_date)
    assert entry.get('original_extracted_receipt_date') == (old_date if recovered else None)


def test_published_legacy_issuer_correction_from_preview_to_combined(tmp_path, monkeypatch):
    from src import receipt_summary
    from src.combined_report import _read, run_combined
    from src.organization_cache import OrganizationCache
    from src.section46_live import LiveSection46
    from src.sync import run_annual_full
    from src.sync_state import refresh_selected_identifiers, review_identifiers
    from src.user_scope import UserScope

    private = tmp_path / 'private'
    registry = tmp_path / 'registry'
    registry.mkdir()
    monkeypatch.setenv('DONATION_RECEIPTS_PRIVATE_ROOT', str(private))
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    scope = UserScope.open('example', tmp_path / 'project')
    scope.create()
    scope.configure('spouse', 'spouse@example.test')
    scope.runtime.mkdir(parents=True)
    name = 'עמותת חסד מדגימה ע״ר'
    csv = tmp_path / 'registry.csv'
    csv.write_text(f'מספר עמותה,שם עמותה בעברית\n580123456,{name}\n', encoding='utf-8-sig')
    OrganizationCache(scope.registry).import_registry(csv)
    text = COMPACT.replace('580123456 : ע"ר', '5801234560 עמותה')
    for attr in ('extract_text_from_pdf', 'extract_text_from_pdf_pymupdf'):
        monkeypatch.setattr(receipt_summary, attr, lambda path: text)
        monkeypatch.setattr(f'src.association_correction.{attr}', lambda path: text)
    monkeypatch.setattr(receipt_summary, 'extract_tax_layout', lambda path: ())
    monkeypatch.setattr('src.sync.LiveSection46', lambda path, cache: LiveSection46(
        path, cache, allowed_requests=set()))
    source = scope.receipts / 'spouse/2024/09_September/receipt.pdf'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'%PDF- synthetic')
    sha = digest(source.read_bytes())
    metadata = ReceiptMetadata(file_name=source.name, organization_name=name, receipt_number='71284',
                               receipt_date='27/09/2024', amount='835')
    entry = {'metadata': asdict(metadata), 'paths': ['2024/09_September/receipt.pdf'], 'logical_id': None,
             'table_amount_revision': 1, 'tax_layout_revision': 1}
    (scope.runtime/'sync-spouse.json').write_text(json.dumps({'version': 1, 'documents': {sha: entry}}))
    mail = Mock(side_effect=AssertionError('Gmail called during local recovery'))
    assert run_annual_full(scope, 'spouse', 2024, mail, resume_pending=True, refresh_base=True)['published'] == 1
    proposal = refresh_selected_identifiers(scope.receipts, scope.reports, scope.accounts, 'spouse',
                                            scope.runtime, 2024, [sha], public_registry=scope.registry)[0]
    change = proposal['proposals']['registration_number']
    assert change['value'] == '580123456' and change['evidence']['original'] == '5801234560'
    review_identifiers(scope.receipts, 'spouse', scope.runtime, 2024,
                       [(sha, 'registration_number', change['value'], change['published_before'])],
                       reports_dir=scope.reports, public_registry=scope.registry)
    run_annual_full(scope, 'spouse', 2024, mail, resume_pending=True, refresh_base=True)
    row, = _read(scope, 'spouse', 2024)[0]
    assert row.meta.registration_number == '580123456'
    assert row.publication == proposal['publication_id']
    assert run_combined(scope, 2024)['combined_donations'] == 1
    mail.assert_not_called()

