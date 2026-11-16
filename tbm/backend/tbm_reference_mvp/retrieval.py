"""Local ranked passage retrieval, separated from slide layout and prose generation."""
import re,math
from collections import Counter
from .intake import equipment_tags
import json
from pathlib import Path

RESOURCES=Path(__file__).resolve().parents[2]/'data'/'knowledge'/'logistics_resources.json'

def resource_catalog():
    return json.loads(RESOURCES.read_text(encoding='utf-8')) if RESOURCES.exists() else []

def related_resources(work):
    return [r for r in resource_catalog() if any(term.lower() in work.lower() for term in r['topics'])]

def tokens(text):
    words=re.findall(r'[가-힣A-Za-z0-9]+',text.lower())
    return [w[i:i+2] for w in words for i in range(max(1,len(w)-1))]

def retrieve(work,sources,limit=5):
    equipment=equipment_tags(work)
    manual=bool(re.search('손수레|수작업|손으로|인력|손수레|핸드카트',work))
    result=[];query=Counter(tokens(work+' '+' '.join(equipment)))
    for row in sources:
        if row['kind'] not in ('자율점검','안전작업지침'):continue
        tag=row['tag']
        if tag=='인력운반' and not manual:continue
        if tag=='손수레' and '손수레' not in work and '핸드카트' not in work:continue
        if tag not in ('인력운반','손수레') and tag not in equipment:continue
        counts=Counter(tokens(row['title']+' '+row['text']))
        score=sum(min(n,counts[t])*(1+math.log(1+len(sources))) for t,n in query.items() if t in counts)
        score/=1+len(row['text'])/600
        if tag in work or tag in equipment:score+=8
        if score>0:result.append({**row,'retrieval_score':round(score,3),'selectable':True})
    return sorted(result,key=lambda r:(-r['retrieval_score'],r['id']))[:limit]
