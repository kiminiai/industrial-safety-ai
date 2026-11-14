"""Verify a downloaded presentation against the saved revision supplied on stdin."""
from itertools import groupby
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

from pptx import Presentation

from scripts.package_demo import check_office_archive


def checked_pages(file, document):
    with ZipFile(file) as archive:
        check_office_archive(archive)
    deck = Presentation(file)
    sections = document['education']['sections']
    pages = []
    for page_no, slide in enumerate(deck.slides, 1):
        boxes = [shape.text for shape in slide.shapes if shape.has_text_frame]
        if len(boxes) != 6 or boxes[-1] != f'{page_no}/{len(deck.slides)}':
            raise ValueError(f'Unexpected page layout or page number on slide {page_no}.')
        match = re.search(r' \| 항목 (\d+)( · 이어짐)?$', boxes[1])
        if not match:
            raise ValueError(f'Missing section label on slide {page_no}.')
        index = int(match[1])
        if not 1 <= index <= len(sections):
            raise ValueError(f'Unknown section on slide {page_no}.')
        section = sections[index - 1]
        notes = slide.notes_slide.notes_text_frame.text
        required = [f"문서: {document['tbm_id']} / 버전: {document['version']}",
                    f"입력·근거 해시: {document['education']['context_sha256']}",
                    "출처 ID: " + ' / '.join(section['reference_ids'])]
        if any(line not in notes.split('\n') for line in required):
            raise ValueError(f'Incorrect revision or references on slide {page_no}.')
        generated = document['education']['model_generated']
        expected_label = '포함 · 사실·현장 적합성 검토 필요' if generated else '아님'
        if f"작성 방식: {document['education']['mode']} / LLM 생성: {expected_label}" not in notes.split('\n'):
            raise ValueError(f'Incorrect model generation label on slide {page_no}.')
        if section['kind'] == 'ai_proposal' and 'AI 생성 제안 · 사실·현장 적합성 검토 필요' not in boxes[1]:
            raise ValueError(f'Missing AI proposal label on slide {page_no}.')
        if f"\n항목 원문: {section['title']}\n{section['text']}\n\n" not in notes:
            raise ValueError(f'Incorrect source text in the notes on slide {page_no}.')
        pages.append((index, bool(match[2]), boxes[2]))
    groups = [(index, list(group)) for index, group in groupby(pages, key=lambda page: page[0])]
    if [index for index, _ in groups] != list(range(1, len(sections) + 1)):
        raise ValueError('Missing or reordered sections in the downloaded presentation.')
    for section, (index, group) in zip(sections, groups):
        if any(continued != (offset > 0) for offset, (_, continued, _) in enumerate(group)):
            raise ValueError(f'Incorrect continuation label in section {index}.')
        # Layout may wrap lines or continue a section on another slide. The notes
        # retain the complete original line breaks as checked above.
        shown = ''.join(body.replace('\n', '') for _, _, body in group)
        expected = (section['title'] + section['text']).replace('\n', '')
        if shown != expected:
            raise ValueError(f'Visible text differs from the saved content in section {index}.')
    return len(deck.slides)


if __name__ == '__main__':
    print(checked_pages(Path(sys.argv[1]), json.load(sys.stdin.buffer)))
