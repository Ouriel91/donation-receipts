import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'ui'))
import json
from unittest.mock import patch
import pytest
import web_ui
from src import reporting, automation
from src.user_scope import UserScope

@pytest.fixture
def context(tmp_path):
    scope=UserScope.open('local',tmp_path)
    scope.create()
    scope.runtime.mkdir(parents=True,exist_ok=True)
    row=dict(id='id',iso='2026-01-01',number='123',receipt='1',money=240.21,tax='',donor='',sources=[('manual','id','abc')],eligible=True)
    view=dict(rows=[row],warning='',revision='rev')
    req=dict(id='id',revision='rev',report='verified',taxpayer='unchecked',version=0)
    return scope,view,req

def test_confirmation(context):
    scope,view,req=context
    rows=view['rows']
    for version,(report,taxpayer,ok) in enumerate([('verified','unchecked',False),('verified','missing',False),('resolved','verified',True),('missing','unchecked',False),('verified','resolved',True)]):
        reporting.record(scope,2026,view,dict(req,report=report,taxpayer=taxpayer,version=version))
        reporting.annotate(rows,reporting.load(scope,2026))
        assert rows[0]['finding']['verified']==ok
        assert reporting.summary(rows)==dict(verified=240.21 if ok else 0,pending=0 if ok else 240.21)
    rows[0]['money']=300
    reporting.annotate(rows,reporting.load(scope,2026))
    assert rows[0]['finding']['changed'] and reporting.summary(rows)['pending']==300
    assert len(reporting.load(scope,2026)['id'])==5

@pytest.mark.parametrize('year,update',[(2025,{}),(2026,dict(version=1)),(2026,dict(revision='stale')),(2026,dict(taxpayer='bad')),(2026,dict(report='missing',taxpayer='verified'))])
def test_invalid(context,year,update):
    scope,view,req=context
    with pytest.raises(ValueError):
        reporting.record(scope,year,view,dict(req,**update))
    assert not reporting.load(scope,year)

def test_optin(context):
    with patch.object(web_ui,'scope',context[0]), patch.object(automation,'task') as task:
        with pytest.raises(web_ui.Notice):
            web_ui.dispatch('schedule',dict(mode='enable',time='08:30'))
        task.assert_not_called()
        task.return_value={'enabled':False}
        with patch.object(web_ui,'connected_accounts',return_value=['one']), patch.object(web_ui,'run_product') as plan:
            req=dict(mode='enable',time='08:30',confirm=True,accounts=['one'])
            for bad in (dict(time=''),dict(confirm='true'),dict(accounts=['other'])):
                with pytest.raises(web_ui.Notice):
                    web_ui.dispatch('schedule',dict(req,**bad))
            plan.return_value=dict(accounts=[dict(initializing=True,extended=False)])
            with pytest.raises(web_ui.Notice):
                web_ui.dispatch('schedule',req)
            task.assert_called_once_with(context[0])
            task.reset_mock()
            plan.return_value=dict(accounts=[dict(initializing=False,extended=False)])
            web_ui.dispatch('schedule',req)
        task.assert_called_with(context[0],'enable','08:30')


def test_portal_preserves_history_and_credit(context):
    scope, view, legacy = context
    row = view['rows'][0]
    reporting.record(scope, 2026, view, legacy)
    original = reporting.load(scope, 2026)
    reporting.annotate([row], original)
    assert not row['finding']['verified']
    req = dict(id='id', revision='rev', version=1, portal='verified')
    for year, change in [(2023, {}), (2026, dict(portal='other')), (2026, dict(version=0))]:
        with pytest.raises(ValueError):
            reporting.record(scope, year, view, dict(req, **change))
    reporting.record(scope, 2026, view, req)
    history = reporting.load(scope, 2026)
    assert history['id'][:-1] == original['id']
    reporting.annotate([row], history)
    assert row['finding']['verified'] and not row['tax']
    row['eligible'] = False
    reporting.annotate([row], history)
    assert row['finding']['verified']
    assert reporting.summary([row]) == dict(verified=0, pending=0)
    row['money'] = 300
    reporting.annotate([row], history)
    assert row['finding']['changed'] and not row['finding']['verified']
    reporting.record(scope, 2026, view, dict(req, version=2, portal='pending'))
    assert len(reporting.load(scope, 2026)['id']) == 3

@pytest.mark.parametrize('report,previous,expected', [
    ('resolved','verified',True), ('verified','unchecked',False), ('missing','verified',False)
])
def test_pre_portal_event(context, report, previous, expected):
    scope, view, _ = context
    rows = view['rows']
    event = dict(report=report, taxpayer=previous, fingerprint='d50da9815334ca1c4327ee3c024667b1939d912f3063496ccd220b16dd48228d')
    reporting.annotate(rows, {'id':[event]})
    assert not rows[0]['finding']['changed']
    assert rows[0]['finding']['verified'] is expected
    credit = web_ui.credit_details(2026, rows)['estimate']
    assert credit > 0
    reporting.annotate(rows, {})
    assert web_ui.credit_details(2026, rows)['estimate'] == credit
