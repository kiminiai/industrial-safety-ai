"""Prepare human review rows from saved risk-candidate API snapshots; never assign safety scores."""
import argparse,csv,json
from pathlib import Path
FIELDS=['query','snapshot_id','candidate_id','rank','risk_factor','work_step','document_id','source_role','source_count','current_measure','additional_measure','review_flags','relevance_0_1_2','condition_alignment','missing_risks','measure_appropriateness','reviewer','review_note']

def review_rows(snapshots):
    rows=[]
    if not isinstance(snapshots,list):raise ValueError('Expected snapshots list')
    for snap in snapshots:
        if snap.get('contract_version')!='risk-candidates-v1' or snap.get('quality_validated') is not False:
            raise ValueError('Expected unvalidated risk candidate snapshot')
        items=snap['items']
        for item in items:
            representative=item['representative_document_id']
            documents=item['supporting_documents']
            if representative not in {doc['document_id'] for doc in documents}:
                raise ValueError('Representative provenance missing')
            for doc in documents:
                meta=doc['metadata'];flags=[]
                if not meta.get('current_measure'):flags.append('CURRENT_MEASURE_MISSING')
                if not meta.get('additional_measure'):flags.append('ADDITIONAL_MEASURE_MISSING')
                if len(items)<5:flags.append('FEWER_THAN_FIVE_CANDIDATES')
                rows.append(dict(query=snap['query'],snapshot_id=snap['snapshot_id'],candidate_id=item['candidate_id'],
                    rank=item['rank'],risk_factor=item['risk_factor'],work_step=meta.get('work_step',''),
                    document_id=doc['document_id'],source_role='representative' if doc['document_id']==representative else 'supporting',
                    source_count=len(doc['source_records']),current_measure=meta.get('current_measure') or '',
                    additional_measure=meta.get('additional_measure') or '',review_flags='|'.join(flags),
                    **{key:'' for key in FIELDS[12:]}))
    return rows

def safe_cell(value):
    value=str(value)
    return "'"+value if value.lstrip().startswith(('=','+','-','@')) else value

def write_review(snapshots,path):
    rows=review_rows(snapshots)
    # Includes private source text: never write inside a Git checkout.
    path=Path(path).resolve()
    if any((parent/'.git').exists() for parent in (path.parent,*path.parents)):
        raise ValueError('Save private review outside Git checkouts')
    with path.open('x',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=FIELDS);writer.writeheader()
        writer.writerows({k:safe_cell(v) for k,v in row.items()} for row in rows)
    return {'rows':len(rows),'quality_scored':False,'uploaded':False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--snapshots',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=p.parse_args(argv)
    try:result=write_review(json.loads(args.snapshots.read_text(encoding='utf-8')),args.output)
    except (OSError,ValueError,KeyError,TypeError):
        print(json.dumps({'status':'failed','private_details_redacted':True}));return 2
    print(json.dumps(result));return 0
if __name__=='__main__':raise SystemExit(main())
