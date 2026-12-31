import os
import sys
import pytest
import hashlib
import json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'ui'))

from contextlib import closing
from tests import test_sync
from test_review_phase3 import scope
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
        if ident == 'first':
            provider.fetch_emails.return_value[0]['attachments'][0]['filename'] = '12345O.pdf'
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
            with pytest.raises(web_ui.Notice, match='Excel'):
                web_ui.dispatch('duplicate-preview', dict(account='primary', year=2026))
            lock.unlink()
            from src.delta_reconcile import audit
            run_combined(user, 2026)
            assert web_ui.snapshot(2026)['warning']
            saved = {p: p.read_bytes() for p in base.rglob('*') if p.is_file()}
            counts = audit(user, web_ui.snapshot)['years'][2026]
            assert counts['verified'] == counts['RESERVED_SINGLE_ROLE'] == 1
            assert counts['ACCOUNT_ROWS'] == counts['UI_ROWS'] == 2
            assert {p: p.read_bytes() for p in base.rglob('*') if p.is_file()} == saved
            request = dict(account='primary', year=2026)
            with monkeypatch.context() as patch:
                def conflict(*args, **kwargs):
                    raise SyncError('historical_source_conflict', 'synthetic')
                patch.setattr('src.delta_reconcile.reconcile', conflict)
                with pytest.raises(web_ui.Notice, match='מקורות'):
                    web_ui.dispatch('duplicate-preview', request)
            with monkeypatch.context() as patch:
                def unexpected(*args, **kwargs):
                    raise RuntimeError('synthetic failure')
                patch.setattr('src.delta_reconcile.reconcile', unexpected)
                with pytest.raises(RuntimeError, match='synthetic failure'):
                    web_ui.dispatch('duplicate-preview', request)
            preview = web_ui.dispatch('duplicate-preview', request)
            assert preview['removed'] == 1
            assert float(preview['amounts'][0]) == 100
            with pytest.raises(ValueError, match='Preview changed'):
                reconcile(user, 'primary', 2026, 'stale')
            assert path.read_bytes() == before
            if repair == 'interrupt':
                def fail_write(*args):
                    raise OSError('injected catalog failure')
                monkeypatch.setattr('src.delta_reconcile.atomic_json', fail_write)
                with pytest.raises(web_ui.Notice, match='לשחזר'):
                    web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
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
            web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
            with pytest.raises(web_ui.Notice):
                web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
            counts = audit(user, web_ui.snapshot)['years'][2026]
            assert counts['consolidated'] == counts['UI_ROWS'] == 1
            assert counts['verified'] == counts['SOURCE_MISMATCH'] == counts['UI_MISMATCH'] == 0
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


@pytest.mark.parametrize('left,right,allowed', [
    ('Copy of receipt', 'plain', True), ('scan_c', 'plain', True),
    ('123O', 'plain', True), ('plain', '123C', True),
    ('123O', '123O', True), ('x ORIGINAL', 'plain', True),
    ('plain', 'x_COPY', True), ('123O', '123C', False),
    ('x ORIGINAL', 'x COPY', False), ('0123O', '123C', False),
    ('Alpha123XYZ_AB123456o', 'Bravo456ABC_XY654321c', True),
    ('Alpha123XYZ_AB123456o__2', 'Bravo456ABC_XY654321c', False),
    ('copy_pre123O', 'next123C', False), ('pre123O', 'next123O', False),
    ('pre123O', '123C', False), ('123O__2', '123C__3', False),
    ('x ORIGINAL', 'x COPY__2', False),
    ('ORIGINAL-x', 'COPY-x', False), ('123C__2', 'plain', False),
    ('123C', '123C', True), ('123O', '0123O', False),
])
def test_role_reissue(tmp_path, monkeypatch, left, right, allowed):
    from tests.test_release_identity_candidate import fixtures
    from src import sync_workbook as sw
    rows, entries, state, base = fixtures(tmp_path, monkeypatch)
    for item, name in zip(state['documents'].values(), (left, right)):
        item['attachment_origins'] = [name + '.pdf']
    result = sw._verified_reissue(list(rows), rows, entries, state, base)
    assert result == (entries['p3']['documents'][0] if allowed else None)


