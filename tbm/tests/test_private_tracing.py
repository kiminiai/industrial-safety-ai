"""Synthetic TBM API and model-adapter tracing; no external network or user DB."""
import asyncio
import json
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_workflow as workflow
from app import private_tracing as tracing
from tbm_reference_mvp.model import LocalOllamaModel

PRIVATE = 'SYNTHETIC-PRIVATE-COMPANY-PASSAGE'
ACCOUNT = 'synthetic-account-password'


class PrivateTracing(unittest.TestCase):
    def setUp(self):
        tracing.shutdown()
        self.fixture = workflow.Workflow('test_generic_work_dialogue_to_saved_pptx')
        self.fixture.setUp()
        self.requests = []
        def receive(request):
            self.requests.append(request)
            return httpx.Response(200, json={})
        self.recorder = tracing.Recorder(tracing.LangSmithTransport(
            tracing.Settings('synthetic-test-langsmith-key-0001'),
            transport=httpx.MockTransport(receive)))
        tracing._recorder = self.recorder

    def tearDown(self):
        tracing.shutdown()
        self.fixture.tearDown()

    def safe_payload(self):
        self.assertTrue(self.recorder.flush())
        payload = [json.loads(r.content) for r in self.requests]
        text = json.dumps(payload)
        self.assertNotIn(PRIVATE, text)
        self.assertNotIn(ACCOUNT, text)
        self.assertTrue(all(not b.get('inputs') and not b.get('outputs') for b in payload))
        return payload

    def test_conditions_search_and_preview_do_not_export_work_or_source_text(self):
        response = self.fixture.post('conditions', {'message':'지게차 운반 '+PRIVATE})
        self.assertEqual(response.status_code, 200, response.text)
        response = self.fixture.post('search', {'work_text':'지게차 운반 '+PRIVATE})
        self.assertEqual(response.status_code, 200, response.text)
        response = self.fixture.post('preview', {**self.fixture.data, 'title':ACCOUNT})
        self.assertEqual(response.status_code, 200, response.text)
        payload = self.safe_payload()
        self.assertEqual({b['name'] for b in payload if 'name' in b},
                         {'tbm.reference.input','tbm.reference.search','tbm.reference.preview'})
        self.assertNotIn('공식 점검표', json.dumps(payload))
        self.assertNotIn('official-p4', json.dumps(payload))

    def test_real_ollama_adapter_returns_private_result_but_trace_is_content_free(self):
        local_requests = []
        def local(request):
            local_requests.append(request)
            return httpx.Response(200, json={'done_reason':'stop','message':{'content':PRIVATE}})
        original = httpx.AsyncClient
        def client(**kwargs): return original(**kwargs, transport=httpx.MockTransport(local))
        with patch('tbm_reference_mvp.model.httpx.AsyncClient', client), patch.dict('os.environ', {'TBM_MVP_TRACE_DIR':''}):
            result = asyncio.run(LocalOllamaModel().json_chat(ACCOUNT, {'source':PRIVATE}, {'type':'object'}))
        self.assertEqual(result, PRIVATE)
        self.assertIn(PRIVATE, local_requests[0].content.decode())
        payload = self.safe_payload()
        self.assertEqual(payload[0]['name'], 'tbm.reference.model')

    def test_older_backend_without_exporter_stays_functional_and_untraced(self):
        source = Path(__file__).resolve().parents[1]/'backend/tbm_reference_mvp/private_tracing.py'
        spec = importlib.util.spec_from_file_location('isolated_tbm_tracing_adapter', source)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, {'app.private_tracing':None}):
            spec.loader.exec_module(module)
        self.assertFalse(module.AVAILABLE)
        @module.trace_stage('tbm.reference.input')
        def original(): return PRIVATE
        module.configure_from_env()
        self.assertEqual(original(), PRIVATE)
        module.shutdown()

