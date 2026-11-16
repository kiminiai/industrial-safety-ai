"""Actual LLM trace from a vague input; subsequent answers are explicit demo data."""
import sys
import os
import json
import uuid
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from fresh_five import ExistingLocalModel, MountedClient
from tbm_reference_mvp.service import create_app
from tbm_reference_mvp.integration import compose_service
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pptx import Presentation
from tbm_reference_mvp.visuals import select_visuals

def main():
    output=HERE/'.runtime'/('logistics-move-'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True)
    os.environ['TEMP']=os.environ['TMP']=str(output)
    app=create_app(db_url='sqlite:///'+str(output/'demo.db'),
        corpus_path=HERE/'.runtime/fresh-five/sources/corpus.json',provider=ExistingLocalModel(),testing=True)
    report={'input':'물류 이동','real_local_llm':True,'subsequent_answers_are_demo_data':True,'dialogue':[]}
    with TestClient(compose_service(FastAPI(),app)) as transport:
        client=MountedClient(transport)
        status=client.get('/api/status').json()
        report['model']=status['model'];report['runtime_code_sha256']=status['runtime_code_sha256']
        headers={'X-TBM-Token':status['token']}
        def post(route,data):
            r=client.post('/api/'+route,headers=headers,json=data)
            assert r.status_code==200,r.text
            return r.json()
        search=post('search',{'work_text':report['input']})
        assert search['insufficient']
        report['bare_input_search']={'insufficient':search['insufficient'],'question':search['followup_question']}
        turn=post('intake',{'message':report['input']})
        assert turn['status']=='asking' and turn['field']=='equipment'
        report['initial_response']=turn
        answers={'equipment':'지게차를 사용합니다.',
                 'method':'팔레트에 실린 상자를 입고장에서 보관구역으로 운반합니다.',
                 'surroundings':'실내 물류창고이며 이동 경로에 보행자 동선이 겹치는 구간이 있습니다.'}
        while turn['status']=='asking':
            assert len(report['dialogue'])<4
            answer=answers[turn['field']]
            report['dialogue'].append({'question':turn['question'],'field':turn['field'],'question_origin':turn.get('question_origin'),
                                       'demo_answer':answer})
            turn=post('intake',{'turn_id':turn['turn_id'],'answer':answer})
        search=post('search',{'work_text':turn['work_text']})
        ref=next(r for r in search['results'] if r['tag']=='지게차' and r['selectable'])
        data={'title':'물류 이동 입력 시연 · 가상 작업조건','work_date':'2026-11-17','work_text':turn['work_text'],
              'intake_id':turn['turn_id'],'conditions_confirmed':True,'reference_ids':[ref['id']]}
        preview=post('preview',data)
        assert preview['education_ready']
        saved=post('documents',{**data,'preview_id':preview['preview_id'],'review_text':preview['review_text'],
                                'reviewed':True,'expected_version':0,'request_id':str(uuid.uuid4())})
        result=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1})
        assert result.status_code==200
        path=output/'물류이동_입력시연_가상답변.pptx';path.write_bytes(result.content)
        deck=Presentation(path)
        assert any(s.shape_type==13 for s in deck.slides[0].shapes)
        report.update({'pptx':str(path),'slides':len(deck.slides),'document_id':saved['tbm_id'],
                       'references':[{'id':ref['id'],'page':ref['page'],'url':ref['source_url']}],
                       'confirmed_demo_work':turn['work_text'],'generated_review':preview['review_text']})
    (output/'dialogue.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
