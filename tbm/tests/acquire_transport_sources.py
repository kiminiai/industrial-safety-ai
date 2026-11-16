"""Archive official transport guidance; source snapshots remain under tbm/."""
import sys,json,hashlib,re,zlib,struct,shutil
from pathlib import Path
from datetime import datetime,timezone
from html.parser import HTMLParser
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'.runtime/deps'))
import olefile
import httpx
DEST=HERE.parents[0]/'data'/'knowledge'
DEST.mkdir(parents=True,exist_ok=True)

class Text(HTMLParser):
    def __init__(self):super().__init__();self.parts=[];self.skip=0
    def handle_starttag(self,t,a):
        if t in ('script','style'):self.skip+=1
        if t in ('p','div','li','br'):self.parts.append('\n')
    def handle_endtag(self,t):
        if t in ('script','style'):self.skip=max(0,self.skip-1)
    def handle_data(self,d):
        if not self.skip:self.parts.append(d)

def hwp_text(data):
    import io
    with olefile.OleFileIO(io.BytesIO(data)) as ole:
        compressed=bool(struct.unpack_from('<I',ole.openstream('FileHeader').read(),36)[0]&1)
        parts=[]
        for name in sorted(ole.listdir()):
            if len(name)!=2 or name[0]!='BodyText':continue
            raw=ole.openstream(name).read()
            if compressed:raw=zlib.decompress(raw,-15)
            pos=0
            while pos+4<=len(raw):
                header=struct.unpack_from('<I',raw,pos)[0];pos+=4
                tag=header&1023;size=header>>20
                if size==4095:size=struct.unpack_from('<I',raw,pos)[0];pos+=4
                value=raw[pos:pos+size];pos+=size
                if tag==67:
                    text=value.decode('utf-16-le',errors='replace')
                    text=re.sub('[\x00-\x08\x0b-\x1f]','',text)
                    parts.append(text.strip())
        return '\n'.join(parts)

def main():
    manifest=[];rows=[]
    old=HERE/'.runtime/fresh-five/sources'
    for path in old.iterdir():
        if path.suffix in ('.pdf','.html') or path.name.endswith('.pages.json'):shutil.copyfile(path,DEST/path.name)
    rows.extend(json.loads((old/'corpus.json').read_text(encoding='utf-8')))
    with httpx.Client(timeout=45,trust_env=False,follow_redirects=True) as client:
        url='https://www.moel.go.kr/common/downloadFile.do?file_seq=20200101160&bbs_seq=20200100734&bbs_id=19&file_ext=hwp'
        r=client.get(url);r.raise_for_status();assert r.content.startswith(b'\xd0\xcf\x11\xe0')
        (DEST/'moel-2020-26.hwp').write_bytes(r.content)
        text=hwp_text(r.content)
        assert '제13조' in text and '손수레' in text and '제3조' in text
        (DEST/'moel-2020-26.txt').write_text(text,encoding='utf-8')
        digest=hashlib.sha256(r.content).hexdigest()
        starts=list(re.finditer(r'제(\d+)조\s*\(',text))
        for i,m in enumerate(starts):
            number=int(m.group(1))
            if not 3<=number<=13:continue
            end=starts[i+1].start() if i+1<len(starts) else len(text)
            quote=text[m.start():end].split('제3장')[0].strip()
            rows.append(make_row('transport-2020-26-a'+str(number),'운반하역 표준안전 작업지침 제'+str(number)+'조',quote,
                '손수레' if number==13 else '인력운반',url,'2020-01-16',digest,'고용노동부고시 제2020-26호 · 제'+str(number)+'조'))
        manifest.append({'source':url,'file':'moel-2020-26.hwp','sha256':digest,'verified':'HWP signature + article headings',
            'scope':'인력운반·손수레 관련 제3~13조; 현장 및 현행 규정 대조 필요'})
        url='https://law.go.kr/LSW/lsLawLinkInfo.do?chrClsCd=010202&lsJoLnkSeq=1016700461'
        r=client.get(url);r.raise_for_status();(DEST/'manual-lifting-law.html').write_bytes(r.content)
        parser=Text();parser.feed(r.text);text='\n'.join(line.strip() for line in ''.join(parser.parts).splitlines() if line.strip())
        (DEST/'manual-lifting-law.txt').write_text(text,encoding='utf-8')
        starts=list(re.finditer(r'제(\d+)조\(',text))
        for i,m in enumerate(starts):
            number=int(m.group(1))
            if number not in (663,664,665,666):continue
            end=starts[i+1].start() if i+1<len(starts) else len(text)
            quote=text[m.start():end].strip()
            rows.append(make_row('manual-lifting-a'+str(number),'산업안전보건기준에 관한 규칙 제'+str(number)+'조',quote,'인력운반',url,
                                 '2025-09-01',hashlib.sha256(r.content).hexdigest(),'법령 조문 제'+str(number)+'조'))
        assert any(row['id']=='manual-lifting-a666' for row in rows)
        manifest.append({'source':url,'file':'manual-lifting-law.html','sha256':hashlib.sha256(r.content).hexdigest(),
                         'scope':'공식 페이지가 제시한 2025-09-01 시행본의 중량물 인력 취급 조문. 현행성 법률 판정 아님'})
    ids=[r['id'] for r in rows];assert len(ids)==len(set(ids))
    (DEST/'corpus.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    (DEST/'acquisition.json').write_text(json.dumps({'acquired_at':datetime.now(timezone.utc).isoformat(),'sources':manifest,
        'existing_official_documents':3,'passages':len(rows),'rights':'법령·고시 본문 및 텍스트 허용 기존 자료만 적재; 외부 사진·도해 제외'},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Archived official sources; passages=',len(rows))
    print([(r['id'],len(r['text'])) for r in rows])

def make_row(id,title,text,tag,url,published,digest,locator):
    return dict(id=id,document_id=id.split('-a')[0],title=title,publisher='고용노동부 / 국가법령정보센터',page=locator,
        tag=tag,kind='안전작업지침',text=text,raw_page=text,text_sha256=hashlib.sha256(text.encode()).hexdigest(),
        pdf_sha256=digest,published=published,source_url=url,license='법령·고시 본문 발췌; 사이트 이미지 미사용',
        limitation='일반 작업지침이며 현장별 위험성평가·안전성 및 법적 적합성 판정을 대신하지 않음')

if __name__=='__main__':main()
