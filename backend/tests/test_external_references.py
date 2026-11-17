import pytest
from app.external_references import find_external_references
from app.risk_candidate_api import risk_candidates,RiskCandidateRequest
from test_e5_candidates import bundle,provider

@pytest.mark.parametrize('query,expected',[
 ('수동 운반 대차 적재 불균형으로 넘어질 위험','KOSHA-CART-LOAD'),
 ('롤테이너 물품 편중 적재','KOSHA-CART-LOAD'),
 ('경사면에서 롤테이너 바퀴 미고정으로 밀림','KOSHA-CART-SLOPE'),
 ('손수레 스토퍼 작동 상태 확인','KOSHA-CART-SLOPE'),
 ('롤테이너 바퀴를 고정하지 않아 경사면에서 밀림','KOSHA-CART-SLOPE'),
 ('카트 한쪽으로 짐을 쌓아 운반','KOSHA-CART-LOAD'),
 ('카트에 물품을 고르지 않게 적재해 넘어질 위험','KOSHA-CART-LOAD'),
 ('롤케이지 물품을 균등하지 않게 쌓아 운반','KOSHA-CART-LOAD'),
 ('대차에 고르게 적재하지 않아 기울어짐','KOSHA-CART-LOAD'),
 ('롤케이지 바퀴를 잠그지 않아 밀릴 위험','KOSHA-CART-SLOPE'),
 ('롤테이너 바퀴가 고정되어 있지 않아 굴러갈 위험','KOSHA-CART-SLOPE'),
])
def test_supported_discovery(query,expected):
    result=find_external_references(query)
    assert expected in [r['reference_id'] for r in result['items']]
    for row in result['items']:
        assert row['pdf_pages'] and row['url'].startswith('https://www.kosha.or.kr/')
        assert row['approved'] is False and row['automatic_adoption_allowed'] is False
        assert 'citation_chunk_id' not in row

@pytest.mark.parametrize('query',[
 '이동식 선반 이동 중 충돌','경사면 지게차 운전','대차 물품 운반',
 '롤테이너 전기 연결부 감전','경사로 작업은 제외하고 대차 운반',
 '바퀴 고정이 아닌 전선 점검','카트 없이 적재 불균형 작업',
 '대차에 고르게 적재하여 적재 불균형이 없음',
 '바퀴를 고정하지 않는 작업은 제외한 롤테이너 운반',
 '롤테이너를 사용하지 않고 바퀴를 잠그지 않아 밀림',
 '대차 바퀴 표면이 고르지 않음',
])
def test_unrelated_or_ambiguous_queries_do_not_receive_links(query):
    assert find_external_references(query)['items']==[]

def test_company_response_and_snapshot_are_preserved(bundle,monkeypatch):
    import app.risk_candidate_api as api
    first=risk_candidates(bundle[0],provider(bundle),RiskCandidateRequest(query='롤테이너 적재 불균형'))
    assert first['external_references']['items']
    monkeypatch.setattr(api,'find_external_references',lambda query:{'items':[]})
    second=risk_candidates(bundle[0],provider(bundle),RiskCandidateRequest(query='롤테이너 적재 불균형'))
    assert first['items']==second['items']
    assert first['search_fingerprint']==second['search_fingerprint']
    assert first['snapshot_id']!=second['snapshot_id']
