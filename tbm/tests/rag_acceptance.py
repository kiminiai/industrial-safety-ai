"""Exercise the actual service composition path with the configured real local model."""
import sys,os,json,uuid,traceback
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(HERE))
from fresh_five import MountedClient
from tbm_reference_mvp.service import create_app
from tbm_reference_mvp.integration import compose_service
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pptx import Presentation

def main():
    output=HERE/'.runtime'/('rag-service-'+uuid.uuid4().hex[:8]);output.mkdir(parents=True)
    os.environ['TEMP']=os.environ['TMP']=str(output)
    os.environ['TBM_MVP_TRACE_DIR']=str(output/'model-trace')
    app=create_app(db_url='sqlite:///'+str(output/'test.db'),testing=True)
    report={'answers_are_scenarios':True,'output':str(output),'cases':[]}
    with TestClient(compose_service(FastAPI(),app)) as raw:
        client=MountedClient(raw);status=client.get('/api/status').json()
        report['model']=status['model'];report['passages']=status['passages'];report['runtime_code_sha256']=status['runtime_code_sha256']
        headers={'X-TBM-Token':status['token']}
        def post(route,data):
            r=client.post('/api/'+route,headers=headers,json=data)
            if r.status_code!=200:raise ValueError(r.text)
            return r.json()
        cases=[('손수레','손수레를 사용합니다.','상자를 손수레에 싣고 입고장에서 보관구역으로 밀어서 운반합니다.'),
               ('수작업','별도 장비 없이 수작업입니다.','상자를 손으로 들어 입고장에서 보관구역으로 옮깁니다.'),
               ('지게차','지게차를 사용합니다.','팔레트에 실린 상자를 입고장에서 보관구역으로 운반합니다.'),
               ('컨베이어','컨베이어를 사용합니다.','컨베이어의 전원을 차단한 후 벨트의 이물질을 청소합니다.'),
               ('크레인','크레인을 사용합니다.','줄걸이로 묶은 중량물을 인양하여 지정 위치에 내립니다.')]
        if len(sys.argv)>1:cases=[c for c in cases if c[0] in sys.argv[1:]]
        for name,equipment,method in cases:
            record={'name':name,'input':'물류 이동','dialogue':[]}
            try:
                answers={'equipment':equipment,'method':method,'surroundings':'실내 물류창고이며 통로에 다른 작업자가 지나다닙니다.'}
                turn=post('intake',{'message':'물류 이동'})
                while turn['status']=='asking':
                    answer=answers[turn['field']];record['dialogue'].append({'question':turn['question'],'answer':answer})
                    assert len(record['dialogue'])<=5
                    turn=post('intake',{'turn_id':turn['turn_id'],'answer':answer})
                search=post('search',{'work_text':turn['work_text']})
                record['retrieved']=[{'id':r['id'],'title':r['title'],'score':r['retrieval_score']} for r in search['results']]
                assert not search['insufficient']
                if name!='지게차':assert not any(r['tag']=='지게차' for r in search['results'])
                data={'title':'물류 이동 · '+name+' · 실제 LLM 작성 시험','work_date':'2026-11-17','work_text':turn['work_text'],
                      'intake_id':turn['turn_id'],'conditions_confirmed':True,'reference_ids':[r['id'] for r in search['results']]}
                preview=post('preview',data);assert preview['education_ready']
                assert preview['lesson']['generation']=='llm_grounded_composition'
                assert preview['visual_assets']
                record['lesson']=preview['lesson']
                saved=post('documents',{**data,'preview_id':preview['preview_id'],'review_text':preview['review_text'],'reviewed':True,
                                        'expected_version':0,'request_id':str(uuid.uuid4())})
                response=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1})
                assert response.status_code==200,response.text
                file=output/(name+'-LLM교육.pptx');file.write_bytes(response.content)
                deck=Presentation(file)
                assert any(s.shape_type==13 for s in deck.slides[0].shapes)
                assert client.get('/api/documents/'+saved['tbm_id']).json()['lesson']==preview['lesson']
                record.update({'passed':True,'pptx':str(file),'slides':len(deck.slides),
                               'picture_count':sum(s.shape_type==13 for slide in deck.slides for s in slide.shapes)})
                print('PASS '+name,flush=True)
            except Exception as exc:
                record.update({'passed':False,'error':str(exc)});traceback.print_exc()
            report['cases'].append(record)
            (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'output':str(output),'results':[{'name':r['name'],'passed':r['passed'],'error':r.get('error')} for r in report['cases']]},ensure_ascii=False),flush=True)
    assert all(r['passed'] for r in report['cases'])

if __name__=='__main__':main()
