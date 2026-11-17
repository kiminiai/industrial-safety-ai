"""Idempotent registration of four page-checked excerpts; originals stay ignored."""
import hashlib,json
from pathlib import Path

DATA=Path(__file__).resolve().parents[1]/'data/knowledge'
WAREHOUSE='9e05b727218b4139aef52931d0d27ac3f662944094a1633d8ab1b0324516e69d'
BATTERY='bfabde6ad66ad64d5d8fa6bf6cb9d54db511254f8bb4a04fdaee7f759649d90a'
EXCERPTS=[
 ('coverage-rack','nlic-warehouse-manual',37,'랙·선반','랙의 최대 적재 하중과 부피를 고려하여 적재한다.'),
 ('coverage-dock','nlic-warehouse-manual',27,'도크','차량운전자는 상하역 작업이 끝나기 전에 차량을 움직이지 않는다.'),
 ('coverage-cargo-lift','nlic-warehouse-manual',35,'화물승강기','적재하중을 초과하여 운행하지 않는다.'),
 ('coverage-battery','battery-manufacturer',23,'배터리충전',
  '1. 충전하기 전에 설치된 배터리 충전에 적절한 충전기를 사용하는지 확인하십시오.\n2. 충전 시 환기 장치가 작동하여야 합니다.'),
]

def main():
    # The operator supplies successful original acquisition receipts, not AI text.
    acquired=json.loads((DATA/'coverage-acquisition.json').read_text(encoding='utf-8'))
    battery=acquired['battery']
    recovered=acquired['recovered_kosha']
    original=DATA/'raw/logistics-library/warehouse-manual.pdf'
    assert hashlib.sha256(original.read_bytes()).hexdigest()==WAREHOUSE
    assert hashlib.sha256((DATA/battery['local_file']).read_bytes()).hexdigest()==BATTERY
    assert hashlib.sha256((DATA/recovered['local_file']).read_bytes()).hexdigest()==recovered['raw_sha256']
    rows=json.loads((DATA/'corpus.json').read_text(encoding='utf-8'))
    rows=[r for r in rows if not r['id'].startswith('coverage-')]
    manual_url='https://www.nlic.go.kr/nlic/file_upload/menual.pdf'
    for key,document,page,tag,text in EXCERPTS:
        is_battery=document=='battery-manufacturer'
        rows.append(dict(id=key,document_id=document,
            title=('BPM16N/BPM20N 제조사 사용설명서 · 충전' if is_battery else '물류창고 안전관리 매뉴얼 · '+tag),
            publisher='두산밥캣 공식 제품자료' if is_battery else '국토해양부·국가물류통합정보센터',
            page=page,tag=tag,kind='안전작업지침',text=text,raw_page=text,
            pdf_sha256=BATTERY if is_battery else WAREHOUSE,
            text_sha256=hashlib.sha256(text.encode()).hexdigest(),
            source_url=(battery['source_url'] if is_battery else manual_url)+'#page='+str(page),
            published='발행일 추가 확인 필요' if is_battery else '2009',
            license='출처를 표시한 짧은 텍스트 인용. 원본 전체·그림은 재배포하지 않음.',
            limitation=('BPM16N/BPM20N 설명서의 충전 수칙 참고. 정부 법규가 아니며 다른 모델·배터리 종류·충전기 사양은 해당 제조사 매뉴얼로 확인. 충전 순서·전압·전류를 일반화하지 않음.'
                        if is_battery else '2009년 매뉴얼의 개별 운용 수칙. 모든 랙·승강기 모델이나 현행 법규 충족을 보장하지 않음. 실제 장비·제조사 기준과 현장 적용성 확인 필요.'),
            review_method='pdf_page_visual_and_text_crosscheck',
            source_notes='원본 파일 SHA256 및 PDF 쪽수 고정. 번호는 수칙 구분용이며 원문의 항목 번호가 아님.' if is_battery else 'PDF 실제 쪽수 기준. 해당 문장만 인용하며 설계·설치 수치를 일반화하지 않음.'))
    assert sum(len(v[4].split()) for v in EXCERPTS if v[1]=='nlic-warehouse-manual')<=25
    assert len(EXCERPTS[-1][4].split())<=25
    (DATA/'corpus.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    receipt=json.loads((DATA/'catalog-acquisition.json').read_text(encoding='utf-8'))
    for item in receipt['sources']:
        if item['status']=='non_pdf_response' and '240856' in item['source_url']:
            item.update(status='downloaded_pdf',recovery_url=recovered['source_url'],
                raw_sha256=recovered['raw_sha256'],pages=recovered['pages'],bytes=recovered['bytes'],
                local_file=recovered['local_file'],recovery_note='동일 제목·80쪽 KOSHA 산업안전보건연구원 공식 배포본. 원래 www 주소는 재시도에도 HTML 응답. 검색 도구의 PDF와 로컬 원본을 혼동하지 않음.')
    receipt['sources']=[r for r in receipt['sources'] if r.get('source_url')!=battery['source_url']]+[
        {**battery,'resource_ids':['coverage-battery'],'generation_allowed':False}]
    receipt['unique_original_urls']=len(receipt['sources'])
    resources=json.loads((DATA/'logistics_resources.json').read_text(encoding='utf-8'))
    for item in resources:
        if '240856' in item.get('url',''):
            item.update(original_url=item.get('original_url',item['url']),url=recovered['source_url'],
                connection='local_original',generation_allowed=False,
                rights_status='KOSHA 연구원 공식 배포본 80쪽 원본 확보. 전체 본문은 생성 근거에 미연결.')
    for key,document,page,tag,_ in EXCERPTS:
        resources=[r for r in resources if r['id']!=key]
        resources.append(dict(id=key,title=next(r['title'] for r in rows if r['id']==key),topics=[tag],
            url=next(r['source_url'] for r in rows if r['id']==key),publisher=next(r['publisher'] for r in rows if r['id']==key),
            connection='local_original',generation_allowed=False,indexed_excerpt_ids=[key],
            rights_status='검토한 짧은 발췌만 생성에 연결. 원본 전체·그림 재사용 승인 아님.'))
    receipt['resource_links']=len(resources)
    (DATA/'catalog-acquisition.json').write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    (DATA/'logistics_resources.json').write_text(json.dumps(resources,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    index=json.loads((DATA/'catalog.json').read_text(encoding='utf-8'))
    index['indexed'].update(official_documents=len({r['document_id'] for r in rows}),passages=len(rows))
    index['logistics_resource_links']=len(resources)
    index['indexed']['manifests']=list(dict.fromkeys(index['indexed']['manifests']+['coverage-acquisition.json']))
    (DATA/'catalog.json').write_text(json.dumps(index,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    library=json.loads((DATA/'logistics-acquisition.json').read_text(encoding='utf-8'))
    for value,title,topics in [(battery,'BPM16N/BPM20N 제조사 사용설명서',['배터리충전']),
                               (recovered,'도·소매업 서비스 기초안전보건교육',['상하차','유통업','물류'])]:
        library['sources']=[r for r in library['sources'] if r['id']!=value['id']]
        library['sources'].append({**value,'title':title,'topics':topics,'pdf_sha256':value['raw_sha256'],
                                   'generation_allowed':False,'rights_review':'짧은 검토 발췌 외 전체 원문 재배포·생성 미허용'})
    (DATA/'logistics-acquisition.json').write_text(json.dumps(library,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'documents':index['indexed']['official_documents'],'passages':len(rows),'resources':len(resources),'recovered_pdf_pages':recovered['pages']}))

if __name__=='__main__':main()
