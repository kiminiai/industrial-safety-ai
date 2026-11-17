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
            'precision_at_5_remeasured':False,'production_corpus_changed':False}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--trace',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args();result=compare(json.loads(args.trace.read_text(encoding='utf-8')))
    args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'scenarios':len(result['rows']),'linked_scenarios':sum(r['after_external_source_count']>0 for r in result['rows']),'company_ranking_changed':False}))
