"""Evidence-gated teaching cards. Editorial interpretations are not accident reports."""
import re
import hashlib
from tbm_reference_mvp.intake import equipment_tags

VERSION = 'tbm-evidence-lesson-v2'
VERIFIED_TEXT = {
 '156775997-p4': '82295c691ae9065d1cd4838d8a88928c4ee20a48d974729608bab49bce2e4d19',
 '156775997-p6': '77a8413770a1c7a6681f5abcd0952ecf0ee55328d0990d56501efc471843c1ee',
 '156775997-p8': '2f5b5a30a2d6a9bc5b00d7edfb587f7859aeefba30052a7554396978afee16ab'}

# Each card is enabled only when every supporting substring exists in the chosen source.
CARDS = {
 '지게차': [
  ('이동·회전·후진 구간에 사람이 들어오면 부딪힘·끼임 위험이 있습니다.',
   '이동동선, 회전·후진 구간 등 부딪힘·끼임 위험구간',
   '사람과 지게차 동선이 완전히 분리되지 않은 구간에는',
   '작업 전 보행자 통로와 차량 통로의 분리 여부를 확인합니다.',
   '위험구간의 관계자 외 출입을 금지하고, 동선이 완전히 분리되지 않은 구간에는 작업지휘자 또는 유도자를 배치합니다.',
   '오늘 보행자와 지게차 동선이 겹치는 곳은 어디이며, 누가 유도합니까?'),
  ('한쪽으로 치우치거나 시야를 가리는 적재는 점검표에서 예방 대상으로 다루는 위험 조건입니다.',
   '운전자 시야를 가리지', '제조사가 정한 적재높이',
   '화물의 치우침·시야 가림, 허용하중과 제조사의 적재높이 기준을 확인합니다.',
   '화물을 한쪽으로 치우치지 않게, 운전자 시야를 가리지 않게 적재하고 허용하중과 제조사 기준을 지킵니다.',
   '이번 화물이 시야를 가리거나 허용하중을 넘지 않는지 어떤 기준으로 확인했습니까?')],
 '컨베이어': [
  ('가동 중 끼임점 등 위험구역에 접근할 때 끼임 위험이 있습니다.',
   '끼임점 등 위험구역에 방호덮개·방호울', '비상정지장치가 모든 라인',
   '방호덮개·방호울 설치 상태와 비상정지장치 위치·정상 작동 여부를 확인합니다.',
   '끼임 위험구역의 방호덮개·방호울을 정상 설치 상태로 유지합니다.',
   '오늘 작업구간의 끼임점과 비상정지장치는 어디에 있습니까?'),
  ('컨베이어 아래로 화물이 떨어질 수 있는 구간은 낙하 위험을 확인해야 합니다.',
   '컨베이어 아래 화물이 떨어질 수 있는 곳', '덮개·울 등 낙하방지',
   '화물이 떨어질 수 있는 구간과 낙하방지 덮개·울의 설치 상태를 확인합니다.',
   '화물이 떨어질 수 있는 곳에 덮개·울 등 낙하방지 조치를 합니다.',
   '오늘 화물이 떨어질 수 있는 구간과 그곳의 낙하방지 조치는 무엇입니까?')],
 '컨베이어_정비': [
  ('청소·정비 중 다른 사람이 설비를 재가동할 수 있는 상황을 예방해야 합니다.',
   '작업 시작 전 전원을 차단', '다른 사람이 재가동하지 못하도록 잠금장치를',
   '청소·정비 시작 전 전원 차단 여부와 재가동 방지 조치를 확인합니다.',
   '덮개 유무와 관계없이 전원을 차단하고, 다른 사람이 재가동하지 못하도록 잠금장치를 하거나 작업중 표지판을 붙입니다.',
   '어느 전원을 차단하고, 다른 사람의 재가동은 어떤 조치로 막습니까?')],
 '크레인': [
  ('중량물을 인양·이동할 때 낙하·협착 위험이 있습니다.',
   '중량물 취급에 따른 낙하·협착', '인양 중인 화물 아래와 이동경로',
   '위험 예방 대책이 포함된 작업계획서와 작업지휘자, 화물 이동경로를 확인합니다.',
   '인양 중인 화물 아래와 이동경로의 작업자 출입을 통제하고, 정한 신호방법과 작업계획에 따라 작업합니다.',
   '화물 아래와 이동경로의 출입을 누가 통제하며, 신호방법은 무엇입니까?'),
  ('줄걸이 용구 손상과 화물에 맞지 않는 용구 사용 여부를 인양 전에 확인해야 합니다.',
   '와이어로프·체인·줄걸이 용구에', '화물의 형상·중량에 맞는 줄걸이',
   '와이어로프·체인·줄걸이의 마모·변형·부식·단선과 화물 형상·중량에 맞는 용구 선정 여부를 확인합니다.',
   '화물에 맞고 안전계수를 충족하는 줄걸이 용구를 선정하며, 적재하중을 초과해 사용하지 않습니다.',
   '사용할 줄걸이 용구의 손상 여부와 화물 중량은 무엇으로 확인했습니까?')]
}

