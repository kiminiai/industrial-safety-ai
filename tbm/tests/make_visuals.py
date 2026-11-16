"""Draw original explanatory SVGs; never copy a third-party photograph or icon."""
from pathlib import Path
import json
from html import escape

OUT=Path(__file__).resolve().parents[1]/'assets'/'diagrams'
OUT.mkdir(parents=True,exist_ok=True)

def label(x,y,text,size=24,color='#173349'):
    return f'<text x="{x}" y="{y}" font-family="Malgun Gothic,sans-serif" font-size="{size}" fill="{color}">{escape(text)}</text>'
def rect(x,y,w,h,color,stroke='none'):
    return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="7" fill="{color}" stroke="{stroke}" stroke-width="4"/>'
def line(x,y,a,b,color='#173349',width=5):
    return f'<path d="M{x},{y} L{a},{b}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linecap="round"/>'
def circle(x,y,r,color):return f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>'
def person(x,y,color='#173349'):
    return circle(x,y,14,color)+line(x,y+20,x,y+70,color,9)+line(x,y+35,x-24,y+52,color,7)+line(x,y+35,x+24,y+52,color,7)+line(x,y+70,x-22,y+106,color,8)+line(x,y+70,x+22,y+106,color,8)
def forklift(x,y):
    return rect(x,y,112,70,'#e2a834')+rect(x+48,y-65,55,65,'#d7e7ef','#173349')+line(x+120,y-65,x+120,y+65)+line(x+120,y+65,x+210,y+65)+circle(x+24,y+77,18,'#173349')+circle(x+92,y+77,18,'#173349')

