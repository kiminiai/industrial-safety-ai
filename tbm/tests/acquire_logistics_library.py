"""Acquire official originals locally; publish receipts, never unreviewed full text.

Run with the project Python environment. Failed/scanned downloads remain explicit.
This inventory is not an assertion of exhaustive coverage or current legal advice.
"""
import hashlib
import io
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
from pypdf import PdfReader

DATA = Path(__file__).resolve().parents[1] / 'data' / 'knowledge'
SOURCES = [
    ('warehouse-manual', '물류창고 안전관리 매뉴얼',
     'https://www.nlic.go.kr/nlic/file_upload/menual.pdf',
     ['도크', '컨베이어', '화물승강기', '랙', '지게차', '롤테이너', '대차', '무인운반차', '전기', '작업안전']),
    ('warehouse-fire-2021', '물류창고 화재안전 관리 매뉴얼',
     'https://www.nlic.go.kr/nlic/download.action?DIV=bbs&DOC_ID=5889&DOC_SEQ=0&SEQ=0',
     ['화재예방', '피난', '비상대응', '소방설비']),
    ('fire-explosion-2026', '여름철 화재폭발사고 안전수칙',
     'https://www.moel.go.kr/local/seoulgangnam/common/downloadFile.do?bbs_id=LOCAL1&bbs_seq=20260700714&file_seq=20260701228',
     ['화재', '폭발', '용접', '위험물']),
    ('heat-prevention-2026', '폭염으로 인한 온열질환 예방수칙',
     'https://www.moel.go.kr/local/seoulgangnam/common/downloadFile.do?bbs_id=LOCAL1&bbs_seq=20260700714&file_seq=20260701229',
     ['폭염', '온열질환', '휴식', '응급조치']),
    ('heat-cases-2026', '업종별 온열질환 주요사례',
     'https://www.moel.go.kr/local/seoulgangnam/common/downloadFile.do?bbs_id=LOCAL1&bbs_seq=20260700714&file_seq=20260701230',
     ['온열질환', '사고사례']),
]


def usable_page(text):
    """Nonempty text is not enough: damaged PDF encodings often return other scripts."""
    letters = re.findall(r'[^\W\d_]', text, re.UNICODE)
    hangul = re.findall(r'[가-힣]', text)
    broken = re.findall(r'[\u0590-\u0dff\x00-\x08\x0e-\x1f]', text)
    return len(hangul) >= 12 and len(hangul) / max(len(letters), 1) >= .45 and len(broken) / max(len(text), 1) < .02


def acquire(destination=DATA):
    raw = destination / 'raw' / 'logistics-library'
    raw.mkdir(parents=True, exist_ok=True)
    receipts = []
    with httpx.Client(timeout=90, trust_env=False, follow_redirects=True) as client:
        for key, title, url, topics in SOURCES:
            receipt = dict(id=key, title=title, source_url=url, topics=topics,
                           generation_allowed=False, rights_review='pending',
                           collected_at=datetime.now(timezone.utc).isoformat())
            try:
                target = raw / (key + '.pdf')
                if target.exists():
                    body = target.read_bytes()
                else:
                    with client.stream('GET', url) as response:
                        response.raise_for_status()
                        data = bytearray()
                        for block in response.iter_bytes():
                            data.extend(block)
                            if len(data) > 40_000_000:
                                raise ValueError('Source exceeds 40 MB acquisition limit')
                    body = bytes(data)
                if not body.startswith(b'%PDF'):
                    raise ValueError('Official endpoint did not return a PDF')
                reader = PdfReader(io.BytesIO(body))
                pages = [page.extract_text() or '' for page in reader.pages]
                usable = [i + 1 for i, page in enumerate(pages) if usable_page(page)]
                target.write_bytes(body)
                (raw / (key + '.pages.json')).write_text(json.dumps(pages, ensure_ascii=False), encoding='utf-8')
                receipt.update(status='downloaded_text' if len(usable) == sum(bool(p.strip()) for p in pages) else
                               'downloaded_partial_text' if usable else 'downloaded_needs_ocr',
                               pdf_sha256=hashlib.sha256(body).hexdigest(), bytes=len(body), pages=len(pages),
                               text_pages=sum(bool(p.strip()) for p in pages), usable_text_pages=usable,
                               local_file=str(target.relative_to(destination)))
            except Exception as exc:
                receipt.update(status='acquisition_failed', error=str(exc)[:240])
            receipts.append(receipt)
    manifest = dict(scope='Selected official logistics safety documents; not exhaustive',
                    originals_stay_local=True, sources=receipts)
    (destination / 'logistics-acquisition.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps([{k: r.get(k) for k in ('id', 'status', 'pages', 'text_pages', 'error')} for r in receipts], ensure_ascii=False))
    return manifest


if __name__ == '__main__':
    acquire()
