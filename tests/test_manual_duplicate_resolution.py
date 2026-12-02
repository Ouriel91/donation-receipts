from contextlib import closing
import json
import sys

import pytest

from src import main, product
from src.combined_report import run_combined
from src.delta_sync import managed_rows
from src.manual_receipts import resolve_manual_duplicate, run_manual
from src.sync_state import SyncError, digest
from src.sync_workbook import ID_HEADER, INDEX, SORT_ROW, load
from src.user_scope import UserScope, annual_report
from tests.test_manual_lifecycle import setup
from tests.test_manual_review_quality import readers
from tests.test_product_coordination import dt, setup_product
from tests.test_sync import env, total
from tests.test_user_scope import register


YEAR = 2026
TEXT = 'עמותה סינטטית\nעמותה רשומה: 580000019\n24/01/2026\nקבלה על תרומה 00583\n₪ 47'
ORIGINAL = b'%PDF-1.4 fictional original for duplicate resolution'
VARIANT = b'%PDF-1.4 fictional rendering of the same donation'
REASON = 'Confirmed against the indexed original'


def queue(scope, monkeypatch, raw=ORIGINAL):
    readers(monkeypatch, TEXT)
    inbox = scope.receipts / 'manual/inbox'
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / 'original.pdf').write_bytes(ORIGINAL)
    assert run_manual(scope, YEAR)['published'] == 1
    (inbox / 'repeat.pdf').write_bytes(raw)
    result = run_manual(scope, YEAR)
    assert result['manual_review'] == result['manual_duplicates'] == 1
    owner = digest(ORIGINAL)
    review_id = f'{owner}:duplicate' if raw == ORIGINAL else digest(raw)
    return review_id, owner


def report(scope, year=YEAR):
    return annual_report(scope.reports, 'manual', year)


def intake(scope):
    return scope.runtime / 'manual-intake.json'


def review_entry(scope, review_id):
    key, _, suffix = review_id.partition(':')
    return json.loads(intake(scope).read_bytes())['duplicates' if suffix else 'documents'][key]


def pending_report_rows(path):
    with closing(load(path)) as workbook:
        review, = (sheet for sheet in workbook if sheet['A1'].value == 'SHA-256')
        return list(review.iter_rows(min_row=2, values_only=True))


def financial_proof(path):
    with closing(load(path)) as workbook:
        entries, rows = managed_rows(workbook)
        links = {publication: tuple(cell.hyperlink.target for cell in sheet[row] if cell.hyperlink)
                 for publication, (sheet, row) in rows.items()}
        return total(workbook), {key: entry['documents'] for key, entry in entries.items()}, links


@pytest.mark.parametrize('raw', [ORIGINAL, VARIANT])
def test_resolution_preserves_publication_and_later_submissions(env, monkeypatch, raw):
    scope, inbox = setup(env, monkeypatch)
    item, owner = queue(scope, monkeypatch, raw)
    run_manual(scope, YEAR - 1)
    run_combined(scope, YEAR)
    original_publication = financial_proof(report(scope))
    combined = annual_report(scope.reports, 'combined', YEAR)
    with closing(load(combined)) as workbook:
        assert total(workbook) == 47
    combined_before = combined.read_bytes()
    annual_before = report(scope).read_bytes()
    catalog = scope.runtime / 'sync-manual.json'
    catalog_before = catalog.read_bytes()
    sources = {path: path.read_bytes() for path in inbox.parent.rglob('*.pdf')}
    assert sorted(sources.values()) == sorted([ORIGINAL, raw])
    if raw == VARIANT:
        before = intake(scope).read_bytes()
        with pytest.raises(SyncError, match='explicitly'):
            resolve_manual_duplicate(scope, YEAR, item, owner, REASON)
        assert intake(scope).read_bytes() == before

    options = {'confirm_logical': raw == VARIANT}
    assert resolve_manual_duplicate(scope, YEAR, item, owner, REASON, **options)
    after = intake(scope).read_bytes()
    event = review_entry(scope, item)['duplicate_resolution']
    assert event['basis'] == ('byte_identical' if raw == ORIGINAL else 'confirmed_financial_identity')
    assert (event['owner_publication_id'], event['owner_sha256'], event['review_id']) == (
        next(iter(original_publication[1])), owner, item)
    assert event['reason'] == REASON and event['at']
    assert not resolve_manual_duplicate(scope, YEAR, item, owner, 'Repeated request', **options)
    assert intake(scope).read_bytes() == after
    assert report(scope).read_bytes() == annual_before
    assert catalog.read_bytes() == catalog_before and combined.read_bytes() == combined_before

    (inbox / 'later-submission.pdf').write_bytes(raw)
    for year in (YEAR, YEAR - 1):
        result = run_manual(scope, year)
        assert result['manual_review'] == result['published'] == 0
        assert pending_report_rows(report(scope, year)) == []
    run_combined(scope, YEAR)
    assert combined.read_bytes() == combined_before
    assert financial_proof(report(scope)) == original_publication
    assert review_entry(scope, item)['duplicate_resolution'] == event
    assert {path: path.read_bytes() for path in inbox.parent.rglob('*.pdf')} == sources