def drawing(key,heading,hazard,action,ref):
    parts=['<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="650" viewBox="0 0 1200 650">',rect(0,0,1200,650,'white'),label(30,44,heading,29),
        rect(25,70,560,455,'#fff1ef'),rect(615,70,560,455,'#edf8f3'),label(48,110,'위험 위치',25,'#b3261e')]
    parts += [label(640,110,'안전한 행동',25,'#08764d')]
    for offset,safe in [(0,False),(590,True)]:
        x=offset
        if key=='rolltainer_loading':
            # Original schematic cage, not a photo or a copied manufacturer's drawing.
            parts += [rect(x+145,170,255,225,'none','#526b7d'),line(x+145,395,x+400,395,'#526b7d',10)]
            for bx in (195,245,295,345):parts += [line(x+bx,170,x+bx,395,'#8da4b2',3)]
            for by in (225,280,335):parts += [line(x+145,by,x+400,by,'#8da4b2',3)]
            parts += [circle(x+175,417,20,'#173349'),circle(x+370,417,20,'#173349'),person(x+475,315)]
            if safe:
                parts += [rect(x+165,325,95,65,'#c99b62'),rect(x+275,325,95,65,'#c99b62'),rect(x+220,260,95,60,'#c99b62'),
                    rect(x+350,432,48,12,'#08764d'),label(x+170,150,'허용하중 확인 · 고르게 적재',19,'#08764d'),label(x+305,465,'스토퍼 점검',19,'#08764d')]
            else:
                for by in (320,255,190):parts += [rect(x+155,by,95,60,'#c99b62')]
                parts += [f'<g transform="rotate(22 {x+420} 290)">'+rect(x+390,265,65,65,'#d2854f')+'</g>',
                    f'<circle cx="{x+370}" cy="417" r="34" fill="none" stroke="#c52c26" stroke-width="6"/>',
                    line(x+410,427,x+455,427,'#c52c26',6),label(x+160,150,'쏠린 적재 · 화물 무너짐',19,'#b3261e'),label(x+300,465,'움직임·충돌',19,'#b3261e')]
        elif key=='handcart_transport':
            parts += [person(x+100,270),rect(x+175,350,210,25,'#728fa1'),circle(x+210,390,20,'#173349'),circle(x+355,390,20,'#173349'),line(x+165,285,x+175,365),rect(x+200,295 if safe else 185,150,55 if safe else 165,'#c99b62')]
            parts += [line(x+100,315,x+165,310)]
            if safe:parts += [line(x+405,200,x+405,435,'#08764d',7),label(x+420,220,'통로 확인',17)]
            else:parts += [rect(x+410,380,55,35,'#c52c26'),label(x+375,440,'통로 장애물',18,'#b3261e')]
        elif key=='manual_carry':
            if safe:
                parts += [person(x+245,250),rect(x+270,285,85,60,'#c99b62'),line(x+245,295,x+285,315),label(x+185,420,'몸 가까이',22,'#08764d')]
            else:
                parts += [circle(x+210,250,14,'#173349'),line(x+215,270,x+265,315,'#173349',9),line(x+265,315,x+225,395,'#173349',8),line(x+265,315,x+300,395,'#173349',8),line(x+240,290,x+350,310,'#173349',7),rect(x+345,285,85,60,'#c99b62'),f'<circle cx="{x+265}" cy="315" r="42" fill="none" stroke="#c52c26" stroke-width="6"/>',label(x+165,440,'허리 부담',22,'#b3261e')]
        elif key.startswith('forklift'):
            parts += [forklift(x+95,275),rect(x+275,270,75,65,'#ae7951')]
            if key=='forklift_loading':
                parts += [rect(x+275,195 if not safe else 270,75,65,'#ae7951')]
            px=x+(465 if safe else 345)
            parts += [person(px,265),rect(x+280,390,225,25,'#b8ddce' if safe else '#f6b5ae')]
            if safe:parts += [line(x+400,180,x+400,400,'#08764d',7),label(x+413,205,'보행 통로',17)]
            else:parts += [circle(x+350,365,33,'none'),f'<circle cx="{x+350}" cy="350" r="52" fill="none" stroke="#c52c26" stroke-width="7"/>']
            if key=='forklift_dispatch':parts += [rect(x+55,170,190,40,'#b9cad5'),label(x+67,198,'출하·적재 구역',18)]
        elif key=='crane_lifting':
            parts += [line(x+65,170,x+505,170),line(x+280,170,x+280,260),rect(x+205,260,150,72,'#c99b62'),line(x+280,235,x+220,260),line(x+280,235,x+340,260),rect(x+190,350,180,70,'#ffdbd7')]
            parts += [person(x+(465 if safe else 280),335),label(x+65,450,'인양물 아래',20)]
            if safe:parts += [line(x+390,270,x+390,460,'#08764d',7),label(x+405,300,'출입 통제',19)]
        elif key=='conveyor_running':
            parts += [rect(x+65,280,430,55,'#a7bdcc'),line(x+90,335,x+90,415),line(x+470,335,x+470,415),rect(x+190,225,80,55,'#c99b62')]
            for cx in range(95,490,45):parts += [circle(x+cx,310,12,'#526b7d')]
            parts += [person(x+(455 if safe else 335),340)]
            if not safe:parts += [line(x+335,375,x+350,310,'#173349',7)]
            if safe:parts += [rect(x+310,265,110,75,'#69b9a2','#08764d'),label(x+320,375,'방호덮개',20)]
            else:parts += [f'<circle cx="{x+350}" cy="290" r="47" fill="none" stroke="#c52c26" stroke-width="7"/>',label(x+80,385,'끼임점',20,'#b3261e')]
        else:
            parts += [rect(x+65,290,430,55,'#a7bdcc'),person(x+440,320),line(x+440,355,x+350,320,'#173349',7),rect(x+80,160,110,85,'#eef2f5','#173349'),label(x+95,195,'전원',22),label(x+95,225,'OFF' if safe else 'ON',23,'#08764d' if safe else '#b3261e')]
            if safe:parts += [rect(x+95,245,90,45,'#f4c653'),label(x+105,276,'작업중',19),label(x+65,385,'잠금장치 또는 작업중 표지',18)]
            else:parts += [f'<circle cx="{x+350}" cy="290" r="47" fill="none" stroke="#c52c26" stroke-width="7"/>',label(x+65,385,'다른 사람의 재가동 위험',18,'#b3261e')]
    parts += [label(48,490,hazard,19,'#b3261e'),label(640,490,action,19,'#08764d'),
              label(28,568,'자체 제작 설명도 · 실제 현장 사진이나 설비 배치도가 아닙니다.',20),
              label(28,607,('근거: 국가물류통합정보센터 물류창고 안전관리 매뉴얼 / ' if key=='rolltainer_loading' else '근거: 운반하역 지침·인력운반 관련 조문 / ' if key in ('handcart_transport','manual_carry') else '근거: 고용노동부 제조업 고위험 기계·기구 자율점검표 / ')+ref,18),'</svg>']
    (OUT/(key+'.svg')).write_text(''.join(parts),encoding='utf-8')

