"""Full local publishers with synthetic mail and a strictly offline tax service."""
from datetime import datetime, timedelta, timezone
import json
from unittest.mock import MagicMock

import pytest

from test_review_phase3 import scope, seed
import web_ui as ui
from src import product, potential_receipts, automation


def test_two_accounts_annual_review_delta_and_export(scope, monkeypatch):
    now = datetime(2026, 11, 15, 10, tzinfo=timezone.utc)
    scope.configure('second', 'second@example.invalid')
    for a in ('box', 'second'):
        (scope.account(a)/'token.json').write_bytes(b'synthetic')
    def gmail(path):
        service = MagicMock()
        users = service.users.return_value
        users.getProfile.return_value.execute.return_value = {
            'emailAddress': (path/'mailbox.txt').read_text().strip()}
        messages = users.messages.return_value
        messages.list.return_value.execute.return_value = {'messages': [{'id':'abc123'}]}
        messages.get.return_value.execute.return_value = {
            'id':'abc123','internalDate':str(int(now.timestamp()-86400)*1000),
            'snippet':'Download your donation receipt here'}
        return service
    monkeypatch.setattr(potential_receipts,'verified_service',gmail)
    def provider(path, *, query):
        box = MagicMock(account_dir=path)
        box.fetch_emails.return_value = []
        return box
    def official(number):
        period = dict(start_date='2016-01-01',end_date='2029-12-31',
                      as_of_date=datetime.now(timezone.utc).date().isoformat())
        return json.dumps(dict(Status=200,Message=period)).encode()
    monkeypatch.setattr('src.section46_live._request_official_once',official)
    result = product.run_product(scope,provider,year=2026,annual_targets=['box','second'],now=now)
    for i in (1,2):
        step = result['stages'][f'account_{i}_potential_2026']
        assert step['messages_checked']==step['added']==step['open_candidates']==1
    view = ui.snapshot(2026)
    assert len(view['potential'])==2
    request,_,_ = seed(scope,'manual',day='',amount='400')
    ui.dispatch('review-fields',request)
    assert ui.snapshot(2023)['total']==400
    for days in (1,2):
        result = product.run_product(scope,provider,now=now+timedelta(days=days))
        for i in (1,2):
            step = result['stages'][f'account_{i}_potential_2026']
            assert step['added']==0 and step['open_candidates']==1
        assert len(ui.snapshot(2026)['potential'])==2
        view = ui.snapshot(2023)
        assert len(view['rows'])==1 and view['total']==400 and not view['warning']
    for name in ('combined_2023','combined_2026'):
        step = automation.stage_info(name,result['stages'][name],[])
        assert step['reports_checked']==step['unchanged_reports']==1 and step['reports_updated']==0
    assert result['status']=='success_with_pending'
    assert view['approved']==400
    package = ui.dispatch('package',dict(year=2023,revision=view['revision'],selection=[view['rows'][0]['id']]))
    assert package['count']==1 and package['total']==400
    assert len(ui.dispatch('export-history',dict(year=2023)))==1



def test_only_matching_period_in_submission(scope,monkeypatch):
    from pathlib import Path
    from test_review_phase3 import evidence
    request,_,_ = seed(scope,'box')
    ui.dispatch('review-fields',request)
    data = evidence()
    proof = json.loads(data['proofText'])
    proof['approval_periods'].append(['2030-01-01','2031-01-01'])
    proof['denial_periods'] = [['2010-01-01','2010-12-31']]
    ui.dispatch('import-proof', dict(data,proofText=json.dumps(proof)))
    view = ui.snapshot(2023)
    selection = dict(year=2023,revision=view['revision'],selection=[view['rows'][0]['id']])
    result = ui.dispatch('package',selection)
    text = (Path(result['path'])/'אישורי סעיף 46.txt').read_text('utf-8-sig')
    assert '2016-01-01' in text and '2030-' not in text and '2010-' not in text
    assert proof['tax_file_number'] not in text
    monkeypatch.setattr(ui.registry(),'official_identity',lambda n:None)
    assert not ui.snapshot(2023)['rows'][0]['eligible']
    with pytest.raises(ui.Notice):
        ui.dispatch('package',selection)


def test_export_live_must_be_fresh_and_cover_day():
    cache,live = MagicMock(), MagicMock()
    cache.lookup_tax.return_value = dict(conflict=False,section46_status='unknown')
    live.fresh.side_effect = lambda e,n:e['fresh']
    live.state = {'organizations':{'x':{'evidence':[
        dict(message=dict(start_date='2023-01-01',end_date='2023-12-31'),fresh=False),
        dict(message=dict(start_date='2024-01-01',end_date='2024-12-31'),fresh=True)]}}}
    assert not ui.export_proofs(cache,live,'x','2023-02-17')


def test_unavailable_journal_keeps_original_failure(scope,monkeypatch):
    from src import review_publication as publication
    def save():
        raise PermissionError('original')
    def missing(*args):
        raise FileNotFoundError('missing')
    monkeypatch.setattr(publication,'_saved',missing)
    with pytest.raises(PermissionError,match='original'):
        publication.commit(scope,None,'proof',[{}],save)
    assert publication.pending(scope)['state']=='saving'


def test_changed_decision_blocks_publication_recovery(scope):
    from src import review_publication as publication
    target = dict(account='manual', state_file='manual-intake.json', sha='a'*64, year=2023)
    item = dict(state='publishing', action='dismiss', targets=[target])
    publication.atomic_json(publication._journal(scope), item)
    publication.atomic_json(scope.runtime/target['state_file'],
                            dict(documents={target['sha']: dict(stage='review')}))
    with pytest.raises(publication.SyncError, match='Decision changed'):
        publication.resume(scope, None)
    assert publication.pending(scope) == item
