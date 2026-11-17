"""Bounded source discovery, separate from company/LLM evidence.

Only original link annotations are stored, not copied PDF text or artwork.
No automatic adoption, legal interpretation, or original-document IDs.
"""
import re

SOURCE='https://www.kosha.or.kr/kosha/data/servicebasis_data.do?articleNo=240856&attachNo=117364&mode=download'
VERSION='kosha-link-discovery-20261117-v2'


def find_external_references(query):
    text=re.sub(r'\s+','',query)
    # These bounded phrases describe the hazard itself, rather than denying it.
    # Leave any other negation in place so exclusions/double negations fail closed.
    text=re.sub(r'바퀴(?:를|가)?(?:고정하지|잠그지)않(?:아|고|은|음)?','바퀴미고정',text)
    text=re.sub(r'바퀴(?:가|를)?고정되어있지않(?:아|고|은|음)?','바퀴미고정',text)
    text=re.sub(r'(?:고르|균등하)지않(?:게|은|아|음)?(?=.{0,12}(?:적재|쌓|싣))','불균등',text)
    text=re.sub(r'고르게적재하지않(?:아|고|은|음)?','적재불균형',text)
    # Discovery is conservative: ambiguous mixed/negated conditions need review.
    if re.search(r'아니|않|없|제외|금지|미사용',text):
        return _result([], 'ambiguous_or_negated_query')
    equipment=bool(re.search(r'롤테이너|롤케이지|운반대차|수동대차|대차|카트|손수레',text))
    refs=[]
    def add(identifier,title,pages,scope):
        refs.append({'reference_id':identifier,'title':title,'source_title':'공단 도소매업 서비스 기초안전보건교육',
                     'url':SOURCE,'pdf_pages':pages,'annotation':scope,
                     'content_kind':'source_link_annotation','condition_alignment':'needs_review',
                     'approved':False,'automatic_adoption_allowed':False,
                     'applicability_notice':'원문과 현재 장비·현장조건을 확인해야 합니다. 법정 기준이나 승인된 대책을 뜻하지 않습니다.'})
    if equipment and re.search(r'적재불균형|편하중|편중적재|한쪽으로|쏠림|불균등',text):
        add('KOSHA-CART-LOAD','운반대차 적재 균형 관련 원문', [43,44], '적재 균형에 관한 자료 위치. 해당 장비의 전도 원인을 입증한 것은 아닙니다.')
    if equipment and re.search(r'경사|스토퍼|바퀴미고정|바퀴고정|바퀴잠금',text):
        add('KOSHA-CART-SLOPE','운반대차 바퀴 점검·경사로 운반 관련 원문',[44,46], '바퀴·스토퍼 점검과 경사로 운반을 각각 확인할 자료 위치. 경사면 주차 적합성을 승인하지 않습니다.')
    return _result(refs,'matched' if refs else 'no_supported_condition_match')


def _result(refs,state):
    return {'version':VERSION,'state':state,'items':refs,'scope':'supplemental_source_discovery',
            'separate_from_company_candidates':True,'quality_validated':False,
            'matching_method':'bounded_condition_phrase_rules','site_facts_verified':False,
            'notice':'조건별 참고 원문 링크입니다. 기업 검색 순위·평가표 대책에는 자동 반영되지 않습니다.'}
