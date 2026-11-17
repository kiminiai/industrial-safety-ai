"""Editable PPTX from an immutable revision; image bytes are embedded, never fetched."""
import base64
import io
import json
import unicodedata
from .errors import DomainError
from .tbm_models import NOTICE

MIME_TYPE = 'application/vnd.openxmlformats-officedocument.presentationml.presentation'
TEMPLATE_VERSION = 'tbm-review-pptx-v2'
MAX_SLIDES = 200
BODY_ROWS = 14
BODY_LINE_PT = 22


def display_text(text):
    """Normalize display whitespace only; speaker notes retain the saved original."""
    return text.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4)

def wrapped_lines(text, width=68):
    """Wrap display text; keep complete original text separately in speaker notes."""
    if any(ord(c) in (0xFFFE, 0xFFFF) or ord(c) < 32 and c not in '\r\n\t' for c in text):
        raise DomainError('PPTX_TEXT_INVALID', '출력할 내용에 지원하지 않는 문자가 있습니다.', 422)
    try:
        text.encode('utf-8')
    except UnicodeError as exc:
        raise DomainError('PPTX_TEXT_INVALID', '출력할 문자의 형식을 확인하세요.', 422) from exc
    rows = []
    for line in display_text(text).split('\n'):
        current, units = '', 0
        for char in line:
            size = 2 if unicodedata.east_asian_width(char) in ('W','F') else 1
            if units + size > width:
                rows.append(current)
                current, units = '', 0
            current += char
            units += size
        rows.append(current)
    return rows

