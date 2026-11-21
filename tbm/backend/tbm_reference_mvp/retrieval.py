"""Local ranked passage retrieval, separated from slide layout and prose generation."""
import re,math
from collections import Counter
from .intake import equipment_tags
import json
from pathlib import Path

RESOURCES=Path(__file__).resolve().parents[2]/'data'/'knowledge'/'logistics_resources.json'

def resource_catalog():
    return json.loads(RESOURCES.read_text(encoding='utf-8')) if RESOURCES.exists() else []

def acquisition_inventory(sources):
    manifest=RESOURCES.with_name('logistics-acquisition.json')
    records=json.loads(manifest.read_text(encoding='utf-8')).get('sources',[]) if manifest.exists() else []
    def available(record):
        candidate=(RESOURCES.parent/record.get('local_file','missing')).resolve()
        return candidate.is_relative_to(RESOURCES.parent.resolve()) and candidate.is_file()
    return {'exhaustive':False,'originals_stay_local':True,'sources':[
        {**{k:r.get(k) for k in ('id','title','source_url','topics','status','pdf_sha256','pages')},
         'usable_text_pages':len(r.get('usable_text_pages',[])),
         'original_available_on_this_server':available(r),
         'indexed_excerpt_count':sum(row['document_id']==r['id'] for row in sources)} for r in records]}

def related_resources(work):
    return [r for r in resource_catalog() if any(term.lower() in work.lower() for term in r['topics'])]

def tokens(text):
    words=re.findall(r'[가-힣A-Za-z0-9]+',text.lower())
    return [w[i:i+2] for w in words for i in range(max(1,len(w)-1))]

def without_location_fields(work):
    # Structured location labels describe the scene, not a work action/equipment.
    return '\n'.join(line for line in work.splitlines() if not re.match(r'^\s*(?:작업\s*장소|장소|현장)\s*[:：]',line))

def work_activity_text(work):
    return '\n'.join(line for line in without_location_fields(work).splitlines()
        if not re.match(r'^\s*(?:사용\s*장비|장비|정확한\s*장비명|사용자가\s*확인한\s*장비명)\s*[:：]',line))

def stacking_action_present(work):
    for match in re.finditer(r'적재(?!장|대|함|물)|쌓',work_activity_text(work)):
        tail=work_activity_text(work)[match.end():match.end()+24]
        if not re.match(r'\s*(?:작업)?(?:은|는|을|를)?\s*(?:하지\s*않|안\s*함|없|금지|지\s*않)',tail):return True
    return False

def work_tags(work):
    work=without_location_fields(work)
    tags=equipment_tags(work)
    # A generic forklift driving checklist is not charging-task evidence.
    if '배터리충전' in tags and not re.search('운반|주행|이동|적재|상차|하차|하역',work):
        tags.discard('지게차')
    return tags

def no_equipment_declared(work):
    values=re.findall(r'(?m)^\s*(?:사용\s*장비|장비)\s*[:：]\s*(.*?)\s*$',work)
    return bool(values and re.fullmatch(r'(?:장비\s*없음|없음|없습니다|사용\s*안\s*함|사용하지\s*않음)[.!]?',values[-1]))

def retrieve(work,sources,limit=5):
    equipment=work_tags(work)
    activity=work_activity_text(work)
    task_scope=without_location_fields(work)
    topics=set()
    for tag,pattern in {'폭염':r'폭염|온열|무더위|고온|더운|무더운',
                        '화재대응':r'화재|피난|대피|소방|비상통로',
                        '화기작업':r'용접|화기작업|화재위험작업|불티|불꽃'}.items():
        for match in re.finditer(pattern,task_scope):
            tail=task_scope[match.end():match.end()+20]
            if not re.match(r'\s*(?:작업)?(?:은|는|을|를|이|가)?\s*(?:없|없이|아니|아님|미실시|미사용|안\s*함|하지\s*않)',tail):topics.add(tag)
    manual='손수레' in equipment or bool(re.search('수작업|손으로|인력',work))
    lifting=bool(re.search(r'(?:손으로|수작업|인력).{0,30}(?:들어|들고)',work))
    result=[];query=Counter(tokens(work+' '+' '.join(equipment)))
    for row in sources:
        if row['kind'] not in ('자율점검','안전작업지침'):continue
        tag=row['tag']
        # Only reviewed equipment-independent excerpts; absence never implies lifting.
        if tag in ('적재·보관','작업장 바닥'):
            if not no_equipment_declared(work):continue
            if tag=='적재·보관' and not stacking_action_present(work):continue
            if tag=='작업장 바닥' and not (re.search(r'바닥|통로',activity) and re.search(r'젖|물기|청소|정리',activity)):continue
        if tag=='인력운반' and not manual:continue
        if tag=='손수레' and tag not in equipment:continue
        if tag not in ('인력운반','손수레','적재·보관','작업장 바닥') and tag not in equipment|topics:continue
        counts=Counter(tokens(row['title']+' '+row['text']))
        score=sum(min(n,counts[t])*(1+math.log(1+len(sources))) for t,n in query.items() if t in counts)
        score/=1+len(row['text'])/600
        if tag in work or tag in equipment:score+=8
        focused=lifting and tag=='인력운반' and bool(re.search(r'근골격계|신체의 부담|취급빈도',row['text']))
        if score>0:result.append({**row,'retrieval_score':round(score,3),'work_action_match':focused,'selectable':True})
    return sorted(result,key=lambda r:(-int(r['work_action_match']),-r['retrieval_score'],r['id']))[:limit]
