"""Resume the reviewed optional TBM integration without replacing live services."""
import hashlib
import os
from pathlib import Path
import re

import httpx
from pydantic import BaseModel,ConfigDict,Field


class ModelFile(BaseModel):
    model_config=ConfigDict(extra='forbid')
    path:str
    sha256:str=Field(pattern=r'^[0-9a-f]{64}$')


class IntegrationConfig(BaseModel):
    model_config=ConfigDict(extra='forbid')
    checkout_path:str
    checkout_commit:str=Field(pattern=r'^[0-9a-f]{40,64}$')
    private_config_file:str
    model_key_file:str
    model_executable:str
    model_files:list[ModelFile]=Field(min_length=1,max_length=8)
    model_alias:str=Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$')
    model_context_size:int=Field(strict=True,ge=512,le=32768)
    model_threads:int=Field(strict=True,ge=1,le=20)
    model_jinja:bool=Field(strict=True)
    expected_education_prompt:str=Field(min_length=1,max_length=120)
    expected_intake_prompt:str=Field(min_length=1,max_length=120)


def private_file(value):
    path=Path(value).resolve(strict=True)
    if not path.is_file() or any((p/'.git').exists() for p in path.parents):
        raise ValueError('Keep TBM credentials in regular files outside Git')
    return path


def reviewed_config(value,backend):
    from app.release import checkout_commit
    cfg=IntegrationConfig.model_validate(value)
    checkout=Path(cfg.checkout_path).resolve(strict=True)
    if (not (checkout/'run-integrated.py').is_file() or
            checkout_commit(checkout.parent)!=cfg.checkout_commit):
        raise ValueError('TBM integration checkout must match its reviewed clean commit')
    private_file(cfg.private_config_file);private_file(cfg.model_key_file)
    exe=Path(cfg.model_executable).resolve(strict=True)
    if not exe.is_file() or exe.name.lower()!='llama-server.exe':
        raise ValueError('Use the existing reviewed local llama-server executable')
    paths=[Path(item.path).resolve(strict=True) for item in cfg.model_files]
    if len(paths)!=len(set(paths)) or any(not p.is_file() for p in paths):
        raise ValueError('Model shards must be distinct regular files')
    match=re.fullmatch(r'(.+)-(\d{5})-of-(\d{5})\.gguf',paths[0].name)
    if match:
        base,number,total=match.groups();count=int(total)
        if count!=len(paths):raise ValueError('All split-model shards must be configured')
        expected=[paths[0].with_name(f'{base}-{i:05d}-of-{count:05d}.gguf') for i in range(1,count+1)]
        if number!='00001' or paths!=expected:raise ValueError('All split-model shards must be listed in order')
    elif len(paths)!=1 or paths[0].suffix.lower()!='.gguf':
        raise ValueError('Use one GGUF or its complete ordered shard set')
    return cfg


def model_ready(cfg):
    # The key is sent only to the existing local model; never log its contents.
    key=Path(cfg.model_key_file).read_text(encoding='utf-8-sig').strip()
    if not key or len(key)>4096 or any(c in key for c in '\r\n'):
        raise ValueError('Invalid private TBM model key file')
    try:
        with httpx.Client(trust_env=False,follow_redirects=False,timeout=3) as c:
            r=c.get('http://127.0.0.1:8054/v1/models',headers={'Authorization':'Bearer '+key})
            if r.status_code in (500,502,503,504):return False
            r.raise_for_status()
            if cfg.model_alias not in {d.get('id') for d in r.json().get('data',[])}:
                raise ValueError('Existing TBM model alias differs; leave that process running')
    except httpx.TransportError:return False
    return True


def ensure_model(cfg,backend,launch,listening,wait):
    child=None
    if not listening(8054):
        for shard in cfg.model_files:
            with Path(shard.path).open('rb') as stream:
                if hashlib.file_digest(stream,'sha256').hexdigest()!=shard.sha256:
                    raise ValueError('TBM model shard checksum differs; no model was started')
        command=[cfg.model_executable,'--model',cfg.model_files[0].path,'--host','127.0.0.1',
            '--port','8054','--alias',cfg.model_alias,'--ctx-size',str(cfg.model_context_size),
            '--threads',str(cfg.model_threads),'--parallel','1']
        if cfg.model_jinja:command.append('--jinja')
        child=launch('tbm-model',command,backend,{**os.environ,'HF_HUB_OFFLINE':'1','TRANSFORMERS_OFFLINE':'1'})
    wait('TBM local model',lambda:model_ready(cfg),child)


def gateway_command(cfg,paths,runtime):
    return [paths['backend_python'],'-X','utf8',str(Path(cfg.checkout_path)/'run-integrated.py'),
        '--backend',paths['backend_path'],'--team-config',str(runtime/'team-server.json'),
        '--private-config',cfg.private_config_file,'--model-key-file',cfg.model_key_file,'--port','8040']


def check_gateway(cfg):
    with httpx.Client(trust_env=False,follow_redirects=False,timeout=5) as c:
        r=c.get('http://127.0.0.1:8040/tbm/api/status');r.raise_for_status();status=r.json()
    if (status.get('database')!='mysql' or status.get('model')!=cfg.model_alias or
            status.get('education_prompt_version')!=cfg.expected_education_prompt or
            status.get('intake_prompt_version')!=cfg.expected_intake_prompt):
        raise ValueError('Existing gateway does not provide the configured TBM integration; leave it running')
    return True
