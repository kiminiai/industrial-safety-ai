"""Recreate the self-contained synthetic corpus used by the store demonstration."""
import hashlib
import json
from pathlib import Path

from sqlalchemy import select

from app import field_observations, tables, tbm_schema
from app.analysis_search import FIELDS, normalized
from app.ingest import HEADERS, ingest


def sample():
    cases = [
        ('수동 대차 운반', '대차와 작업자 충돌'), ('선반 재고 정리', '물품 낙하'),
        ('롤테이너 이동', '이동 중 넘어짐'), ('박스 적재', '손가락 끼임'),
        ('손수레 이동', '운반 중 미끄러짐'),
    ]
    rows, documents = [], []
    for i in range(20):
        step, hazard = cases[i % len(cases)]
        source_id = f'SYN-CURRENT-{i:02}'
        row = dict(zip(HEADERS, [source_id, step, hazard, '합성 검증', None,
                                  f'경로 확인 · 검증 항목 {i + 1}', None, None]))
        rows.append(row)
        metadata = {key: normalized(row[column]) for key, column in FIELDS.items()}
        # This label is the input schema expected by the reviewed search module.
        metadata['source_type'] = 'company_risk_assessment'
        documents.append({'document_id': f'DOC-{i + 1:05d}', 'metadata': metadata,
                          'source_ids': [source_id], 'source_count': 1,
                          'source_records': [{'source_id': source_id, 'source_row': i + 2}],
                          'search_text_work': '작업 단계: ' + step,
                          'search_text_work_risk': '작업 단계: ' + step + '\n유해·위험요인: ' + hazard})
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False).encode('utf-8')).hexdigest()
    bundle = {'source_name': '합성 기능검증 자료', 'sheet_name': '검증',
              'sha256': digest, 'headers': HEADERS, 'records': rows}
    corpus = ''.join(json.dumps(doc, ensure_ascii=False) + '\n' for doc in documents).encode('utf-8')
    return bundle, corpus


def prepare(db, folder: Path):
    bundle, corpus = sample()
    path = folder / 'synthetic.jsonl'
    if path.exists() and path.read_bytes().replace(b'\r\n', b'\n') != corpus:
        raise ValueError('기존 synthetic.jsonl 내용이 다릅니다. 새 시연 폴더를 선택하세요.')
    db.initialize()
    with db.session() as session:
        sources = session.execute(select(tables.source_documents.c.sha256)).fetchall()
        if any(row['sha256'] != bundle['sha256'] for row in sources):
            raise ValueError('다른 원본이 들어 있는 DB입니다. 전용 합성 DB를 선택하세요.')
    tbm_schema.initialize(db)
    field_observations.initialize(db)
    result = ingest(db, bundle)
    try:
        stream = path.open('xb')
    except FileExistsError:
        if path.read_bytes().replace(b'\r\n', b'\n') != corpus:
            raise ValueError('시연 검색 파일이 다른 작업에서 변경됐습니다.')
    else:
        try:
            with stream:
                stream.write(corpus)
        except OSError:
            path.unlink(missing_ok=True)
            raise
    return result
