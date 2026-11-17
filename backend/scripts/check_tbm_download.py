"""Verify a downloaded presentation against the saved revision supplied on stdin."""
from itertools import groupby
import hashlib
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
    media_pages = []
    media = document['education'].get('media', [])
    for page_no, slide in enumerate(deck.slides, 1):
        boxes = [shape.text for shape in slide.shapes if shape.has_text_frame]
        if len(boxes) not in (5, 6) or boxes[-1] != f'{page_no}/{len(deck.slides)}':
            raise ValueError(f'Unexpected page layout or page number on slide {page_no}.')
        material = re.search(r' \| 자료 (\d+)( · 이어짐)?$', boxes[1])
        if material:
            index = int(material[1])
            if not 1 <= index <= len(media):
                raise ValueError('Unexpected media slide.')
            item = media[index-1]
            notes = slide.notes_slide.notes_text_frame.text
            required = [f"문서: {document['tbm_id']} / 버전: {document['version']}",
                        f"입력·근거 해시: {document['education']['context_sha256']}",
                        f"참고자료 ID: {item['media_id']}", f"참고자료 해시: {item['sha256']}"]
            metadata = {k: v for k, v in item.items() if k != 'image_base64'}
            if any(line not in notes.split('\n') for line in required) or json.dumps(metadata, ensure_ascii=False, sort_keys=True) not in notes:
                raise ValueError('Media provenance or revision differs.')
            pictures = [shape for shape in slide.shapes if shape.shape_type == 13]
            links = [run.hyperlink.address for shape in slide.shapes if shape.has_text_frame
                     for paragraph in shape.text_frame.paragraphs for run in paragraph.runs if run.hyperlink.address]
            if pictures:
                if item['kind'] != 'image' or len(pictures) != 1 or len(boxes) != 5 or links:
                    raise ValueError('Unexpected embedded picture.')
                if hashlib.sha256(pictures[0].image.blob).hexdigest() != item['image_sha256']:
                    raise ValueError('Embedded image differs from saved bytes.')
                media_pages.append((index, 'image', bool(material[2]), ''))
            else:
                if len(boxes) != 6 or links != [item['video_url'] or item['source']['source_url']]:
                    raise ValueError('Media source/video hyperlink differs.')
                media_pages.append((index, 'credits', bool(material[2]), boxes[2]))
            continue
        if media_pages or len(boxes) != 6:
            raise ValueError('Education text must precede media slides.')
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
        if deck.core_properties.subject == 'tbm-review-pptx-v2':
            originals = [line.removeprefix('원문 JSON: ') for line in notes.split('\n') if line.startswith('원문 JSON: ')]
            if len(originals) != 1 or json.loads(originals[0]) != {'title':section['title'],'text':section['text']}:
                raise ValueError(f'Incorrect source text in the notes on slide {page_no}.')
        elif f"\n항목 원문: {section['title']}\n{section['text']}\n\n" not in notes:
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
        # Export v2 normalizes CRLF and expands tabs for display; originals stay
        # in notes. Keep validation compatible with existing v1 downloads.
        expected = section['title'] + '\n\n' + section['text']
        if deck.core_properties.subject == 'tbm-review-pptx-v2':
            expected = expected.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4)
        expected = expected.replace('\n', '')
        if shown != expected:
            raise ValueError(f'Visible text differs from the saved content in section {index}.')
    groups = [(index, list(group)) for index, group in groupby(media_pages, key=lambda page: page[0])]
    if [index for index, _ in groups] != list(range(1, len(media)+1)):
        raise ValueError('Missing or reordered media slides.')
    for item, (index, group) in zip(media, groups):
        picture_count = 1 if item['kind'] == 'image' else 0
        if [kind for _, kind, _, _ in group[:picture_count]] != ['image'] * picture_count:
            raise ValueError('Image must precede its credits.')
        credits = group[picture_count:]
        if not credits or any(kind != 'credits' or continued != (offset > 0)
                              for offset, (_, kind, continued, _) in enumerate(credits)):
            raise ValueError('Media credits are incomplete.')
        source = item['source']
        lines = [source['title'], item['caption'], '발행처: '+source['publisher'],
                 '원문: '+source['source_url'], '이용 근거: '+source['reuse_basis']]
        if source['license_url']: lines.append('이용조건: '+source['license_url'])
        if item['video_url']: lines.append('영상: '+item['video_url'])
        shown = ''.join(body.replace('\n', '') for _, _, _, body in credits)
        expected = '\n\n'.join(lines)
        if deck.core_properties.subject == 'tbm-review-pptx-v2':
            expected = expected.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4)
        if shown != expected.replace('\n', ''):
            raise ValueError('Visible media credits differ from the saved source.')
    return len(deck.slides)


if __name__ == '__main__':
    print(checked_pages(Path(sys.argv[1]), json.load(sys.stdin.buffer)))
