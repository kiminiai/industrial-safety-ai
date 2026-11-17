"""LLM writes the lesson from immutable excerpts, then a separate pass audits support."""
import re,json,unicodedata
from typing import Literal, Annotated
from pydantic import BaseModel,ConfigDict,Field
from .intake import equipment_tags
from .retrieval import tokens

VERSION='tbm-rag-composition-v8-source-bound'
class Strict(BaseModel):model_config=ConfigDict(extra='forbid')
def prose_pattern(minimum,maximum):
    # llama.cpp's schema grammar uses pattern instead of min/maxLength: bound both.
    return r'^[^"\\\x00-\x1f0-9０-９㐀-䶿一-鿿]{'+str(minimum)+','+str(maximum)+r'}$'
class Card(Strict):
    stage:str=Field(min_length=2,max_length=36,pattern=prose_pattern(2,36))
    scenario:str=Field(min_length=12,max_length=90,pattern=prose_pattern(12,90))
    check:str=Field(min_length=12,max_length=90,pattern=prose_pattern(12,90))
    method:str=Field(min_length=12,max_length=260)
    question:str=Field(min_length=10,max_length=75,pattern=prose_pattern(10,75))
    reference_id:str
class Composition(Strict):
    cards:list[Card]=Field(min_length=1,max_length=3)
    missing_information:list[Annotated[str,Field(max_length=120,pattern=prose_pattern(1,120))]]=Field(max_length=5)
class ProseCard(Strict):
    action_id:str
    stage:str=Field(min_length=2,max_length=36,pattern=prose_pattern(2,36))
    scenario:str=Field(min_length=12,max_length=90,pattern=prose_pattern(12,90))
    question:str=Field(min_length=10,max_length=75,pattern=prose_pattern(10,75))
class ProseComposition(Strict):
    cards:list[ProseCard]=Field(min_length=1,max_length=3)
    missing_information:list[Annotated[str,Field(max_length=120,pattern=prose_pattern(1,120))]]=Field(max_length=5)
class AuditItem(Strict):
    card_index:int
    supported:bool
    reason:str=Field(max_length=200)
class Audit(Strict):
    checks:list[AuditItem]
class ActionSelection(Strict):
    action_ids:list[str]=Field(min_length=1,max_length=3)

def sections(cards):
    result=[]
    for title,key in [('작업별 사고 상황','scenario'),('작업 전 확인사항','check'),('안전한 작업방법','method'),('작업자 확인 질문','question')]:
        text='\n\n'.join(f"{i}. {c[key]}\n[근거: {c['reference_id']} / {c['page']}]" for i,c in enumerate(cards,1))
        if key=='scenario':text='근거를 작업조건에 적용해 설명한 예상 위험이며 실제 발생 사고 기록이 아닙니다.\n\n'+text
        result.append({'title':title,'text':text,'kind':'review_note','reference_ids':list(dict.fromkeys(c['reference_id'] for c in cards))})
    return result

def blocked(reason):
    return {'version':VERSION,'ready':False,'cards':[],'generation':'missing_evidence',
            'sections':[{'title':'근거 보완 필요','text':reason,'kind':'review_note','reference_ids':[]}]}

def source_actions(ref):
    chunks=re.split(r'(?m)(?=^\s*\d+\.\s)',ref['text'])
    actions=[]
    for chunk in chunks:
        value=chunk.strip()
        if re.match(r'^\d+\.',value):
            value=re.sub(r'^\d+\.\s*','',value)
            # Remove trailing statutory citations only; retain action conditions.
            value=re.sub(r'\s*\((?:규칙|법)[^)]*\)','',value).strip()
        value=re.sub(r'^제\d+조\([^)]*\)\s*','',value)
        value=re.sub(r'\s*<개정[^>]*>\s*$','',value)
        if '?' in value:value=value[:value.rfind('?')+1]
        if len(chunks)>1 and not re.match(r'^\s*\d+\.',chunk):continue
        if 12<=len(value)<=260:actions.append(value)
    return actions