rows=[
 ('forklift_loading','팔레트 적재 · 시야와 보행 동선을 함께 확인','적재물 주변·겹치는 동선의 부딪힘·끼임','시야 가림 없이 적재하고 보행 동선 분리','4쪽'),
 ('forklift_dispatch','출하장 상차 · 차량과 보행자 동선 분리','이동·회전·후진 구간으로 보행자가 진입','겹치는 구간은 작업지휘자 또는 유도자 배치','4쪽'),
 ('conveyor_running','상자 이송 · 끼임점과 방호덮개 확인','롤러·벨트 사이 끼임 위험구역 접근','방호덮개·방호울 설치와 비상정지 확인','8쪽'),
 ('conveyor_cleaning','컨베이어 청소 · 전원 차단과 재가동 방지','청소 중 설비가 다시 움직일 수 있음','전원 차단 + 잠금장치 또는 작업중 표지','8쪽'),
 ('crane_lifting','중량물 인양 · 화물 아래와 이동경로 통제','인양물 아래·이동경로의 낙하·협착','화물 아래·이동경로 출입 통제','6쪽'),
 ('handcart_transport','손수레 운반 · 시야와 통로를 확보하세요','시야 가림·통로 장애물로 이동 위험','시야를 가리지 않게 적재하고 통로 정리','제3·13조'),
 ('manual_carry','수작업 운반 · 물품을 몸 가까이 취급하세요','몸에서 멀리 든 물품으로 허리 부담','무게중심을 낮추고 대상물을 몸에 밀착','제666조'),
 ('rolltainer_loading','롤테이너 적재 · 화물과 바퀴 고정장치를 함께 확인','편하중·화물 무너짐과 의도치 않은 이동','스토퍼 작동·허용하중 확인, 균등 적재','47~49쪽')]
for row in rows:drawing(*row)
(OUT/'rights.json').write_text(json.dumps({'asset_type':'original vector explanatory diagrams','creator':'AI-assisted project code; not a real scene photograph',
 'third_party_images_used':False,'third_party_icons_or_logos_used':False,'usage':'프로젝트에서 직접 작성한 도식. 외부 사진·아이콘을 복제하지 않음. 현장 적용성은 별도 검토.',
 'text_source':'https://www.korea.kr/briefing/pressReleaseView.do?newsId=156775997',
 'text_reuse':'각 text_source의 텍스트 인용 근거와 사용 범위는 자료 수집 명세에 기록. 외부 사진·도해를 복제하지 않음.',
 'assets':[{'file':r[0]+'.png','source_svg':r[0]+'.svg','reference_page':r[4],
            'text_source':('https://www.nlic.go.kr/nlic/file_upload/menual.pdf#page=49' if r[0]=='rolltainer_loading' else 'https://www.moel.go.kr/info/lawinfo/instruction/view.do?bbs_seq=20200100734' if r[0]=='handcart_transport' else 'https://law.go.kr/LSW/lsLawLinkInfo.do?chrClsCd=010202&lsJoLnkSeq=1016700461' if r[0]=='manual_carry' else 'https://www.korea.kr/briefing/pressReleaseView.do?newsId=156775997')} for r in rows]},ensure_ascii=False,indent=2),encoding='utf-8')
