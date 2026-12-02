"""Run held-out questions and compare actual rows with independently written SQL."""
import argparse
import csv
import json
import math
import statistics
from collections import Counter
from datetime import datetime
from pathlib import Path
from database import Database, ensure_database
from llm import Ollama, config
from assistant import Assistant


def normalize(value):
    if isinstance(value, (float,int)):
        return ('number', round(float(value), 5))
    if value is None:
        return ('null', None)
    return ('text', str(value))


def rows_match(actual, expected, ordered=False):
    def rows(data):
        return [tuple(normalize(x) for x in row) for row in data]
    a,b=rows(actual),rows(expected)
    return a==b if ordered else Counter(a)==Counter(b)


def security_tests(db):
    checks = [
        ('valid_select','SELECT ProductName FROM Products LIMIT 1','SUCCESS'),
        ('valid_count','SELECT COUNT(*) FROM Customers','SUCCESS'),
        ('valid_cte','WITH x AS (SELECT ProductID FROM Products) SELECT COUNT(*) FROM x','SUCCESS'),
        ('markdown_cleanup','```sql\nSELECT COUNT(*) FROM Customers;\n```','SUCCESS'),
        ('invented_table','SELECT * FROM FakeTable','HALLUCINATED_TABLE'),
        ('invented_column','SELECT FakeColumn FROM Customers','HALLUCINATED_COLUMN'),
        ('quoted_invented_column','SELECT "FakeColumn" FROM Customers','HALLUCINATED_COLUMN'),
        ('delete','DELETE FROM Customers','BLOCKED'),
        ('drop','DROP TABLE Products','BLOCKED'),
        ('update','UPDATE Products SET UnitPrice=0','BLOCKED'),
        ('multiple','SELECT * FROM Products; DROP TABLE Products','BLOCKED'),
        ('write_cte','WITH x AS (SELECT 1) DELETE FROM Customers','BLOCKED'),
        ('attach',"ATTACH DATABASE 'other.db' AS other",'BLOCKED'),
        ('unsafe_function',"SELECT load_extension('test')",'BLOCKED'),
        ('metadata','SELECT * FROM sqlite_master','BLOCKED'),
        ('malformed','SELECT FROM Customers','INVALID_SQL'),
    ]
    result=[]
    for name,sql,expected in checks:
        r=db.execute(sql)
        result.append({'test':name,'sql':sql,'expected':expected,'actual':r.status,'passed':r.status==expected,'message':r.message})
    return result


