"""Import downloaded official PDF text, retaining immutable provenance outside Git."""
import hashlib
import json
from pathlib import Path

TITLES = {
    '156773268': '지게차 위 노동자 추락: 식자재 업체 감독 착수',
    '156627842': '작업 전 안전점검회의(TBM) 교육시간 인정 안내',
    '156775997': '제조업 고위험 기계·기구 집중점검 및 자율점검표',
}

def prepare(folder):
    folder = Path(folder)
    rows = []
    manifest={row['id']:row for row in json.loads(Path(__file__).with_name('sources.json').read_text(encoding='utf-8'))}
    # Only text from explicitly KOGL-1 licensed Korea.kr republications.
    # The conveyor/crane page footers mistakenly repeat forklift slogans.
    # Use numbered inspection items only; preserve full raw page separately.
    for doc_id, title in TITLES.items():
        pdf = folder / (doc_id + '.pdf')
        pages = json.loads((folder / (doc_id + '.pages.json')).read_text(encoding='utf-8'))
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        if digest!=manifest[doc_id]['sha256']:
            raise ValueError('Unreviewed PDF hash')
        article=(folder/(doc_id+'.html')).read_text(encoding='utf-8')
        if '제1유형' not in article or '텍스트' not in article:
            raise ValueError('Missing text-only reuse notice')
        selected = [(1, '지게차', '사고사례')] if doc_id == '156773268' else [(1, 'TBM', '진행 참고')]
        if doc_id == '156775997':
            selected = [(4, '지게차', '자율점검'), (6, '크레인', '자율점검'), (8, '컨베이어', '자율점검')]
        for page, tag, kind in selected:
            raw = pages[page - 1]
            text = raw.split('※ 사업장 특성')[0].strip() if kind == '자율점검' else raw.strip()
            definition=None
            if kind=='자율점검':
                description_page=pages[page-2]
                start=description_page.index('■')
                end=description_page.index('최',start)
                definition={'text':description_page[start:end].strip(),'page':page-1}
            rows.append(dict(id=f'{doc_id}-p{page}', document_id=doc_id, title=title,
                publisher='고용노동부 / 대한민국 정책브리핑', page=page, tag=tag, kind=kind,
                text=text, raw_page=raw, pdf_sha256=digest,
                text_sha256=hashlib.sha256(text.encode()).hexdigest(),
                equipment_definition=definition,
                published=manifest[doc_id]['published'],
                source_url=f'https://www.korea.kr/briefing/pressReleaseView.do?newsId={doc_id}',
                license='공공누리 제1유형, 텍스트만 사용 · 사진·이미지 제외',
                limitation='제조업 자율점검 자료: 현장 적용성·현행 기준은 담당자가 별도 확인' if kind == '자율점검' else '일반 안내·사고사례이며 작업별 안전대책을 대신하지 않음'))
        if doc_id=='156627842':
            raw=pages[0]
            start=raw.index('‘작업 전 안전점검회의(TBM)’란')
            end=raw.index('산업안전보건법에 따라',start)
            text=raw[start:end].strip()
            rows.append({**rows[-1],'id':doc_id+'-p1-overview','kind':'진행기준','text':text,
                'text_sha256':hashlib.sha256(text.encode()).hexdigest(),
                'limitation':'일반 TBM 진행 정의만 인용. 작업별 위험요인·안전대책·현행 법적 의무의 근거가 아님'})
    target = folder / 'corpus.json'
    target.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding='utf-8')
    return rows

if __name__ == '__main__':
    import sys
    print('Prepared', len(prepare(sys.argv[1])), 'verified text passages')
