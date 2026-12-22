"""Local-only review through the UI dispatcher and real Excel publishers."""
import base64
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ui'))
import web_ui as ui
from src import review_publication as pub
from src.receipt_metadata_extractor import ReceiptMetadata
from src.sync_state import digest
from src.user_scope import UserScope, annual_report
from src.organization_cache import OrganizationCache

NUMBER='580123456'
NAME='מרכז עזרה לדוגמה'
OTHER='580123450'
STAMP='2024-01-02T00:00:00+00:00'


@pytest.fixture
def scope(tmp_path,monkeypatch):
    scope = UserScope.open('local',tmp_path)
    scope.create()
    scope.configure('box','example@example.invalid')
    scope.runtime.mkdir(parents=True)
    OrganizationCache(scope.registry).import_registry(
        f'מספר עמותה,שם עמותה בעברית\n{NUMBER},{NAME} (ע״ר)\n{OTHER},ארגון אחר\n'.encode())
    monkeypatch.setattr(ui,'scope',scope)
    monkeypatch.setattr(ui,'_last_view',{})
    monkeypatch.setattr('urllib.request.OpenerDirector.open',lambda *a,**k:pytest.fail('External request'))
    monkeypatch.setattr('src.providers.gmail_provider.GmailProvider.__init__',lambda *a,**k:pytest.fail('Gmail'))
    return scope


def seed(scope,a,number=NUMBER,day='17/02/2023',amount='',code='12345',catalog=False):
    raw = b'%PDF- synthetic '+(a+code).encode()
    sha = digest(raw)
    relative = ('review' if a=='manual' else '2024/01_January')+'/'+sha+'.pdf'
    original = scope.receipts/a/relative
    original.parent.mkdir(parents=True,exist_ok=True)
    original.write_bytes(raw)
    meta = ReceiptMetadata(file_name=original.name,organization_name=NAME,
        registration_number=number,receipt_number=code,receipt_date=day,amount=amount)
    reason = 'missing_or_ambiguous_date_or_amount' if a=='manual' else 'invalid_donation_amount'
    path = scope.runtime/(f'sync-{a}.json' if catalog else 'manual-intake.json' if a=='manual' else f'delta-{a}.json')
    state = json.loads(path.read_bytes()) if path.exists() else dict(version=1,documents={})
    if a!='manual' and not catalog:
        state.update(account=a,checkpoint=STAMP,messages={},coverage=[[1,2]])
    item = dict(metadata=asdict(meta),paths=[relative],logical_id=None,table_amount_revision=1,tax_layout_revision=1)
    if catalog:
        item.update(publication_pending=reason)
    else:
        item.update(stage='review',reason=reason)
    state['documents'][sha]=item
    path.write_text(json.dumps(state))
    return dict(year=2024,account=a,sha=sha,reason=reason,date='2023-02-17',amount='400'),original,path


@pytest.mark.parametrize('a,catalog',[('box',False),('manual',False),('box',True)])
def test_local_publication(scope,a,catalog):
    request,original,path = seed(scope,a,day='',amount='400',catalog=catalog)
    before = original.read_bytes()
    inbox = scope.receipts/'manual/inbox/next.pdf'
    inbox.parent.mkdir(parents=True,exist_ok=True)
    inbox.write_bytes(b'untouched')
    result = ui.dispatch('review-fields',request)
    assert 2023 in result['years']
    assert inbox.read_bytes()==b'untouched'
    assert original.read_bytes()==before
    record = json.loads(path.read_bytes())
    assert len(record['documents'][request['sha']]['review_history'])==1
    if a=='box' and not catalog:
        assert record['checkpoint']==STAMP and record['coverage']==[[1,2]]
    if catalog:
        assert not (scope.runtime/'delta-box.json').exists()
    assert not pub.pending(scope)
    view = ui.snapshot(2023)
    assert not view['warning'] and len(view['rows'])==1 and view['total']==400
    assert view['rows'][0]['iso']=='2023-02-17'
    assert ui.dispatch('publish-review',dict(year=2023))=={'pending':False}
    assert ui.snapshot(2023)['total']==400


