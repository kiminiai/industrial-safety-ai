"""Real LLM handcart/manual branches; explicitly reject unrelated forklift evidence."""
import sys
import os
import json
import uuid
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from fresh_five import ExistingLocalModel,MountedClient
from tbm_reference_mvp.service import create_app
from tbm_reference_mvp.integration import compose_service
from tbm_reference_mvp.visuals import select_visuals
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pptx import Presentation

def main():
    output=HERE/'.runtime'/('manual-logistics-'+uuid.uuid4().hex[:8])
    output.mkdir(parents=True)
    os.environ['TEMP']=os.environ['TMP']=str(output)
    app=create_app(db_url='sqlite:///'+str(output/'demo.db'),
        corpus_path=HERE/'.runtime/fresh-five/sources/corpus.json',provider=ExistingLocalModel(),testing=True)
    report={'input':'물류 이동','real_local_llm':True,'answers_are_explicit_test_data':True,'cases':[]}
    with TestClient(compose_service(FastAPI(),app)) as transport:
        client=MountedClient(transport);status=client.get('/api/status').json()
        report['model']=status['model'];report['runtime_code_sha256']=status['runtime_code_sha256']
        headers={'X-TBM-Token':status['token']}
        def post(route,data):
            r=client.post('/api/'+route,headers=headers,json=data)
            assert r.status_code==200,r.text
            return r.json()
        for name,equipment,method in [
            ('손수레','손수레를 사용합니다.','상자를 손수레에 싣고 입고장에서 보관구역으로 밀어서 운반합니다.'),
            ('수작업','별도 장비 없이 수작업으로 진행합니다.','상자를 손으로 들어 입고장에서 보관구역으로 옮깁니다.')]:
            record={'case':name,'dialogue':[]}
            answers={'equipment':equipment,'method':method,
                     'surroundings':'실내 물류창고이며 통로에 다른 작업자가 지나다닙니다.'}
            turn=post('intake',{'message':'물류 이동'})
            while turn['status']=='asking':
                assert len(record['dialogue'])<5
                answer=answers[turn['field']]
                record['dialogue'].append({'field':turn['field'],'question':turn['question'],
                    'question_origin':turn.get('question_origin'),'test_answer':answer})
                turn=post('intake',{'turn_id':turn['turn_id'],'answer':answer})
            first=post('search',{'work_text':turn['work_text']})
            assert first['insufficient'] and first['results']==[]
            reply='추가로 사용하는 장비는 없습니다. '+equipment
            record['coverage_followup']={'question':first['followup_question'],
                'origin':'server coverage question (not LLM generated)','test_answer':reply}
            # Same re-confirmation entry point as the UI, using the actual negative answer only.
            turn=post('intake',{'message':turn['work_text']+'\n추가로 확인한 실제 작업: '+reply})
            assert turn['status']=='ready',turn
            search=post('search',{'work_text':turn['work_text']})
            assert search['insufficient'] and search['results']==[]
            general=next(r for r in search['general_guides'] if r['selectable'])
            data={'title':name+' 물류 이동 · 교육자료 작성 보류 시험','work_date':'2026-11-17',
                  'work_text':turn['work_text'],'intake_id':turn['turn_id'],
                  'conditions_confirmed':True,'reference_ids':[general['id']]}
            forced=client.post('/api/preview',headers=headers,json={**data,'reference_ids':['156775997-p4']})
            assert forced.status_code==422,'Unrelated forklift evidence was accepted'
            preview=post('preview',data)
            assert not preview['education_ready'] and preview['lesson']['cards']==[]
            assert all(r['tag']=='TBM' and r['kind']=='진행기준' for r in preview['references'])
            assert all(p['reference_id']==general['id'] for p in preview['review_basis']['ai_selections'])
            saved=post('documents',{**data,'preview_id':preview['preview_id'],'review_text':preview['review_text'],
                'reviewed':True,'expected_version':0,'request_id':str(uuid.uuid4())})
            assert select_visuals(saved)==[]
            download=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1})
            assert download.status_code==200
            path=output/(name+'_교육자료작성보류.pptx');path.write_bytes(download.content)
            deck=Presentation(path)
            assert not any(s.shape_type==13 for slide in deck.slides for s in slide.shapes)
            for slide in deck.slides:
                metadata=json.loads(slide.notes_slide.notes_text_frame.text.split('출처 스냅샷\n',1)[1])
                assert all(r['tag']=='TBM' for r in metadata['references'])
                assert metadata['lesson']['ready'] is False
            record.update({'passed':True,'education_ready':False,'search_results':search['results'],
                'attached_reference_ids':[r['id'] for r in saved['references']],
                'forced_forklift_reference_status':forced.status_code,'picture_count':0,
                'final_text':preview['review_text'],'notice':preview['notice'],
                'pptx':str(path),'slides':len(deck.slides),'meeting_completed':saved['meeting_completed']})
            report['cases'].append(record)
            (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
