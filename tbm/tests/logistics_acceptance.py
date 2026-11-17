"""Actual local-model API acceptance; synthetic work conditions, no expert claim."""
import hashlib
import io
import json
import uuid
import os
import sys
from pathlib import Path
import httpx
from pptx import Presentation


def main():
    output=Path(__file__).parent/'.runtime'/('logistics-real-'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True)
    report={'mock':False,'conditions_are_synthetic':True,'cases':[]}
    base=os.environ.get('TBM_TEST_API_BASE_URL','http://127.0.0.1:8057/tbm')
    report['base_url']=base
    with httpx.Client(base_url=base,timeout=600,trust_env=False) as client:
        status=client.get('/api/status').json()
        report.update({k:status.get(k) for k in ('model','passages','runtime_code_sha256','education_prompt_version')})
        headers={'X-TBM-Token':status['token']}
        for work,tag,reference in [('폭염 속 물류창고에서 수작업으로 상자를 분류합니다. 주변 통로에 다른 작업자가 있습니다.','폭염','logistics-reviewed-heat-prevention-2026-temperature'),
                         ('물류창고 용접 작업 전 화재감시자와 불티 비산방지조치를 확인합니다. 작업 구역에 다른 작업자가 있습니다.','화기작업','logistics-reviewed-fire-explosion-2026-spark')]:
            if len(sys.argv)>1 and tag not in sys.argv[1:]:continue
            record={'work':work,'topic':tag}
            report['cases'].append(record)
            try:
                refs=client.post('/api/search',json={'work_text':work},headers=headers)
                refs.raise_for_status()
                refs=[r for r in refs.json()['results'] if r['tag']==tag]
                assert any(r['id']==reference for r in refs)
                data=dict(title=tag+' · 실제 LLM 검증',work_text=work,work_date='2026-11-17',
                          conditions_confirmed=True,reference_ids=[reference])
                response=client.post('/api/preview',json=data,headers=headers)
                if response.status_code!=200:raise ValueError(response.text)
                preview=response.json();assert preview['education_ready']
                assert preview['lesson']['generation']=='llm_grounded_composition'
                record['lesson']=preview['lesson']
                response=client.post('/api/documents',headers=headers,json={**data,'preview_id':preview['preview_id'],
                    'review_text':preview['review_text'],'reviewed':True,'expected_version':0,'request_id':str(uuid.uuid4())})
                response.raise_for_status();saved=response.json()
                assert saved['references']==preview['references']
                reopened=client.get('/api/documents/'+saved['tbm_id']);reopened.raise_for_status()
                assert reopened.json()['lesson']==preview['lesson']
                response=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1})
                response.raise_for_status()
                target=output/(tag+'.pptx');target.write_bytes(response.content)
                deck=Presentation(io.BytesIO(response.content))
                notes=''.join(s.notes_slide.notes_text_frame.text for s in deck.slides)
                assert all(r['pdf_sha256'] in notes for r in saved['references'])
                record.update(passed=True,document_id=saved['tbm_id'],slides=len(deck.slides),
                              pptx=str(target),pptx_sha256=hashlib.sha256(response.content).hexdigest())
            except Exception as exc:
                record.update(passed=False,error=str(exc))
            (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(tag+' '+str(record['passed']),flush=True)
    print(str(output),flush=True)
    if not report['cases'] or not all(r['passed'] for r in report['cases']):raise SystemExit(1)


if __name__=='__main__':main()