@pytest.mark.parametrize('which', ['owner', 'review'])
@pytest.mark.parametrize('damage', ['missing', 'different'])
def test_resolution_refuses_missing_or_changed_pdf(env, monkeypatch, which, damage):
    scope, inbox = setup(env, monkeypatch)
    item, owner = queue(scope, monkeypatch)
    target = next(inbox.parent.glob(f'*/**/{owner}.pdf')) if which == 'owner' else (
        inbox.parent / review_entry(scope, item)['paths'][0])
    if damage == 'missing':
        target.unlink()
    else:
        target.write_bytes(b'%PDF-1.4 different synthetic content')
    before = intake(scope).read_bytes()
    with pytest.raises((FileNotFoundError, ValueError)):
        resolve_manual_duplicate(scope, YEAR, item, owner, REASON)
    assert intake(scope).read_bytes() == before


def test_resolution_requires_byte_equality_even_for_a_matching_digest(env, monkeypatch):
    scope, inbox = setup(env, monkeypatch)
    item, owner = queue(scope, monkeypatch)
    target = inbox.parent / review_entry(scope, item)['paths'][0]
    target.write_bytes(VARIANT)
    monkeypatch.setattr('src.manual_receipts.digest', lambda raw: owner if raw == VARIANT else digest(raw))
    with pytest.raises(SyncError, match='PDF sources'):
        resolve_manual_duplicate(scope, YEAR, item, owner, REASON)
    assert review_entry(scope, item)['stage'] == 'review'


@pytest.mark.parametrize('raw', [ORIGINAL, VARIANT])
def test_conflicting_published_amount_is_preserved(env, monkeypatch, raw):
    scope, _ = setup(env, monkeypatch)
    item, owner = queue(scope, monkeypatch, raw)
    with closing(load(report(scope))) as workbook:
        _, rows = managed_rows(workbook)
        (sheet, row), = rows.values()
        amount, = (cell for cell in sheet[row] if cell.value == 47)
        amount.value = 61
        workbook.save(report(scope))
    with pytest.raises(SyncError, match='published identity conflict'):
        resolve_manual_duplicate(scope, YEAR, item, owner, REASON, confirm_logical=raw == VARIANT)
    assert review_entry(scope, item)['stage'] == 'review'


def test_logical_duplicate_requires_a_compatible_complete_identity(env, monkeypatch):
    scope, _ = setup(env, monkeypatch)
    item, owner = queue(scope, monkeypatch, VARIANT)
    state = json.loads(intake(scope).read_bytes())
    state['documents'][item]['metadata']['receipt_number'] = ''
    intake(scope).write_text(json.dumps(state), encoding='utf-8')
    with pytest.raises(SyncError, match='complete compatible identity'):
        resolve_manual_duplicate(scope, YEAR, item, owner, REASON, confirm_logical=True)
    assert review_entry(scope, item)['stage'] == 'review'


def test_resolution_refuses_multiple_indexed_owners(env, monkeypatch):
    scope, _ = setup(env, monkeypatch)
    item, owner = queue(scope, monkeypatch)
    with closing(load(report(scope))) as workbook:
        entries, rows = managed_rows(workbook)
        publication, = entries
        sheet, row = rows[publication]
        second = 'd-' + digest(b'fictional second owner')
        replacement = {ID_HEADER: second, SORT_ROW: sheet.max_row + 1}
        sheet.append([replacement.get(sheet.cell(1, cell.column).value, cell.value) for cell in sheet[row]])
        workbook[INDEX].append([second, json.dumps(entries[publication])])
        workbook.save(report(scope))
    with pytest.raises(SyncError, match='exactly one active indexed'):
        resolve_manual_duplicate(scope, YEAR, item, owner, REASON)
    assert review_entry(scope, item)['stage'] == 'review'


def test_cli_selects_scoped_review_item_without_refreshing_other_user(env, monkeypatch, capsys):
    scope, _ = setup(env, monkeypatch)
    other = register(env[0], 'beta')
    item, owner = queue(scope, monkeypatch)
    assert queue(other, monkeypatch) == (item, owner)
    baseline = intake(other).read_bytes(), report(other).read_bytes()
    monkeypatch.setattr(main.UserScope, 'open', lambda user: UserScope(user, scope.project))
    monkeypatch.setattr(sys, 'argv', ['donation-receipts', '--user', scope.user, '--mode', 'manual',
                                     '--year', str(YEAR), '--resolve-manual-duplicate', item, owner, REASON])
    main.main()
    assert "'manual_duplicate_resolved': 1" in capsys.readouterr().out
    assert review_entry(scope, item)['stage'] == 'resolved_duplicate'
    assert (intake(other).read_bytes(), report(other).read_bytes()) == baseline
    assert review_entry(other, item)['stage'] == 'review'


def test_product_delta_refreshes_all_affected_review_sheets(setup_product, monkeypatch):
    project, provider, _ = setup_product
    scope = register(project, 'alpha')
    item, owner = queue(scope, monkeypatch)
    run_manual(scope, YEAR - 1)
    assert all(pending_report_rows(report(scope, year)) for year in (YEAR, YEAR - 1))
    expected = financial_proof(report(scope))
    assert resolve_manual_duplicate(scope, YEAR, item, owner, REASON)
    result = product.run_product(scope, provider, now=dt('2026-04-02'),
                                 initial_floor='2026-03-31T00:00:00+00:00')
    assert result['status'] == 'success'
    assert result['stages']['manual']['manual_review'] == 0
    assert all(pending_report_rows(report(scope, year)) == [] for year in (YEAR, YEAR - 1))
    assert financial_proof(report(scope)) == expected
