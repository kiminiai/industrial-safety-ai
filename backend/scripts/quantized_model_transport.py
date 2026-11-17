"""Loopback-only transport preserving the model gateway prompts and validators."""
import httpx
import copy
import re
from app.providers import validated_loopback_endpoint


def selected_schema(schema,passages):
    groups={}
    for passage in passages:
        match=re.search(r'(?:^|\n)유해·위험요인: (.*?)(?=\n(?:사고 유형|현재 안전조치|추가 위험감소 대책):|\Z)',passage['text'],re.S)
        if not match:return None
        group=groups.setdefault(' '.join(match[1].split()),{'hazard':match[1].strip(),'ids':[]})
        group['ids'].append(passage['chunk_id'])
    if not groups:return None
    # Enforce separate selected sources during decoding, not by inventing any
    # missing hazard or measure after generation. Full validators still run.
    candidate=schema['$defs']['GroundedCandidate']
    variants=[]
    for group in groups.values():
        ids=group['ids']
        item=copy.deepcopy(candidate)
        item['properties']['hazard']={'type':'string','const':group['hazard']}
        item['properties']['citation_chunk_ids']={'type':'array','minItems':1,'maxItems':len(ids),'items':{'type':'string','enum':ids}}
        def loosen_strings(value):
            if isinstance(value,dict):
                for key in ('minLength','maxLength','pattern'):value.pop(key,None)
                for child in value.values():loosen_strings(child)
            elif isinstance(value,list):
                for child in value:loosen_strings(child)
        loosen_strings(item);variants.append(item)
    return {'type':'object','additionalProperties':False,'required':['candidates'],'properties':{
        'candidates':{'anyOf':[{'type':'array','prefixItems':variants,'minItems':len(variants),'maxItems':len(variants)},
                               {'type':'array','maxItems':0}]}}}


def generate(request,messages,base_url,*,transport=None,output_schema=None,reference_passages=()):
    endpoint=validated_loopback_endpoint(base_url)
    root=endpoint.removesuffix('/v1/chat/completions')
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=180,transport=transport) as client:
        response=client.post(root+'/apply-template',json={'messages':messages,'add_generation_prompt':True})
        response.raise_for_status();prompt=response.json()['prompt']
        if not isinstance(prompt,str) or len(prompt)>200000:raise ValueError('Invalid model prompt')
        response=client.post(root+'/tokenize',json={'content':prompt,'add_special':False})
        response.raise_for_status();tokens=response.json()['tokens']
        if not isinstance(tokens,list):raise ValueError('Invalid token count')
        if len(tokens)>7000:raise OverflowError('Model context too long')
        payload={**request,'messages':messages}
        if output_schema is not None:
            selected=selected_schema(output_schema,reference_passages)
            if selected:payload['response_format']={'type':'json_schema','json_schema':{'name':'selected_evidence_v1','schema':selected}}
        response=client.post(endpoint,json=payload)
        response.raise_for_status()
        if len(response.content)>1024*1024:raise ValueError('Model output too large')
        result=response.json();choice=result['choices'][0];message=choice['message']
        if message.get('tool_calls') or message.get('function_call'):raise ValueError('Tool calls not allowed')
        content=message['content']
        if not isinstance(content,str) or not content.strip():raise ValueError('Missing generated text')
        usage=result['usage']
        return content,choice['finish_reason']=='stop',usage['prompt_tokens'],usage['completion_tokens']