def test_final_veto_diagnostics(tmp_path, monkeypatch):
    from tests.test_release_identity_candidate import fixtures
    from src import sync_workbook as sw
    rows, entries, state, base = fixtures(tmp_path, monkeypatch)
    doc = entries['p2']['documents'][0]
    entries['p3']['documents'] = [doc]
    rows['p3'][0].cell(3, 5).value = None
    reasons = []
    assert not sw._verified_reissue(list(rows), rows, entries, state, base, diagnostics=reasons)
    assert reasons == ['REPEATED_SHA']


def test_audit_across_sources_and_years(scope, monkeypatch, capsys):
    from test_review_phase3 import seed
    from src.delta_reconcile import audit
    import web_ui
    scope.configure('second', 'second@example.invalid')
    for account, year in [('box', 2023), ('manual', 2023), ('second', 2024)]:
        request, _, _ = seed(scope, account, day='', amount='400')
        request['date'] = f'{year}-02-17'
        web_ui.dispatch('review-fields', request)
    report = audit(scope, web_ui.snapshot)
    assert report['accounts'] == 2
    years = report['years']
    assert set(years) == {2023, 2024}
    assert years[2023]['MANUAL'] == years[2023]['ACCOUNT_ROWS'] == 1
    assert years[2023]['CROSS_CONSOLIDATED'] == 1
    combined = web_ui.snapshot(2023)
    with pytest.raises(web_ui.Notice):
        web_ui.dispatch('number-preview', dict(year=2023, id=combined['rows'][0]['id'],
                                               revision=combined['revision']))
    for counts in years.values():
        assert counts['UI_ROWS'] == counts['COMBINED_ROWS'] == 1
        assert counts['UI_MISMATCH'] == counts['SOURCE_MISMATCH'] == 0
    from src.delta_reconcile import audit_command
    from src import installation
    monkeypatch.setattr(installation, 'CONFIG', scope.project / 'location.json')
    monkeypatch.setattr(installation, 'SETTINGS', scope.project)
    monkeypatch.setattr(installation, 'legacy', lambda: scope.project)
    before = {p: p.read_bytes() for p in scope.project.rglob('*') if p.is_file()}
    capsys.readouterr()
    assert audit_command(history=True) == 0
    groups = json.loads(capsys.readouterr().out)['groups']
    assert {(g['account'],g['year'],g['counts']['active']) for g in groups} == {
        ('account-1',2023,1), ('MANUAL',2023,1), ('account-2',2024,1)}
    assert audit_command() == 0
    assert json.loads(capsys.readouterr().out) == json.loads(json.dumps(report))
    assert {p: p.read_bytes() for p in scope.project.rglob('*') if p.is_file()} == before

    catalog = scope.runtime / 'sync-box.json'
    state = json.loads(catalog.read_bytes())
    next(iter(state['documents'].values()))['review_decision'] = {'action': 'distinct'}
    catalog.write_text(json.dumps(state))
    run_combined(scope, 2023)
    view = web_ui.snapshot(2023)
    assert len(view['rows']) == 2 and not view['warning']
    assert view['approved'] is not None
    counts = audit(scope, web_ui.snapshot)['years'][2023]
    assert counts['CROSS_DISTINCT'] == 1 and not counts.get('CROSS_REVIEW')
    assert not any(item[1] == 'possible_duplicate' for item in view['review'])


@pytest.mark.parametrize('tax', ['', '23456'])
def test_lone_role_requires_complementary_reporting(tax):
    from src.sync_workbook import _reissue_name_check
    from src.receipt_metadata_extractor import ReceiptMetadata
    records = [(Path(key), ReceiptMetadata(tax_report_number=tax)) for key in ('one', 'two')]
    assert _reissue_name_check([[Path('123O.pdf')], [Path('plain.pdf')]], records) == 'RESERVED_OC'


@pytest.mark.parametrize('case', ['same', 'different', 'distinct', 'duplicate', 'fill', 'history', 'standalone', 'row',
                                  pytest.param('browser', marks=pytest.mark.skipif(
                                      not os.environ.get('RECEIPT_BROWSER'), reason='requires Playwright'))])
