import {useState} from 'react';
export const measureStatuses={unconfirmed:'이행 미확인',not_started:'미착수',in_progress:'진행 중',implemented:'이행 완료(사용자 기록)'};

export default function MeasureEditor({risk,onChange}) {
 const [current,setCurrent]=useState(risk.current_measures||'');
 function currentChange(value){
  setCurrent(value);
  const items=value.split('\n').map(s=>s.trim()).filter(Boolean);
  onChange({current_measures:items.join('\n'),current_measure_items:items});
 }
 function update(index,patch){onChange({measures:risk.measures.map((m,i)=>i===index?{...m,...patch}:m)});}
 function implementation(index,patch){
  const old=risk.measures[index].implementation||{status:'unconfirmed'};
  const next={...old,...patch};
  if(next.status!=='implemented'){delete next.confirmed_by;delete next.confirmed_on;}
  update(index,{implementation:next});
 }
 return <>
  <label>현재 안전보건조치<textarea aria-label="현재 안전보건조치" value={current} maxLength={10000}
   onChange={e=>currentChange(e.target.value)} placeholder="현장에서 시행 중인 조치를 한 줄에 하나씩 입력해 주세요."/></label>
  <small>현재 조치는 최대 30개입니다. 추가 대책의 이행 상태를 바꿔도 현재 조치로 자동 이동하지 않습니다.</small>
  <h3>채택한 추가 위험 감소 대책</h3>
  <p>평가표에 채택한 대책과 실제 현장 이행 기록을 구분해 주세요. 완료는 사용자가 입력한 기록입니다.</p>
  {risk.measures.map((measure,index)=><fieldset key={index} className="api-fields"><legend>추가 대책 {index+1}</legend>
   <label>추가 위험 감소 대책<textarea aria-label={`추가 위험 감소 대책 ${index+1}`} value={measure.text} maxLength={10000}
    onChange={e=>update(index,{text:e.target.value,...(measure.implementation?{implementation:{status:'unconfirmed'}}:{})})}/></label>
   <small>대책 문장을 변경하면 기존 이행 확인을 미확인으로 되돌립니다.</small>
   <label>이행 상태<select aria-label={`이행 상태 ${index+1}`} value={measure.implementation?.status||'unconfirmed'}
    onChange={e=>implementation(index,{status:e.target.value})}>{Object.entries(measureStatuses).map(([value,name])=><option key={value} value={value}>{name}</option>)}</select></label>
   {measure.implementation?.status==='implemented'&&<>
    <label>확인자<input aria-label={`확인자 ${index+1}`} maxLength={300} value={measure.implementation.confirmed_by||''} onChange={e=>implementation(index,{confirmed_by:e.target.value||null})}/></label>
    <label>확인일<input type="date" aria-label={`확인일 ${index+1}`} value={measure.implementation.confirmed_on||''} onChange={e=>implementation(index,{confirmed_on:e.target.value||null})}/></label>
    <small>이행 완료 기록에는 확인자와 확인일을 모두 입력해 주세요.</small>
   </>}
   <label>이행 메모<textarea aria-label={`이행 메모 ${index+1}`} maxLength={10000} value={measure.implementation?.note||''} onChange={e=>implementation(index,{note:e.target.value||null})}/></label>
   <button type="button" onClick={()=>onChange({measures:risk.measures.filter((_,i)=>i!==index)})}>추가 대책 {index+1} 삭제</button>
  </fieldset>)}
  <button type="button" disabled={risk.measures.length>=30} onClick={()=>onChange({measures:[...risk.measures,{text:'',implementation:{status:'unconfirmed'}}]})}>추가 대책 추가</button>
 </>;
}