def compact(text): return re.sub(r'\s+', '', text)

def build_lesson(work, references):
    cards = []
    for ref in references:
        if ref['kind'] != '자율점검': continue
        if ref['tag'] not in equipment_tags(work): continue
        if hashlib.sha256(ref['text'].encode()).hexdigest() != VERIFIED_TEXT.get(ref['id']): continue
        topic = ref['tag']
        if topic == '컨베이어' and re.search('정비|청소|이물|보수', work): topic += '_정비'
        text = compact(ref['text'])
        for scenario, anchor1, anchor2, check, method, question in CARDS.get(topic, []):
            if not all(compact(anchor) in text for anchor in (anchor1, anchor2)): continue
            # Full numbered source items support the edited wording, not merely a citation ID.
            parts = re.split(r'(?m)(?=^\s*\d+\.\s)', ref['text'])
            quotes = [part.strip() for part in parts if re.match(r'^\s*\d+\.',part)]
            cards.append(dict(scenario=scenario, check=check, method=method, question=question,
                              reference_id=ref['id'], quotes=quotes, page=ref['page'], url=ref['source_url']))
    if not cards:
        return {'version': VERSION, 'ready': False, 'cards': [], 'sections': [
            {'title': '교육자료 작성 보류 · 추가 확인 필요', 'text':
             '기본 TBM 진행안만으로는 작업별 교육자료를 완성할 수 없습니다.\n'
             '사용 장비와 구체적인 작업 단계를 추가로 확인해 주세요.\n'
             '보유 점검표: 지게차 / 컨베이어 / 크레인. 실제 사용하지 않는 장비를 선택하지 마세요.\n'
             '수작업만 하는 경우에는 해당 작업의 위험성평가 또는 검증된 작업절차 자료를 추가해야 합니다.',
             'kind': 'review_note', 'reference_ids': []}]}
    sections = []
    for title, key in [('작업별 사고 상황', 'scenario'), ('작업 전 확인사항', 'check'),
                       ('안전한 작업방법', 'method'), ('작업자 확인 질문', 'question')]:
        text = '\n\n'.join(f"{i}. {card[key]}\n[근거: {card['reference_id']} / {card['page']}쪽]" for i, card in enumerate(cards, 1))
        if key == 'scenario': text = '점검표의 위험·예방 항목을 설명한 예상 상황입니다. 실제 사고 발생 기록이 아닙니다.\n\n' + text
        sections.append({'title': title, 'text': text, 'kind': 'review_note', 'reference_ids': list(dict.fromkeys(c['reference_id'] for c in cards))})
    return {'version': VERSION, 'ready': True, 'cards': cards, 'sections': sections,
            'authorship': '근거 검증을 거친 서버 편집 규칙; 자유 생성 대책 아님', 'expert_validated': False}

def lesson_text(lesson):
    return '\n\n'.join(section['title']+'\n'+section['text'] for section in lesson['sections'])
