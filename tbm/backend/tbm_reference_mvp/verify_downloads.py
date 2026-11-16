"""Compare actual browser downloads against saved MySQL-backed API snapshots."""
import hashlib
import json
import re
from pathlib import Path
import httpx
from pptx import Presentation
from pptx.util import Inches

def compact(text):return re.sub(r'\s+','',text)

def verify(folder):
    folder=Path(folder)
    report=json.loads((folder/'browser-report.json').read_text(encoding='utf-8'))
    assert report['completed']
    checked=[]
    with httpx.Client(base_url=report.get('origin','http://127.0.0.1:8051'),trust_env=False) as client:
        for scenario,download in zip(report['scenarios'],report['downloads']):
            file=folder/Path(download).name
            response=client.get('/api/documents/'+scenario['document_id'],params={'version':scenario['version']})
            response.raise_for_status();saved=response.json()
            deck=Presentation(file)
            bodies=''.join(shape.text for slide in deck.slides for shape in slide.shapes if shape.has_text_frame and abs(shape.top-Inches(1.5))<10)
            for section in saved['education']['sections']:
                assert compact(section['text']) in compact(bodies), section['title']
            for slide in deck.slides:
                notes=slide.notes_slide.notes_text_frame.text
                if saved.get('intake'):
                    exported=json.loads(notes.split('출처 스냅샷\n',1)[1])
                    assert exported['intake']==saved['intake']
                assert scenario['document_id'] in notes
                assert '"version": '+str(scenario['version']) in notes
                for source in saved['references']:
                    assert source['source_url'] in notes
                    assert source['pdf_sha256'] in notes
                    assert source['text_sha256'] in notes
                for shape in slide.shapes:
                    assert shape.left>=0 and shape.top>=0
                    assert shape.left+shape.width<=deck.slide_width+10
                    assert shape.top+shape.height<=deck.slide_height+10
            assert saved['meeting_completed'] is False
            checked.append({'scenario':scenario['tag'],'document_id':saved['tbm_id'],'version':saved['version'],
                'slides':len(deck.slides),'sha256':hashlib.sha256(file.read_bytes()).hexdigest(),
                'review_and_full_references_match':True,'source_metadata_in_every_slide_note':True})
    (folder/'file-verification.json').write_text(json.dumps(checked,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(checked,ensure_ascii=False,indent=2))

if __name__=='__main__':
    import sys
    verify(sys.argv[1])
