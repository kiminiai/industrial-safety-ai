"""Bounded official quotations + whole-document links, without republishing original PDFs."""
import sys,json,hashlib,re
from pathlib import Path
from datetime import datetime,timezone
sys.path.insert(0,str(Path(__file__).parent/'.runtime/deps'))
import httpx
from pypdf import PdfReader
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data'/'knowledge'

def main():
    raw=DATA/'raw';raw.mkdir(parents=True,exist_ok=True)
    url='https://www.nlic.go.kr/nlic/file_upload/menual.pdf'
    file=raw/'nlic-warehouse.pdf'
    if not file.exists():
        response=httpx.get(url,timeout=60,trust_env=False,follow_redirects=True);response.raise_for_status()
        assert response.content.startswith(b'%PDF');file.write_bytes(response.content)
    pages=[p.extract_text() for p in PdfReader(file).pages]
    assert len(pages)==115 and '스토퍼' in pages[48]
    text=pages[48]
    # Faithful short quotations, 25 whitespace-delimited words in total. No PDF photo reuse.
    excerpts=[
      ('stopper','사용전 바퀴고정장치(스토퍼) 작동 상태를 확인하여 이상이 있을시 사용을 금하고 즉\n시 수리한다.'),
      ('load','최대 적재 하중을 고려하여 화물을 적재해야 한다.'),
      ('balance','무게 중심을 고려하여 화물을 고르게 적재한다.')]
    assert sum(len(value.split()) for _,value in excerpts)<=25
    for _,value in excerpts:assert value in text,value
    digest=hashlib.sha256(file.read_bytes()).hexdigest()
    rows=json.loads((DATA/'corpus.json').read_text(encoding='utf-8'))
    rows=[r for r in rows if not r['id'].startswith('nlic-rolltainer-')]
    for key,value in excerpts:
        original=value
        value=value.replace('즉\n시','즉시')
        rows.append({'id':'nlic-rolltainer-'+key,'document_id':'nlic-warehouse-manual','title':'물류창고 안전관리 매뉴얼 · 롤테이너 운용관리',
          'publisher':'국토교통부 국가물류통합정보센터','page':49,'tag':'롤테이너','kind':'안전작업지침',
          'text':value,'raw_page':original,'text_sha256':hashlib.sha256(value.encode()).hexdigest(),'pdf_sha256':digest,
          'published':None,'source_url':url+'#page=49','license':'출처를 명시한 제한적 본문 인용. 원문 PDF·사진·도해 재배포 안 함.',
          'limitation':'과거 발간 매뉴얼 참고자료. 실제 제품의 제조사 허용하중·스토퍼 설명서와 현장 조건을 우선 확인.',
          'source_notes':'49쪽 운용관리의 짧은 발췌. PDF 줄바꿈으로 갈린 즉/시만 즉시로 복원. 롤테이너 적재와 고정장치 점검에 관한 근거이며 제품별 보편 하중값을 제시하지 않음.'})
    (DATA/'corpus.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    topics=[('입고·검수',['입고','검수'],71),('하역·도크',['하역','상차','하차','도크'],25),
      ('분류·피킹',['분류','피킹'],71),('운반·통로',['운반','이동','통로'],71),('보관·적재',['보관','적재','쌓'],36),
      ('포장·출고',['포장','출고','출하'],71),('컨베이어',['컨베이어','컨베어'],28),('화물승강기',['승강기','리프트'],31),
      ('보관랙',['보관랙','랙','선반'],36),('지게차',['지게차','forklift'],39),('롤테이너',['롤테이너','롤케이지','롤박스','rolltainer'],47),
      ('대차·손수레',['대차','손수레','핸드카트'],50),('무인운반차',['무인운반','AGV'],51),('건축물·바닥',['바닥','계단','출입구'],57),
      ('화재·피난',['화재','피난','소방'],61),('기계설비',['기계설비'],64),('전기설비',['전기','충전'],67),
      ('인력운반·근골격계',['수작업','손으로','근골격','인력','중량물'],71)]
    resources=[{'id':'nlic-'+str(i),'title':'물류창고 안전관리 매뉴얼 · '+title,'topics':keys,
      'url':url+'#page='+str(page),'publisher':'국토교통부 국가물류통합정보센터',
      'connection':'original_link','generation_allowed':False,'rights_status':'원문 열람 링크; 전체 본문·그림 재배포 권한을 확인한 것으로 간주하지 않음'}
      for i,(title,keys,page) in enumerate(topics,1)]
    resources += [
      {'id':'kosha-retail','title':'현장 작업자를 위한 도·소매업 서비스 기초안전보건교육','topics':['롤테이너','물류','적재','유통'],
       'url':'https://www.kosha.or.kr/kosha/data/servicebasis_data.do?articleNo=240856&attachNo=117364&mode=download',
       'publisher':'한국산업안전보건공단','connection':'original_link','generation_allowed':False,
       'rights_status':'웹 색인 본문 확인. 직접 다운로드는 PDF 대신 비PDF 응답이어서 적재하지 않음'},
      {'id':'nise-rolltainer','title':'롤테이너를 이용한 물품 운반','topics':['롤테이너','운반'],
       'url':'https://www.nise.go.kr/eduCnts/sub03/page0224.jsp','publisher':'국립특수교육원',
       'connection':'original_link','generation_allowed':False,'rights_status':'공식 원문 연결; 교육 대상·이용조건 추가 확인 필요'},
      {'id':'kosha-logistics-training','title':'택배 물류센터 작업 시 안전수칙','topics':['물류','입고','분류','포장','출하','적재'],
       'url':'https://www.kosha.or.kr/ebook/fcatalog/access/ecatalogt.jsp?Dir=560&start=28',
       'publisher':'한국산업안전보건공단','connection':'original_link','generation_allowed':False,'rights_status':'공식 e-book 연결; 본문 변경·그림 재사용 권한 확인 전 생성 근거에서 제외'}]
    (DATA/'logistics_resources.json').write_text(json.dumps(resources,ensure_ascii=False,indent=2),encoding='utf-8')
    manifest={'collected_at':datetime.now(timezone.utc).isoformat(),'source_url':url,'raw_sha256':digest,'raw_pages':len(pages),
      'raw_stays_local':'raw/nlic-warehouse.pdf','quoted_words':sum(len(v.split()) for _,v in excerpts),
      'quoted_passages':len(excerpts),'linked_topic_resources':len(resources),'external_images_reused':False,
      'license_conclusion':'원문 전체의 자유 재배포를 확인한 것이 아님. 짧은 본문 인용과 원문 링크로 제한.',
      'coverage_note':'확인한 공식 매뉴얼의 물류 주제별 연결 목록. 세상 모든 TBM 자료를 수집했다는 뜻이 아님.'}
    (DATA/'rolltainer-acquisition.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    catalog=json.loads((DATA/'catalog.json').read_text(encoding='utf-8'))
    catalog['indexed']={'official_documents':len({r['document_id'] for r in rows}),'passages':len(rows),
                        'manifests':['acquisition.json','rolltainer-acquisition.json']}
    catalog['logistics_resource_links']=len(resources)
    (DATA/'catalog.json').write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'passages':len(rows),'quote_words':manifest['quoted_words'],'linked_resources':len(resources)},ensure_ascii=False))

if __name__=='__main__':main()