@pytest.mark.parametrize('a',['box','manual'])
def test_retry(scope,a):
    request,original,path = seed(scope,a)
    with patch.object(pub,'run_combined',side_effect=PermissionError):
        with pytest.raises(PermissionError):
            ui.dispatch('review-fields',request)
    assert annual_report(scope.reports,a,2023).is_file()
    assert ui.snapshot(2023)['publicationPending']
    ui.dispatch('publish-review',dict(year=2023))
    assert not pub.pending(scope)
    assert len(json.loads(path.read_bytes())['documents'][request['sha']]['review_history'])==1
    assert ui.snapshot(2023)['total']==400



def evidence(day='2023-02-17',number=NUMBER):
    document = b'%PDF- synthetic tax document'
    proof = dict(registration_number=number,tax_file_number='900000001',
        approval_periods=[['2016-01-01','2024-12-31']],denial_periods=[],
        source_url='https://www.gov.il/he/service/confirmation-of-donations',
        verification='operator_attested_official_intervals',retrieved_at=datetime.now(timezone.utc).isoformat(),
        evidence_sha256=digest(document))
    return dict(number=number,taxFile=proof['tax_file_number'],day=day,year=2023,
                proofText=json.dumps(proof),document=base64.b64encode(document).decode(),attested=True)


@pytest.mark.parametrize('a',['box','manual'])
def test_controlled_issuer_and_historical_approval(scope,a,monkeypatch):
    request,original,path=seed(scope,a,number='',amount='400')
    ui.dispatch('review-fields',request)
    text=NAME+'\nמספר עמותה: '+NUMBER+'0'
    for read in ('extract_text_from_pdf','extract_text_from_pdf_pymupdf'):
        monkeypatch.setattr('src.association_correction.'+read,lambda path:text)
    monkeypatch.setattr('src.sync_state._extract_row',lambda *a,**kw:ReceiptMetadata(
        receipt_number='12345',receipt_date='17/02/2023',amount='400'))
    req = dict(account=a,year=2023,sha=request['sha'])
    assert ui.dispatch('proposal',req)['search']
    with pytest.raises(ui.Notice):
        ui.dispatch('proposal',dict(req,selected=OTHER))
    req.update(selected=NUMBER)
    p = ui.dispatch('proposal',req)
    assert p['before']==NUMBER+'0' and p['value']==NUMBER
    with pytest.raises(ui.Notice):
        ui.dispatch('correct',dict(req,value=NUMBER,fingerprint='changed'))
    ui.dispatch('correct',dict(req,value=NUMBER,fingerprint=p['fingerprint']))
    row,=ui.snapshot(2023)['rows']
    assert row['number']==NUMBER and row['eligibility']=='unknown' and not row['eligible']
    catalog=json.loads((scope.runtime/f'sync-{a}.json').read_bytes())
    proof=catalog['documents'][request['sha']]['verified_identifier_updates']['registration_number']
    assert proof['evidence']['original']==NUMBER+'0' and proof['document_sha256']==request['sha']
    assert proof['source'] and proof['reviewed_at']
    ui.dispatch('import-proof',evidence())
    row,=ui.snapshot(2023)['rows']
    assert row['eligible'] and row['money']==400 and row['eligibility']=='approved'


def test_number_already_correct(scope):
    request,_,_=seed(scope,'box',day='17/04/2023')
    ui.dispatch('review-fields',dict(request,date='2023-04-17',amount='300'))
    data=evidence('2023-04-17')
    assert ui.dispatch('evidence',data)['count']==1
    for bad in (dict(data,attested=False),dict(data,document='AA=='),dict(data,taxFile='900000002'),
                dict(data,proofText=data['proofText'].replace('www.gov.il','example.invalid')),
                dict(data,proofText=data['proofText'].replace('2016-01-01','2024-01-01'))):
        with pytest.raises(ui.Notice):
            ui.dispatch('import-proof',bad)
    row,=ui.snapshot(2023)['rows']
    assert row['number']==NUMBER and row['eligibility']=='unknown' and not row['eligible']
    ui.dispatch('import-proof',data)
    ui.dispatch('import-proof',data)
    view=ui.snapshot(2023)
    assert len(view['rows'])==1 and view['approved']==300
    assert len(OrganizationCache(scope.registry)._tax_evidence[NUMBER])==1


