'use strict';
const $=id=>document.getElementById(id);
let csrf='',mode='ra',hits=[],run=null,preview=null,saved=null,site=null,busy=false,saveKey=crypto.randomUUID();
const sampleMove='물류창고 내부에서 지게차로 파렛트에 적재된 화물을 운반합니다. 작업자와 지게차가 같은 통로를 이용합니다. 작업 전 적재 균형과 운전자 시야를 확인하려고 합니다.';
const sampleLoad='물류창고에서 작업자 A는 차량 적재함의 박스를 수작업으로 내려 파렛트에 쌓고, 작업자 B는 전동 지게차로 보관 구역까지 운반합니다. 박스 크기와 무게는 일정하지 않으며, 차량 주변에서 작업자와 지게차가 함께 이동합니다.';
function message(text,error=false){$('status').textContent=text;$('status').classList.toggle('error',error);}
async function api(path,body,method='POST',key=null,binary=false){
 const headers={};if(body!==undefined){headers['Content-Type']='application/json';headers['X-Demo-Token']=csrf;}
 if(key)headers['Idempotency-Key']=key;
 const response=await fetch(path,{method,credentials:'same-origin',headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',redirect:'error'});
 if(!response.ok){let data;try{data=await response.json();}catch{}throw Error(data?.error?.message|| (typeof data?.detail==='string'?data.detail:'처리에 실패했습니다. 입력을 유지하고 다시 시도해 주세요.'));}
 return binary?response.blob():response.json();
}
async function action(fn){if(busy)return;busy=true;document.querySelectorAll('button,input,textarea').forEach(n=>{n.dataset.wasDisabled=String(n.disabled);n.disabled=true;});const start=Date.now();const timer=setInterval(()=>message(`처리 중 · ${Math.floor((Date.now()-start)/1000)}초\nAI 생성은 수 분 걸릴 수 있습니다. 화면을 유지해 주세요.`),1000);try{await fn();}catch(e){message(e.message,true);}finally{clearInterval(timer);document.querySelectorAll('button,input,textarea').forEach(n=>{if(n.dataset.wasDisabled!==undefined){n.disabled=n.dataset.wasDisabled==='true';delete n.dataset.wasDisabled;}});busy=false;refresh();}}
function invalidateDraft(){run=null;preview=null;saved=null;saveKey=crypto.randomUUID();$('draft-card').hidden=true;$('download').hidden=true;$('saved').textContent='';}
function reset(){hits=[];invalidateDraft();$('results-card').hidden=true;}
function refresh(){$('generate').disabled=!document.querySelector('#results input:checked');$('search').textContent=mode==='ra'?'위험요인 검색':'공식 안전자료 검색';$('download').textContent=mode==='ra'?'Excel 다운로드':'PPT 다운로드';$('tab-ra').setAttribute('aria-pressed',mode==='ra');$('tab-tbm').setAttribute('aria-pressed',mode==='tbm');}
for(const [id,value]of[['sample-move',sampleMove],['sample-load',sampleLoad],['sample-direct','']])$(id).onclick=()=>{reset();$('work').value=value;$('work').focus();};
for(const [id,value]of[['tab-ra','ra'],['tab-tbm','tbm']])$(id).onclick=()=>{mode=value;reset();refresh();message(value==='ra'?'위험요인 검색부터 평가표 저장·Excel 출력까지 체험해 보세요.':'공식 안전자료를 선택해 교육자료를 만들고 PPT로 출력해 보세요.');};
$('work').oninput=reset;$('date').oninput=reset;$('title').oninput=reset;
$('search').onclick=()=>action(async()=>{
 reset();const text=$('work').value.trim();if(text.length<2)throw Error('작업 내용을 입력해 주세요.');
 let result;if(mode==='ra'){result=await api('/api/v1/search?q='+encodeURIComponent(text)+'&limit=5',undefined,'GET');hits=result.items;}
 else{result=await api('/tbm/api/search',{work_text:text});hits=[...result.results,...result.general_guides].filter(x=>x.selectable);}
 $('results').replaceChildren();$('source-note').textContent=mode==='ra'?'교육용 가상 사례를 키워드로 찾은 결과입니다. 팀 서비스의 기업 데이터·E5 성능 평가 결과와 다릅니다.':'공개 안전자료의 원문과 적용 범위를 확인하세요. 선택은 실제 조치 시행을 뜻하지 않습니다.';
 hits.forEach((row,i)=>{const card=document.createElement('article');card.className='result';const label=document.createElement('label');label.className='choice';const check=document.createElement('input');check.type='checkbox';check.value=String(i);check.onchange=()=>{invalidateDraft();refresh();};const text=document.createElement('span');text.textContent=mode==='ra'?row.evidence.text:row.title;label.append(check,text);card.append(label);if(row.source_url){const link=document.createElement('a');link.textContent='공식 원문 열기';link.href=row.source_url;link.target='_blank';link.rel='noopener noreferrer';card.append(link);} $('results').append(card);});
 $('results-card').hidden=false;$('generate').textContent=mode==='ra'?'선택한 위험요인으로 AI 초안 만들기':'선택한 근거로 TBM 교육자료 만들기';message(hits.length?'관련 항목을 선택하고 AI 초안을 만들어 보세요.':'작업에 맞는 근거를 찾지 못했습니다. 작업 내용을 확인해 주세요.');
});
function tbmPayload(){return{work_text:$('work').value.trim(),title:$('title').value.trim(),work_date:$('date').value,reference_ids:[...document.querySelectorAll('#results input:checked')].map(x=>hits[Number(x.value)].id),conditions_confirmed:true};}
$('generate').onclick=()=>action(async()=>{
 const chosen=[...document.querySelectorAll('#results input:checked')].map(x=>hits[Number(x.value)]);if(!chosen.length)throw Error('항목을 먼저 선택해 주세요.');invalidateDraft();
 if(mode==='ra'){run=await api('/api/v1/drafts',{work_text:$('work').value.trim(),chunk_ids:chosen.map(x=>x.evidence.chunk_id)},'POST',crypto.randomUUID());renderDraft();}
 else{const payload=tbmPayload();if(!payload.title||!payload.work_date)throw Error('자료 제목과 작업일을 입력해 주세요.');preview=await api('/tbm/api/preview',payload);renderTbm();}
 $('draft-card').hidden=false;message('초안이 준비됐습니다. 내용과 근거를 검토한 뒤 저장해 주세요.');
});
function renderDraft(){$('draft').replaceChildren();for(const [i,item]of run.data.candidates.entries()){const card=document.createElement('article');card.className='review-item';const h=document.createElement('h3');h.textContent=`${i+1}. ${item.hazard}`;const currentLabel=document.createElement('label');currentLabel.textContent='현재 안전조치 · 확인한 내용만 직접입력';const current=document.createElement('textarea');current.dataset.current=String(i);current.rows=2;const proposedLabel=document.createElement('label');proposedLabel.textContent='AI 추가 대책 · 필요한 내용을 수정해 주세요';const proposed=document.createElement('textarea');proposed.dataset.proposed=String(i);proposed.value=item.proposed_reduction_measures.join('\n');card.append(h,currentLabel,current,proposedLabel,proposed);$('draft').append(card);}}
function renderTbm(){$('draft').replaceChildren();for(const item of preview.lesson?.cards||[]){const card=document.createElement('article');card.className='review-item';const h=document.createElement('h3');h.textContent=item.stage;card.append(h);for(const [label,key]of[['예상 위험','scenario'],['확인사항','check'],['작업방법','method'],['작업자 질문','question']]){const p=document.createElement('p');p.textContent=label+': '+item[key];card.append(p);}$('draft').append(card);}for(const visual of preview.visual_assets||[]){const img=document.createElement('img');img.src='/tbm/api/visuals/'+encodeURIComponent(visual.key)+'.png';img.alt='작업별 안전교육 도식';img.width=300;img.loading='lazy';$('draft').append(img);}const details=document.createElement('details');const title=document.createElement('summary');title.textContent='공식 원문 근거 확인';const text=document.createElement('pre');text.className='source';text.textContent=preview.review_text||preview.notice||'';details.append(title,text);$('draft').append(details);}
$('save').onclick=()=>action(async()=>{
 if(mode==='ra'){if(!run)throw Error('먼저 초안을 생성해 주세요.');if(!site)site=await api('/api/v1/sites',{name:'심사위원 체험용 가상 물류창고'});
 const risks=run.data.candidates.map((x,i)=>({hazard:x.hazard,origin_run_id:run.run_id,current_measures:document.querySelector(`[data-current="${i}"]`).value||null,measures:document.querySelector(`[data-proposed="${i}"]`).value.split('\n').filter(x=>x.trim()).map(text=>({text}))}));
 saved=await api('/api/v1/assessments',{site_id:site.site_id,title:$('title').value.trim()||'체험 평가표',assessment_date:$('date').value||null,document_state:'saved',tasks:[{name:$('title').value.trim()||'체험 작업',description:$('work').value.trim(),risk_items:risks}]},'POST',saveKey);}
 else{if(!preview?.preview_id)throw Error('먼저 교육자료를 생성해 주세요.');saved=await api('/tbm/api/documents',{...tbmPayload(),reviewed:false,review_text:'',expected_version:0,document_id:null,request_id:saveKey,preview_id:preview.preview_id});}
 $('download').hidden=false;$('saved').textContent='체험 공간에 저장했습니다. 파일을 다운로드할 수 있습니다.';message('저장 완료. 실제 안전조치 이행·교육 실시 완료를 뜻하지 않습니다.');
});
$('download').onclick=()=>action(async()=>{if(!saved)throw Error('먼저 저장해 주세요.');const path=mode==='ra'?`/api/v1/assessments/${saved.assessment_id}/export.xlsx?expected_version=${saved.version}`:`/tbm/api/documents/${saved.tbm_id}/export.pptx?version=${saved.version}`;const blob=await api(path,undefined,'GET',null,true);const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=mode==='ra'?'SafeMate-체험-평가표.xlsx':'SafeMate-체험-TBM.pptx';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);message('파일을 다운로드했습니다.');});
$('date').value=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Seoul',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
action(async()=>{const session=await api('/demo/session',{});csrf=session.csrf;message('체험 준비 완료. 예시 작업을 선택하거나 직접입력해 주세요.');});
