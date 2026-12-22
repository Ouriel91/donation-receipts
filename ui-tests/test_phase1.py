"""Local-only installation and Gmail checks. No Google endpoints or real profile."""
import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'ui'))
import web_ui as ui
from src import installation
from src.providers import gmail_auth as auth
from src.user_scope import UserScope


@pytest.fixture
def household(tmp_path, monkeypatch):
    scope = UserScope.open('local', tmp_path)
    scope.create()
    scope.runtime.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ui, 'scope', scope)
    return scope


def test_new_account_project(household):
    def add(name, project):
        conf = dict(client_id=name+'.apps.googleusercontent.com', client_secret='synthetic',
                    auth_uri='https://accounts.google.com/o/oauth2/auth',
                    token_uri='https://oauth2.googleapis.com/token', project_id=project)
        ui.onboard(dict(account=name, address=name+'@example.invalid', credentials=dict(installed=conf)))
    with pytest.raises(ui.Notice):
        add('bad', 'bad&other=1')
    add('one', 'demo-one')
    with pytest.raises(ui.Notice):
        add('two', 'demo-one')
    add('two', 'demo-two')
    assert ui.profile('two')['project'] == 'demo-two'
    assert 'synthetic' not in json.dumps(ui.profile('one'))
    assert ui.installation_info()['data'] == str(household.project)


def test_restart_uses_saved_token(household):
    household.configure('one', 'one@example.invalid')
    folder = household.account('one')
    steps = []
    with patch.object(auth, 'InstalledAppFlow') as flow, patch.object(auth, 'build') as build:
        creds = flow.from_client_secrets_file.return_value.run_local_server.return_value
        creds.to_json.return_value = json.dumps(dict(token='fake', refresh_token='fake',
            client_id='demo', client_secret='synthetic', expiry='2099-01-01T00:00:00.000000Z'))
        build.return_value.users.return_value.getProfile.return_value.execute.return_value = {
            'emailAddress': 'one@example.invalid'}
        auth.verified_service(folder, interactive=True, check_search=True, progress=steps.append)
    assert [s[:3] for s in steps] == ['1/4', '2/4', '3/4', '4/4']
    code = """
import sys
from pathlib import Path
from unittest.mock import patch
from src.providers import gmail_auth as auth
with patch.object(auth,'InstalledAppFlow') as flow, patch.object(auth,'build') as build, patch.object(auth.Credentials,'refresh') as refresh:
    build.return_value.users.return_value.getProfile.return_value.execute.return_value={'emailAddress':'one@example.invalid'}
    auth.verified_service(Path(sys.argv[1]))
    assert build.call_args.kwargs['credentials'].token == 'fake'
    flow.from_client_secrets_file.assert_not_called()
    refresh.assert_not_called()
"""
    subprocess.run([sys.executable, '-B', '-c', code, str(folder)], cwd=ui.ROOT, check=True)


def test_port(tmp_path, monkeypatch):
    monkeypatch.setattr(ui, 'ROOT', tmp_path)
    for name in ('PORT','HOST','ORIGIN'):
        monkeypatch.setattr(ui, name, getattr(ui, name))
    ui.select_port()
    assert ui.PORT == 8765
    config = tmp_path/'port.txt'
    for invalid in ('0','1023','65536','8765/','localhost:8765'):
        config.write_text(invalid)
        with pytest.raises(ui.Notice):
            ui.select_port()
    config.write_text('8766\n', encoding='utf-8-sig')
    ui.select_port()
    assert ui.ORIGIN == 'http://127.0.0.1:8766' == 'http://'+ui.HOST


def test_shortcut_refuses_overwrite(tmp_path):
    with patch.object(installation.subprocess, 'run') as mocked:
        installation.create_shortcut()
    args, kwargs = mocked.call_args
    command = args[0]
    command[-1] = command[-1].replace("[Environment]::GetFolderPath('DesktopDirectory')", '$env:DR_TEST_DESKTOP')
    assert 'DesktopDirectory' not in command[-1]
    kwargs['env']['DR_TEST_DESKTOP'] = str(tmp_path)
    subprocess.run(command, **kwargs)
    shortcut, = tmp_path.glob('*.lnk')
    assert installation.ID[:12] in shortcut.name
    shortcut.write_bytes(b'original')
    with pytest.raises(subprocess.CalledProcessError):
        subprocess.run(command, **kwargs)
    assert shortcut.read_bytes() == b'original'
    assert list(tmp_path.iterdir()) == [shortcut]



def test_loopback_rejects_other_installation(tmp_path, monkeypatch):
    from http.client import HTTPConnection
    from threading import Thread

    monkeypatch.setattr(installation, 'SETTINGS', tmp_path)
    with ui.LocalServer(('127.0.0.1', 0), ui.Request) as server:
        port = server.server_port
        monkeypatch.setattr(ui, 'PORT', port)
        monkeypatch.setattr(ui, 'HOST', f'127.0.0.1:{port}')
        monkeypatch.setattr(ui, 'ORIGIN', 'http://'+ui.HOST)
        with pytest.raises(OSError):
            ui.LocalServer(server.server_address, ui.Request)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            (tmp_path/'instance').write_text('0'*64)
            assert not ui.healthy()
            (tmp_path/'instance').write_text(ui.instance)
            assert ui.healthy()
            for origin, expected in [('http://127.0.0.1:1', 403), (ui.ORIGIN, 200)]:
                conn = HTTPConnection('127.0.0.1', port, timeout=3)
                conn.request('POST', '/status', '{}', {'Origin': origin, 'X-Local': ui.key,
                                                       'Content-Type': 'application/json'})
                assert conn.getresponse().status == expected
                conn.close()
        finally:
            server.shutdown()
            thread.join()


def test_binding_rejects_different_installation(household, monkeypatch):
    root = household.project
    monkeypatch.setattr(installation, 'CONFIG', root/'location.json')
    monkeypatch.setattr(installation, 'SETTINGS', root)
    monkeypatch.setattr(installation, 'validate', lambda path: path)
    installation.CONFIG.write_text(json.dumps(dict(root=str(root), binding='demo')))
    (root/'.installation').write_text(installation.ID+'demo')
    assert installation.resolve() == root
    monkeypatch.setattr(installation, 'ID', 'another')
    with pytest.raises(installation.LocationError):
        installation.resolve()
