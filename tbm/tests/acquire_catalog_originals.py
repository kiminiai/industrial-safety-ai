"""Audit every unique original in the TBM resource list, without following page links.

Original bytes stay local. An HTML error at a PDF endpoint is not a collected PDF.
Existing verified originals are reused rather than counted as new downloads.
"""
import hashlib
import json
import subprocess
import uuid
import io
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urldefrag,urlsplit,urlencode,urljoin
import httpx
from pypdf import PdfReader

DATA=Path(__file__).resolve().parents[1]/'data'/'knowledge'
ALLOWED={'www.nlic.go.kr','www.kosha.or.kr','www.nise.go.kr','www.moel.go.kr','www.korea.kr','law.go.kr','www.law.go.kr'}


def main():
    resources=json.loads((DATA/'logistics_resources.json').read_text(encoding='utf-8'))
    link_count=len(resources)
    corpus=json.loads((DATA/'corpus.json').read_text(encoding='utf-8'))
    resources += [{'id':'corpus-'+r['document_id'],'url':r['source_url']} for r in {r['document_id']:r for r in corpus}.values()]
    attachments=json.loads((DATA.parents[1]/'backend/tbm_reference_mvp/sources.json').read_text(encoding='utf-8'))
    resources += [{'id':'attachment-'+r['id'],'url':'https://www.korea.kr/common/download.do?'+urlencode({'fileId':r['file_id'],'tblKey':'GMN'})} for r in attachments]
    acquired=json.loads((DATA/'logistics-acquisition.json').read_text(encoding='utf-8'))['sources']
    known={urldefrag(r['source_url'])[0]:r for r in acquired if r.get('pdf_sha256')}
    urls={}
    for row in resources:
        base=urldefrag(row['url'])[0]
        urls.setdefault(base,[]).append(row['id'])
    raw=DATA/'raw'/'catalog';raw.mkdir(parents=True,exist_ok=True)
    receipts=[]
    with httpx.Client(timeout=40,trust_env=False,follow_redirects=False) as client:
        for url,ids in urls.items():
            parts=urlsplit(url)
            receipt=dict(source_url=url,resource_ids=ids,collected_at=datetime.now(timezone.utc).isoformat(),generation_allowed=False)
            if parts.scheme!='https' or parts.hostname not in ALLOWED:
                receipt.update(status='outside_explicit_allowlist');receipts.append(receipt);continue
            if url in known and (DATA/known[url]['local_file']).is_file():
                receipt.update(status='existing_verified_pdf',raw_sha256=known[url]['pdf_sha256'],
                               local_file=known[url]['local_file'],pages=known[url]['pages'])
                receipts.append(receipt);continue
            try:
                current=url
                for _ in range(5):
                    with client.stream('GET',current) as response:
                        if response.is_redirect:
                            current=urljoin(current,response.headers['location'])
                            target_parts=urlsplit(current)
                            if target_parts.scheme!='https' or target_parts.hostname not in ALLOWED:
                                raise ValueError('Redirect outside explicit official host allowlist')
                            continue
                        response.raise_for_status();body=bytearray()
                        for chunk in response.iter_bytes():
                            body.extend(chunk)
                            if len(body)>40_000_000:raise ValueError('Source exceeds 40 MB limit')
                        break
                else:raise ValueError('Too many redirects')
                body=bytes(body);digest=hashlib.sha256(body).hexdigest()
                pdf=body.startswith(b'%PDF')
                expected_hwp='file_ext=hwp' in url or parts.path.endswith('.hwp')
                hwp=body.startswith(bytes.fromhex('D0CF11E0A1B11AE1'))
                expected_pdf=not expected_hwp and ('mode=download' in url or 'downloadFile.do' in url or '/common/download.do' in url or parts.path.endswith('.pdf'))
                if (expected_pdf and not pdf) or (expected_hwp and not hwp):
                    receipt.update(status='non_pdf_response',http_status=response.status_code,raw_sha256=digest)
                else:
                    suffix='.pdf' if pdf else '.hwp' if hwp else '.html'
                    target=raw/(digest+suffix);target.write_bytes(body)
                    text=body.decode('utf-8',errors='replace') if not (pdf or hwp) else ''
                    rejected=not (pdf or hwp) and any(term in text.lower() for term in ('access denied','request rejected','request blocked','접근이 차단','forbidden'))
                    receipt.update(status='access_error_html' if rejected else 'downloaded_pdf' if pdf else 'downloaded_hwp' if hwp else 'downloaded_html_unreviewed',
                                   http_status=response.status_code,raw_sha256=digest,bytes=len(body),local_file=str(target.relative_to(DATA)))
                    if pdf:receipt['pages']=len(PdfReader(io.BytesIO(body)).pages)
            except Exception as exc:
                receipt.update(status='acquisition_failed',error=str(exc)[:200])
                # Schannel can negotiate this official host when OpenSSL cannot.
                # Keep normal certificate/revocation checks; never use --insecure.
                if isinstance(exc,httpx.ConnectError) and parts.hostname=='www.nise.go.kr':
                    temporary=raw/(uuid.uuid4().hex+'.html')
                    try:
                        result=subprocess.run(['curl.exe','--fail','--proto','=https','--max-time','30',
                            '--max-filesize','40000000','--silent','--show-error','--write-out','%{http_code}',
                            '--output',str(temporary),url],capture_output=True,timeout=35,check=True)
                        if result.stdout.strip()!=b'200':raise ValueError('Native TLS fetch did not return HTTP 200')
                        body=temporary.read_bytes();digest=hashlib.sha256(body).hexdigest()
                        target=raw/(digest+'.html')
                        if not target.exists():temporary.replace(target)
                        else:temporary.unlink()
                        receipt.update(status='downloaded_html_unreviewed',http_status=200,raw_sha256=digest,
                            bytes=len(body),local_file=str(target.relative_to(DATA)),transport='Windows Schannel, normal certificate checks')
                        receipt.pop('error',None)
                    except Exception as fallback:
                        receipt['native_tls_error']=str(fallback)[:200]
            receipts.append(receipt)
    report=dict(resource_links=link_count,audited_entries=len(resources),unique_original_urls=len(urls),exhaustive=False,
                scope='Every unique original URL in the current TBM catalog, not every logistics publication',sources=receipts)
    (DATA/'catalog-acquisition.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    catalog=json.loads((DATA/'catalog.json').read_text(encoding='utf-8'))
    catalog['catalog_acquisition_manifest']='catalog-acquisition.json'
    (DATA/'catalog.json').write_text(json.dumps(catalog,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'links':link_count,'unique_originals':len(urls),'results':[(r['resource_ids'],r['status']) for r in receipts]},ensure_ascii=False))


if __name__=='__main__':main()