def build_tbm_pptx(document):
    content = document.get('education')
    if content is None:
        raise DomainError('TBM_EDUCATION_REQUIRED', '먼저 교육자료 초안을 생성·저장하세요.', 422)
    wrapped_lines(document['input']['title'])
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
    except ImportError as exc:
        raise DomainError('PPTX_DEPENDENCY_MISSING', 'PPTX 출력 의존성을 설치하세요.', 503) from exc
    # Prepare every page before allocating the file. No silent clipping.
    pages = []
    for index, section in enumerate(content['sections'], 1):
        rows = wrapped_lines(section['title'] + '\n\n' + section['text'])
        for start in range(0, len(rows), BODY_ROWS):
            pages.append((index, section, rows[start:start+BODY_ROWS], start > 0))
    from .tbm_media import MediaSnapshot
    media_pages = []
    for index, value in enumerate(content.get('media', []), 1):
        item = MediaSnapshot.model_validate(value)
        if item.kind == 'image':
            media_pages.append((index, item, None, False))
        lines = [item.source.title, item.caption, '발행처: ' + item.source.publisher,
                 '원문: ' + item.source.source_url, '이용 근거: ' + item.source.reuse_basis]
        if item.source.license_url:
            lines.append('이용조건: ' + item.source.license_url)
        if item.video_url:
            lines.append('영상: ' + item.video_url)
        rows = wrapped_lines('\n\n'.join(lines))
        wrapped_lines(json.dumps(item.metadata(), ensure_ascii=False))
        for start in range(0, len(rows), BODY_ROWS):
            media_pages.append((index, item, rows[start:start+BODY_ROWS], start > 0))
    total_pages = len(pages) + len(media_pages)
    if total_pages > MAX_SLIDES:
        raise DomainError('PPTX_SLIDE_LIMIT', '교육자료가 너무 깁니다. 내용을 나누어 저장하세요.', 422)
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    deck.core_properties.title = 'TBM 교육자료 검토용 초안'
    deck.core_properties.subject = TEMPLATE_VERSION
    deck.core_properties.author = '김장전팀'

    def box(slide, x, y, w, h, text, size, color, bold=False, body=False):
        shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        frame = shape.text_frame
        frame.word_wrap = True
        frame.margin_left = frame.margin_right = Inches(.06)
        frame.margin_top = frame.margin_bottom = Inches(.02)
        for i, line in enumerate(text.split('\n')):
            p = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
            p.text = line
            p.font.name, p.font.size, p.font.bold = '맑은 고딕', Pt(size), bold
            p.font.color.rgb = RGBColor(*color)
            p.space_after = Pt(0 if body else 3)
            if body:
                p.space_before = Pt(0)
                p.line_spacing = Pt(BODY_LINE_PT)
        return shape

    for page_no, (section_no, section, rows, continued) in enumerate(pages, 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor(247,249,252)
        box(slide,.6,.3,12.1,.55,'TBM 교육자료 · 검토용 초안',25,(24,46,76),True)
        label = {'user_input':'사용자 입력', 'reference':'선택 참고자료 · 적용성 확인 필요',
                 'review_note':'진행자 검토', 'ai_proposal':'AI 생성 제안 · 사실·현장 적합성 검토 필요'}[section['kind']]
        box(slide,.6,.95,12.1,.4,f"{document['input']['work_date']} | {label} | 항목 {section_no}" + (' · 이어짐' if continued else ''),12,(55,95,123))
        box(slide,.6,1.5,12.1,4.75,'\n'.join(rows),18,(30,42,58),body=True)
        # Full provenance is in editable speaker notes; IDs also appear on-page.
        refs = ' / '.join(section['reference_ids']) or ('사용자 입력을 바탕으로 한 AI 제안' if section['kind'] == 'ai_proposal' else '사용자 입력·검토 안내')
        if len(wrapped_lines('출처: '+refs, width=160)) > 1:
            refs = '전체 출처 ID는 발표자 노트 참조'
        box(slide,.6,6.2,12.1,.35,'출처: '+refs,10,(70,85,100))
        box(slide,.6,6.7,11.3,.5,NOTICE,10,(85,95,110))
        box(slide,11.9,6.85,.8,.3,f'{page_no}/{total_pages}',10,(70,85,100))
        slide.notes_slide.notes_text_frame.text = (
            f"문서: {document['tbm_id']} / 버전: {document['version']}\n"
            f"자료 제목: {document['input']['title']}\n"
            f"출력 양식: {TEMPLATE_VERSION}\n"
            f"작업일: {document['input']['work_date']}\n"
            f"작성 방식: {content['mode']} / LLM 생성: {'포함 · 사실·현장 적합성 검토 필요' if content['model_generated'] else '아님'}\n"
            f"입력·근거 해시: {content['context_sha256']}\n"
            f"출처 ID: {' / '.join(section['reference_ids'])}\n"
            f"항목 원문: {display_text(section['title'])}\n{display_text(section['text'])}\n\n"
            '원문 JSON: ' + json.dumps({'title':section['title'],'text':section['text']},ensure_ascii=False)
            + '\n\n' + NOTICE)
    for page_no, (index, item, rows, continued) in enumerate(media_pages, len(pages) + 1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = RGBColor(247,249,252)
        box(slide,.6,.3,12.1,.55,'TBM 참고자료 · 현장 적용성 확인 필요',25,(24,46,76),True)
        label = '참고 이미지' if rows is None else '자료 출처·이용조건'
        box(slide,.6,.95,12.1,.4,f"{document['input']['work_date']} | {label} | 자료 {index}" + (' · 이어짐' if continued else ''),12,(55,95,123))
        if rows is None:
            scale = min(12.1 / item.width, 4.5 / item.height)
            width, height = item.width * scale, item.height * scale
            slide.shapes.add_picture(io.BytesIO(base64.b64decode(item.image_base64)),
                Inches(.6+(12.1-width)/2), Inches(1.5+(4.5-height)/2), width=Inches(width), height=Inches(height))
            box(slide,.6,6.2,12.1,.35,'자료명·출처·이용조건은 이어지는 장표와 발표자 노트에 있습니다.',10,(70,85,100))
        else:
            box(slide,.6,1.5,12.1,4.75,'\n'.join(rows),18,(30,42,58),body=True)
            link = box(slide,.6,6.2,12.1,.35,'영상 열기 · 인터넷 연결 필요' if item.video_url else '원문 보기',11,(25,80,155))
            link.text_frame.paragraphs[0].runs[0].hyperlink.address = item.video_url or item.source.source_url
        box(slide,.6,6.7,11.3,.5,NOTICE,10,(85,95,110))
        box(slide,11.9,6.85,.8,.3,f'{page_no}/{total_pages}',10,(70,85,100))
        slide.notes_slide.notes_text_frame.text = (
            f"문서: {document['tbm_id']} / 버전: {document['version']}\n"
            f"출력 양식: {TEMPLATE_VERSION}\n"
            f"입력·근거 해시: {content['context_sha256']}\n"
            f"참고자료 ID: {item.media_id}\n참고자료 해시: {item.sha256}\n"
            '참고자료 메타데이터:\n' + json.dumps(item.metadata(), ensure_ascii=False, sort_keys=True)
            + '\n\n' + NOTICE)
    out = io.BytesIO()
    try:
        deck.save(out)
    except (ValueError, UnicodeError) as exc:
        raise DomainError('PPTX_TEXT_INVALID', '출력할 문자의 형식을 확인하세요.', 422) from exc
    return out.getvalue()
