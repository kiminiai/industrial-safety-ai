"""Narrow recommendation guard; never alter historical sources or infer safety."""
import re

POLICY_VERSION='work-context-v2'
_CONTEXT=re.compile(r'산소결핍|산소부족|산소농도|저산소|질식|밀폐공간|밀폐구역|밀폐탱크|밀폐창고|맨홀|정화조|지하피트|황화수소|일산화탄소|이산화탄소|드라이아이스|질소가스|불활성가스|유해가스|유독가스|가스누출|환기불량|환기부족|호흡불가|호흡곤란|매몰')
_NEGATED=re.compile(r'^(?:이|가|은|는|도|의|위험|위험이|위험은|가능성|가능성이){0,3}(?:없|아님|아닌|아니|발생하지않)')

def has_asphyxiation_context(query):
    text=re.sub(r'\s+','',query)
    return any(not _NEGATED.match(text[m.end():]) for m in _CONTEXT.finditer(text))

def needs_asphyxiation_context(group,documents):
    representative=documents[group['representative_document_id']]
    accident=str(representative['metadata'].get('accident_type') or '')
    hazard=str(group.get('risk_factor') or '')
    return '질식' in accident or '질식' in hazard

_CHEMICAL=re.compile(r'세정제|세척제|소독제|화학물질|약품|용제|시약')
_CHEMICAL_OPERATIONS=(r'희석',r'혼합|배합',r'소분|분주',r'계량')

def chemical_operation(query):
    """Only explicit chemical handling operations constrain work metadata.

    A shared exposure sentence is not proof that a shelf/filter task is a
    dilution task. Raw records and their hazard descriptions remain untouched.
    """
    text=re.sub(r'\s+','',query)
    if not _CHEMICAL.search(text):return None
    for pattern in _CHEMICAL_OPERATIONS:
        for match in re.finditer(pattern,text):
            if not re.match(r'^(?:하|을|를)?(?:지않|하지않|안함|아님|없)',text[match.end():]):
                return pattern
    return None

def matches_chemical_operation(document,operation):
    if not operation:return True
    # Match the actual task metadata, not measures/hazard prose repeated across
    # unrelated equipment. No inferred task rewriting or fabricated references.
    work=re.sub(r'\s+','',str(document['metadata'].get('work_step') or ''))
    return bool(re.search(operation,work))
