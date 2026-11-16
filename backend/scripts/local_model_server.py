"""Explicit CPU-only development model server. Downloads nothing and binds loopback."""
import json
import os
import threading
import sys
from pathlib import Path
from contextlib import asynccontextmanager
from typing import Literal
import torch
from transformers import AutoTokenizer, AutoModelForCausalLM
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.local_model_protocol import generation_context, normalize_content, normalize_suggestions, normalize_format

MODEL_PATH=Path(os.environ['LOCAL_MODEL_PATH']).resolve()
torch.set_num_threads(8)
tokenizer=None
model=None
lock=threading.Lock()

@asynccontextmanager
async def lifespan(app):
    global tokenizer,model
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
    model: Literal['qwen-local-dev']
    messages: list[Message]=Field(min_length=2,max_length=2)
    temperature: float=0
    max_tokens: int=Field(default=512,ge=1,le=1500)
    stream: Literal[False]=False
    response_format: dict

@app.get('/health')
def health():return {'status':'ok' if model is not None else 'loading','model':'Qwen2.5-1.5B-Instruct','device':'cpu','external_forwarding':False}

@app.get('/v1/models')
def models():
    if model is None:raise HTTPException(503,'Model is loading')
    return {'object':'list','data':[{'id':'qwen-local-dev','object':'model','owned_by':'local'}]}

@app.post('/v1/chat/completions')
def chat(request:Chat):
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
        prompt=tokenizer.apply_chat_template(messages,tokenize=False,add_generation_prompt=True)
        inputs=tokenizer(prompt,return_tensors='pt')
        if inputs.input_ids.shape[1]>7000:raise HTTPException(413,'Model context too long')
        with torch.inference_mode():
            output=model.generate(**inputs,max_new_tokens=request.max_tokens,do_sample=False,
                                  pad_token_id=tokenizer.eos_token_id)
        generated=output[0,inputs.input_ids.shape[1]:]
        content=tokenizer.decode(generated,skip_special_tokens=True)
        stopped=generated[-1].item()==tokenizer.eos_token_id
        if stopped:
            try:
                if task == 'tbm_format':
                    content = normalize_format(content)
                elif task == 'draft':
                    content = normalize_content(content, source)
                else:
                    content = normalize_suggestions(content, source)
            except ValueError:raise HTTPException(502,'Invalid model JSON or citation; no draft returned')
        return {'model':'qwen-local-dev','choices':[{'finish_reason':'stop' if stopped else 'length',
                  'message':{'role':'assistant','content':content}}],
                'usage':{'prompt_tokens':inputs.input_ids.shape[1],'completion_tokens':len(generated)}}
    finally:lock.release()

if __name__=='__main__':
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=8001,access_log=False)