def test_installed_patterns(env, monkeypatch, case):
    import web_ui
    from src.delta_reconcile import audit, reconcile
    from src.historical_review import installation
    from src.sync import publish
    base, registry, provider, _ = env
    monkeypatch.setenv('DONATION_RECEIPTS_REGISTRY_ROOT', str(registry))
    user = UserScope.open('local', base)
    user.create()
    user.configure('primary', 'alpha@example.test')
    provider.account_dir = user.account('primary')
    monkeypatch.setattr(web_ui, 'scope', user)
    incomplete = case in ('browser', 'distinct', 'duplicate', 'fill', 'history', 'standalone', 'row')
    year, month, positions = (2025, '03', (7, 8)) if incomplete else (2026, '12', (2, 5))
    args = dict(accounts_dir=user.accounts, receipts_dir=user.receipts, reports_dir=user.reports,
                account='primary', root=user.runtime, public_registry=user.registry, user=user.user,
                identity_scope=user.identity_scope('primary'))
    def delta():
        run_delta(**args, provider=provider, manifest_path=user.manifest, now=NOW, year=year)
    plain = test_sync.synthetic_text
    def contents(raw):
        return bytes.fromhex(raw.rsplit(b'\n%fixture:', 1)[1].decode()) if case == 'browser' else raw

    monkeypatch.setattr(test_sync, 'synthetic_text', lambda raw: plain(contents(raw)).replace('קבלה מס \n', 'קבלה\n') +
                        ('אישור דיווח: 456789\n' if json.loads(contents(raw))['variant']=='reported' else ''))
    if case == 'browser':
        monkeypatch.setattr('src.pdf_donation_validator.extract_text_from_pdf_bytes',
                            lambda raw: test_sync.synthetic_text(raw))
    originals, messages, attachments = [], [], {}
    for i in range(2, positions[-1]+1):
        target = i in positions
        number = ('' if incomplete else '12345') if target else str(10000+i)
        day = 15 if target and case != 'standalone' else i
        raw = document(number, amount='1' if case == 'browser' and i == 4 else '100', date=f'{day:02}/{month}/{year}',
                       variant='reported' if not incomplete and i==5 else str(i))
        if case == 'browser':
            import pymupdf
            with pymupdf.open() as pdf:
                pdf.new_page().insert_text((50, 50), 'Synthetic receipt')
                raw = pdf.tobytes() + b'\n%fixture:' + raw.hex().encode()
        mail(provider, raw, msg=str(i))
        if target:
            originals.append(raw)
            stem = 'Alpha123XYZ_AB123456' if i==2 or case=='same' else 'Bravo456ABC_XY654321'
            name = f'Synthetic_ABC_12345_12345{i}.pdf' if incomplete else stem+('o.pdf' if i==2 else 'c.pdf')
            provider.fetch_emails.return_value[0]['attachments'][0]['filename'] = name
        if case == 'browser':
            message, = provider.fetch_emails.return_value
            message['attachments'][0]['attachment_id'] = str(i)
            messages.append(message)
            attachments[str(i)] = raw
            continue
        with monkeypatch.context() as old:
            if not incomplete and i==5:
                old.setattr("src.sync_workbook._verified_identity_pairs", lambda *a, **kw: {})
            delta()
    if case == 'browser':
        provider.fetch_emails.return_value = messages
        provider.download_attachment.side_effect = lambda message_id, attachment_id: attachments[attachment_id]
        delta()
    path = annual_report(user.reports, 'primary', year)
    with closing(load(path)) as wb:
        entries, rows = managed_rows(wb)
        assert sorted(n for ws,n in rows.values() if metadata(ws,n).receipt_number in ('','12345')) == list(positions)
    run_combined(user, year)
    if case == 'row':
        assert web_ui.dispatch('view', dict(year=year))['publishedSnapshotMatches']
        published = path.read_bytes()
        path.write_bytes(published + b'synthetic revision')
        try:
            assert not web_ui.dispatch('view', dict(year=year))['publishedSnapshotMatches']
        finally:
            path.write_bytes(published)
        with monkeypatch.context() as pending:
            pending.setattr(web_ui.publication, 'pending', lambda scope: {
                'targets': [{'year': year, 'account': 'primary'}]})
            assert not web_ui.dispatch('view', dict(year=year))['publishedSnapshotMatches']
        for missing, value in [(True, '0017'), (False, 'AB-0018/2')]:
            view = web_ui.snapshot(year)
            row = next(r for r in view['rows'] if (not r['receipt']) == missing and r['receipt'] != '0017')
            request = dict(year=year, id=row['id'], revision=view['revision'])
            before = path.read_bytes()
            offer = web_ui.dispatch('number-preview', request)
            assert before == path.read_bytes()
            request.update(token=offer['edit_token'])
            for bad in ('=1+1', ' ', row['receipt']):
                with pytest.raises(web_ui.Notice):
                    web_ui.dispatch('number-save', dict(request, value=bad))
            assert before == path.read_bytes()
            request.update(value=value)
            result = web_ui.dispatch('number-save', request)
            assert not result['removed'] and result['snapshot']
            with pytest.raises(web_ui.Notice):
                web_ui.dispatch('number-save', request)
            refreshed = web_ui.snapshot(year)['rows']
            assert len(refreshed) == len(view['rows'])
            assert any(r['receipt'] == value and r['manualReceipt'] and r['money'] == row['money'] for r in refreshed)
        for filename in ('sync-primary.json', 'delta-primary.json'):
            items = json.loads((user.runtime / filename).read_bytes())['documents'].values()
            assert sum(any(h.get('origin') == 'manual_entry' for h in item.get('review_history', []))
                       for item in items) == 2
        delta()
        publish(**args, year=year, full_report=True)
        run_combined(user, year)
        assert {'0017','AB-0018/2'} <= {r['receipt'] for r in web_ui.snapshot(year)['rows']}
        return
    if case in ('browser', 'history', 'fill', 'standalone'):
        monkeypatch.setattr(test_sync, 'synthetic_text', lambda raw: plain(contents(raw)).replace(
            'קבלה מס \n', "תרומה - מס' קבלה : " + (
                '0018' if case == 'standalone' and raw == originals[1] else '0017') + '\n'))
        delta()
        publish(**args, year=year, full_report=True)
        run_combined(user, year)
        with closing(load(path)) as wb:
            _, rows = managed_rows(wb)
            assert sum(not metadata(*r).receipt_number for r in rows.values()) == 2
    request = dict(account='primary', year=year)
    if case == 'browser':
        import subprocess
        from http.server import ThreadingHTTPServer
        from threading import Thread, local
        from src import historical_review

        def forbidden(*args, **kwargs):
            pytest.fail('The browser must not run a historical audit')
        monkeypatch.setattr(historical_review, 'installation', forbidden)
        # Request-level tripwires catch stray source reads even if they bypass
        # the historical audit entry point. Publishing can hash source files
        # while rebuilding COMBINED under the existing transaction guards.
        current = local()
        dispatch = web_ui.dispatch
        read_bytes = Path.read_bytes
        inspect = historical_review._inspect

        def recorded_read(path):
            if path.suffix.lower() == '.pdf' and hasattr(current, 'pdfs'):
                current.pdfs.add(path)
            return read_bytes(path)

        def recorded_inspect(*args, **kwargs):
            if hasattr(current, 'inspected'):
                current.inspected.append(args[5])
            return inspect(*args, **kwargs)

        def audited_dispatch(action, data):
            current.pdfs, current.inspected = set(), []
            try:
                result = dispatch(action, data)
                if action in ('view', 'status'):
                    assert not current.pdfs and not current.inspected
                elif action == 'receipt-edit-preview':
                    assert len(current.pdfs) == 1
                    assert not current.inspected
                return result
            finally:
                del current.pdfs, current.inspected

        monkeypatch.setattr(Path, 'read_bytes', recorded_read)
        monkeypatch.setattr(historical_review, '_inspect', recorded_inspect)
        monkeypatch.setattr(web_ui, 'dispatch', audited_dispatch)
        monkeypatch.setattr(web_ui, 'key', '0' * 64)
        with ThreadingHTTPServer(('127.0.0.1', 0), web_ui.Request) as server:
            host = f'127.0.0.1:{server.server_port}'
            monkeypatch.setattr(web_ui, 'HOST', host)
            origin = f'http://{host}'
            monkeypatch.setattr(web_ui, 'ORIGIN', origin)
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                subprocess.run(['node', str(Path(__file__).with_name('browser.cjs')), '--correction', origin],
                               check=True, timeout=180)
            finally:
                server.shutdown()
                thread.join()
        for republish in (delta, lambda: publish(**args, year=year, full_report=True)):
            republish()
            run_combined(user, year)
            assert sorted(r['receipt'] for r in web_ui.snapshot(year)['rows']) == [
                '0017', '10004', '10005', '10006', 'A-102', 'A-103']
            assert any(r['receipt'] == '10004' and r['money'] == 500 and 'amount' in r['manualFields'] for r in web_ui.snapshot(year)['rows'])
        assert set(originals) <= {p.read_bytes() for p in user.receipts.rglob('*.pdf')}
        return
    if case in ('history', 'standalone'):
        before = path.read_bytes()
        group, = installation(user)
        assert group['counts']['recoverable'] == 2
        assert group['counts']['actionable'] >= 2
        if case == 'history':
            assert group['counts']['duplicate_groups'] == 1
            assert group['counts']['duplicate_rows'] == 2
        assert before == path.read_bytes()
        tokens = [r['token'] for r in group['rows'] if r.get('token')]
        with pytest.raises(ValueError):
            reconcile(user, 'primary', year, historical=['0' * 64])
        if case == 'standalone':
            result = reconcile(user, 'primary', year, historical=tokens)
            assert not result['removed']
            delta()
            publish(**args, year=year, full_report=True)
            run_combined(user, year)
            with closing(load(path)) as wb:
                _, rows = managed_rows(wb)
                assert len(rows) == 7
                assert sorted(metadata(*r).receipt_number for r in rows.values())[:2] == ['0017', '0018']
            return
        view = web_ui.snapshot(year)
        selected = next(r for r in view['rows'] if not r['receipt'])
        offer = web_ui.dispatch('number-preview', dict(year=year, id=selected['id'], revision=view['revision']))
        assert offer['suggestion'] == '0017' and offer['token'] in tokens
        tokens.sort(key=lambda t: t != offer['token'])
        reconcile(user, 'primary', year, historical=tokens[:1])
        with pytest.raises(ValueError, match='Preview changed'):
            reconcile(user, 'primary', year, historical=tokens[1:])
        with closing(load(path)) as wb:
            _, rows = managed_rows(wb)
            assert len(rows) == 7
            assert sorted(metadata(*r).receipt_number for r in rows.values())[:2] == ['', '0017']
        view = web_ui.snapshot(year)
        other = next(r for r in view['rows'] if not r['receipt'])
        req = dict(year=year, id=other['id'], revision=view['revision'])
        second = web_ui.dispatch('number-preview', req)
        web_ui.dispatch('number-save', dict(req, token=second['edit_token'], value='0017'))
        # Leave the March pair pending and correct an unrelated publication.
        for current, value in [('10002', 'A-102'), ('10003', 'A-103')]:
            web_ui.invalidate_views()
            monkeypatch.setattr(web_ui, 'scope', UserScope.open('local', base))
            view = web_ui.snapshot(year)
            unrelated = next(r for r in view['rows'] if r['receipt'] == current)
            edit = dict(year=year, id=unrelated['id'], revision=view['revision'])
            token = web_ui.dispatch('number-preview', edit)['edit_token']
            web_ui.dispatch('number-save', dict(edit, token=token, value=value))
            assert web_ui.dispatch('duplicate-preview', request)['removed'] == 0
            group, = installation(user, selected_year=year)
            locked = next(r for r in group['rows'] if r['publication'] == unrelated['sources'][0][1])
            assert 'edit_token' not in locked and 'החלטה קודמת' in locked['explanation']
        # Manual number history requires focused consent even when the PDFs
        # currently agree. Normal refreshes must preserve both publications.
        for refresh in (delta, lambda: publish(**args, year=year, full_report=True)):
            refresh()
            assert len(web_ui.snapshot(year)['rows']) == 7
        request['focus'] = other['sources'][0][1]
        plan = web_ui.dispatch('duplicate-preview', dict(request, candidateOnly=True))
        comparison, = plan['candidates']
        assert len(set(comparison['hashes'])) == 2
        assert all(row[4] == '0017' for row in comparison['rows'])
        assert comparison['origin'] == 'manual_confirmation'
        assert web_ui.dispatch('duplicate-preview', dict(request, focus=unrelated['sources'][0][1])) == {'removed': 0}
        request.update(candidate=comparison['token'], decision='fill-archive')
        plan = web_ui.dispatch('duplicate-preview', request)
        assert plan['removed'] == 1
        web_ui.dispatch('duplicate-approve', dict(request, approval=plan['approval']))
        delta()
        publish(**args, year=year, full_report=True)
        run_combined(user, year)
        assert len(web_ui.snapshot(year)['rows']) == 6
        return
    counts = audit(user, web_ui.snapshot)['years'][year]
    preview = web_ui.dispatch('duplicate-preview', request)
    if incomplete:
        assert counts['CONFLICT_OR_INCOMPLETE'] == 1 and not preview['removed']
        candidate, = preview['candidates']
        assert [p[1] for p in candidate['rows']] == list(positions)
        request.update(candidate=candidate['token'], decision=case)
        preview = web_ui.dispatch('duplicate-preview', request)
    else:
        assert counts['verified'] == counts['CONTENT_REISSUE'] == 1, dict(counts)
    if case == 'fill':
        assert candidate['number'] == '0017' and not preview['removed']
        before = path.read_bytes()
        with monkeypatch.context() as changed:
            changed.setattr(test_sync, 'synthetic_text', lambda raw: plain(raw).replace(
                'קבלה מס \n', "תרומה - מס' קבלה : " + ('0017' if raw == originals[0] else '0018') + '\n'))
            assert web_ui.dispatch('duplicate-preview', dict(account='primary', year=year)) == {'removed': 0}
            with pytest.raises(web_ui.Notice):
                web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
        assert path.read_bytes() == before
        web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
        with pytest.raises(web_ui.Notice):
            web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
        corrected = audit(user, web_ui.snapshot)['years'][year]
        assert corrected['ACCOUNT_ROWS'] == corrected['COMBINED_ROWS'] == corrected['UI_ROWS'] == 7
        with closing(load(path)) as wb:
            _, rows = managed_rows(wb)
            assert sum(metadata(*r).receipt_number == '0017' for r in rows.values()) == 2
        request = dict(account='primary', year=year)
        preview = web_ui.dispatch('duplicate-preview', request)
    assert preview['removed'] == int(case!='distinct')
    before = path.read_bytes()
    pdf = next(p for p in user.receipts.rglob('*.pdf') if p.read_bytes()==originals[0])
    pdf.write_bytes(b'changed')
    with pytest.raises(web_ui.Notice):
        web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
    assert path.read_bytes()==before
    pdf.write_bytes(originals[0])
    web_ui.dispatch('duplicate-approve', dict(request, approval=preview['approval']))
    for _ in range(2):
        delta()
        publish(**args, year=year, full_report=True)
        run_combined(user, year)
        counts = audit(user, web_ui.snapshot)['years'][year]
        assert counts['CONFIRMED_DISTINCT' if case=='distinct' else 'consolidated']==1
        assert counts['ACCOUNT_ROWS']==counts['COMBINED_ROWS']==counts['UI_ROWS']==positions[-1]-1-preview['removed']
        if not incomplete:
            assert [r['tax'] for r in web_ui.snapshot(year)['rows']].count('456789')==1
        assert not web_ui.dispatch('duplicate-preview', dict(account='primary',year=year))['removed']
        assert set(originals) <= {p.read_bytes() for p in user.receipts.rglob('*.pdf')}