def test_multiple_years_and_conflict(scope):
    for a,year in [('manual',2023),('box',2024)]:
        request,_,_=seed(scope,a,code=str(year))
        ui.dispatch('review-fields',dict(request,date=f'{year}-02-17'))
    data=evidence()
    assert ui.dispatch('import-proof',data)['years']==[2023,2024]
    assert all(ui.snapshot(y)['approved']==400 for y in [2023,2024])
    proof=json.loads(data['proofText'])
    proof['denial_periods'],proof['approval_periods']=proof['approval_periods'],[]
    conflicting = dict(data,proofText=json.dumps(proof))
    assert ui.dispatch('evidence',conflicting)['conflict']
    with pytest.raises(ui.Notice):
        ui.dispatch('import-proof',conflicting)
    assert all(ui.snapshot(y)['approved']==400 for y in [2023,2024])
    ui.dispatch('import-proof',dict(conflicting,confirmConflict=True))
    for y in [2023,2024]:
        row,=ui.snapshot(y)['rows']
        assert not row['eligible'] and row['eligibility']=='unknown'


@pytest.mark.parametrize('start',['2016-01-01','2024-01-01',None])
def test_date_lookup(scope,monkeypatch,start):
    request,_,_=seed(scope,'box')
    ui.dispatch('review-fields',request)
    calls=[]
    def fake(number):
        calls.append(number)
        message = dict(start_date=start,end_date='2029-12-31',
                       as_of_date=datetime.now(timezone.utc).date().isoformat()) if start else 'Charity association number not found'
        return json.dumps(dict(Status=200,Message=message)).encode()
    monkeypatch.setattr('src.section46_live._request_official_once',fake)
    query = dict(year=2023,day='2023-02-17',number=NUMBER)
    ui.dispatch('check-date',query)
    ui.dispatch('check-date',query)
    assert calls==[NUMBER]
    row,=ui.snapshot(2023)['rows']
    assert row['eligibility']==('approved' if start=='2016-01-01' else 'unknown')
    assert row['eligible']==(start=='2016-01-01')


def test_explicit_denial(scope):
    request,_,_=seed(scope,'manual')
    ui.dispatch('review-fields',request)
    data=evidence()
    proof=json.loads(data['proofText'])
    proof['denial_periods'],proof['approval_periods']=proof['approval_periods'],[]
    ui.dispatch('import-proof',dict(data,proofText=json.dumps(proof)))
    row,=ui.snapshot(2023)['rows']
    assert row['eligibility']=='denied' and not row['eligible']


@pytest.mark.parametrize('a',['box','manual'])
def test_recovery_before_source_and_preserve_queue(scope,a):
    request,_,path=seed(scope,a)
    other,_,_=seed(scope,a,code='77777')
    untouched=json.loads(path.read_bytes())['documents'][other['sha']]
    with patch.object(pub,'_source',side_effect=PermissionError):
        with pytest.raises(PermissionError):
            ui.dispatch('review-fields',dict(request,date='2023-02-17',amount='135.15'))
    assert pub.pending(scope)
    ui.dispatch('publish-review',dict(year=2023))
    assert json.loads(path.read_bytes())['documents'][other['sha']]==untouched
    assert ui.snapshot(2023)['total']==135.15


def test_manual_prior_year_review(scope):
    request,original,_=seed(scope,'manual')
    pub.run_manual(scope,2024,review_targets=set())
    assert pub.affected_manual_reviews(scope,request['sha'])==[2024]
    result=ui.dispatch('review-fields',request)
    assert result['years']==[2023,2024]
    assert pub.affected_manual_reviews(scope,request['sha'])==[]
    assert original.exists() and ui.snapshot(2023)['total']==400 and ui.snapshot(2024)['total']==0


@pytest.mark.parametrize('a',['manual','box'])
def test_prior_decision_and_unchanged_field(scope,a):
    request,_,path=seed(scope,a,amount='91.25',day='')
    request.pop('amount')
    ui.dispatch('review-fields',request)
    before=json.loads(path.read_bytes())['documents'][request['sha']]
    next_request,_,_=seed(scope,a,day='17/04/2023',code='12346')
    next_request.pop('date')
    ui.dispatch('review-fields',next_request)
    assert json.loads(path.read_bytes())['documents'][request['sha']]==before
    view=ui.snapshot(2023)
    assert view['total']==491.25 and len(view['rows'])==2
    assert {(r['iso'],r['money']) for r in view['rows']}=={('2023-02-17',91.25),('2023-04-17',400)}


