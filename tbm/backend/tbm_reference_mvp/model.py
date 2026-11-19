from .private_tracing import trace_stage
"""Isolated authenticated loopback llama.cpp client; never uses analyst prompts."""
import json
import os
from pathlib import Path
import httpx
from urllib.parse import urlsplit

def trace_response(model,context,content):
    trace=os.environ.get('TBM_MVP_TRACE_DIR')
    if not trace:return
    import uuid
    root=Path(trace).resolve();tbm=Path(__file__).resolve().parents[2]
    if not root.is_relative_to(tbm):raise ValueError('Trace output must remain under tbm')
    root.mkdir(parents=True,exist_ok=True)
    (root/(uuid.uuid4().hex+'.json')).write_text(json.dumps({'task':context.get('task'),
        'model':model,'context':context,'content':content},ensure_ascii=False,indent=2),encoding='utf-8')

class TBMModel:
    model='tbm-qwen'
    def __init__(self):
        self.model=os.environ.get('TBM_MVP_MODEL_ALIAS','tbm-qwen')
        self.endpoint=os.environ.get('TBM_MVP_MODEL_ENDPOINT','http://127.0.0.1:8052/v1/chat/completions')
        parts=urlsplit(self.endpoint)
        if parts.scheme!='http' or parts.hostname!='127.0.0.1' or parts.port not in (8052,8054) or parts.path!='/v1/chat/completions' or parts.query or parts.fragment or parts.username or parts.password:
            raise ValueError('Only the dedicated local TBM model ports are allowed')
    @trace_stage("tbm.reference.model")
    async def json_chat(self, system, context, schema):
        key=Path(os.environ['TBM_MVP_MODEL_KEY_FILE']).read_text(encoding='utf-8').strip()
        short_question = set(schema.get('properties',{})) == {'question'}
        async with httpx.AsyncClient(timeout=300,trust_env=False,follow_redirects=False) as client:
            result=await client.post(self.endpoint,
                headers={'Authorization':'Bearer '+key},json={'model':self.model,'temperature':0,'max_tokens':192 if short_question else 2400,
                'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(context,ensure_ascii=False)}],
                'response_format':{'type':'json_schema','json_schema':{'name':'tbm_result','strict':True,'schema':schema}}})
        result.raise_for_status()
        message=result.json()['choices'][0]
        trace_response(self.model,context,message['message']['content'])
        if message['finish_reason']!='stop':raise ValueError('Truncated model response')
        return message['message']['content']

class LocalOllamaModel:
    """Approved local-only alternative; no external API or new model download."""
    def __init__(self):
        self.model=os.environ.get('TBM_MVP_OLLAMA_MODEL','qwen2.5:7b')
        self.endpoint=os.environ.get('TBM_MVP_OLLAMA_ENDPOINT','http://127.0.0.1:18001/api/chat')
        parts=urlsplit(self.endpoint)
        if (parts.scheme!='http' or parts.hostname!='127.0.0.1' or parts.port not in (18001,11434)
            or parts.path!='/api/chat' or parts.query or parts.fragment or parts.username or parts.password):
            raise ValueError('Dedicated local Ollama endpoint required')
    @trace_stage("tbm.reference.model")
    async def json_chat(self,system,context,schema):
        async with httpx.AsyncClient(timeout=240,trust_env=False,follow_redirects=False) as client:
            result=await client.post(self.endpoint,json={'model':self.model,'stream':False,'format':schema,
                'options':{'temperature':0,'num_predict':2400,'num_ctx':8192},
                'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(context,ensure_ascii=False)}]})
        result.raise_for_status();data=result.json()
        if data.get('done_reason')=='length':raise ValueError('Truncated local model response')
        content=data['message']['content']
        trace=os.environ.get('TBM_MVP_TRACE_DIR')
        if trace:
            import uuid
            root=Path(trace).resolve();tbm=Path(__file__).resolve().parents[2]
            if not root.is_relative_to(tbm):raise ValueError('Trace output must remain under tbm')
            root.mkdir(parents=True,exist_ok=True)
            (root/(uuid.uuid4().hex+'.json')).write_text(json.dumps({'task':context.get('task'),
                'model':self.model,'context':context,'content':content,'done_reason':data.get('done_reason')},ensure_ascii=False,indent=2),encoding='utf-8')
        return content

def configured_model():
    return TBMModel() if os.environ.get('TBM_MVP_MODEL_KEY_FILE') else LocalOllamaModel()
