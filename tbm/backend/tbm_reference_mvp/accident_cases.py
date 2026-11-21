"""Local, pinned official accident records; never model-generated accident facts."""
import csv
import hashlib
import io
import os
import re
from pathlib import Path

from .intake import equipment_tags

SOURCE_URL = 'https://www.data.go.kr/data/15163146/fileData.do'
SOURCE_SHA256 = 'c33663ff811cc9571a318ff119632c51115f5af5de76c324d608402a3fd1eff5'
COLUMNS = ('재해구분(제목)', '재해발생 개요(내용)', '재해발생 원인', '재해예방 대책')
EQUIPMENT = {
    '화물승강기': ('리프트', '승강기'),
    '지게차': ('지게차',), '크레인': ('크레인',), '컨베이어': ('컨베이어', '컨베어'),
    '손수레': ('손수레', '대차',), '롤테이너': ('롤테이너', '롤테이너카트'),
    '핸드파레트': ('핸드파레트', '핸드팔레트', '핸드파렛트'),
}
ACTIONS = (('운반', '운송', '이동', '주행'), ('적재', '상차', '하차', '하역'),
           ('인양', '양중'), ('정비', '수리', '청소', '점검'))


def load_cases(path=None):
    """No network or ingestion. Optional source failure leaves ordinary TBM usable."""
    path = path or os.environ.get('TBM_ACCIDENT_CASES_CSV')
    if not path:
        return []
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError('Unreviewed accident CSV hash')
    reader = csv.DictReader(io.StringIO(raw.decode('cp949'), newline=''))
    if tuple(reader.fieldnames or ()) != COLUMNS:
        raise ValueError('Unexpected accident CSV columns')
    result = []
    for number, row in enumerate(reader, 1):
        if None in row or any(not isinstance(row.get(k), str) for k in COLUMNS):
            raise ValueError('Invalid accident CSV record')
        if any(len(row[k]) > 20000 for k in COLUMNS):
            continue
        result.append({'case_id': f'K01-{number:04}', 'title': row[COLUMNS[0]],
                       'overview': row[COLUMNS[1]], 'cause': row[COLUMNS[2]],
                       'prevention': row[COLUMNS[3]], 'source_url': SOURCE_URL,
                       'source_sha256': SOURCE_SHA256, 'csv_record': number,
                       'publisher': '한국산업안전보건공단',
                       'reuse': '공공데이터포털 이용허락범위 제한 없음',
                       'images': [], 'content_mode': 'original_excerpt'})
    return result


def select_cases(work, cases):
    """Conservative equipment AND operation overlap, not an expert relevance score."""
    tags = equipment_tags(work)
    equipment = [words for tag, words in EQUIPMENT.items() if tag in tags]
    actions = [words for words in ACTIONS if any(w in work for w in words)]
    if not equipment or not actions:
        return []
    ranked = []
    for row in cases:
        # Match actual accident circumstances, not generic prevention boilerplate.
        evidence = row['title'] + '\n' + row['overview']
        matched_equipment = [words for words in equipment if any(w in evidence for w in words)]
        matched_actions = [words for words in actions if any(w in evidence for w in words)]
        if not row['overview'].strip() or not matched_equipment or not matched_actions:
            continue
        # Unrequested machine categories must not become the accident's focus.
        if any(tag not in tags and any(w in evidence for w in words)
               for tag, words in EQUIPMENT.items()):
            continue
        if re.search(r'팔레트\s*위[에에서]*\s*탑승|파렛트\s*위[에에서]*\s*탑승|포크\s*위[에에서]*\s*탑승', evidence) and not re.search(r'탑승|고소',work):
            continue
        score = sum(w in evidence for words in matched_equipment + matched_actions for w in words)
        score += 5*sum(w in row['title'] for words in matched_equipment + matched_actions for w in words)
        ranked.append((score, row))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]['case_id']))
    return [{**row, 'match_basis': '장비·작업 용어 일치. 현장조건의 동일성·전문가 적합성은 미확인.'}
            for _, row in ranked[:1]]
