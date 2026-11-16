"""Keep the user's literal input; label all assumed answers as demo data."""
import sys,json,uuid
from pathlib import Path
import httpx
from pptx import Presentation

def main():
    out=Path(__file__).parent/'.runtime'/('rolltater-'+uuid.uuid4().hex[:8]);out.mkdir(parents=True)
    report={'input':'롤테이터 적재','assumption':'롤테이너에 상자를 손으로 적재하는 가상 답변. 실제 장비명은 미확인.', 'dialogue':[]}
    try:
        with httpx.Client(base_url='http://127.0.0.1:8057/tbm',trust_env=False,timeout=240) as c:
            status=c.get('/api/status').json();headers={'X-TBM-Token':status['token']}
            report['model']=status['model'];report['runtime_code_sha256']=status['runtime_code_sha256']
            def post(route,data):
                r=c.post('/api/'+route,headers=headers,json=data)
                if r.status_code!=200:raise ValueError(r.text)
                return r.json()
            turn=post('intake',{'message':report['input']})
            report['initial_response']=turn
            answers={'equipment':'롤테이너(바퀴가 달린 철제 운반대)를 사용하며, 상자는 손으로 적재합니다.',
                     'method':'상자를 손으로 들어 멈춰 있는 롤테이너 내부에 적재합니다.',
                     'surroundings':'실내 물류창고 적재구역이며 통로에 다른 작업자가 지나다닙니다.'}
            while turn['status']=='asking':
                assert len(report['dialogue'])<5
                answer=answers[turn['field']]
                report['dialogue'].append({'question':turn['question'],'demo_answer':answer,'origin':turn.get('question_origin')})
                turn=post('intake',{'turn_id':turn['turn_id'],'answer':answer})
            search=post('search',{'work_text':turn['work_text']})
            report['retrieved']=[{'id':r['id'],'title':r['title'],'tag':r['tag']} for r in search['results']]
            assert not search['insufficient'] and not any(r['tag']=='지게차' for r in search['results'])
            data={'title':'롤테이터 적재 · 롤테이너 가정 시연','work_date':'2026-11-17','work_text':turn['work_text'],
                  'intake_id':turn['turn_id'],'conditions_confirmed':True,'reference_ids':[r['id'] for r in search['results']]}
            p=post('preview',data);assert p['education_ready']
            assert not any(v['key'].startswith('forklift') for v in p['visual_assets'])
            report['lesson']=p['lesson'];report['visual_assets']=p['visual_assets']
            saved=post('documents',{**data,'preview_id':p['preview_id'],'review_text':p['review_text'],'reviewed':True,
                                    'expected_version':0,'request_id':str(uuid.uuid4())})
            r=c.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1});r.raise_for_status()
            path=out/'롤테이터적재_롤테이너가정_실제LLM.pptx';path.write_bytes(r.content)
            deck=Presentation(path)
            report.update({'passed':True,'pptx':str(path.resolve()),'slides':len(deck.slides),'document_id':saved['tbm_id']})
    except Exception as e:
        report.update({'passed':False,'error':str(e)})
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    assert report['passed']

if __name__=='__main__':main()
