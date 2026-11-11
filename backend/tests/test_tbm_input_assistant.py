import json
import pytest
from fastapi.testclient import TestClient
from app.db import Database
from app.main import create_app
from app.tbm_schema import initialize
from app.tbm_assistant import LABELS
from scripts.local_model_protocol import generation_context, normalize_suggestions


def test_cpu_runner_distinguishes_tbm_input_from_risk_evidence():
    assert generation_context({'message':'비가 옵니다.', 'field_labels':LABELS}) == ('tbm', '비가 옵니다.')
    assert generation_context({'reference_passages':[{'chunk_id':'a'}]}) == ('draft', {'a'})
    with pytest.raises(ValueError):
        generation_context({'message':'비가 옵니다.'})
    with pytest.raises(ValueError):
        normalize_suggestions('{"proposals":[{"field":"weather","quote":"폭설"}]}', '비가 옵니다.')


def test_tbm_message_only_suggests_verbatim_fields_and_does_not_save(tmp_path,monkeypatch):
    monkeypatch.setenv('TBM_PREPARATION_ENABLED','1')
    database=Database.for_test(tmp_path/'tbm.db')
    database.initialize()
    initialize(database)
    class LocalProvider:
        local_only=True
        async def json_chat(self,system,context,schema):
            return json.dumps({'proposals':[{'field':'weather','quote':'비가 옵니다.'},
                {'field':'changes','quote':'현장 변경사항 없음'}]})
    key='test-local-tbm-project-access-1234567890'
    try:
        with TestClient(create_app(database=database,api_key=key,draft_provider=LocalProvider()),headers={'X-Project-Key':key}) as client:
            result=client.post('/api/v1/tbm/assistant',json={'message':'비가 옵니다.'})
            assert result.status_code==200
            assert result.json()['proposals']==[{'field':'weather','text':'비가 옵니다.','label':'날씨'}]
            assert result.json()['saved'] is False
            assert client.get('/api/v1/tbm/preparations').json()['total']==0
    finally:
        database.close()
