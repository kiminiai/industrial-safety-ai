"""Download official Qwen 7B GGUF shards for isolated local TBM verification only."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import httpx

ROOT=Path(__file__).parent/'.runtime'/'qwen-7b'
FILES={
 'qwen2.5-7b-instruct-q4_k_m-00001-of-00002.gguf':(3993201344,'dfce12e3862a5283ccfb88221b48480e58745165de856439950d0f22590580db'),
 'qwen2.5-7b-instruct-q4_k_m-00002-of-00002.gguf':(689872288,'539cf93f78e887edea1c04e2d7d8cdaca9d01dae9c9025bcb8accbe29df3d72a')}

def main():
    ROOT.mkdir(parents=True,exist_ok=True)
    with httpx.Client(timeout=120,follow_redirects=True,trust_env=False) as client:
        metadata=client.get('https://huggingface.co/api/models/Qwen/Qwen2.5-7B-Instruct-GGUF')
        metadata.raise_for_status();revision=metadata.json()['sha']
        for name,(size,digest) in sorted(FILES.items(),key=lambda item:item[1][0]):
            target=ROOT/name
            if not target.exists():
                part=target.with_suffix('.part')
                url=f'https://huggingface.co/Qwen/Qwen2.5-7B-Instruct-GGUF/resolve/{revision}/{name}'
                chunk=4*1024*1024
                def fetch(start):
                    end=min(size-1,start+chunk-1)
                    for attempt in range(3):
                        try:
                            r=client.get(url,params={'part':start},headers={'Range':f'bytes={start}-{end}'})
                            r.raise_for_status()
                            if r.status_code!=206 or r.headers.get('content-range')!=f'bytes {start}-{end}/{size}' or len(r.content)!=end-start+1:
                                raise ValueError('Unexpected model byte range')
                            return r.content
                        except (httpx.HTTPError,ValueError):
                            if attempt==2:raise
                resume=(part.stat().st_size//chunk)*chunk if part.exists() else 0
                if resume>size:raise ValueError('Invalid partial model size')
                with ThreadPoolExecutor(max_workers=8) as pool, part.open('r+b' if part.exists() else 'wb') as out:
                    out.truncate(resume);out.seek(resume)
                    # Bounded batches prevent completed responses accumulating gigabytes.
                    for batch in range(resume,size,chunk*16):
                        for block in pool.map(fetch,range(batch,min(size,batch+chunk*16),chunk)):out.write(block)
                        out.flush()
                        print(name+' '+str(out.tell())+'/'+str(size),flush=True)
                if part.stat().st_size!=size:raise ValueError('Model size mismatch')
                with part.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
                if actual!=digest:raise ValueError('Model hash mismatch')
                part.replace(target)
            with target.open('rb') as f:actual=hashlib.file_digest(f,'sha256').hexdigest()
            if target.stat().st_size!=size or actual!=digest:raise ValueError('Existing model hash mismatch')
            print('Verified '+name,flush=True)
        (ROOT/'receipt.json').write_text(json.dumps({'repository':'Qwen/Qwen2.5-7B-Instruct-GGUF','revision':revision,'files':FILES},indent=2),encoding='utf-8')

if __name__=='__main__':main()
