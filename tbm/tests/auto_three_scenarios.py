"""Real model/API/MySQL/PPTX acceptance for the original three Git scenarios.

No edited education text, fake provider, fixed lesson or substituted conditions.
This creates labelled review documents; it does not claim onsite safety approval.
"""
import argparse,hashlib,io,json,re,time,uuid
from pathlib import Path
import httpx
from pptx import Presentation

def main():
    p=argparse.ArgumentParser();p.add_argument('--base-url',required=True);p.add_argument('--scenarios',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--scenario',type=int,choices=[1,2,3]);p.add_argument('--reference-id');args=p.parse_args()
    if args.reference_id and not args.scenario:p.error('--reference-id requires --scenario')
    args.output.mkdir(parents=True,exist_ok=True)
    source=args.scenarios.read_text(encoding='utf-8')
    chunks=re.split(r'(?=## 시나리오 [123]\.)',source)[1:]
    assert len(chunks)==3
    names=['이동식_선반_재고정리','수동_대차_물품운반','롤테이너_운반적재']
    tags=['인력운반','손수레','롤테이너'];diagrams=['manual_carry','handcart_transport','rolltainer_loading']
    expected=[args.scenario] if args.scenario else [1,2,3]
    report={'expected_scenarios':expected,'reference_filter':args.reference_id,'real_model':True,'manual_education_edit':False,'source_sha256':hashlib.sha256(source.encode()).hexdigest(),'cases':[],'completed':False}
    with httpx.Client(base_url=args.base_url,trust_env=False,timeout=1200,headers={'Origin':args.base_url}) as c:
        status=c.get('/api/status').json();headers={'X-TBM-Token':status['token']}
        report['runtime']={k:v for k,v in status.items() if k!='token'}
        assert status['database']=='mysql'
        assert status['education_prompt_version']=='tbm-rag-composition-v13-context'
        def post(route,data):
            response=c.post('/api/'+route,headers=headers,json=data)
            if response.status_code!=200:raise ValueError(str(response.status_code)+' '+response.text[:2000])
            return response.json()
        try:
            for i,(chunk,name,tag,diagram) in enumerate(zip(chunks,names,tags,diagrams),1):
                if i not in expected:continue
                checkpoint=args.output/f'case-{i}.json'
                if checkpoint.exists():
                    saved_case=json.loads(checkpoint.read_text(encoding='utf-8'))
                    if saved_case.get('passed') and saved_case.get('runtime_code_sha256')==status['runtime_code_sha256']:
                        report['cases'].append(saved_case);continue
                record={'scenario':i,'name':name,'passed':False,'runtime_code_sha256':status['runtime_code_sha256']};report['cases'].append(record)
                started=time.monotonic();print('START',i,name,flush=True)
                work=chunk.split('### 4.')[0].strip()
                assert len(work)<=4000
                search=post('search',{'work_text':work})
                refs=[r for r in search['results'] if r.get('selectable') and r['tag']==tag][:3]
                if args.reference_id:refs=[r for r in refs if r['id']==args.reference_id]
                assert refs,tag
                data={'title':f'[자동생성 검증] 시나리오 {i} {name}','work_date':'2026-11-17',
                      'work_text':work,'reference_ids':[r['id'] for r in refs],'conditions_confirmed':True}
                (args.output/f'input-{i}.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
                preview=post('preview',data)
                assert preview['education_ready'] and preview['model_generated']
                assert preview['lesson']['generation']=='llm_grounded_composition'
                assert preview['lesson']['generated_fields']==['stage','scenario']
                assert [v['key'] for v in preview['visual_assets']]==[diagram]
                assert all(row['supported'] for row in preview['lesson']['automatic_audit']['checks'])
                print('PREVIEW',i,'cards',len(preview['lesson']['cards']),flush=True)
                payload={**data,'preview_id':preview['preview_id'],'reviewed':True,'review_text':preview['review_text'],
                         'expected_version':0,'request_id':str(uuid.uuid4())}
                saved=post('documents',payload);again=post('documents',payload)
                assert saved==again
                assert c.get('/api/documents/'+saved['tbm_id']).json()==saved
                assert saved['lesson']==preview['lesson']
                r=c.get('/api/documents/'+saved['tbm_id']+'/export.pptx',params={'version':saved['version']});r.raise_for_status()
                file=args.output/f'{i:02d}_{name}_서비스자동생성.pptx';file.write_bytes(r.content)
                deck=Presentation(io.BytesIO(r.content));images=[s for slide in deck.slides for s in slide.shapes if s.shape_type==13]
                assert len(images)==1 and diagram in images[0].name
                plain=''.join(s.text if s.has_text_frame else ''.join(cell.text for row in s.table.rows for cell in row.cells) if s.has_table else '' for slide in deck.slides for s in slide.shapes)
                compact=lambda text:''.join(text.split())
                catalog={r['id']:r for r in saved['references']}
                for card in saved['lesson']['cards']:
                    assert all(q in work for q in card['condition_quotes'])
                    assert card['method'] in catalog[card['reference_id']]['text']
                    for field in ('scenario','check','method','question'):assert compact(card[field]) in compact(plain),field
                    assert card['check_origin']=='source_derived_review_instruction'
                notes=''.join(slide.notes_slide.notes_text_frame.text for slide in deck.slides)
                assert saved['lesson']['version'] in notes and diagram in notes
                for ref in saved['references']:assert ref['pdf_sha256'] in notes
                (args.output/f'snapshot-{i}.json').write_text(json.dumps(saved,ensure_ascii=False,indent=2),encoding='utf-8')
                record.update(passed=True,document_id=saved['tbm_id'],version=saved['version'],slides=len(deck.slides),
                              images=len(images),diagram=diagram,file=str(file.resolve()),pptx_sha256=hashlib.sha256(r.content).hexdigest(),
                              elapsed_seconds=round(time.monotonic()-started,1),idempotent_retry_verified=True,
                              cards=saved['lesson']['cards'],missing_information=saved['lesson']['missing_information'])
                checkpoint.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print('PASS',i,record['elapsed_seconds'],flush=True)
            report['completed']=len(report['cases'])==len(expected) and all(r['passed'] for r in report['cases'])
        except Exception as exc:
            if report['cases']:report['cases'][-1]['error']=str(exc)
            raise
        finally:(args.output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    assert report['completed'];print('ALL_THREE_PASSED' if len(expected)==3 else 'TARGETED_CASE_PASSED',flush=True)
if __name__=='__main__':main()