def test_distinct_audit_requires_same_review():
    from src.delta_reconcile import _confirmed_distinct
    entries = {'a': {'documents': ['one']}, 'b': {'documents': ['two']}}
    record = dict(action='distinct', publications=['a', 'b'], pair='first')
    state = {'documents': {key: {'review_decision': dict(record)} for key in ('one', 'two')}}
    assert _confirmed_distinct(['b', 'a'], entries, state)
    state['documents']['two']['review_decision']['pair'] = 'another'
    assert not _confirmed_distinct(['a', 'b'], entries, state)
    for item in state['documents'].values():
        item['review_decision'] = dict(record, publications=['a', 'c'])
    assert not _confirmed_distinct(['a', 'b'], entries, state)


@pytest.mark.parametrize('human', [False, True])
def test_manual_history(scope, monkeypatch, human):
    import web_ui
    from src.manual_receipts import run_manual
    from src.historical_review import installation
    from src.receipt_metadata_extractor import ReceiptMetadata
    from test_review_phase3 import NUMBER, NAME
    source = scope.receipts / 'manual' / '2023' / '02_February' / 'sample.pdf'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'%PDF- synthetic manual receipt')
    def read(*args, **kwargs):
        return ReceiptMetadata(file_name='sample.pdf', account='manual', organization_name=NAME,
                               registration_number=NUMBER, receipt_date='17/02/2023',
                               amount='400', receipt_number=number), None
    number = ''
    monkeypatch.setattr('src.manual_receipts._inspect', read)
    from dataclasses import asdict
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    intake = dict(stage='extracted', logical_id=None, metadata=asdict(read()[0]),
                  paths=['2023/02_February/sample.pdf'])
    (scope.runtime / 'manual-intake.json').write_text(json.dumps(dict(version=1, documents={sha:intake})))
    monkeypatch.setattr('src.sync.LiveSection46.prepare', lambda *a, **kw: None)
    run_manual(scope, 2023)
    run_combined(scope, 2023)
    number = '0034'
    for engine in ('extract_text_from_pdf', 'extract_text_from_pdf_pymupdf'):
        monkeypatch.setattr('src.receipt_summary.' + engine, lambda path: 'קבלה מס 0034')
    group, = installation(scope)
    assert group['counts'].get('recoverable') == 1, group
    offer, = group['rows']
    view = web_ui.snapshot(2023)
    request = dict(year=2023, id=view['rows'][0]['id'], revision=view['revision'])
    proposal = web_ui.dispatch('number-preview', request)
    assert proposal['suggestion'] == number and proposal['token'] == offer['token']
    token, value = (proposal['edit_token'], '0035') if human else (proposal['token'], number)
    result = web_ui.dispatch('number-save', dict(request, token=token, value=value))
    assert not result['removed']
    for name in ('manual-intake.json', 'sync-manual.json'):
        item, = json.loads((scope.runtime / name).read_bytes())['documents'].values()
        assert item['metadata']['receipt_number'] == ('0035' if human else number)
    assert installation(scope)[0]['counts'].get('missing', 0) == 0


