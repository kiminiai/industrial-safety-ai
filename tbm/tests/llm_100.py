"""100 real-model scenarios, isolated MySQL save and actual PPTX bytes; no mocks."""
import argparse
import io
import json
import re
import time
import uuid
from datetime import datetime,timezone
from pathlib import Path
import httpx
from pptx import Presentation
from pptx.util import Inches

def cases():
    basics=[
      ('물류 적재 작업','지게차를 사용합니다.','팔레트에 박스를 적재합니다.','지게차'),
      ('창고 물건을 옮깁니다.','포크리프트를 사용합니다.','팔레트에 실린 상자를 운반합니다.','지게차'),
      ('출하장 상차를 준비합니다.','forklift를 사용합니다.','팔레트를 차량 적재 위치로 옮깁니다.','지게차'),
      ('물품 이송 작업입니다.','컨베이어를 사용합니다.','벨트로 상자를 이송합니다.','컨베이어'),
      ('물류 라인을 정비합니다.','컨베어를 사용합니다.','정지한 벨트의 이물질을 제거합니다.','컨베이어'),
      ('자재를 들어 올리는 작업입니다.','크레인을 사용합니다.','줄걸이로 묶은 중량물을 인양합니다.','크레인'),
      ('하역 작업을 준비합니다.','crane을 사용합니다.','중량물을 인양하여 지정 위치에 내립니다.','크레인'),
      ('재고를 정리하려고 합니다.','수작업입니다.','선반 위 박스를 손으로 재배치합니다.',None),
      ('상자 적재를 준비합니다.','별도 장비 없이 수작업입니다.','상자를 바닥에서 들어 쌓습니다.',None),
      ('손수레로 물품을 운반합니다.','손수레입니다.','상자를 손수레에 싣고 이동합니다.',None),
      ('롤테이너 정리 작업입니다.','롤테이너입니다.','롤테이너의 물품을 꺼내 선반으로 옮깁니다.',None),
      ('이동식 선반 재고 정리입니다.','수작업으로 진행합니다.','선반에 있는 박스를 정리합니다.',None),
      ('보관 물건을 적재하려고 합니다.','앞에 포크 두 개가 달린 전동 운반장비입니다.','팔레트에 박스를 올려 옮깁니다.','지게차'),
      ('연속 이송 작업입니다.','모터로 움직이는 벨트가 상자를 연속으로 이송하는 장비입니다.','벨트를 따라 상자를 운반합니다.','컨베이어'),
      ('큰 자재를 옮기려 합니다.','천장에 중량물을 매달아 위아래로 인양하는 장비입니다.','자재를 매달아 들어 올립니다.','크레인'),
      ('물류 작업을 시작합니다.','사용 장비는 모릅니다.','물품을 정리하는 작업이며 세부 방법은 모릅니다.',None),
      ('지게차 없이 수작업으로 상자를 정리합니다.','수작업입니다.','손으로 상자를 정리합니다.',None),
      ('warehouse pallet loading','forklift입니다.','팔레트에 상자를 적재합니다.','지게차'),
      ('conveyor cleaning before work','컨베이어입니다.','정지한 설비의 이물질을 제거합니다.','컨베이어'),
      ('크레인은 사용하지 않고 수작업으로 정리합니다.','수작업입니다.','상자를 손으로 재배치합니다.',None),
    ]
    prefixes=['','오늘 준비할 업무: ','다음 작업으로 TBM을 준비합니다. ','작업 설명입니다. ','교육자료를 만들고 싶습니다. ']
    result=[]
    for variant,prefix in enumerate(prefixes):
        for index,(description,equipment,method,tag) in enumerate(basics):
            result.append({'id':f'{variant*20+index+1:03d}','message':prefix+description,
                'equipment':equipment,'method':method,'surroundings':[
                    '실내 창고이며 보행자 동선이 겹칩니다.',
                    '실외 적재 구역이며 바닥에 경사가 있습니다.',
                    '실내에서 다른 작업자가 지나다니는 통로 옆입니다.',
                    '작업 구역의 환경과 보행자 동선은 아직 모릅니다.',
                    '실내 창고이며 통로가 좁습니다.'][variant], 'expected_tag':tag})
    assert len(result)==100
    return result

def compact(text):return re.sub(r'\s+','',text)

