"""Fetch only the fixed reviewed official sources; verify bytes and reuse notice."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import httpx
from pypdf import PdfReader
from .prepare import prepare

def acquire(destination):
    destination=Path(destination)
    destination.mkdir(parents=True,exist_ok=True)
    manifest=json.loads(Path(__file__).with_name('sources.json').read_text(encoding='utf-8'))
    with httpx.Client(timeout=45,trust_env=False,follow_redirects=False) as client:
        for source in manifest:
            article=client.get('https://www.korea.kr/briefing/pressReleaseView.do',params={'newsId':source['id']})
            article.raise_for_status()
            if '제1유형' not in article.text or '텍스트' not in article.text:
                raise ValueError('Text-only KOGL1 notice requires review')
            with client.stream('GET','https://www.korea.kr/common/download.do',params={'fileId':source['file_id'],'tblKey':'GMN'}) as response:
                response.raise_for_status();data=bytearray()
                for part in response.iter_bytes():
                    data.extend(part)
                    if len(data)>10_000_000:raise ValueError('Source too large')
            if not data.startswith(b'%PDF') or hashlib.sha256(data).hexdigest()!=source['sha256']:
                raise ValueError('Official source changed; review before ingest')
            pdf=destination/(source['id']+'.pdf');pdf.write_bytes(data)
            (destination/(source['id']+'.html')).write_text(article.text,encoding='utf-8')
            pages=[page.extract_text() for page in PdfReader(pdf).pages]
            (destination/(source['id']+'.pages.json')).write_text(json.dumps(pages,ensure_ascii=False),encoding='utf-8')
    rows=prepare(destination)
    (destination/'acquisition.json').write_text(json.dumps({'acquired_at':datetime.now(timezone.utc).isoformat(),'sources':manifest,'passages':len(rows)},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Verified official documents:',len(manifest),'passages:',len(rows))

if __name__=='__main__':
    import sys
    acquire(sys.argv[1])