def action_applicable(action,work):
    # Conditional specialist hazards require an explicit work condition, not just a matching document.
    for pattern in ('분진','유해.?위험물','위험물','밀폐','가연','인화','방사선','수중'):
        if re.search(pattern,action) and not re.search(pattern,work):return False
    return True

def source_check_candidate(action):
    """Source-derived review instructions, never a statement of onsite completion."""
    if re.search(r'최대\s*적재\s*하중|허용하중|정격하중',action):
        return '화물 중량과 사용 장비의 허용하중을 확인합니다.'
    rules=[
        (r'중량과 무게중심.*안내표시','물품 중량과 무게중심의 안내표시 여부와 내용을 확인합니다.'),
        (r'운반통로|안전운반 통로','운반 경로의 장애물 유무와 안전한 통로 확보 여부를 확인합니다.'),
        (r'중간 또는 하부|중간이나 하부','쌓인 물품의 중간이나 하부에서 빼내는 작업이 있는지 확인합니다.'),
        (r'차체|차륜','운반 대차의 차체와 바퀴 회전의 이상 유무를 확인합니다.'),
        (r'편중|시야를 가리지','적재물의 편중 여부와 진행방향 시야 확보 여부를 확인합니다.'),
        (r'스토퍼|바퀴고정장치','바퀴고정장치의 작동 상태와 이상 유무를 확인합니다.'),
        (r'무게 중심|무게중심','화물의 무게중심과 균형 적재 상태를 확인합니다.'),
        (r'최대\s*적재\s*하중|허용하중|정격하중','화물 중량과 사용 장비의 허용하중을 확인합니다.'),
        ('온·습도계','온습도계 비치 여부와 체감온도 측정 및 조치 기록을 확인합니다.'),
        ('온열질환 증상','작업 전 온열질환 증상과 응급조치 요령을 안내할 준비 여부를 확인합니다.'),
        ('시원하고 깨끗한 물','시원하고 깨끗한 물을 충분히 제공할 준비 여부를 확인합니다.'),
        ('불꽃·불티','용접방화포 등 불꽃과 불티 비산을 막을 조치의 준비 여부를 확인합니다.'),
        ('화재감시자','화재감시자 배치 계획과 담당자를 확인합니다.'),
        ('비상대피시설','비상통로와 비상대피시설의 설치 및 관리 상태를 확인합니다.'),
        ('통로유도등','통로유도등과 피난구유도등의 위치를 확인합니다.')]
    return next((text for pattern,text in rules if re.search(pattern,action)),None)


def assemble_source_bound(proposal,selected_actions):
    """Only the service may populate source text, citation and check instructions."""
    ids=[c.action_id for c in proposal.cards]
    if len(ids)!=len(set(ids)) or set(ids)!=set(selected_actions):
        raise ValueError('선택한 안전수칙이 누락되거나 중복됨')
    cards=[]
    for row in proposal.cards:
        source=selected_actions[row.action_id]
        check=source_check_candidate(source['text']) or '연결된 원문 안전수칙을 오늘 작업에서 준수할 준비 여부를 확인합니다.'
        cards.append(Card(stage=row.stage,scenario=row.scenario,question=row.question,
                          method=source['text'],reference_id=source['reference_id'],check=check))
    return Composition(cards=cards,missing_information=proposal.missing_information)

