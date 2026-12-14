#!/usr/bin/env python3
"""Convert Newman JSON into Allure 2 results and calculate observed metrics.
Missing/skipped assertions are NOT counted as successful. No real secrets/HTTP bodies
are copied into Allure. Raw Newman reports are retained for this local demo only.
"""
import argparse
import collections
import hashlib
import json
import math
from pathlib import Path
import time
import uuid
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]

def load(p):
    return json.loads(p.read_text(encoding='utf-8'))

def save(p, data):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

def percent(n, d):
    return round(100*n/d, 2) if d else None

def label_pct(v):
    return f'{v:.2f}%' if v is not None else 'N/A'

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reports', type=Path, default=ROOT/'reports')
    ap.add_argument('--results', type=Path, default=ROOT/'allure-results')
    ap.add_argument('--coverage', type=Path, default=ROOT/'target/site/jacoco/jacoco.xml')
    ap.add_argument('--runs', type=int, default=3)
    args = ap.parse_args()
    report, out = args.reports, args.results
    report.mkdir(parents=True, exist_ok=True); out.mkdir(parents=True, exist_ok=True)
    # Remove stale results but preserve any restored history folder.
    for p in out.glob('*-result.json'): p.unlink()
    for p in out.glob('*-attachment.*'): p.unlink()
    cases = load(ROOT/'data/cases.json'); manifest = load(ROOT/'data/manifest.json')
    histories = collections.defaultdict(list); run_rows=[]; durations=[]; problems=[]
    covered_ops=set(); passed_ops=set(); covered_scenarios=set(); passed_scenarios=set()
    expected_ops={m['operation'] for m in manifest}
    planned=len(cases)*sum(len(m['assertions']) for m in manifest)
    run_flags={}; records=[]
    for i in range(1,args.runs+1):
        path=report/f'newman-{i}.json'; issue=[]; execution_map={}; raw={}; now=int(time.time()*1000)
        try:
            raw=load(path)['run']
            for e in raw['executions']:
                key=(e['cursor']['iteration'],e['item']['name'])
                if key in execution_map: issue.append('Duplicate execution: '+str(key))
                execution_map[key]=e
            # Only actual HTTP responses count as an executed scenario.
            if raw.get('failures'): issue.append(f"Newman reported {len(raw['failures'])} failure(s)")
        except (OSError,ValueError,TypeError,KeyError) as ex:
            issue.append(f'Newman report unavailable/invalid: {type(ex).__name__}')
        try:
            rc=int((report/f'exit-{i}.txt').read_text().strip())
        except (OSError,ValueError): rc=None;issue.append('Missing Newman exit code')
        if rc != 0: issue.append(f'Newman exit code: {rc}')
        # Report timestamps are run completion timestamps, not individual assertion timings.
        stamp=raw.get('timings',{}).get('completed') or now
        counts=collections.Counter(); req_count=0; run_times=[]
        for j,case in enumerate(cases):
            for item in manifest:
                e=execution_map.get((j,item['name']),{})
                response=e.get('response') or {}; actual_code=response.get('code'); rt=response.get('responseTime')
                seen={a.get('assertion'):a for a in (e.get('assertions') or [])}
                actual_response=isinstance(actual_code,int) and actual_code>=100
                scenario_key=(case['case'],item['name'])
                if actual_response:
                    req_count+=1; covered_ops.add(item['operation']); covered_scenarios.add(scenario_key)
                    if isinstance(rt,(int,float)) and rt>=0: durations.append(rt);run_times.append(rt)
                scenario_ok=actual_response
                for assertion in item['assertions']:
                    a=seen.get(assertion); detail=''
                    if not actual_response or a is None:
                        status='broken'; detail='No HTTP response or assertion result; inspect Newman logs.'
                    elif a.get('skipped'):
                        status='skipped'; detail='Assertion was skipped.'
                    elif a.get('error') or a.get('passed') is False:
                        status='failed'; detail=str((a.get('error') or {}).get('message','Assertion failed')) if isinstance(a.get('error'),dict) else 'Assertion failed'
                    else: status='passed'
                    counts[status]+=1; scenario_ok &= status=='passed'
                    identity=f"{item['name']}::{assertion}::{case['case']}"
                    hid=hashlib.sha256(identity.encode()).hexdigest()
                    histories[identity].append(status)
                    uid=str(uuid.uuid4()); attachment=f'{uid}-attachment.json'
                    save(out/attachment,{'repeat':i,'case':case['case'],'operation':item['operation'],'httpStatus':actual_code,'responseTimeMs':rt})
                    result={'uuid':uid,'historyId':hid,'testCaseId':hashlib.sha256(f"{item['name']}::{assertion}".encode()).hexdigest(),
                        'name':f"{assertion} [{case['case']}]",'fullName':identity,'status':status,'stage':'finished',
                        'start':stamp,'stop':stamp,
                        'labels':[{'name':'parentSuite','value':'Tasks API / Newman'},{'name':'suite','value':item['name']},{'name':'framework','value':'Newman'},{'name':'language','value':'javascript'},{'name':'host','value':'CI runner'}],
                        'parameters':[{'name':'case','value':case['case']},{'name':'repeat','value':str(i),'excluded':True}],
                        'attachments':[{'name':'HTTP metadata (no body or secrets)','source':attachment,'type':'application/json'}]}
                    if detail: result['statusDetails']={'message':detail[:500]}
                    records.append((uid,result,identity))
                if scenario_ok: passed_ops.add(item['operation']);passed_scenarios.add(scenario_key)
        expected_requests=len(cases)*len(manifest)
        if req_count!=expected_requests: issue.append(f'HTTP responses: {req_count}/{expected_requests}')
        if counts['passed']!=planned: issue.append(f"Successful assertions: {counts['passed']}/{planned}")
        run_ok=not issue;run_flags[i]=run_ok
        if issue: problems.extend(f'Run {i}: {x}' for x in issue)
        run_rows.append({'run':i,'exit_code':rc,'passed':counts['passed'],'failed':counts['failed'],'broken':counts['broken'],'skipped':counts['skipped'],'planned':planned,'responses':req_count,'expected_requests':expected_requests,'duration_ms':raw.get('timings',{}).get('completed',0)-raw.get('timings',{}).get('started',0) if raw.get('timings',{}).get('completed') and raw.get('timings',{}).get('started') else None,'successful':run_ok})
    mixed={key:values for key,values in histories.items() if 'passed' in values and any(x!='passed' for x in values)}
    # Mark flaky/mixed outcomes explicitly; repeated runs are measurements, not retries to turn CI green.
    for uid,r,key in records:
        if key in mixed: r.setdefault('statusDetails',{})['flaky']=True
        save(out/f'{uid}-result.json',r)
    # Preserve process failures not visible as assertion failures in Allure.
    for i,ok in run_flags.items():
        if not ok:
            uid=str(uuid.uuid4()); identity=f'Infrastructure / Newman run {i}'
            save(out/f'{uid}-result.json',{'uuid':uid,'historyId':hashlib.sha256(identity.encode()).hexdigest(),'name':identity,'fullName':identity,'status':'broken','stage':'finished','statusDetails':{'message':'; '.join(p for p in problems if p.startswith(f'Run {i}:'))},'labels':[{'name':'suite','value':'Pipeline diagnostics'}]})
    coverage={}
    try:
        root=ET.parse(args.coverage).getroot()
        for typ in ['LINE','BRANCH','INSTRUCTION','METHOD']:
            c=root.find(f"counter[@type='{typ}']")
            if c is not None:
                hit=int(c.attrib['covered']);miss=int(c.attrib['missed']);coverage[typ]={'covered':hit,'total':hit+miss,'percent':percent(hit,hit+miss)}
        if not coverage or coverage.get('LINE',{}).get('total',0)==0: raise ValueError('No line counters')
    except (OSError,ValueError,ET.ParseError,KeyError):
        problems.append('JaCoCo XML missing or invalid; code coverage not measured.')
    passed=sum(r['passed'] for r in run_rows);total=planned*args.runs
    stable_pass=sum(all(s=='passed' for s in v) for v in histories.values())
    vals=sorted(durations); p95=vals[math.ceil(0.95*len(vals))-1] if vals else None
    summary={'planned_assertion_executions':total,'passed':passed,'failed':sum(r['failed'] for r in run_rows),'broken':sum(r['broken'] for r in run_rows),'skipped':sum(r['skipped'] for r in run_rows),'pass_rate_percent':percent(passed,total),'repeat_runs':run_rows,'successful_runs':sum(run_flags.values()),'logical_assertions':len(histories),'consistently_passed':stable_pass,'mixed_outcomes_count':len(mixed),'mixed_outcomes_percent':percent(len(mixed),len(histories)),'mixed_outcomes':mixed,'response_time_ms':{'samples':len(vals),'mean':round(sum(vals)/len(vals),2) if vals else None,'p95':p95},'api_coverage':{'operations_exercised':sorted(covered_ops),'operations_with_at_least_one_passing_scenario':sorted(passed_ops),'operations_planned':sorted(expected_ops),'operations_percent':percent(len(covered_ops),len(expected_ops)),'case_scenarios_exercised':len(covered_scenarios),'case_scenarios_with_at_least_one_pass':len(passed_scenarios),'case_scenarios_planned':len(cases)*len(manifest)},'code_coverage':coverage,'problems':problems}
    save(report/'metrics.json',summary)
    md=['# Tasks API — фактические результаты','',f'- Успешные проверки: **{passed}/{total} ({label_pct(summary["pass_rate_percent"])})**',f'- Успешные полные прогоны: **{summary["successful_runs"]}/{args.runs}**',f'- Стабильно прошедшие логические проверки: **{stable_pass}/{len(histories)}**',f'- Смешанные исходы (pass + non-pass): **{len(mixed)}/{len(histories)}**',f'- API-покрытие по операциям: **{len(covered_ops)}/{len(expected_ops)} ({label_pct(summary["api_coverage"]["operations_percent"])})**',f'- Сценарии с фактическим HTTP-ответом: **{len(covered_scenarios)}/{len(cases)*len(manifest)}**',f'- Время HTTP-ответа: mean={summary["response_time_ms"]["mean"]} ms; p95={p95} ms (N={len(vals)})','', '## JaCoCo — покрытие Kotlin-кода','']
    for typ in ['LINE','BRANCH','INSTRUCTION','METHOD']:
        c=coverage.get(typ);md.append(f'- {typ}: {c["covered"]}/{c["total"]} ({label_pct(c["percent"])})' if c else f'- {typ}: N/A — нет измерения')
    md+=['','## Независимые прогоны','','| Прогон | Passed | Failed | Broken | Skipped | HTTP | Exit |','|---:|---:|---:|---:|---:|---:|---:|']
    for r in run_rows: md.append(f'| {r["run"]} | {r["passed"]}/{r["planned"]} | {r["failed"]} | {r["broken"]} | {r["skipped"]} | {r["responses"]}/{r["expected_requests"]} | {r["exit_code"]} |')
    md+=['','## Интерпретация','','3 повтора — ограниченная выборка, ноль смешанных исходов не доказывает отсутствие flaky-тестов. API coverage — охват документированных операций, не покрытие всех требований. Индивидуальное время assertion не измеряется; HTTP latency отдельно.','', '## Проблемы','']
    md += ['- '+x for x in problems] or ['- Не обнаружены.']
    (report/'SUMMARY.md').write_text('\n'.join(md)+'\n',encoding='utf-8')
    (out/'environment.properties').write_text(f'Language=Kotlin/JVM\nRunner=Newman 6.2.1\nData.cases={len(cases)}\nIndependent.runs={args.runs}\nAssertions.passed={passed}/{total}\nAPI.operations.covered={len(covered_ops)}/{len(expected_ops)}\nJaCoCo.line={label_pct(coverage.get("LINE",{}).get("percent"))}\nMixed.outcomes={len(mixed)}\n',encoding='utf-8')
    # Attach the aggregate summary to a separate informational result only when no test records exist is unnecessary;
    # provide metrics alongside Allure, and its environment widget displays the summary values.
    print('\n'.join(md))
    return 1 if problems else 0

if __name__=='__main__': raise SystemExit(main())
