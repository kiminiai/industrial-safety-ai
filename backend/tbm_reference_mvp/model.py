"""Isolated authenticated loopback llama.cpp client; never uses analyst prompts."""
import json
import os
from pathlib import Path
import httpx

class TBMModel:
    model='tbm-qwen'
    async def json_chat(self, system, context, schema):
        key=Path(os.environ['TBM_MVP_MODEL_KEY_FILE']).read_text(encoding='utf-8').strip()
        async with httpx.AsyncClient(timeout=180,trust_env=False,follow_redirects=False) as client:
            result=await client.post('http://127.0.0.1:8052/v1/chat/completions',
                headers={'Authorization':'Bearer '+key},json={'model':self.model,'temperature':0,'max_tokens':600,
                'messages':[{'role':'system','content':system},{'role':'user','content':json.dumps(context,ensure_ascii=False)}],
                'response_format':{'type':'json_schema','json_schema':{'name':'tbm_result','strict':True,'schema':schema}}})
        result.raise_for_status()
        message=result.json()['choices'][0]
        if message['finish_reason']!='stop':raise ValueError('Truncated model response')
        return message['message']['content']
