"""Merge actual attempts by case ID; the newest result wins, including failures."""
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from pptx import Presentation

def summarize(destination,folders):
    latest={};attempts=0;initial_failures=[];required_version=None
    for index,folder in enumerate(map(Path,folders)):
        report=json.loads((folder/'report.json').read_text(encoding='utf-8'))
        required_version=report.get('intake_prompt_version') or required_version
        for row in report['results']:
            attempts+=1;latest[row['id']]=(row,folder,report.get('runtime_code_sha256'))
            if not row['passed']:initial_failures.append({'case_id':row['id'],'error':row.get('error'),'round':index+1})
    rows=[];origins=Counter();modes=Counter();versions=Counter();code_hashes=Counter()
    for case_id in sorted(latest):
        row,folder,code_hash=latest[case_id]
        if not row['passed']:
            rows.append({'id':case_id,'passed':False,'error':row.get('error')});continue
        file=folder/row['pptx'];deck=Presentation(file)
        proof=json.loads(deck.slides[0].notes_slide.notes_text_frame.text.split('출처 스냅샷\n',1)[1])
        assert proof['document_id']==row['document_id'] and proof['version']==row['version']
        assert proof['model']=='tbm-qwen-soak'
        origins.update(a.get('question_origin') or 'unrecorded' for a in proof['intake']['answers'])
        modes.update([row['mode']])
        versions.update([proof['intake']['prompt_version']])
        code_hashes.update([code_hash or 'unrecorded'])
        rows.append({**row,'intake_version':proof['intake']['prompt_version'],
            'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),'runtime_code_sha256':code_hash,'evidence_directory':folder.name})
    expected={f'{i:03d}' for i in range(1,101)}
    result={'finished_at':datetime.now(timezone.utc).isoformat(),'real_model':True,
        'model':'Qwen2.5-1.5B-Instruct Q4_K_M, separate llama.cpp, CPU 2 threads',
        'scope':'20 work types x 5 wording/environment combinations; actual model/API/MySQL/PPTX. Separate from team HTTPS browser checks.',
        'unique_scenarios':len(rows),'final_passed':sum(r['passed'] for r in rows),
        'completed_attempts':attempts,'missing_ids':sorted(expected-set(latest)),
        'modes':dict(modes),'question_origins':dict(origins),'intake_versions':dict(versions),
        'required_intake_version':required_version,'earlier_failures':initial_failures,
        'runtime_code_hashes':dict(code_hashes),
        'wrong_equipment_hypotheses':sum(r.get('wrong_equipment_hypotheses',0) for r in rows),
        'safety_expert_review':False,'results':rows}
    result['complete']=(not result['missing_ids'] and result['final_passed']==100
        and (not required_version or versions.get(required_version)==100)
        and len(code_hashes)==1 and 'unrecorded' not in code_hashes)
    destination=Path(destination);destination.parent.mkdir(parents=True,exist_ok=True)
    destination.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='results'},ensure_ascii=False,indent=2))
    if not result['complete']:raise SystemExit('100-case validation is not complete')

if __name__=='__main__':summarize(sys.argv[1],sys.argv[2:])
