"""Explicit CPU-only development model server. Downloads nothing and binds loopback."""
import json
import os
import threading
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.local_model_protocol import generation_context, normalize_content, normalize_suggestions, normalize_format

MODEL_PATH=Path(os.environ['LOCAL_MODEL_PATH']).resolve()
ENGINE=os.environ.get('LOCAL_MODEL_ENGINE','transformers')
ALIAS=os.environ.get('LOCAL_MODEL_ALIAS','qwen-local-dev')
if ENGINE not in ('transformers','llama_cpp'):raise ValueError('Unknown local model engine')
tokenizer=None
model=None
lock=threading.Lock()

@asynccontextmanager
async def lifespan(app):
    global tokenizer,model
    if ENGINE=='llama_cpp':
        import httpx
        from app.providers import validated_loopback_endpoint
        base=os.environ['LOCAL_MODEL_QUANTIZED_BASE_URL']
        validated_loopback_endpoint(base)
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=10) as client:
            response=client.get(base.rstrip('/')+'/models');response.raise_for_status()
            if ALIAS not in {row['id'] for row in response.json()['data']}:raise ValueError('Quantized model alias mismatch')
        model=True
    else:
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM
        torch.set_num_threads(8)
        tokenizer=AutoTokenizer.from_pretrained(MODEL_PATH,local_files_only=True,trust_remote_code=False)
        model=AutoModelForCausalLM.from_pretrained(MODEL_PATH,local_files_only=True,trust_remote_code=False,
                                                 use_safetensors=True,torch_dtype=torch.float32).eval()
    yield

app=FastAPI(lifespan=lifespan)
class Message(BaseModel):
    model_config=ConfigDict(extra='forbid')
    role: Literal['system','user']
    content: str=Field(max_length=70000)
class Chat(BaseModel):
    model_config=ConfigDict(extra='forbid')
    model: str=Field(min_length=1,max_length=180)
    messages: list[Message]=Field(min_length=2,max_length=2)
    temperature: float=0
    max_tokens: int=Field(default=512,ge=1,le=1500)
    stream: Literal[False]=False
    response_format: dict

@app.get('/health')
def health():return {'status':'ok' if model is not None else 'loading','model':'Qwen2.5-1.5B-Instruct','device':'cpu','runtime':ENGINE,'alias':ALIAS,'external_forwarding':False}

@app.get('/v1/models')
def models():
    if model is None:raise HTTPException(503,'Model is loading')
    return {'object':'list','data':[{'id':ALIAS,'object':'model','owned_by':'local'}]}

@app.post('/v1/chat/completions')
def chat(request:Chat):
    if request.model!=ALIAS:raise HTTPException(422,'Unexpected model alias')
    if not lock.acquire(blocking=False):raise HTTPException(429,'Model busy')
    try:
        if [m.role for m in request.messages]!=['system','user']:raise HTTPException(422,'Expected system then user')
        system=request.messages[0].content
        if '\nJSON Schema:\n' not in system:raise HTTPException(422,'Explicit JSON schema required')
        try:
            schema=json.loads(system.split('\nJSON Schema:\n',1)[1])
            context=json.loads(request.messages[1].content)
            task, source = generation_context(context)
        except (ValueError,KeyError,TypeError):raise HTTPException(422,'Invalid source context')
        messages=[m.model_dump() for m in request.messages]
        if task == 'draft':
            messages[0]['content']+='\nReturn compact JSON. Do not collapse distinct selected hazards into one because of a candidate-count limit. Use only the given citation IDs. Do not emit markdown or invent measures. If evidence is insufficient, return {"candidates":[]}.'
        elif task == 'tbm_format':
            messages[0]['content']+='\nReturn only a JSON object with the requested actions. No markdown.'
        else:
            messages[0]['content']+='\nReturn compact JSON with proposals only. Each quote must be copied exactly from the user message.'
        if ENGINE=='llama_cpp':
            from scripts.quantized_model_transport import generate
            import httpx
            try:
                content,stopped,prompt_tokens,completion_tokens=generate(request.model_dump(),messages,os.environ['LOCAL_MODEL_QUANTIZED_BASE_URL'],
                    output_schema=schema if task=='draft' else None,reference_passages=context.get('reference_passages',[]))
            except OverflowError:raise HTTPException(413,'Model context too long')
            except httpx.TimeoutException:raise HTTPException(504,'Local model timeout')
            except httpx.HTTPStatusError as exc:raise HTTPException(429 if exc.response.status_code==429 else 502,'Local model unavailable')
            except (httpx.HTTPError,ValueError,KeyError,TypeError,IndexError):raise HTTPException(502,'Invalid local model response')
        else:
            import torch
            prompt=tokenizer.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
            inputs=tokenizer(prompt,return_tensors='pt')
            if inputs.input_ids.shape[1]>7000:raise HTTPException(413,'Model context too long')
            with torch.inference_mode():
                output=model.generate(**inputs,max_new_tokens=request.max_tokens,do_sample=False,
                                      pad_token_id=tokenizer.eos_token_id)
            generated=output[0,inputs.input_ids.shape[1]:]
            content=tokenizer.decode(generated,skip_special_tokens=True)
            stopped=generated[-1].item()==tokenizer.eos_token_id
            prompt_tokens=inputs.input_ids.shape[1];completion_tokens=len(generated)
        if stopped:
            try:
                if task == 'tbm_format':
                    content = normalize_format(content)
                elif task == 'draft':
                    content = normalize_content(content, source)
                else:
                    content = normalize_suggestions(content, source)
            except ValueError:raise HTTPException(502,'Invalid model JSON or citation; no draft returned')
        return {'model':ALIAS,'choices':[{'finish_reason':'stop' if stopped else 'length',
                  'message':{'role':'assistant','content':content}}],
                'usage':{'prompt_tokens':prompt_tokens,'completion_tokens':completion_tokens}}
    finally:lock.release()

if __name__=='__main__':
    import uvicorn
    port=int(os.environ.get('LOCAL_MODEL_PORT','8001'))
    if not 1024<=port<=65535:raise ValueError('Use an unprivileged local model port')
    uvicorn.run(app,host='127.0.0.1',port=port,access_log=False)
