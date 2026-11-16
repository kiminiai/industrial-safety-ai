"""Isolated authenticated loopback llama.cpp client; never uses analyst prompts."""
import json
import os
from pathlib import Path
import httpx
from urllib.parse import urlsplit

class TBMModel:
    model='tbm-qwen'
    def __init__(self):
        self.model=os.environ.get('TBM_MVP_MODEL_ALIAS','tbm-qwen')
        self.endpoint=os.environ.get('TBM_MVP_MODEL_ENDPOINT','http://127.0.0.1:8052/v1/chat/completions')
        parts=urlsplit(self.endpoint)
        if parts.scheme!='http' or parts.hostname!='127.0.0.1' or parts.port not in (8052,8054) or parts.path!='/v1/chat/completions' or parts.query or parts.fragment or parts.username or parts.password:
            raise ValueError('Only the dedicated local TBM model ports are allowed')
    async def json_chat(self, system, context, schema):
        key=Path(os.environ['TBM_MVP_MODEL_KEY_FILE']).read_text(encoding='utf-8').strip()
        async with httpx.AsyncClient(timeout=180,trust_env=False,follow_redirects=False) as client:
            result=await client.post(self.endpoint,
                headers={'Authorization':'Bearer '+key},json={'model':self.model,'temperature':0,'max_tokens':600,
                'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(context,ensure_ascii=False)}],
                'response_format':{'type':'json_schema','json_schema':{'name':'tbm_result','strict':True,'schema':schema}}})
        result.raise_for_status()
        message=result.json()['choices'][0]
        if message['finish_reason']!='stop':raise ValueError('Truncated model response')
        return message['message']['content']
