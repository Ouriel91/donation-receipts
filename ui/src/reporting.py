"""Private, owner-attested findings. Never infer personal portal data from PDFs."""
from datetime import datetime, timezone
from decimal import Decimal
import json

from src.private_runtime import atomic_json, safe_path
from src.sync_state import digest

STATES = ('unchecked', 'verified', 'clarify', 'missing', 'resolved')
CONFIRMED = ('verified', 'resolved')


def file_for(scope, year):
    return safe_path(scope.runtime / f'reporting-{year}.json')


def load(scope, year):
    path = file_for(scope, year)
    history = json.loads(path.read_bytes()) if path.exists() else {}
    if not isinstance(history, dict):
        raise ValueError('Invalid reporting history')
    return history


def fingerprint(row):
    # Changes in evidence or a regrouped donation require another confirmation.
    material = [row[k] for k in ('id','iso','number','receipt','money','tax','donor')]
    material.append(sorted(sorted(h.split(',')) for _,_,h in row['sources']))
    if row.get('reportingCorrection'):
        material.append(row['reportingCorrection'])
    return digest(json.dumps(material, sort_keys=True).encode())


def annotate(rows, history):
    for row in rows:
        events = history.get(row['id'], [])
        saved = events[-1] if events else {}
        changed = bool(saved and saved['fingerprint'] != fingerprint(row))
        report, taxpayer = (('clarify','clarify') if changed else
                            (saved.get('report','unchecked'), saved.get('taxpayer','unchecked')))
        if report not in STATES or taxpayer not in STATES:
            raise ValueError('Invalid reporting state')
        # Old events required two confirmations. Never promote a partial decision.
        portal = saved.get('portal')
        if portal is not None and portal not in ('pending', 'verified'):
            raise ValueError('Invalid portal decision')
        confirmed = (report in CONFIRMED and taxpayer in CONFIRMED
                     if portal is None else portal == 'verified')
        row['finding'] = dict(changed=changed,
                              verified=confirmed and not changed,
                              version=len(events), recorded=saved.get('at'))


def record(scope, year, view, request):
    if view.get('creditInfo',{}).get('historyError') or year < 2026 or view['warning'] or not view['revision'] or view['revision'] != request.get('revision'):
        raise ValueError('Stale report')
    row, = (r for r in view['rows'] if r['id'] == request.get('id'))
    if 'portal' in request:
        if request['portal'] not in ('pending', 'verified') or {'report','taxpayer'} & request.keys():
            raise ValueError('Invalid portal decision')
        decision = dict(portal=request['portal'])
    else:
        decision = legacy_decision(request)
    history = load(scope, year)
    events = history.setdefault(row['id'], [])
    if request.get('version') != len(events):
        raise ValueError('Changed finding')
    events.append(dict(**decision, fingerprint=fingerprint(row),
                       at=datetime.now(timezone.utc).isoformat(timespec='seconds')))
    atomic_json(file_for(scope, year), history)


def legacy_decision(request):
    report, taxpayer = request.get('report'), request.get('taxpayer')
    if report not in STATES or taxpayer not in STATES:
        raise ValueError('Unknown finding')
    if report not in CONFIRMED and taxpayer in CONFIRMED:
        raise ValueError('Verify the report before confirming the taxpayer')
    return dict(report=report, taxpayer=taxpayer)


def summary(rows):
    approved = [r for r in rows if r['eligible']]
    verified = sum((Decimal(str(r['money'])) for r in approved if r['finding']['verified']),Decimal(0))
    pending = sum((Decimal(str(r['money'])) for r in approved if not r['finding']['verified']),Decimal(0))
    return {'verified':float(verified), 'pending':float(pending)}