def test_legacy_unmanaged_unknown(scope):
    request,_,_=seed(scope,'box')
    ui.dispatch('review-fields',request)
    from src.sync_workbook import INDEX
    from contextlib import closing
    path=annual_report(scope.reports,'box',2023)
    with closing(pub.load(path)) as wb:
        entries,rows=pub.managed_rows(wb)
        key,=rows
        sheet,row=rows[key]
        sheet.cell(row,pub._report_field_columns(sheet)['section46_status']).value=pub.REVIEW_STATUS
        index=wb[INDEX]
        payload=json.loads(index['B2'].value)
        payload['managed'].pop(pub.LIVE_HEADERS[0],None)
        index['B2']=json.dumps(payload,ensure_ascii=False)
        wb.save(path)
    ui.dispatch('import-proof',evidence())
    catalog=json.loads((scope.runtime/'sync-box.json').read_bytes())
    assert catalog['historical_section46'][key]['number']==NUMBER
    assert ui.snapshot(2023)['approved']==400


def test_protected_status_keeps_pending_decision(scope):
    request,_,_=seed(scope,'box')
    ui.dispatch('review-fields',request)
    from contextlib import closing
    from openpyxl.comments import Comment
    path=annual_report(scope.reports,'box',2023)
    before=path.read_bytes()
    with closing(pub.load(path)) as wb:
        _,rows=pub.managed_rows(wb)
        (sheet,row),=rows.values()
        cell=sheet.cell(row,pub._report_field_columns(sheet)['section46_status'])
        original=cell.value
        cell.comment=Comment('keep','tester')
        wb.save(path)
    with pytest.raises(pub.SyncError):
        ui.dispatch('import-proof',evidence())
    assert pub.pending(scope)
    with closing(pub.load(path)) as wb:
        _,rows=pub.managed_rows(wb)
        (sheet,row),=rows.values()
        cell=sheet.cell(row,pub._report_field_columns(sheet)['section46_status'])
        assert cell.value==original and cell.comment.text=='keep'
    path.write_bytes(before)
    ui.dispatch('publish-review',dict(year=2023))
    assert ui.snapshot(2023)['approved']==400 and not pub.pending(scope)


@pytest.mark.parametrize('a', ['box', 'manual'])
def test_missing_source_vs_never_published(scope, a, monkeypatch):
    from src import combined_report
    request, pdf, _ = seed(scope, a)
    original = pdf.read_bytes()
    # Reproduce an older combined workbook with blank review placeholders.
    with monkeypatch.context() as m:
        m.setattr(combined_report, 'source_expected', lambda *args: True)
        ui.dispatch('review-fields', request)
    other = 'box' if a == 'manual' else 'manual'
    view = ui.snapshot(2023)
    assert view['sourceCoverage'] == [dict(account=other, year=2023, expected=False)]
    assert not view['warning'] and not any(r[1]=='source_report_missing' for r in view['review'])
    assert not annual_report(scope.reports, other, 2023).exists()
    assert combined_report.run_combined(scope, 2023)['combined_review'] == 0
    assert combined_report.run_combined(scope, 2023)['unchanged_reports'] == 1
    source = annual_report(scope.reports, a, 2023)
    source.rename(source.with_suffix('.saved'))
    view = ui.snapshot(2023)
    assert view['warning']
    assert [r[0] for r in view['review'] if r[1]=='source_report_missing'] == [a]
    assert combined_report.run_combined(scope, 2023)['combined_pending'] == 1
    assert pdf.read_bytes() == original

    # Workbook provenance is sufficient even after loss of both local indexes.
    monkeypatch.setattr(ui, 'read_run_state', lambda *_:dict(reports={}, runs={}))
    monkeypatch.setattr(ui, 'source_expected', lambda *_:False)
    lost = ui.snapshot(2023)
    assert lost['warning']
    assert [r[0] for r in lost['review'] if r[1]=='source_report_missing'] == [a]
