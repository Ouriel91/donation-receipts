import json,sys,os,unittest,tempfile
from pathlib import Path
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'ui'))
from src.providers import gmail_auth as auth
from src.sync_state import SyncError
from src import automation as daily,product
from src.user_scope import UserScope
from src.private_runtime import operational_lock
import web_ui


class Tests(unittest.TestCase):
    def setUp(self):
        refresh = patch.object(daily.registry_sync, 'refresh', return_value={'status':'not_due'})
        self.addCleanup(refresh.stop)
        refresh.start()
        temp=tempfile.TemporaryDirectory(dir=os.environ.get('DR_TEST_TEMP'))
        self.addCleanup(temp.cleanup)
        self.scope=UserScope.open('local',Path(temp.name).resolve())
        self.scope.create()
        self.scope.registry.write_text('{"version":1,"organizations":{}}')
        self.scope.configure('first','expected@example.invalid')
        self.folder=self.scope.account('first')
        self.token=self.folder/'token.json'
        self.token.write_bytes(b'previous')
        self.scope.runtime.mkdir(parents=True,exist_ok=True)
        def mock(name):
            m=patch.object(auth,name)
            self.addCleanup(m.stop)
            return m.start()
        self.flow=mock('InstalledAppFlow')
        self.creds=mock('Credentials').from_authorized_user_file.return_value
        self.creds.to_json.return_value='verified'
        self.flow.from_client_secrets_file.return_value.run_local_server.return_value=self.creds
        self.api=mock('build').return_value.users.return_value
        self.profile=self.api.getProfile.return_value.execute
        self.profile.return_value={'emailAddress':'expected@example.invalid'}
        mock('Request')

    def denied(self,code='authentication_required',interactive=False):
        with self.assertRaises(SyncError) as ctx:
            auth.verified_service(self.folder,interactive=interactive)
        self.assertEqual(ctx.exception.code,code)
        self.assertIn(code,web_ui.AUTH_MESSAGES)
        self.assertEqual(web_ui.explain(ctx.exception),web_ui.AUTH_MESSAGES[code])
        if not interactive:self.flow.from_client_secrets_file.assert_not_called()
        self.api.messages.assert_not_called()
        if self.token.exists():self.assertEqual(self.token.read_bytes(),b'previous')

    def test_missing(self):
        self.token.unlink()
        auth.Credentials.from_authorized_user_file.side_effect=FileNotFoundError()
        self.denied()
        self.assertFalse(self.token.exists())

    def test_revoked(self):
        self.creds.valid=False
        self.creds.refresh.side_effect=auth.RefreshError('revoked')
        self.denied()

    def test_temporary_refresh(self):
        from google.auth.exceptions import TransportError
        self.creds.valid=False
        self.creds.refresh.side_effect=auth.RefreshError('temporary',retryable=True)
        with self.assertRaises(TransportError):
            auth.verified_service(self.folder)
        self.flow.from_client_secrets_file.assert_not_called()
        self.assertEqual(self.token.read_bytes(),b'previous')

    def test_malformed(self):
        auth.Credentials.from_authorized_user_file.side_effect=ValueError()
        self.denied()

    def test_wrong_saved(self):
        self.profile.return_value={'emailAddress':'other@example.invalid'}
        self.denied('mailbox_mismatch')

    def test_wrong_interactive(self):
        self.profile.return_value={'emailAddress':'other@example.invalid'}
        self.denied('mailbox_mismatch',True)

    def expire(self):
        self.creds.valid=False
        self.creds.refresh.side_effect=lambda _:setattr(self.creds,'valid',True)

    def test_wrong_refresh(self):
        self.expire()
        self.test_wrong_saved()

    def test_expired(self):
        self.expire()
        def check():
            self.assertEqual(self.token.read_bytes(),b'previous')
            return {'emailAddress':'EXPECTED@example.invalid'}
        self.profile.side_effect=check
        auth.verified_service(self.folder)
        self.assertEqual(self.token.read_text(),'verified')
        self.flow.from_client_secrets_file.assert_not_called()

    def test_explicit(self):
        auth.verified_service(self.folder,interactive=True)
        self.assertEqual(self.token.read_text(),'verified')

    def test_no_refresh_grant(self):
        self.creds.valid=False
        self.creds.refresh_token=None
        self.denied()

    def test_provider_401(self):
        error=Exception('unauthorized')
        error.resp=MagicMock(status=401)
        self.profile.side_effect=error
        self.denied()

    def test_completed_source_survives_second_failure(self):
        self.scope.configure('second','second@example.invalid')
        for a in ('first','second'):
            (self.scope.runtime/f'delta-{a}.json').write_text(json.dumps(dict(version=1,account=a,documents={},messages={},
                checkpoint=None,discovery_floor='2026-01-01T00:00:00+02:00')))
        (self.scope.account('second')/'token.json').write_bytes(b'previous')
        report=self.scope.runtime/'completed.xlsx'
        def source(**kwargs):
            if kwargs['account']=='first':
                report.write_bytes(b'first publication')
                return {'published':1}
            raise SyncError('authentication_required','Reconnect')
        with patch.object(product,'run_delta',side_effect=source),patch.object(product,'_potential_years',return_value=[]),patch.object(product,'_known_years',return_value=[]),patch.object(product,'run_manual',return_value={}):
            self.assertEqual(daily.execute(self.scope),1)
        result=json.loads((self.scope.runtime/'automatic-delta.json').read_bytes())
        self.assertEqual(result['problems'],{'second':'authentication_required'},result)
        self.assertEqual(report.read_bytes(),b'first publication')

    def test_run_bound_worker(self):
        scope=self.scope
        with patch.object(daily.installation,'require_root',return_value=scope.project),patch.object(daily,'task',return_value=dict(enabled=True,conflict=False,time="09:00")),patch.object(daily,'execute',return_value=0) as worker:
            self.assertEqual(daily.main(daily.binding(scope)),0)
            worker.assert_called_once()
            self.assertEqual(worker.call_args.args,(scope,))

    def test_schedule_binding(self):
        with patch.object(daily.installation,'require_root',return_value=self.scope.project),patch.object(daily,'task') as status:
            self.assertEqual(daily.main('wrong'),3)
            status.assert_not_called()
            status.return_value=dict(enabled=True,conflict=True)
            self.assertEqual(daily.main(daily.binding(self.scope)),3)

    def test_overlap(self):
        with operational_lock(self.scope.runtime):
            self.assertEqual(daily.execute(self.scope),2)

    def test_missing_scheduled(self):
        self.token.unlink()
        self.assertEqual(daily.execute(self.scope),1)
        self.assertEqual(json.loads((self.scope.runtime/'automatic-delta.json').read_bytes())['problems'],{'first':'authentication_required'})

    def test_wrong_delta(self):
        self.profile.return_value={'emailAddress':'other@example.invalid'}
        self.creds.valid=True
        path=self.scope.runtime/'delta-first.json'
        path.write_text(json.dumps(dict(version=1,account='first',documents={},messages={},
            discovery_floor='2026-01-01T00:00:00+02:00',checkpoint='2026-01-02T00:00:00+02:00',
            attachment_coverage=[[1767218400,1767304801]])))
        with patch.object(product,'run_manual',return_value={}),patch.object(product,'_known_years',return_value=[]):
            self.assertEqual(daily.execute(self.scope),1)
        outcome=json.loads((self.scope.runtime/'automatic-delta.json').read_bytes())
        self.assertEqual(outcome['problems'],{'first':'mailbox_mismatch'},outcome)
        self.assertEqual(json.loads(path.read_bytes())['checkpoint'],'2026-01-02T00:00:00+02:00')
        self.assertEqual(self.token.read_bytes(),b'previous')
        self.flow.from_client_secrets_file.assert_not_called()

    def test_invalid_time(self):
        with self.assertRaises(ValueError):daily.task(self.scope,'enable','27:00')

    def test_no_scheduled_initialization(self):
        self.assertEqual(daily.execute(self.scope),1)
        self.assertEqual(json.loads((self.scope.runtime/'automatic-delta.json').read_bytes())['status'],'preview_required')
        self.assertFalse((self.scope.runtime/'delta-first.json').exists())

    def test_failed_search_preserves_token(self):
        self.api.messages.return_value.list.return_value.execute.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError):
            auth.verified_service(self.folder, interactive=True, check_search=True)
        self.assertEqual(self.token.read_bytes(),b'previous')


if __name__=='__main__':
    unittest.main()
