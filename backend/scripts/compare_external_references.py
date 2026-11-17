"""Compare source-discovery coverage against a saved private E5 diagnostic trace.

Does not assign expert relevance labels or measure model Precision@5.
Run: python scripts/compare_external_references.py --trace PATH --output PATH
"""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.external_references import find_external_references

def compare(trace):
    rows=[]
    for key,entry in trace.items():
        after=find_external_references(entry['query'])
        rows.append({'scenario':key,'query':entry['query'],
                     'company_candidate_ids':[c['representative_document_id'] for c in entry['candidates']],
                     'company_ranking_changed':False,
                     'before_external_source_count':0,
                     'after_external_source_count':len(after['items']),
                     'external_references':after,
                     'relevance_assessment':'source topic coverage only; no expert or safety validation'})
    return {'scope':'saved diagnostic queries, supplemental links only','rows':rows,
            'comparison_mode':'offline_discovery_simulation','before_api_response_observed':False,
            'before_external_count_assumed_zero':True,
            'precision_at_5_remeasured':False,'production_corpus_changed':False}


def compare_snapshots(before,after):
    """Compare observed responses, never turn link coverage into relevance labels."""
    import hashlib
    def digest(value):
        return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
    def indexed(data):
        result={}
        for row in data['rows']:
            if row['id'] in result:raise ValueError('Duplicate query ID')
            body=row['response']
            if body.get('contract_version')!='risk-candidates-v1' or body['query']!=row['query']:
                raise ValueError('Query/response contract mismatch')
            result[row['id']]=row
        return result
    left,right=indexed(before),indexed(after)
    if not left or left.keys()!=right.keys():raise ValueError('Use the same nonempty query set')
    rows=[]
    for identifier,prior in left.items():
        current=right[identifier]
        if (prior['query'],prior['cohort'])!=(current['query'],current['cohort']):
            raise ValueError('Do not compare different queries or cohorts')
        a,b=prior['response'],current['response']
        def rank(body):
            return [(r['candidate_id'],r['rank'],r['representative_document_id']) for r in body['items']]
        def core(body):
            return {key:value for key,value in body.items() if key not in ('external_references','snapshot_id')}
        old_refs={r['reference_id'] for r in a['external_references']['items']}
        new_refs={r['reference_id'] for r in b['external_references']['items']}
        rows.append({'query_id':identifier,'cohort':prior['cohort'],'query':prior['query'],
            'search_identity_unchanged':a['search_fingerprint']==b['search_fingerprint'],
            'company_ranking_changed':rank(a)!=rank(b),
            'company_response_unchanged':core(a)==core(b),
            'before_company_sha256':digest(core(a)),'after_company_sha256':digest(core(b)),
            'before_external_source_count':len(old_refs),'after_external_source_count':len(new_refs),
            'added_external_reference_ids':sorted(new_refs-old_refs),'removed_external_reference_ids':sorted(old_refs-new_refs),
            'human_relevance_0_1_2':None,'condition_applicability':None,'reviewer':None,
            'relevance_assessment':'not_assigned; analyst review required'})
    return {'comparison_mode':'observed_api_responses','before_backend_commit':before['backend_commit'],
        'after_backend_commit':after['backend_commit'],'rows':rows,
        'comparison_valid':all(r['search_identity_unchanged'] for r in rows),
        'all_company_responses_unchanged':all(r['company_response_unchanged'] for r in rows),
        'precision_at_5_remeasured':False,'safety_validated':False,
        'notice':'Reference-link additions are not relevant-risk improvements. Original nine-query labels are not recreated.'}

if __name__=='__main__':
    p=argparse.ArgumentParser();mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--trace',type=Path);mode.add_argument('--before',type=Path)
    p.add_argument('--after',type=Path);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if bool(args.before)!=bool(args.after):p.error('--before and --after must be supplied together')
    result=(compare_snapshots(json.loads(args.before.read_text(encoding='utf-8')),json.loads(args.after.read_text(encoding='utf-8')))
            if args.before else compare(json.loads(args.trace.read_text(encoding='utf-8'))))
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'scenarios':len(result['rows']),'linked_scenarios':sum(r['after_external_source_count']>0 for r in result['rows']),
        'comparison_mode':result['comparison_mode'],'company_ranking_changed':any(r['company_ranking_changed'] for r in result['rows'])}))