def validate(comp,work,refs):
    catalog={r['id']:r for r in refs}
    for c in comp.cards:
        if c.reference_id not in catalog:raise ValueError('인용 ID가 검색 근거에 없음')
        ref=catalog[c.reference_id]
        if c.method not in source_actions(ref):raise ValueError('안전 행동이 연결된 근거의 원문 수칙과 일치하지 않음')
        if not c.question.endswith('?') or c.question.count('?')!=1:raise ValueError('확인 질문은 짧고 완결된 의문문 하나여야 함')
        if not (re.search('부딪|충돌|끼|전도|넘어|부담|요통|낙하|흔들|떨어|굴러|베임|미끄|손상|다칠|상해|위험|부상|부서|고장|사고|끌려|말려|찔|베일|절단|감전|질식|무너|붕괴|전복|파손|훼손|쏟|충격|골절|과부하|과적|불안정|온열질환|열사병|열탈진|화재|화상',c.scenario)
                or re.search(r'신체\s*상태가\s*악화|허용\s*하중.{0,12}(?:넘|초과)',c.scenario)
                or (re.search(r'않으면|않은\s*채|없으면|누락되면',c.scenario)
                    and re.search(r'수\s*없|(?:안전|확인|준수|알).{0,30}(?:없|못|어렵)',c.scenario))
                or (re.search(r'최대\s*적재\s*하중|허용하중|정격하중',ref['text'])
                    and re.search('하중|중량|무게',c.scenario) and re.search(r'넘|초과|모르|알\s*수\s*없|확인되지|확인하지',c.scenario))):
            raise ValueError('위험상황이 단순 작업설명에 그침: '+c.scenario)
        if re.search(r'허용\s*하중.{0,12}(?:넘|초과)',c.scenario) and not re.search(r'최대\s*적재\s*하중|허용\s*하중|정격\s*하중',ref['text']):
            raise ValueError('해당 근거가 다루지 않는 하중 위험 생성')
        if re.search(r'원문이 준비|작성하세요|설명하세요|JSON|scenario|action_id',c.scenario+c.question):
            raise ValueError('교육 문장에 생성 지시가 섞임')
        prose=' '.join([c.stage,c.scenario,c.check,c.method,c.question])
        for hazard in ('폭발','터질','화재','중독'):
            if hazard in c.scenario and hazard not in ref['text']+' '+ref.get('title',''):raise ValueError('해당 근거가 다루지 않는 사고유형 생성')
        mechanical=r'파손|부서|부러|고장|붕괴|(?:구조|설비|장비|기계|롤테이너|선반|랙)[^.!?]{0,16}손상'
        if re.search(mechanical,c.scenario) and not re.search(mechanical,ref['text']):
            raise ValueError('원문에 없는 설비 파손·고장 원인을 추가함. 파손을 추측하지 말고 원문이 직접 뒷받침하는 위험만 설명하세요.')
        if re.search(r'최대\s*적재\s*하중|허용하중|정격하중',c.method) and (not re.search(r'허용\s*하중|최대\s*적재\s*하중|정격\s*하중',c.check) or not re.search('중량|무게',c.check)):
            raise ValueError('작업 전 확인사항에 제품의 허용하중 확인이 빠짐. 물품 중량 확인과 제품 허용하중 확인을 모두 명시하세요.')
        if re.search(r'온열질환|열사병|열탈진|신체\s*상태가\s*악화',c.scenario) and not re.search('폭염|온열|고온',ref['text']+' '+ref.get('title','')):
            raise ValueError('해당 근거가 다루지 않는 온열질환 생성')
        if re.search(r'(?:하고|되어|돼)\s*있(?:습니다|다)',c.check):
            raise ValueError('미확인 현장 상태를 진행·완료 사실로 서술함. check는 무엇의 여부를 확인할지 쓰고 현재 하고 있다고 확정하지 마세요.')
        if equipment_tags(prose)-equipment_tags(work):raise ValueError('사용자가 확인하지 않은 장비를 추가함')
        if re.search(r'확인했습니다|조치했습니다|완료되었습니다|이미 적용',prose):raise ValueError('미확인 현장 조치를 완료로 서술함')
        for number in re.findall(r'\d+(?:\.\d+)?\s*(?:kg|㎏|킬로그램|미터|센티미터|cm|톤|분|명|시간|초|℃|°\s*[Cc]|도|%|퍼센트)',prose):
            if number not in work and number not in ref['text']:raise ValueError('근거 없는 수치 생성')

