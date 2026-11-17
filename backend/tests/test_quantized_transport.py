import json
import httpx
import pytest
from scripts.quantized_model_transport import generate


@pytest.mark.parametrize('fault',['none','length','too_long','tool','bad_content','upstream'])
def test_quantized_transport_preserves_messages_and_bounds_context(fault):
    calls=[];messages=[{'role':'system','content':'unchanged prompt'},{'role':'user','content':'synthetic work'}]
    request={'model':'synthetic-model','max_tokens':600,'temperature':0,'response_format':{'type':'json_object'},'stream':False}
    def handle(r):
        calls.append(r.url.path)
        body=json.loads(r.content)
        if r.url.path=='/apply-template':
            assert body['messages']==messages;return httpx.Response(200,json={'prompt':'rendered prompt'})
        if r.url.path=='/tokenize':return httpx.Response(200,json={'tokens':[1]*(7001 if fault=='too_long' else 20)})
        assert body=={**request,'messages':messages}
        if fault=='upstream':return httpx.Response(503,text='private upstream detail')
        message={'content':'' if fault=='bad_content' else '{"candidates":[]}'}
        if fault=='tool':message['tool_calls']=[{'id':'unapproved'}]
        return httpx.Response(200,json={'choices':[{'finish_reason':'length' if fault=='length' else 'stop','message':message}],
                                       'usage':{'prompt_tokens':20,'completion_tokens':10}})
    transport=httpx.MockTransport(handle)
    if fault in ('tool','bad_content'):
        with pytest.raises(ValueError):generate(request,messages,'http://127.0.0.1:8062/v1',transport=transport)
    elif fault=='too_long':
        with pytest.raises(OverflowError):generate(request,messages,'http://127.0.0.1:8062/v1',transport=transport)
        assert calls==['/apply-template','/tokenize']
    elif fault=='upstream':
        with pytest.raises(httpx.HTTPStatusError):generate(request,messages,'http://127.0.0.1:8062/v1',transport=transport)
    else:
        content,stopped,prompt_tokens,completion_tokens=generate(request,messages,'http://127.0.0.1:8062/v1',transport=transport)
        assert stopped is (fault=='none') and prompt_tokens==20 and completion_tokens==10


@pytest.mark.parametrize('url',['https://example.com/v1','http://localhost:8062/v1','http://127.0.0.1:8062/v1?token=secret'])
def test_runtime_cannot_forward_to_unreviewed_destinations(url):
    with pytest.raises(ValueError):generate({},[],url)


def test_selected_sources_stay_separate_and_input_schema_is_unchanged():
    from app.models import GeneratedDraft
    from scripts.quantized_model_transport import selected_schema
    schema=GeneratedDraft.model_json_schema();before=json.dumps(schema,sort_keys=True)
    passages=[{'chunk_id':'a','text':'유해·위험요인: 합성 충돌\n사고 유형: 합성'},
              {'chunk_id':'b','text':'유해·위험요인: 합성 낙하\n현재 안전조치: 합성'},
              {'chunk_id':'c','text':'유해·위험요인: 합성  충돌\n사고 유형: 합성'}]
    alternatives=selected_schema(schema,passages)['properties']['candidates']['anyOf']
    result=alternatives[0]
    assert alternatives[1]=={'type':'array','maxItems':0} # Preserve model abstention.
    assert result['minItems']==result['maxItems']==2
    assert result['prefixItems'][0]['properties']['citation_chunk_ids']['items']['enum']==['a','c']
    assert result['prefixItems'][0]['properties']['hazard']['const']=='합성 충돌'
    assert result['prefixItems'][1]['properties']['citation_chunk_ids']['items']['enum']==['b']
    assert json.dumps(schema,sort_keys=True)==before
    assert selected_schema(schema,[{'chunk_id':'x','text':'unstructured public text'}]) is None
    single=selected_schema(schema,passages[:1])['properties']['candidates']['anyOf'][0]
    assert single['minItems']==single['maxItems']==1
    assert single['prefixItems'][0]['properties']['hazard']['const']=='합성 충돌'
