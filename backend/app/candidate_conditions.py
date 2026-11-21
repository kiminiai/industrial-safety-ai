"""Narrow recommendation guard; never alter historical sources or infer safety."""
import re

POLICY_VERSION='asphyxiation-work-context-v1'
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
