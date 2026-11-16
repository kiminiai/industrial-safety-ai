"""Real service test after the user confirmed the equipment is a rolltainer."""
import sys,json,uuid,re,hashlib
from pathlib import Path
import httpx
from pptx import Presentation

def main():
    out=Path(__file__).parent/'.runtime'/('confirmed-rolltainer-'+uuid.uuid4().hex[:8]);out.mkdir(parents=True)
    report={'input':'롤테이너 적재','equipment_confirmed_by_user':True,'other_answers_are_test_scenario':True,'dialogue':[]}
    try:
        with httpx.Client(base_url='http://127.0.0.1:8057/tbm',timeout=240,trust_env=False) as c:
            status=c.get('/api/status').json();headers={'X-TBM-Token':status['token']}
            report.update({'model':status['model'],'runtime_code_sha256':status['runtime_code_sha256']})
            def post(path,data):
                r=c.post('/api/'+path,headers=headers,json=data)
                if r.status_code!=200:raise ValueError(r.text)
                return r.json()
            turn=post('intake',{'message':report['input']})
            answers={'equipment':'롤테이너를 사용합니다.',
              'method':'상자를 손으로 들어 롤테이너 내부에 적재합니다. 상자의 중량과 제품의 허용하중은 아직 확인하지 못했습니다.',
              'surroundings':'실내 물류창고 적재구역이며 통로에 다른 작업자가 지나다닙니다. 스토퍼 상태는 작업 전에 확인해야 합니다.'}
            while turn['status']=='asking':
                assert len(report['dialogue'])<5
                answer=answers[turn['field']]
                report['dialogue'].append({'question':turn['question'],'answer':answer})
                turn=post('intake',{'turn_id':turn['turn_id'],'answer':answer})
            search=post('search',{'work_text':turn['work_text']})
            assert any(r['id'].startswith('nlic-rolltainer-') for r in search['results'])
            assert not any(r['tag']=='지게차' for r in search['results'])
            report['retrieved']=[{'id':r['id'],'title':r['title'],'tag':r['tag']} for r in search['results']]
            data={'title':'롤테이너 적재 · 위험 위치와 안전한 행동','work_date':'2026-11-17','work_text':turn['work_text'],
              'intake_id':turn['turn_id'],'conditions_confirmed':True,'reference_ids':[r['id'] for r in search['results']]}
            p=post('preview',data);assert p['education_ready']
            assert any(card['reference_id'].startswith('nlic-rolltainer-') for card in p['lesson']['cards'])
            assert [v['key'] for v in p['visual_assets']]==['rolltainer_loading']
            prose=' '.join(card[field] for card in p['lesson']['cards'] for field in ('scenario','check','method','question'))
            assert not re.search(r'\d+\s*(kg|㎏|킬로그램|톤)',prose,re.I),'An unconfirmed numerical load was stated'
            assert '분진' not in prose and '지게차' not in prose
            saved=post('documents',{**data,'preview_id':p['preview_id'],'review_text':p['review_text'],'reviewed':True,
                'expected_version':0,'request_id':str(uuid.uuid4())})
            r=c.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1});r.raise_for_status()
            path=out/'롤테이너적재_공식근거_전용도식.pptx';path.write_bytes(r.content)
            deck=Presentation(path)
            images=[s for slide in deck.slides for s in slide.shapes if s.shape_type==13]
            assert len(images)==1 and 'rolltainer_loading' in images[0].name
            assert 'nlic-rolltainer' in deck.slides[0].notes_slide.notes_text_frame.text
            report.update({'passed':True,'document_id':saved['tbm_id'],'lesson':p['lesson'],'diagram':p['visual_assets'],
              'pptx':str(path.resolve()),'slides':len(deck.slides),'pptx_sha256':hashlib.sha256(r.content).hexdigest()})
    except Exception as e:report.update({'passed':False,'error':str(e)})
    (out/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True,indent=2),flush=True)
    assert report['passed']

if __name__=='__main__':main()
