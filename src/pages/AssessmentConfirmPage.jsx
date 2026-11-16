import {useLocation,useNavigate} from 'react-router-dom';
import {useEffect,useRef,useState} from 'react';
import {telemetry} from '../telemetry';
import {getApi,errorMessage} from '../api/connection';
import {newRequestKey} from '../api/risk-api.mjs';
import '../styles/confirm.css';
import {measureStatuses} from '../components/MeasureEditor';
export default function AssessmentConfirmPage(){
 const {state}=useLocation(),navigate=useNavigate(),pending=useRef(null);
 const [mode,setMode]=useState(state?.payload?.document_state||'draft'),[checks,setChecks]=useState(null),[busy,setBusy]=useState(false),[error,setError]=useState(''),[ack,setAck]=useState(false);
 useEffect(()=>{if(state?.payload)telemetry.enter('assessment','c');},[!!state?.payload]);
 if(!state?.payload)return <div><p>검토할 내용이 없습니다.</p><button onClick={()=>navigate('/assessments')}>목록으로</button></div>;
 const payload={...state.payload,document_state:mode};
 async function check(){setBusy(true);setError('');try{setChecks(await getApi().checkAssessment(payload));setAck(false);}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
 async function save(){setBusy(true);setError('');try{
 const body=state.assessmentId?{...payload,expected_version:state.version}:payload,signature=JSON.stringify(body);
 if(pending.current?.signature!==signature)pending.current={signature,key:newRequestKey()};
 telemetry.enter('assessment','d');
 const saved=await telemetry.wait(()=>state.assessmentId?getApi().updateAssessment(state.assessmentId,body,pending.current.key):getApi().createAssessment(body,pending.current.key));
 if(saved.document_state==='saved')telemetry.finish('assessment');
 navigate('/assessments',{state:{savedId:saved.assessment_id,message:'서버에 저장했습니다. 버전 '+saved.version}});
 }catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
 return <div className="assessment-confirm-page"><h2>최종 검토 및 저장</h2><div className="confirm-work-name"><strong>{payload.title}</strong></div>
 {payload.tasks.map((t,ti)=><section key={ti}><h3>{t.name}</h3><p>{t.description}</p>{t.risk_items.map((r,ri)=><article className="confirm-hazard-card" key={ri}><strong>{r.hazard}</strong><p>현재 조치: {r.current_measures||'미입력'}</p><p>현재 수준: {r.current_risk_level||'미입력'} / 개선 후: {r.expected_risk_level||'미입력'}</p><p>채택한 추가 대책:</p><ul>{r.measures.map((m,i)=><li key={i}>{m.text} · {measureStatuses[m.implementation?.status||'unconfirmed']}{m.implementation?.status==='implemented'&&<> · 확인자: {m.implementation.confirmed_by||'미입력'} · 확인일: {m.implementation.confirmed_on||'미입력'}</>}{m.implementation?.note&&<> · 메모: {m.implementation.note}</>}</li>)}</ul><p>담당: {r.assignee_name||'미입력'} · 예정일: {r.due_date||'미입력'}</p></article>)}</section>)}
 <label className="api-fields">저장 상태<select aria-label="저장 상태" disabled={busy} value={mode} onChange={e=>{setMode(e.target.value);setChecks(null);setAck(false);}}><option value="draft">작성중 (임시 저장)</option><option value="saved">저장본 (파일 출력 가능)</option></select></label>
 <p className="api-notice">저장은 제출·승인이나 안전조치 완료를 뜻하지 않습니다.</p>
 {error&&<p role="alert" className="api-notice api-error">{error}</p>}
 {checks&&<section className="api-notice"><strong>입력 확인사항 {checks.warning_count}건</strong><ul>{checks.warnings.map((w,i)=><li key={i}>{w.message} ({w.field})</li>)}</ul><p>{checks.notice}</p><label><input type="checkbox" checked={ack} disabled={busy} onChange={e=>setAck(e.target.checked)}/> 확인사항을 검토했습니다.</label></section>}
 <div className="api-actions"><button disabled={busy} onClick={()=>navigate('/assessment/draft',{state:{...state,payload}})}>내용 수정</button><button disabled={busy} onClick={check}>입력 누락 확인</button><button disabled={busy||!checks||!ack} onClick={save}>{busy?'처리 중…':'서버에 저장'}</button></div></div>;
}