@pytest.mark.parametrize('registration,name,issue', [
    ('', '', 'missing_registration'),
    ('123', 'example', 'invalid_registration'),
    ('580123452', 'example', 'unlisted'),
    ('580123456', 'different', 'name_mismatch'),
    ('580123450', '', 'missing_name'),
])
def test_history_registry_classification(scope, registration, name, issue):
    from openpyxl import Workbook
    from src.historical_review import _inspect, _protected
    from src.organization_cache import OrganizationCache
    from src.sync_workbook import COLUMN_HEADERS_HE
    ws = Workbook().active
    fields = ['registration_number','organization_name','receipt_number','receipt_date',
              'amount','tax_report_number','donor_id']
    ws.append([COLUMN_HEADERS_HE[f] for f in fields])
    ws.append([registration, name, '', '17/02/2023', 400, '', ''])
    result = _inspect(scope, 'box', 2023, {}, {}, {}, None, {}, ws, 2, OrganizationCache(scope.registry))
    assert issue in result['issues'] and result['section46_review']
    assert 'issuer' not in result and result['reason'] == 'inconsistent'
    entry = dict(owned_source_fields=True, managed={COLUMN_HEADERS_HE['receipt_number']:'009'})
    assert _protected(entry, ws, 2, {}, None, 'box')
    entry['managed'].clear()
    assert _protected(entry, ws, 2, {'verified_identifier_updates':{'receipt_number':{'value':''}}}, None, 'box')
