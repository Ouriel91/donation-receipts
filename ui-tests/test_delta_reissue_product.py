import sys
import pytest
import hashlib
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ui'))

from contextlib import closing
from tests import test_sync
from tests.test_sync import env, document, mail, total
from tests.test_delta_sync import NOW
from src.user_scope import UserScope
from src.delta_sync import run_delta, managed_rows
from src.sync_workbook import load, metadata
from src.user_scope import annual_report
from src.combined_report import run_combined


@pytest.mark.parametrize('repair', [False, True, 'interrupt'])
def test_product_reissue(env, monkeypatch, repair):
    from src import sync_workbook
    from src.delta_reconcile import reconcile
    from src.sync_state import SyncError
    import web_ui
    base, registry, provider, _ = env
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    user = UserScope.open("local", base)
    user.create()
    user.configure("primary", "alpha@example.test")
    provider.account_dir = user.account('primary')
    revised = document(variant='reissued')
    plain = test_sync.synthetic_text
    monkeypatch.setattr(test_sync, 'synthetic_text', lambda raw: plain(raw) + (
        'אישור דיווח: 456789\n' if raw == revised else ''))
    path = annual_report(user.reports, 'primary', 2026)
    monkeypatch.setattr(web_ui, 'scope', user)
    third = document(variant='third')
    originals = set()
    for ident, raw in [('first', document()), ('second', revised), ('third', third), ('third', third)]:
        repeat = raw in originals
        originals.add(raw)
        mail(provider, raw, msg=ident)
        args = dict(provider=provider, accounts_dir=user.accounts, receipts_dir=user.receipts,
                  reports_dir=user.reports, manifest_path=user.manifest, account='primary',
                  root=user.runtime, public_registry=user.registry, user=user.user,
                  identity_scope=user.identity_scope('primary'), now=NOW)
        if repair and raw == revised:
            # Simulate a previously released version that published two rows.
            with monkeypatch.context() as patch:
                patch.setattr(sync_workbook, '_verified_identity_pairs', lambda *a, **kw: {})
                run_delta(**args)
            with closing(load(path)) as wb:
                _, active = managed_rows(wb)
                assert len(active) == 2
                sheet, row = list(active.values())[-1]
                note = sheet.cell(row, sheet.max_column + 1)
                note.value = 'Manual annotation'
                annotation = sheet.title, note.coordinate
                wb.save(path)
            before = path.read_bytes()
            with pytest.raises(SyncError, match='Preview'):
                run_delta(**args)
            lock = path.with_name('~$' + path.name)
            lock.touch()
            with pytest.raises(ValueError, match='close Excel'):
                reconcile(user, 'primary', 2026)
            lock.unlink()
            preview = reconcile(user, 'primary', 2026)
            assert preview['removed'] == 1
            with pytest.raises(ValueError, match='Preview changed'):
                reconcile(user, 'primary', 2026, 'stale')
            assert path.read_bytes() == before
            if repair == 'interrupt':
                def fail_write(*args):
                    raise OSError('injected catalog failure')
                monkeypatch.setattr('src.delta_reconcile.atomic_json', fail_write)
                with pytest.raises(OSError, match='injected'):
                    reconcile(user, 'primary', 2026, preview['approval'])
                marker = json.loads((user.runtime / 'delta-repair-pending.json').read_bytes())
                backup = user.runtime / 'report-backups' / 'delta' / marker['snapshot']
                assert (backup / path.relative_to(base)).read_bytes() == before
                for name in ('sync-primary.json', 'delta-primary.json', 'product-run-state.json'):
                    assert (backup / user.runtime.relative_to(base) / name).read_bytes() == (user.runtime / name).read_bytes()
                combined = annual_report(user.reports, 'combined', 2026)
                assert (backup / combined.relative_to(base)).read_bytes() == combined.read_bytes()
                with pytest.raises(ValueError, match='Interrupted'):
                    reconcile(user, 'primary', 2026)
                with pytest.raises(ValueError, match='Interrupted'):
                    run_combined(user, 2026)
                with pytest.raises(ValueError, match='Restore'):
                    run_delta(**args)
                return
            reconcile(user, 'primary', 2026, preview['approval'])
            assert any(p.read_bytes() == before for p in user.runtime.rglob('.backup-*.xlsx'))
            assert reconcile(user, 'primary', 2026) == {'removed': 0}
        else:
            run_delta(**args)
        with closing(load(path)) as wb:
            entries, rows = managed_rows(wb)
            assert len(rows) == 1 and total(wb) == 100
            if repair and ident != 'first':
                assert wb[annotation[0]][annotation[1]].value == 'Manual annotation'
            entry = next(iter(entries.values()))
            assert set(entry['documents']) == {hashlib.sha256(data).hexdigest() for data in originals}
            assert originals <= {p.read_bytes() for p in user.receipts.rglob('*.pdf')}
            if ident != 'first':
                from src.report_layout import _report_field_columns
                sheet, row = next(iter(rows.values()))
                link = sheet.cell(row, _report_field_columns(sheet)['file_name']).hyperlink
                assert hashlib.sha256(revised).hexdigest() in link.target
                assert entry['representative_document'] == hashlib.sha256(revised).hexdigest()
                assert metadata(*next(iter(rows.values()))).tax_report_number == '456789'
        run_combined(user, 2026)
        current = path.read_bytes(), annual_report(user.reports, 'combined', 2026).read_bytes()
        if repeat:
            assert current == previous
        previous = current
        view = web_ui.snapshot(2026)
        assert not view['warning']
        assert len(view['rows']) == 1 and view['total'] == 100
        if ident != 'first':
            assert view['rows'][0]['tax'] == '456789'


@pytest.mark.parametrize('case', ['cleared', 'formula', 'distinct', 'existing', 'bridge', 'donor', 'tax'])
def test_reissue_requires_unambiguous_evidence(tmp_path, monkeypatch, case):
    from tests.test_release_identity_candidate import fixtures
    from src import sync_workbook as sw
    rows, entries, state, base = fixtures(tmp_path, monkeypatch, conflict=case == 'tax')
    sheet, row = rows['p2']
    if case == 'cleared':
        entries['p2']['managed'] = {sw.COLUMN_HEADERS_HE['tax_report_number']: '123456'}
    elif case == 'formula':
        sheet.cell(row, 5).value = '=1'
    elif case in ('distinct', 'existing'):
        state['documents'][entries['p2']['documents'][0]]['review_decision'] = {'action': case}
    elif case == 'bridge':
        sheet.append([sheet.cell(row, col).value if col != 2 else None for col in range(1, 8)])
        rows['bridge'] = (sheet, sheet.max_row)
    elif case == 'donor':
        for index in (2, 3):
            sheet.cell(index, 6).value = str(index)
    assert sw._verified_identity_pairs(rows, entries, state, base) == {}