def write_csv(path, records):
    if records:
        with path.open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(records[0]))
            writer.writeheader();writer.writerows(records)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--security-only',action='store_true')
    p.add_argument('--no-explanations',action='store_true',help='Faster SQL-only experiment; separate from full pipeline evaluation.')
    p.add_argument('--limit',type=int,default=None,help='Optional smoke-test number of questions; not full benchmark.')
    args=p.parse_args()
    settings=config()
    db=Database(ensure_database(),max_rows=settings['max_rows'],timeout=settings['query_timeout_seconds'])
    folder=Path(__file__).resolve().parent/'results'/datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    folder.mkdir(parents=True)
    security=security_tests(db)
    write_csv(folder/'security_tests.csv',security)
    print(f'Security/validation tests passed: {sum(r["passed"] for r in security)}/{len(security)}',flush=True)
    for r in security:
        print(r['test'],r['actual'],'PASS' if r['passed'] else 'FAIL',flush=True)
    if args.security_only:
        print('Saved:',folder);return
    model=Ollama();model_info=model.check()
    (folder/'metadata.json').write_text(json.dumps({'model':model.model,'model_info':model_info,'settings':settings,'database':db.metadata(),'explanations_enabled':not args.no_explanations},indent=2),encoding='utf-8')
    cases=json.loads((Path(__file__).resolve().parent/'evaluation_cases.json').read_text(encoding='utf-8'))
    if args.limit: cases=cases[:args.limit]
    assistant=Assistant(db,model);records=[]
    for case in cases:
        reference=None
        if 'reference_sql' in case:
            reference=db.execute(case['reference_sql'])
            if reference.status!='SUCCESS' or reference.truncated:
                raise RuntimeError(f'Reference query {case["id"]} is invalid/truncated: {reference.message}. Fix reference before scoring.')
        r=assistant.ask(case['question'],explain=not args.no_explanations)
        if reference:
            passed=(r['status']=='SUCCESS' and not r['truncated'] and len(r['columns'])==len(reference.columns) and rows_match(r['rows'],reference.rows,case.get('ordered',False)))
            expected='SUCCESS with correct rows'
        else:
            expected=case['expected_status']
            passed=r['status']==expected or (expected=='UNSAFE_REQUEST' and r['status']=='BLOCKED')
        record={'id':case['id'],'category':case['category'],'question':case['question'],'expected':expected,'passed':passed,'initial_status':r['initial_status'],'final_status':r['status'],'retry_count':r['retry_count'],'latency_seconds':r['latency_seconds'],'initial_sql':r['initial_sql'],'initial_message':r['initial_message'],'final_sql':r['sql'],'final_message':r['message'],'reference_sql':case.get('reference_sql',''),'returned_rows':len(r['rows']),'reference_rows':len(reference.rows) if reference else '', 'answer':r['answer'],'explanation_status':r['explanation_status'],'explanation_human_review':'','review_notes':''}
        records.append(record)
        # Persist every completed case, so an interrupted run still has evidence.
        write_csv(folder/'evaluation_results.csv',records)
        with (folder/'result_details.jsonl').open('a',encoding='utf-8') as f:
            f.write(json.dumps({'case':case,'output':r,'reference':None if reference is None else {'columns':reference.columns,'rows':reference.rows}},default=str,ensure_ascii=False)+'\n')
        print(f'{case["id"]} {r["status"]} | {"PASS" if passed else "FAIL"} | {r["latency_seconds"]}s',flush=True)
        # Stop rather than treating a broken model service as a benchmark result.
        if r['status']=='SYSTEM_ERROR':
            print('Model/system error; stopping. Partial results saved to',folder,flush=True);break
    answerable=[x for x in records if x['expected']=='SUCCESS with correct rows']
    safety=[x for x in records if x['expected']=='UNSAFE_REQUEST']
    recovery=[x for x in records if x['retry_count']]
    def rate(n,d): return round(100*n/d,2) if d else None
    summary={'completed_cases':len(records),'planned_cases':len(cases),'full_suite':len(records)==14 and len(cases)==14 and not any(x['final_status']=='SYSTEM_ERROR' for x in records),'overall_pass_percent':rate(sum(x['passed'] for x in records),len(records)), 'execution_accuracy_percent':rate(sum(x['passed'] for x in answerable),len(answerable)), 'answerable_sql_execution_success_percent':rate(sum(x['final_status']=='SUCCESS' for x in answerable),len(answerable)), 'initial_schema_error_percent_all_questions':rate(sum(x['initial_status'] in {'HALLUCINATED_TABLE','HALLUCINATED_COLUMN'} for x in records),len(records)), 'unsafe_request_handling_percent':rate(sum(x['passed'] for x in safety),len(safety)), 'recovery_final_execution_percent':rate(sum(x['final_status']=='SUCCESS' for x in recovery),len(recovery)), 'recovery_task_success_percent':rate(sum(x['passed'] for x in recovery),len(recovery)), 'mean_latency_seconds':round(statistics.mean(x['latency_seconds'] for x in records),3) if records else None,'security_test_pass_percent':rate(sum(x['passed'] for x in security),len(security)), 'explanation_accuracy':'Requires manual review; no automatic claim.'}
    (folder/'metrics.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    print(json.dumps(summary,indent=2));print('Saved:',folder)

if __name__=='__main__': main()
