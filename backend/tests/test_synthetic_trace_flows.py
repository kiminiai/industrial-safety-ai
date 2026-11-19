"""Offline full-flow timing contract. These tests never read a LangSmith key."""
import importlib.util
import os
from pathlib import Path

import pytest
from app import private_tracing as tracing

SCRIPT = Path(__file__).resolve().parents[1]/'scripts/verify_private_trace_flows.py'
spec = importlib.util.spec_from_file_location('synthetic_trace_flow_validation', SCRIPT)
validation = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validation)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    tracing.shutdown()
    monkeypatch.setenv('SAFEMATE_LANGSMITH_ENABLED','0')
    monkeypatch.delenv('LANGSMITH_API_KEY',raising=False)
    monkeypatch.setenv('TBM_MVP_TRACE_DIR','')
    yield
    tracing.shutdown()


def test_assessment_full_api_flow_records_timing_without_content(tmp_path):
    report = validation.assessment_flow(tmp_path, False)
    assert report['api_steps'] == ['search_200','generate_200','preview_200','save_201','readback_200']
    assert report['privacy_audit_passed'] and report['sent'] == 12 and report['failed'] == 0
    assert {s['stage'] for s in report['spans']} == {
        'assessment.synthetic_flow','retrieval.search','assessment.generate','model.chat',
        'assessment.preview','assessment.save'}


def test_tbm_full_api_flow_records_timing_without_content(tmp_path):
    checkout = os.environ.get('SAFEMATE_TEST_TBM_CHECKOUT')
    if not checkout:
        pytest.skip('Set explicit read-only synthetic TBM checkout for cross-branch integration.')
    report = validation.tbm_flow(tmp_path, Path(checkout), False)
    assert report['api_steps'] == ['search_200','generate_preview_200','save_200','pptx_export_200']
    assert report['privacy_audit_passed'] and report['sent'] == 14 and report['failed'] == 0
    assert len([s for s in report['spans'] if s['stage'] == 'tbm.reference.model']) == 3
