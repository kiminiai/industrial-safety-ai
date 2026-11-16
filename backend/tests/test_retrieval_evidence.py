import copy
import pytest
from test_e5_candidates import bundle,provider
from app.risk_candidate_api import risk_candidates,RiskCandidateRequest
from app.retrieval_evidence import build_evidence,module
from app.errors import DomainError


def result(bundle):return risk_candidates(bundle[0],provider(bundle),RiskCandidateRequest(query='가상'))


def test_direct_analyst_bundle_preserves_each_document_and_backend_source_links(bundle):
    output=result(bundle);item=output['items'][0];e=item['evidence_bundle'];docs=item['supporting_documents']
    assert e['approved'] is False and e['human_review_required'] is True and e['review_status']=='pending'
    assert e['draft']=={'current_measure':None,'additional_measure':None,'llm_suggestion':None}
    for field,source in [('current_measure_candidates','current_measure'),('additional_measure_candidates','additional_measure')]:
        assert len(e[field])==3
        for row,doc in zip(e[field],docs,strict=True):
            assert row['text']==doc['metadata'][source]
            assert row['source_ids']==doc['source_ids']
            assert row['source_records']==doc['source_records']
            assert row['citation_chunk_id']==doc['citation_chunk_id']
            assert row['document_id']==doc['document_id']
    e['additional_measure_candidates'][0]['source_records'].clear()
    assert len(docs[0]['source_records'])==1
    assert result(bundle)['items'][0]['evidence_bundle']['additional_measure_candidates'][0]['source_records']


def test_missing_fields_are_not_invented_and_order_stays_fixed(bundle):
    item=result(bundle)['items'][0];docs=copy.deepcopy(item['supporting_documents'])
    for doc in docs:doc['metadata']['current_measure']=None;doc['metadata']['additional_measure']=None
    e=build_evidence('test',{'risk_factor':item['risk_factor'],'representative_document_id':item['representative_document_id']},docs)
    assert e['current_measure_candidates']==e['additional_measure_candidates']==[]
    assert e['additional_measure_evidence_status']=='not_found_in_pool'
    assert [r['document_id'] for r in e['reference_documents']]==[d['document_id'] for d in docs]


def test_foreign_source_or_automatic_approval_is_rejected(bundle,monkeypatch):
    item=result(bundle)['items'][0];original=module.build_bundle
    def bad(*args):
        value=original(*args);value['candidates'][0]['approved']=True;return value
    monkeypatch.setattr(module,'build_bundle',bad)
    with pytest.raises(DomainError) as exc:build_evidence('test',item,item['supporting_documents'])
    assert exc.value.code=='INVALID_EVIDENCE_BUNDLE'