def source_rule_lesson(provider,selected_actions,refs):
    catalog={r['id']:r for r in refs};cards=[]
    for action in selected_actions.values():
        ref=catalog[action['reference_id']]
        check=source_check_candidate(action['text']) or '연결된 원문 수칙을 오늘 작업에 적용할 수 있는지와 이행 준비 여부를 확인합니다.'
        cards.append({'stage':'작업 전 수칙 확인','scenario':ref['title']+' · 원문 위치: '+str(ref['page']),
            'check':check,'method':action['text'],'question':'이 수칙을 오늘 작업에 적용할 준비가 되었나요?',
            'reference_id':ref['id'],'quote':ref['text'],'quotes':[ref['text']],
            'page':ref['page'],'url':ref['source_url'],'check_origin':'source_derived_review_instruction'})
    lesson={'version':VERSION,'ready':True,'cards':cards,'generation':'source_grounded_rules',
        'model':provider.model,'model_role':'select_source_actions_only','generated_fields':[],
        'method_origin':'exact official source instructions','missing_information':[],
        'expert_validated':False,'attempts':1,
        'scope':'원문 수칙 교육자료입니다. 생성된 사고 시나리오나 현장 적용성 검증 결과가 아닙니다.',
        'automatic_audit':{'type':'deterministic_source_identity','checks':[
            {'card_index':i,'supported':True,'reason':'원문 수칙과 출처가 정확히 일치함; 현장 적용성은 별도 확인'} for i in range(len(cards))]}}
    validate_source_rules(lesson,refs)
    lesson['sections']=[]
    for title,key in [('공식 수칙의 출처와 적용 범위','scenario'),('작업 전 확인사항','check'),('안전한 작업방법 · 원문 수칙','method'),('작업자 확인 질문','question')]:
        lesson['sections'].append({'title':title,'text':'\n\n'.join(str(i)+'. '+c[key] for i,c in enumerate(cards,1)),
            'kind':'review_note','reference_ids':list(dict.fromkeys(c['reference_id'] for c in cards))})
    return lesson

def validate_source_rules(lesson,refs):
    catalog={r['id']:r for r in refs}
    if not 1<=len(lesson['cards'])<=3:raise ValueError('원문 수칙 개수 오류')
    for card in lesson['cards']:
        ref=catalog[card['reference_id']]
        check=source_check_candidate(card['method']) or '연결된 원문 수칙을 오늘 작업에 적용할 수 있는지와 이행 준비 여부를 확인합니다.'
        if (card['method'] not in source_actions(ref) or card['quote']!=ref['text']
            or card['scenario']!=ref['title']+' · 원문 위치: '+str(ref['page'])
            or card['check']!=check or card['question']!='이 수칙을 오늘 작업에 적용할 준비가 되었나요?'):
            raise ValueError('원문 수칙 교육자료와 출처 연결이 변경됨')

