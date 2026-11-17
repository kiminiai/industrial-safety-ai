"""Register short, visually checked official excerpts, not broken PDF extraction.

The originals and rendered pages remain in the ignored local acquisition directory.
No third-party illustrations are copied; no claim of complete safety coverage.
"""
import hashlib
import json
from pathlib import Path

DATA=Path(__file__).resolve().parents[1]/'data'/'knowledge'
REVIEWED_PDFS={
 'warehouse-fire-2021':'f8b302b4ed85065c09c0b124030268d8b7408a63751fd6f2d1a9af112afa22a1',
 'fire-explosion-2026':'73c4606e04edb984d25c2841c2c1dc8bfcd66ca716f9c1985f8bdee04f586627',
 'heat-prevention-2026':'4ea468f6f415198f9d8f8b5e6f059c3bcb126f5557e271822efda005a8272af9'}
EXCERPTS=[
 ('warehouse-fire-2021',40,'화재대응','evacuation-sign','평상 시 통로유도등과 피난구유도등의 위치를 알아둔다.'),
 ('fire-explosion-2026',1,'화기작업','watcher','화재위험작업 시 화재감시자 배치'),
 ('fire-explosion-2026',1,'화기작업','spark','화재위험작업 시 용접방화포 등 불꽃·불티 비산방지조치 실시'),
 ('fire-explosion-2026',1,'화재대응','exit','비상통로 등 비상대피시설 설치 및 관리'),
 ('heat-prevention-2026',1,'폭염','temperature','작업장소에 온·습도계 비치하여 체감온도 측정 및 조치사항 기록'),
 ('heat-prevention-2026',1,'폭염','training','폭염작업 전 온열질환 증상 및 응급조치 요령 알리기'),
 ('heat-prevention-2026',1,'폭염','water','시원하고 깨끗한 물 충분히 제공'),
]


def main():
    receipts=json.loads((DATA/'logistics-acquisition.json').read_text(encoding='utf-8'))
    catalog={s['id']:s for s in receipts['sources']}
    rows=json.loads((DATA/'corpus.json').read_text(encoding='utf-8'))
    rows=[r for r in rows if not r['id'].startswith('logistics-reviewed-')]
    counts={}
    for key,page,tag,suffix,text in EXCERPTS:
        if key=='heat-prevention-2026':
            if suffix!='temperature':continue
            # Same-page complementary instructions form one reviewed context.
            # Do not force the model to infer health guidance from measurement alone.
            originals=[item[4] for item in EXCERPTS if item[0]==key]
            text='\n'.join(str(i)+'. '+value for i,value in enumerate(originals,1))
        else:originals=[text]
        counts[key]=counts.get(key,0)+len(text.split())
        assert counts[key]<=25,'Keep document quotations bounded'
        source=catalog[key]
        assert source.get('pdf_sha256') and source['status'].startswith('downloaded')
        if source['pdf_sha256']!=REVIEWED_PDFS[key]:
            raise ValueError('Official original changed; visually review excerpts before updating '+key)
        rows.append(dict(id='logistics-reviewed-'+key+'-'+suffix,document_id=key,
            title=source['title']+' · '+tag,publisher='국토교통부·소방청 외' if key=='warehouse-fire-2021' else '고용노동부·한국산업안전보건공단',
            page=page,tag=tag,kind='안전작업지침',text=text,raw_page='\n'.join(originals),
            text_sha256=hashlib.sha256(text.encode()).hexdigest(),pdf_sha256=source['pdf_sha256'],
            source_url=source['source_url']+'#page='+str(page),published='2021' if key=='warehouse-fire-2021' else '2026',
            license='출처를 명시한 짧은 원문 인용. 원문 전체·그림 재배포 안 함.',
            limitation='개별 예방수칙 발췌이며 해당 작업의 전체 안전대책이나 현행 법규 충족을 보장하지 않음. 현장 적용성 검토 필요.',
            source_notes='원문 PDF 확인 후 짧게 전사. 깨진 자동 추출문은 생성에 사용하지 않음. 동일 페이지의 상호 보완 수칙은 함께 제공하며 번호는 구분용 표시로 원문 문장번호가 아님.',
            review_method='pdf_visual_transcription' if key!='warehouse-fire-2021' else 'pdf_text_crosscheck'))
    (DATA/'corpus.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    index=json.loads((DATA/'catalog.json').read_text(encoding='utf-8'))
    index['indexed'].update(official_documents=len({r['document_id'] for r in rows}),passages=len(rows))
    index['indexed']['manifests']=list(dict.fromkeys(index['indexed']['manifests']+['logistics-acquisition.json']))
    index['scope_note']='Local originals, indexed short excerpts, and link-only references are distinct. Coverage is not exhaustive.'
    (DATA/'catalog.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
    resources=json.loads((DATA/'logistics_resources.json').read_text(encoding='utf-8'))
    for key in ('warehouse-fire-2021','fire-explosion-2026','heat-prevention-2026','heat-cases-2026'):
        source=catalog[key]
        item=dict(id='library-'+key,title=source['title'],topics=source['topics'],url=source['source_url'],
                  publisher='국토교통부·소방청 외' if key=='warehouse-fire-2021' else '고용노동부·한국산업안전보건공단',
                  connection='local_original',generation_allowed=False,
                  indexed_excerpt_ids=[r['id'] for r in rows if r['document_id']==key],
                  rights_status='전체 원문은 로컬 보관. 검토한 짧은 인용만 생성에 사용.' if key!='heat-cases-2026' else '한글 추출문이 깨져 생성 근거에서 제외. 원문 열람 가능.')
        resources=[r for r in resources if r['id']!=item['id']]+[item]
    (DATA/'logistics_resources.json').write_text(json.dumps(resources,ensure_ascii=False,indent=2),encoding='utf-8')
    index['logistics_resource_links']=len(resources)
    (DATA/'catalog.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'documents':index['indexed']['official_documents'],'passages':len(rows),'resources':len(resources),'quoted_words_by_document':counts}))

if __name__=='__main__':main()
