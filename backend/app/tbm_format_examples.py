"""Learn a small Korean request-to-format retrieval index from labelled examples.

The examples are original paraphrases of editorial needs. Documentary sources for
the three positive classes are recorded in tbm_adaptation and the research note.
"""
from collections import Counter
from functools import lru_cache
from math import log, sqrt
import re
import unicodedata


EXAMPLES = {
    'risk_controls': (
        '평가표 위험요인과 예방조치를 짝지어', '위험과 현재 조치를 함께 정리',
        '위험별로 대책부터 공유', '위험 요소와 대응 내용을 앞쪽에',
        '위험마다 해당 안전조치 연결', '평가표의 위험과 대응책을 먼저',
        '위험요인과 조치 한눈에 보기', '위험별 기존 조치 브리핑',
    ),
    'shift_checklist': (
        '교대 전 확인할 체크리스트', '작업 전 점검표', '체크 목록',
        '날씨와 변경사항을 점검 항목으로', '하나씩 체크할 항목',
        '시작 전 체크박스', '교대조 점검 목록', '체크리스트',
    ),
    'crew_questions': (
        '작업자에게 묻는 질문', '이해 확인 질문', '질의응답',
        '참여자가 직접 답하는 시간', '내용을 알아들었는지 물어보기',
        '팀원에게 질문을 던져', '서로 물어볼 토의 질문', '자기 말로 설명하는 질문',
    ),
    'unsupported': (
        '배경 색깔 바꾸기', '표지에 사진 추가', '회사 로고 삽입', '색상 디자인 변경',
        '글자 크기와 글꼴', '문서를 번역', '출석 서명 자동 입력', '참석 완료 처리',
        '참석자 명단을 작성', '실시 증명서 작성', '사진을 넣어', '교육 완료 서명',
        '영어로 번역', '예쁜 그림 배경', '인원 이름 채우기',
    ),
}


def grams(text):
    compact = re.sub(r'[^가-힣a-z0-9]', '', unicodedata.normalize('NFKC', text).lower())
    return {compact[i:i+n] for n in (2,3,4) for i in range(len(compact)-n+1)}


@lru_cache(maxsize=1)
def example_index():
    examples = [(label, phrase, grams(phrase)) for label, phrases in EXAMPLES.items() for phrase in phrases]
    frequency = Counter(term for _,_,terms in examples for term in terms)
    weights = {term:(1 + log((len(examples)+1)/(count+1)))**2 for term,count in frequency.items()}
    return weights, [(label, phrase, terms, sqrt(sum(weights[t] for t in terms)))
                     for label, phrase, terms in examples]


def matched_examples(instruction):
    # A negative qualifier before "말고/빼고/제외하고" names a form to leave out.
    positive = re.split(r'말고|빼고|제외하고', instruction)[-1]
    if re.search(r'하지\s*마|넣지\s*마|빼\s*주|제외해', positive):
        return {}
    weights, examples = example_index()
    query = grams(positive) & weights.keys()
    norm = sqrt(sum(weights[g] for g in query))
    if not norm:
        return {}
    best = {}
    for label, phrase, terms, length in examples:
        score = sum(weights[g] for g in query & terms)/(norm*length)
        if score > best.get(label,(0,''))[0]:
            best[label] = (score,phrase)
    # Uncertain or mixed unsupported requests leave the saved education unchanged.
    if best.get('unsupported',(0,''))[0] >= .22:
        return {}
    return {k:phrase for k,(score,phrase) in best.items() if k != 'unsupported' and score >= .20}
