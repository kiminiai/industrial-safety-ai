"""Fresh real local-model checks; all writable state stays under tbm/."""
import os
import sys
import json
import hashlib
from pathlib import Path
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = HERE / '.runtime' / 'visual-five-20261117-delivery'
OUT.mkdir(parents=True, exist_ok=True)
os.environ['TEMP'] = os.environ['TMP'] = str(OUT)
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / 'tbm' / 'backend'))
sys.path.append(str(ROOT / 'backend'))
sys.path.insert(0, str(HERE))

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pptx import Presentation
from tbm_reference_mvp.service import create_app
from tbm_reference_mvp.integration import compose_service
from llm_100 import cases
import uuid

def run_one(client, headers, case, output):
    def post(route, payload):
        response=client.post('/api/'+route,headers=headers,json=payload)
        assert response.status_code==200, response.text
        return response.json()
    turn=post('intake',{'message':case['message']})
    dialogue=[]
    while turn['status']=='asking':
        assert len(dialogue)<6
        answer=case[turn['field']]
        dialogue.append({'field':turn['field'],'question':turn['question'],'answer':answer})
        turn=post('intake',{'turn_id':turn['turn_id'],'answer':answer})
    search=post('search',{'work_text':turn['work_text']})
    ref=next(row for row in search['results'] if row['tag']==case['expected_tag'] and row['selectable'])
    data={'title':case['id'], 'work_date':'2026-11-17','work_text':turn['work_text'],
          'reference_ids':[ref['id']],'conditions_confirmed':True,'intake_id':turn['turn_id']}
    preview=post('preview',data)
    assert preview['education_ready'] and len(preview['lesson']['sections'])==4
    saved=post('documents',{**data,'preview_id':preview['preview_id'],'reviewed':True,
        'review_text':preview['review_text'],'expected_version':0,'request_id':str(uuid.uuid4())})
    assert saved['lesson']==preview['lesson'] and saved['meeting_completed'] is False
    assert client.get('/api/documents/'+saved['tbm_id']).json()==saved
    response=client.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':1})
    assert response.status_code==200
    file=output/(case['id']+'-'+saved['tbm_id']+'.pptx')
    file.write_bytes(response.content)
    deck=Presentation(file)
    body=''.join(shape.text if shape.has_text_frame else ''.join(cell.text for row in shape.table.rows for cell in row.cells) if shape.has_table else '' for slide in deck.slides for shape in slide.shapes)
    compact=lambda value: ''.join(value.split())
    for card in preview['lesson']['cards']:
        for field in ('scenario','check','method','question'):assert compact(card[field]) in compact(body),field
    assert compact('실제 사고 기록 아님') in compact(body)
    assert any(shape.has_table for slide in deck.slides for shape in slide.shapes)
    assert any(shape.shape_type==13 for shape in deck.slides[0].shapes), 'Missing embedded task diagram'
    assert 'third_party_images_used' in deck.slides[0].notes_slide.notes_text_frame.text
    return {'id':case['id'],'passed':True,'pptx':file.name,'document_id':saved['tbm_id'],
            'slides':len(deck.slides),'questions':dialogue,'education_ready':True}

class MountedClient:
    def __init__(self, client): self.client = client
    def get(self, path, **kwargs): return self.client.get('/tbm' + path, **kwargs)
    def post(self, path, **kwargs): return self.client.post('/tbm' + path, **kwargs)

from tbm_reference_mvp.model import LocalOllamaModel
ExistingLocalModel = LocalOllamaModel

def main():
    report = {'started_at': datetime.now(timezone.utc).isoformat(), 'real_model': True,
              'database': 'isolated SQLite under tbm (not production MySQL)', 'mount': '/tbm/', 'results': []}
    with (OUT / 'model.log').open('w', encoding='utf-8') as log:
        try:
            app = create_app(db_url='sqlite:///' + str(OUT/'fresh.db'), corpus_path=ROOT/'tbm'/'data'/'knowledge'/'corpus.json', testing=True, provider=ExistingLocalModel())
            with TestClient(compose_service(FastAPI(), app)) as underlying:
                client = MountedClient(underlying)
                status = client.get('/api/status').json()
                report['runtime_code_sha256'] = status['runtime_code_sha256']
                report['model'] = status['model']
                headers = {'X-TBM-Token': status['token']}
                chosen = [cases()[i] for i in (0, 3, 5, 4, 2)]
                names = ['지게차_팔레트_적재', '컨베이어_상자_이송', '크레인_중량물_인양', '컨베이어_정지후_청소', '지게차_출하장_상차']
                for case, name in zip(chosen, names):
                    case['id'] = name
                    try:
                        result = run_one(client, headers, case, OUT)
                        file = OUT/result['pptx']
                        deck = Presentation(file)
                        snapshot = client.get('/api/documents/'+result['document_id']).json()
                        assert 'review_basis' in snapshot
                        for slide in deck.slides:
                            metadata = json.loads(slide.notes_slide.notes_text_frame.text.split('출처 스냅샷\n', 1)[1])
                            assert metadata['review_basis'] == snapshot['review_basis']
                        result['sha256'] = hashlib.sha256(file.read_bytes()).hexdigest()
                        result['review_basis_preserved'] = True
                        print('PASS '+name, flush=True)
                    except Exception as exc:
                        import traceback
                        traceback.print_exc()
                        result = {'id': name, 'passed': False, 'error': str(exc)}
                        print('FAIL '+name+': '+str(exc), flush=True)
                    report['results'].append(result)
                    (OUT/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            report['finished_at'] = datetime.now(timezone.utc).isoformat()
            (OUT/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            assert len(report['results']) == 5 and all(r['passed'] for r in report['results'])
        finally:
            pass  # Existing model service belongs to the operator; never stop or reconfigure it.

if __name__ == '__main__': main()
