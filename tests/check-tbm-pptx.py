"""Read an actual downloaded synthetic PPTX and compare it with a saved TBM version."""
import json
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile


def texts(archive, name):
    return [e.text or '' for e in ET.fromstring(archive.read(name)).iter('{http://schemas.openxmlformats.org/drawingml/2006/main}t')]


def verify(file, document):
    sections = document['education']['sections']
    with ZipFile(file) as archive:
        assert archive.testzip() is None
        slides = [n for n in archive.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml', n)]
        assert len(slides) == len(sections), 'This short fixture should have one slide per section.'
        for number, section in enumerate(sections, 1):
            slide = ''.join(texts(archive, f'ppt/slides/slide{number}.xml'))
            notes = '\n'.join(texts(archive, f'ppt/notesSlides/notesSlide{number}.xml'))
            assert section['title'] in slide
            assert section['text'].replace('\n', '') in slide
            assert f"문서: {document['tbm_id']} / 버전: {document['version']}" in notes
            assert all(ref in notes for ref in section['reference_ids'])
    return len(slides)


if __name__ == '__main__':
    print(verify(Path(sys.argv[1]), json.loads(sys.stdin.buffer.read())))
