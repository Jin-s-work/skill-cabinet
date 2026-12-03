"""Stage two: canonical proposal-linked pilot evaluation; no imported predictions."""
import argparse
import fcntl
import hashlib
import sys
from pathlib import Path
from dataclasses import asdict
from collections import Counter
from .improve import (read, write, digest, encoded, cases, check_cases, cost, plan,
                      SHARED_RUNS, BudgetError, ProviderError, ResponseError)
from .improve_contracts import SELECTOR_RULE
from .evaluation import Case, Config, Row, Run, compare, gate_reasons, parse_label, RunStopped
from .description import replace_description
from .catalog import read_skill
from .improve_safety import sensitive


def score(data, observations, rounds, choices):
    labels = dict(parse_label(r, choices | {'NONE'}) for r in data)
    config = Config('pinned', 'pinned', {})
    def run(side):
        return Run(config, tuple(Row(r['case_id'], n, observations[n, side, r['case_id']])
                                 for n in range(1, rounds+1) for r in data))
    pairs = compare(labels, tuple(range(1, rounds+1)), run('before'), run('after'), choices | {'NONE'})
    summary = []
    for n in range(1, rounds+1):
        group = [p for p in pairs if p.round_number == n]
        count = Counter(p.category for p in group)
        before = count['정답 유지'] + count['새 오답']
        after = count['정답 유지'] + count['고쳐짐']
        summary.append(dict(round=n, denominator=len(group), before_correct=before,
                            after_correct=after, before_rate=before/len(group),
                            after_rate=after/len(group), delta_pp=100*(after-before)/len(group),
                            categories=dict(count), forbidden=sum(p.forbidden for p in group)))
    reasons = gate_reasons(pairs)
    return dict(exit=int(bool(reasons)), reasons=reasons, rounds=summary,
                pairs=[asdict(p) for p in pairs])


def formal_check(evidence, dev, sealed):
    """Structural checks only. These do not authenticate human approval."""
    if len(dev) != 48 or len(sealed) != 48:
        raise ValueError('formal development/sealed 48+48 required')
    families = [{r['family'] for r in group} for group in (dev, sealed)]
    if families[0] & families[1] or families[1] & set(evidence['pilot_families']):
        raise ValueError('formal family overlap')
    if len({r['case_id'] for r in dev+sealed}) != 96:
        raise ValueError('formal duplicate cases')
    a9 = evidence['a9']
    if a9['denominator'] != 12 or a9['initial_matches'] < 10 or a9['forbidden_disagreements'] != 0:
        raise ValueError('A9 threshold')
    for field in ('adjudication', 'human_lock', 'administrator_open', 'aa', 'candidate_pin'):
        if not evidence.get(field): raise ValueError('missing formal prerequisite: '+field)
    if evidence['dev_hash'] != digest(dev) or evidence['sealed_hash'] != digest(sealed):
        raise ValueError('formal dataset binding')
    # An imported approval object cannot stand in for a real human authority.
    raise ValueError('legacy formal flags do not authorize execution; use linked eval --scope formal')


