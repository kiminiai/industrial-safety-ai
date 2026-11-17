"""Editable field briefing layout; source-backed content only, no invented attendance."""
import io
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR
from .visuals import select_visuals
import json

VERSION='tbm-field-visual-v4'
NAVY=(23,47,73)
TEAL=(0,108,114)
INK=(27,43,57)

def build_field_pptx(snapshot):
    lesson=snapshot['lesson']
    if not lesson['ready']:raise ValueError('Evidence-backed lesson required')
    deck=Presentation();deck.slide_width=Inches(13.333);deck.slide_height=Inches(7.5)
    title=snapshot['input']['title'].replace('_',' ')
    deck.core_properties.title=title+' | 작업 전 TBM'
    deck.core_properties.subject=VERSION

    def text(slide,x,y,w,h,value,size=18,color=INK,bold=False):
        box=slide.shapes.add_textbox(Inches(x),Inches(y),Inches(w),Inches(h))
        frame=box.text_frame;frame.word_wrap=True
        frame.margin_left=frame.margin_right=Inches(.04)
        frame.margin_top=frame.margin_bottom=0
        for i,line in enumerate(value.split('\n')):
            p=frame.paragraphs[0] if i==0 else frame.add_paragraph()
            p.text=line;p.font.name='맑은 고딕';p.font.size=Pt(size);p.font.bold=bold
            p.font.color.rgb=RGBColor(*color);p.space_after=Pt(6)
        return box

    def slide(heading,number):
        s=deck.slides.add_slide(deck.slide_layouts[6])
        s.background.fill.solid();s.background.fill.fore_color.rgb=RGBColor(255,255,255)
        text(s,.45,.28,12.4,.55,heading,27,NAVY,True)
        text(s,.48,.92,12.3,.42,snapshot['input']['work_date']+'  |  '+title+'  |  현장 적용성 확인 후 사용',13,TEAL)
        text(s,.48,6.96,11.9,.28,'공식 원문 수칙 교육자료 / 실제 교육 실시·조치 이행은 별도 확인',11)
        text(s,12.3,6.96,.6,.28,str(number),11)
        return s

    source_rules=lesson.get('generation')=='source_grounded_rules'
    cards=lesson['cards']
    visual_records=[]
    for visual in select_visuals(snapshot):
        s=slide('위험 위치와 안전한 행동을 함께 확인하세요',len(deck.slides)+1)
        picture=s.shapes.add_picture(str(visual['path']),Inches(.5),Inches(1.35),width=Inches(12.3),height=Inches(5.0))
        picture.crop_top=.08;picture.crop_bottom=.17
        picture.name='TBM original diagram: '+visual['key']
        picture._element.nvPicPr.cNvPr.set('descr','자체 제작 설명도: '+visual['key']+' / 실제 현장 사진 아님')
        text(s,.55,6.42,12.1,.4,'자체 제작 설명도 · 실제 현장 배치 아님 | 원문 위치: '+visual['reference_page'],12,TEAL)
        visual_records.append({k:v for k,v in visual.items() if k!='path'})
    refs=list(dict.fromkeys(c['reference_id'] for c in cards))
    markers={ref:str(i+1) for i,ref in enumerate(refs)}
    stages={'지게차':['운반·회전·후진','화물 적재'], '크레인':['인양·이동','줄걸이 준비'],
            '컨베이어':['설비 가동·이송','화물 이송·낙하구간']}
    per_page=1 if any(len(c['method'])>120 for c in cards) else 2
    for start in range(0,len(cards),per_page):
        s=slide('오늘 작업에서 확인할 공식 안전수칙' if source_rules else '오늘 작업의 위험과 안전대책',len(deck.slides)+1)
        chunk=cards[start:start+per_page]
        table=s.shapes.add_table(len(chunk)+1,4,Inches(.48),Inches(1.55),Inches(12.35),Inches(4.7)).table
        for col,width in zip(table.columns,[1.45,3.45,3.25,4.2]):col.width=Inches(width)
        table.rows[0].height=Inches(.48)
        headers=['작업단계','근거 자료 · 적용범위' if source_rules else '위험요인 · 사고 상황','작업 전 확인사항','안전대책 · 작업방법']
        for j,value in enumerate(headers):table.cell(0,j).text=value
        for i,card in enumerate(chunk,1):
            ref=next(r for r in snapshot['references'] if r['id']==card['reference_id'])
            stage=card.get('stage') or ('정지 후 청소·정비' if '전원을 차단' in card['method'] else stages.get(ref['tag'],['작업 확인']*2)[(start+i-1)%2])
            values=[stage,card['scenario'],card['check'],card['method']+'\n\n[근거 '+markers[card['reference_id']]+']']
            table.rows[i].height=Inches(4.22/len(chunk))
            for j,value in enumerate(values):table.cell(i,j).text=value
        for i,row in enumerate(table.rows):
            for j,cell in enumerate(row.cells):
                cell.fill.solid();cell.fill.fore_color.rgb=RGBColor(*(NAVY if i==0 else ((236,246,245) if j==3 else (245,247,250))))
                cell.margin_left=cell.margin_right=Inches(.14);cell.margin_top=cell.margin_bottom=Inches(.13)
                cell.vertical_anchor=MSO_ANCHOR.TOP
                for p in cell.text_frame.paragraphs:
                    p.font.name='맑은 고딕';p.font.size=Pt(16 if i==0 else 18);p.font.bold=i==0 or j==0
                    p.font.color.rgb=RGBColor(*( (255,255,255) if i==0 else INK));p.space_after=Pt(4)
        text(s,.5,6.4,12.2,.4,'단계별 참고 항목입니다. 실제 작업 순서·현장 조치 상태는 담당자가 확인합니다.',12,TEAL)

    for start in range(0,len(cards),2):
        s=slide('시작 전, 작업자가 직접 답해 주세요',len(deck.slides)+1)
        for i,card in enumerate(cards[start:start+2]):
            y=1.55+i*1.45
            text(s,.55,y,.6,.6,f'{start+i+1:02}',24,TEAL,True)
            text(s,1.25,y,11.3,.72,card['question'],22,NAVY,True)
            text(s,1.25,y+.78,11.2,.4,'현장 답변: ____________________________________________________',16)
        text(s,.55,5.25,12.1,.45,'추가 위험 · 미확인 사항 · 담당자에게 확인할 내용',20,NAVY,True)
        text(s,.55,5.85,12.1,.55,'_________________________________________________________________',18)

    if lesson.get('missing_information'):
        s=slide('시작 전에 추가로 확인할 현장정보',len(deck.slides)+1)
        for i,value in enumerate(lesson['missing_information']):
            text(s,.65,1.55+i*.9,12.0,.8,str(i+1)+'. '+value,20,NAVY)
    s=slide('교육 내용의 근거와 적용 범위',len(deck.slides)+1)
    for i,ref_id in enumerate(refs):
        ref=next(r for r in snapshot['references'] if r['id']==ref_id)
        text(s,.55,1.55+i*1.1,12.1,.95,f"[{markers[ref_id]}] {ref['title']} · {ref['tag']} · 원문 위치: {ref['page']}\n{ref['source_url']}",15)
    text(s,.55,5.2,12.1,.75,('적용 범위: AI가 선택한 공식 수칙을 원문 그대로 구성한 교육자료입니다.\n사고 시나리오를 생성하지 않았으며 현장 적용성은 담당자가 확인해야 합니다.' if source_rules else '적용 범위: 표시한 공식 근거를 바탕으로 LLM이 작성한 검토용 초안입니다.\n현장 위험성평가·실제 작업조건과 대조해 사용하세요.'),18)
    s=slide('현장 확인 기록 · 실제 실시 후 작성',len(deck.slides)+1)
    text(s,.55,1.65,12.1,.8,'교육·조치가 완료됐다고 자동으로 기록하지 않습니다.\n진행자와 작업자가 확인한 내용을 기입해 주세요.',20,NAVY)
    text(s,.55,4.15,12.1,.6,'현장 / 구역: __________________   진행자: __________________',18)
    text(s,.55,5.0,12.1,.6,'교육 일시 / 참석자: ______________________________________',18)
    text(s,.55,5.85,12.1,.6,'조치 확인 담당자 / 미완료 조치: ___________________________',18)
    for s in deck.slides:
        s.notes_slide.notes_text_frame.text='출력 양식: '+VERSION+'\n원본·편집·이행 상태는 별도로 보존합니다.\n도식 출처·제작 기록\n'+json.dumps(visual_records,ensure_ascii=False)
    out=io.BytesIO();deck.save(out);return out.getvalue()