async def compose_lesson(provider,work,references,*,source_rules=False):
    refs=[r for r in references if r['kind'] in ('자율점검','안전작업지침')]
    if not refs:return blocked('현재 검색 근거로 작업별 위험과 대책을 확인할 수 없습니다. 작업 대상·방법을 추가 확인하거나 공식 작업자료를 보완해 주세요.')
    schema=ProseComposition.model_json_schema()
    actions={r['id']+'-action'+str(i):{'reference_id':r['id'],'text':a} for r in refs for i,a in enumerate(source_actions(r),1) if action_applicable(a,work)}
    if not actions:return blocked('검색 근거에서 적용 가능한 원문 수칙을 찾지 못했습니다.')
    selection_schema=ActionSelection.model_json_schema()
    selection_schema['properties']['action_ids']['items']['enum']=list(actions)
    selection=ActionSelection.model_validate_json(await provider.json_chat(
        '오늘 확인한 작업의 실제 동작과 단계에 직접 필요한 안전수칙 1~3개를 선택하세요. 장비 이름이 같다는 이유만으로 다른 작업단계를 고르지 마세요. '
        'confirmed_work의 작업 대상과 방법을 우선하고, 주변 환경은 그 다음으로 고려하세요. 청소·정비와 가동·운반 작업은 서로 다른 단계입니다. '
        '제공된 action ID만 JSON으로 반환하세요. 수칙 원문을 변경하지 마세요.',
        {'task':'select_tbm_actions','confirmed_work':work,'actions':actions},selection_schema))
    if len(set(selection.action_ids))!=len(selection.action_ids) or any(i not in actions for i in selection.action_ids):raise ValueError('Invalid action selection')
    action_choices=list(dict.fromkeys(actions[i]['text'] for i in selection.action_ids))
    if not action_choices:return blocked('검색 근거에서 적용 가능한 안전 수칙 원문을 확인하지 못했습니다. 자료를 보완해 주세요.')
    selected_actions={key:actions[key] for key in selection.action_ids}
    if source_rules:return source_rule_lesson(provider,selected_actions,refs)
    schema['$defs']['ProseCard']['properties']['action_id']['enum']=list(selected_actions)
    schema['properties']['cards']['minItems']=len(action_choices)
    schema['properties']['cards']['maxItems']=len(action_choices)
    check_candidates={a:source_check_candidate(a) for a in action_choices if source_check_candidate(a)}
    errors=[]
    previous=None
    for attempt in range(3):
        raw=""
        try:
            # Isolate each source action: a small local model otherwise copies conditions
            # between unrelated rules when asked for several cards in one completion.
            generated_cards=[];unknown=[]
            for action_id,source_action in selected_actions.items():
                one_schema=ProseComposition.model_json_schema()
                one_schema['$defs']['ProseCard']['properties']['action_id']['enum']=[action_id]
                one_schema['properties']['cards']['minItems']=1
                one_schema['properties']['cards']['maxItems']=1
                one_raw=await provider.json_chat(
                    '오늘 작업의 안전수칙 한 개를 한국어 TBM 교육으로 설명하세요. 카드 한 개만 작성합니다. '
                    'stage: 해당 작업단계. scenario: 수칙을 지키지 않을 경우의 조건부 상황 한 문장. '
                    'question: 오늘 현장에서 확인할 대상에 대한 짧은 의문문 한 개, 반드시 ?로 끝냅니다. '
                    'scenario는 없으면 또는 하지 않으면 같은 조건부로 쓰고 실제 현장 사실로 단정하지 마세요. '
                    '원문에서 직접 알 수 없는 사고·설비 파손·수치·장비를 추가하지 마세요. '
                    '준비 수칙은 준비 누락 시 그 작업수칙을 이행할 수 없음을 설명해도 됩니다. '
                    'missing_information은 실제로 확인할 정보만 작성합니다. '
                    '설명 지시를 답변에 복사하지 마세요. 숫자와 한자를 쓰지 마세요. 오류를 수정하여 JSON만 반환하세요.',
                    {'task':'compose_tbm_lesson','confirmed_work':work,
                     'selected_actions':{action_id:source_action},'previous_errors':errors,'previous_attempt':previous},one_schema)
                raw=one_raw
                part=json.loads(one_raw)
                generated_cards.extend(part.get('cards',[]));unknown.extend(part.get('missing_information',[]))
            raw=json.dumps({'cards':generated_cards,'missing_information':list(dict.fromkeys(unknown))[:5]},ensure_ascii=False)
            candidate=json.loads(raw)
            # Normalize generated prose only. Source instructions remain byte-for-byte exact.
            for card in candidate.get('cards',[]):
                for key in ('stage','scenario','check','question'):
                    if isinstance(card.get(key),str):card[key]=unicodedata.normalize('NFKC',card[key])
            candidate['missing_information']=[unicodedata.normalize('NFKC',value) if isinstance(value,str) else value
                                               for value in candidate.get('missing_information',[])]
            generated=[card.get(key,'') for card in candidate.get('cards',[]) for key in ('stage','scenario','check','question')]
            generated+=candidate['missing_information']
            if any(isinstance(value,str) and any(c.isdecimal() for c in value) for value in generated):
                raise ValueError('수치 기준을 새로 작성하지 마세요. 값을 추측하지 말고 측정 여부와 확인할 항목만 설명하세요.')
            comp=assemble_source_bound(ProseComposition.model_validate(candidate),selected_actions)
            if len(comp.cards)!=len(action_choices) or {c.method for c in comp.cards}!=set(action_choices):
                raise ValueError('선택한 안전수칙이 누락되거나 중복됨')
            for card in comp.cards:
                matched=[r for r in refs if card.method in source_actions(r)]
                if matched:card.reference_id=next((r['id'] for r in matched if r['id']==card.reference_id),matched[0]['id'])
                question=card.question.strip().replace('？','?')
                card.question=question.split('?',1)[0].strip()+'?' if '?' in question else question
                card.scenario=card.scenario.replace('[','').replace(']','')
            validate(comp,work,refs)
            audit=Audit.model_validate_json(await provider.json_chat(
                '각 항목의 method에 적힌 원문 수칙과 확인된 작업조건이 scenario/check/question을 직접 뒷받침하는지 엄격히 심사하세요. '
                '최대 적재 하중을 고려하거나 허용하중을 준수하라는 수칙을 실행하려면 화물 중량과 제품 허용하중을 확인해야 합니다. '
                '이 두 값을 확인하자는 check/question은 그 수칙의 필수 확인사항입니다. 원문에 확인이라는 단어가 없다는 이유로 거절하지 마세요. '
                '단, 실제 중량·허용하중 수치나 확인 완료를 추측하면 false입니다. '
                'scenario는 사고 기록 인용이 아니라 수칙 미준수의 조건부 위험 설명입니다. 원문 조건의 직접적인 반대 상태(허용하중 미확인·초과, 불균형 적재, 고정장치 이상)는 설명할 수 있습니다. 이를 원문에 같은 문장이 없다는 이유만으로 거절하지 마세요. '
                '막연히 안전에 관련된 내용이라는 이유로 통과시키지 마세요. 원문 수칙에 없는 기계 파손 원인, 포크 낙하 같은 추가 사고 메커니즘은 false입니다. '
                '원문의 안전한 자세나 예방행동 자체를 사고 원인으로 뒤집어 쓴 문장도 false입니다. '
                '사용자가 말하지 않은 장비·수치·현장상태 또는 원문에 없는 대책이 있으면 supported=false로 하세요. '
                '각 card_index(0부터)에 대해 supported와 한국어 reason을 JSON으로 반환하세요. 이 검사는 전문가 검수가 아닙니다.',
                {'task':'audit_tbm_lesson','confirmed_work':work,'cards':[c.model_dump() for c in comp.cards],
                 'sources':[{'card_index':i,'id':c.reference_id,'text':c.method,
                             'title':next(r['title'] for r in refs if r['id']==c.reference_id)} for i,c in enumerate(comp.cards)]},Audit.model_json_schema()))
            if len(audit.checks)!=len(comp.cards) or sorted(c.card_index for c in audit.checks)!=list(range(len(comp.cards))):
                raise ValueError('모든 항목의 근거 점검이 완료되지 않음')
            if not all(c.supported for c in audit.checks):raise ValueError('; '.join(c.reason for c in audit.checks if not c.supported))
            catalog={r['id']:r for r in refs}
            cards=[{**c.model_dump(),'quote':catalog[c.reference_id]['text'],'quotes':[catalog[c.reference_id]['text']],
                    'page':catalog[c.reference_id]['page'],'url':catalog[c.reference_id]['source_url'],
                    'check_origin':'source_derived_review_instruction'} for c in comp.cards]
            return {'version':VERSION,'ready':True,'cards':cards,'sections':sections(cards),
                'generation':'llm_grounded_composition','model':provider.model,'missing_information':comp.missing_information,
                'method_origin':'LLM selects source action IDs; server attaches exact instructions',
                'prose_action_ids':[c.action_id for c in ProseComposition.model_validate(candidate).cards],
                'generated_fields':['stage','scenario','question'],
                'automatic_audit':audit.model_dump(),'expert_validated':False,'attempts':attempt+1}
        except (ValueError,TypeError) as exc:
            if isinstance(raw,str) and re.search('[㐀-䶿一-鿿]',raw):
                previous=None
                errors.append('작업단계·위험상황·확인사항·질문·미확인사항을 모두 한국어로 작성하세요. 중국어 문장을 복사하지 마세요.')
            else:
                try:json.loads(raw);previous=None
                except (ValueError,TypeError):previous={'invalid_json':raw[:2000] if isinstance(raw,str) else str(type(raw))}
                errors.append(str(exc)[:1200])
    raise ValueError('교육 내용·인용 검증 실패: '+' / '.join(errors))