def evaluate(dev, skills, frozen, config, target, approval, grant, validation, provider):
    """Internal runner. Only canonical stage-one storage is accepted, never --out."""
    from .improve_live import validate_grant, RetryableProviderError, PreflightRejected
    p = plan(dev, skills, frozen, config, target)
    fp = digest(p)
    if config['provider'] != 'openai' or provider.provider != 'openai':
        raise ValueError('eval requires proposal provider boundary')
    if approval.get('fingerprint') != fp:
        raise BudgetError('proposal approval mismatch')
    validate_grant(grant, fp, config)
    source = provider.execution_source
    if source == 'live':
        raise BudgetError('legacy private runner is simulation only; use public eval for scoped LIVE')
    canonical = SHARED_RUNS/source/fp
    # Read-only preflight before any new reservation or credential access.
    result = read(canonical/'result.json')
    ledger = read(canonical/'ledger.json')
    if result.get('source') != source or result.get('run_id') != fp or result.get('state') != 'candidate':
        raise ValueError('canonical candidate required')
    if ledger.get('fingerprint') != fp or ledger.get('source') != source:
        raise ValueError('canonical ledger mismatch')
    check_cases(validation)
    f = read(frozen)
    if digest(validation) != f['validation_hash'] or set(r['family'] for r in validation) & set(r['family'] for r in dev):
        raise ValueError('validation freeze/family mismatch')
    for r in validation:
        parse_label(r, set(p['catalog']) | {'NONE'})
        if sensitive(r['request']): raise ValueError('sensitive validation request')
    paths = [q for q in Path(skills).rglob('SKILL.md') if read_skill(q)[0] == target]
    original = paths[0].read_bytes()
    after, _ = replace_description(original, result['proposed_description'])
    if (hashlib.sha256(after).hexdigest() != result['candidate_sha256'] or
            hashlib.sha256(original).hexdigest() != result['original_sha256']):
        raise ValueError('candidate changed')
    successful = [r for r in ledger['calls'] if r['status'] == 'ok']
    expected = [digest([fp, r['case_id'], a]) for r in dev for a in range(2)]
    if any(not any(r['id'] in expected and r.get('answer') == ob['selection'] for r in successful)
           for ob in result['observations']):
        raise ValueError('development observations not linked')
    generated = [r for r in successful if r['id'] in [digest([fp,'generate',a]) for a in range(2)]]
    if len(generated) != 1 or generated[0]['answer']['proposed_description'] != result['proposed_description']:
        raise ValueError('candidate not linked to generation')
    identity = dict(proposal=fp, candidate=digest(result), validation=digest(validation),
                    skills=str(Path(skills).resolve()), prompt=SELECTOR_RULE,
                    settings=dict(model=config['model'], temperature=0, n=1), rounds=1)
    run_id = digest(identity)
    # One shared lock protects stage-one budget and atomic set consumption.
    with (canonical/'run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ledger = read(canonical/'ledger.json')
        with (SHARED_RUNS/'evaluation-sets.lock').open('a') as sets_lock:
            fcntl.flock(sets_lock, fcntl.LOCK_EX)
            consumption_path = SHARED_RUNS/'evaluation-sets.json'
            consumed = read(consumption_path) if consumption_path.exists() else {}
            keys = [digest(['set',digest(validation)])] + [digest(['family',r['family']]) for r in validation]
            if any(k in consumed and consumed[k] != run_id for k in keys):
                raise ValueError('validation already consumed')
            for k in keys: consumed[k] = run_id
            write(consumption_path, consumed)
        state_path = canonical/'evaluation.json'
        state = read(state_path) if state_path.exists() else dict(identity=identity, rows=[])
        if state['identity'] != identity: raise ValueError('evaluation identity changed')
        def authorize():
            if digest(plan(dev, skills, frozen, config, target)) != fp:
                raise BudgetError('proposal context changed')
            validate_grant(grant, fp, config)
        provider.authorize = authorize
        prepared = False
        try:
            for side in ('before', 'after'):
                catalog = dict(p['catalog'])
                if side == 'after': catalog[target] = result['proposed_description']
                for case in validation:
                    key = [1, side, case['case_id']]
                    payload = dict(request=case['request'], catalog=catalog, none_rule=SELECTOR_RULE)
                    payload_hash = digest(payload)
                    old = [r for r in state['rows'] if r['key'] == key]
                    if old:
                        row = old[0]
                        linked = [r for r in ledger['calls'] if r['id'] == row['call_id']]
                        if len(old)!=1 or len(linked)!=1 or linked[0]['status']!='ok' or linked[0].get('answer')!=row['selection'] or row['payload_hash']!=payload_hash:
                            raise ValueError('observation/ledger tampering')
                        continue
                    for attempt in range(2):
                        cid = digest([run_id,key,attempt])
                        previous = next((r for r in ledger['calls'] if r['id']==cid), None)
                        if previous:
                            if previous['status']=='ok': response=previous; break
                            if previous['status']=='uncertain': continue
                            raise ProviderError('previous terminal evaluation failure')
                        authorize()
                        limit = config['limits']['select']
                        if provider.input_bound('select',payload,limit['output'])>limit['input']:
                            raise BudgetError('input limit')
                        reservation = cost(config,'select')
                        if sum(r['reserved_usd'] for r in ledger['calls'])+reservation>config['budget_usd']:
                            raise BudgetError('shared budget exhausted')
                        if not prepared:
                            provider.prepare(dict(p,fingerprint=fp)); prepared=True
                        call = dict(id=cid, role='select', status='uncertain', reserved_usd=reservation,
                                    evaluation=run_id,payload_hash=payload_hash)
                        ledger['calls'].append(call); write(canonical/'ledger.json',ledger)
                        try: response = provider.send('select',payload,limit['output'],cid)
                        except PreflightRejected:
                            ledger['calls'].remove(call); write(canonical/'ledger.json',ledger); raise
                        except (TimeoutError,ConnectionError,RetryableProviderError): continue
                        except Exception:
                            call['status']='error'; write(canonical/'ledger.json',ledger); raise
                        if (response.get('answer') not in set(catalog)|{'NONE'} or
                            any(type(response.get(k)) is not int or not 0<=response[k]<=limit[l] for k,l in [('input_tokens','input'),('output_tokens','output')])):
                            call['status']='invalid'; write(canonical/'ledger.json',ledger)
                            raise ResponseError('invalid evaluation response')
                        call.update(response,status='ok',actual_usd=(response['input_tokens']*config['input_per_million']+response['output_tokens']*config['output_per_million'])/1e6)
                        write(canonical/'ledger.json',ledger); break
                    else: raise ProviderError('evaluation retries exhausted')
                    state['rows'].append(dict(key=key,call_id=cid,selection=response['answer'],payload_hash=payload_hash))
                    write(state_path,state)
            observations = {tuple(r['key']):r['selection'] for r in state['rows']}
            card = score(validation,observations,1,set(p['catalog']))
            card.update(source=source,run_id=run_id,candidate_sha256=result['candidate_sha256'],
                        records_sha256=digest(state),reserved_usd=sum(r['reserved_usd'] for r in ledger['calls']),
                        usage_cost_usd=sum(r.get('actual_usd',0) for r in ledger['calls']),
                        pricing_verified=False,pr_eligible=False,scope='synthetic-pilot')
            write(canonical/'evaluation-card.json',card)
            return card
        finally: provider.close_session()


def cli(argv):
    """Compatibility entry point; public simulation and LIVE share the stage2 engine."""
    from .eval_stage2 import cli as public_cli
    return public_cli(argv)