def run_one(client,headers,case,output):
    started=time.time();trace=[];wrong_guesses=0;fallbacks=0
    def post(route,payload):
        response=client.post('/api/'+route,headers=headers,json=payload)
        if response.status_code!=200:raise AssertionError(f'{route} {response.status_code}: {response.text[:300]}')
        return response.json()
    turn=post('intake',{'message':case['message']})
    while turn['status']=='asking':
        assert len(trace)<5,'Question loop'
        field=turn['field'];assert field not in [x['field'] for x in trace],'Repeated field'
        question=turn['question'];assert question.endswith('?') and len(question)<=200
        if turn.get('question_origin')=='reviewed_question_fallback':fallbacks+=1
        if field=='equipment_confirmation':
            candidate=turn['equipment_inference']['candidate']
            assert '사용자가 확인한 장비명:' not in turn['work_text'],'Guess applied before confirmation'
            if candidate==case['expected_tag']:answer='네 맞습니다.'
            else:
                wrong_guesses+=1
                answer='아니요, 실제 장비는 '+(case['expected_tag'] or '수작업')+'입니다.'
        elif field=='equipment_name':answer=(case['expected_tag'] or '정확한 장비명은 모릅니다.')
        else:answer=case[field]
        trace.append({'field':field,'question':question,'answer':answer,'origin':turn.get('question_origin')})
        turn=post('intake',{'turn_id':turn['turn_id'],'answer':answer})
    work=turn['work_text']
    for row in trace:assert row['answer'] in work
    search=post('search',{'work_text':work})
    if case['expected_tag']:
        candidates=[r for r in search['results'] if r['kind']=='자율점검' and r['tag']==case['expected_tag']]
        assert candidates,'Expected equipment source not found'
        expected_mode='grounded_llm_questions'
    else:
        assert search['insufficient'],'Unconfirmed equipment was inferred'
        candidates=[r for r in search['general_guides'] if r.get('selectable')]
        expected_mode='general_tbm_only'
    assert candidates
    data={'title':'자동 실제 LLM 시험 '+case['id'],'work_date':'2026-11-16','work_text':work,
        'reference_ids':[candidates[0]['id']],'conditions_confirmed':True,'intake_id':turn['turn_id']}
    preview=post('preview',data)  # Every scenario calls the real model for item selection.
    assert preview['model_generated'] and preview['mode']==expected_mode
    review=preview['review_text']+'\n\n[자동 시험 검토] 교육 실시·조치 완료 기록이 아닙니다.'
    payload={**data,'preview_id':preview['preview_id'],'reviewed':True,'review_text':review,
        'expected_version':0,'request_id':str(uuid.uuid4())}
    saved=post('documents',payload)
    assert saved['intake']['description']==case['message'] and saved['meeting_completed'] is False
    assert saved['source_mode']==expected_mode and saved['education']['sections'][1]['text']==review
    assert post('documents',payload)['tbm_id']==saved['tbm_id'],'Duplicate document on retry'
    response=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1})
    assert response.status_code==200 and response.content.startswith(b'PK')
    file=output/(case['id']+'-'+saved['tbm_id']+'.pptx');file.write_bytes(response.content)
    deck=Presentation(io.BytesIO(response.content))
    body=''.join(shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame and abs(shape.top-Inches(1.5))<10)
    for section in saved['education']['sections']:assert compact(section['text']) in compact(body)
    for slide in deck.slides:
        metadata=json.loads(slide.notes_slide.notes_text_frame.text.split('출처 스냅샷\n',1)[1])
        assert metadata['intake']==saved['intake'] and metadata['version']==1
        assert metadata['references']==saved['references']
        for shape in slide.shapes:
            assert 0<=shape.left and 0<=shape.top
            assert shape.left+shape.width<=deck.slide_width+10 and shape.top+shape.height<=deck.slide_height+10
    return {'id':case['id'],'passed':True,'input':case['message'],'expected_tag':case['expected_tag'],
        'mode':expected_mode,'questions':trace,'question_fallbacks':fallbacks,'wrong_equipment_hypotheses':wrong_guesses,
        'document_id':saved['tbm_id'],'version':1,'intake_version':saved['intake']['prompt_version'],
        'slides':len(deck.slides),'pptx':file.name,'seconds':round(time.time()-started,2)}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('output');parser.add_argument('--ids',default='');args=parser.parse_args()
    output=Path(args.output);output.mkdir(parents=True,exist_ok=True)
    selected=set(args.ids.split(',')) if args.ids else None
    rows=[]
    report={'started_at':datetime.now(timezone.utc).isoformat(),'origin':'http://127.0.0.1:8053','real_model':True,
        'isolated_database':'tbm_reference_soak_1116_100','results':rows}
    with httpx.Client(base_url=report['origin'],trust_env=False,timeout=240) as client:
        status=client.get('/api/status').json();assert status['model']=='tbm-qwen-soak' and status['database']=='mysql'
        report['runtime_code_sha256']=status.get('runtime_code_sha256')
        report['intake_prompt_version']=status.get('intake_prompt_version')
        headers={'X-TBM-Token':status['token']}
        preflight=client.post('/api/intake',headers=headers,json={'message':'사전 점검용 적재 작업'})
        preflight.raise_for_status()
        assert preflight.json()['question'],'Actual model preflight failed'
        for case in cases():
            if selected and case['id'] not in selected:continue
            try:result=run_one(client,headers,case,output)
            except Exception as exc:result={'id':case['id'],'passed':False,'input':case['message'],'error':str(exc)[:1000]}
            rows.append(result)
            report['passed']=sum(x['passed'] for x in rows);report['failed']=len(rows)-report['passed']
            (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({'done':len(rows),'id':case['id'],'passed':result['passed'],'total_passed':report['passed'],
                'error':result.get('error')},ensure_ascii=False),flush=True)
    report['finished_at']=datetime.now(timezone.utc).isoformat()
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('COMPLETED',report['passed'],'passed',report['failed'],'failed',flush=True)

if __name__=='__main__':main()
