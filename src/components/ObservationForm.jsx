import {useEffect, useRef, useState} from 'react';
import {getApi, downloadFile, errorMessage} from '../api/connection';
import {newRequestKey} from '../api/risk-api.mjs';
import {telemetry} from '../telemetry';

const scenarios = {
  shelf_inventory:'선반 재고 정리', handcart:'수동 대차 운반', rolltainer:'롤테이너 운반·적재',
};
const metrics = {
  seconds:'작성 시간(초)', rework_requests:'보완 요청(회)',
  missed_risks:'중요 위험 누락(건)', unsuitable_measures:'부적절한 대책(건)',
};
const methods = {manual:'기존 방식', assisted:'SafeMate'};
function blankMethod() {
  return {outcome:'pending',seconds:null,rework_requests:null,missed_risks:null,unsuitable_measures:null};
}
function newObservation() {
  return {participant:'',protocol:'',scenario:'',conditions:'',order:'unrecorded',baseline_reference:'',
    reviewer:'',notes:'',manual:blankMethod(),assisted:blankMethod()};
}
function signed(value) {return value == null ? '미집계' : value > 0 ? '+'+value : String(value);}

export default function ObservationForm({aid,version,renderTarget,onNew}) {
  const [form,setForm] = useState(newObservation);
  const [oid,setOid] = useState(newRequestKey), [saved,setSaved] = useState(null);
  const [records,setRecords] = useState([]), [hasMore,setMore] = useState(false);
  const [page,setPage] = useState(0), [refresh,setRefresh] = useState(0);
  const [dirty,setDirty] = useState(false), [busy,setBusy] = useState(false);
  const [error,setError] = useState(''), [listError,setListError] = useState('');
  const [clock,setClock] = useState(null);
  const started = useRef(0);
  const pickingTarget = Boolean(renderTarget);
  useEffect(() => {
    const controller = new AbortController();
    setListError('');setRecords([]);setMore(false);
    if (!aid || !version || pickingTarget) return;
    telemetry.wait(()=>getApi().listObservations(aid,version,{limit:20,offset:page*20},{signal:controller.signal}))
      .then(result => {if (!controller.signal.aborted) {setRecords(result.items);setMore(result.has_more);}})
      .catch(reason => {if (!controller.signal.aborted) setListError(errorMessage(reason));});
    return () => controller.abort();
  }, [aid,version,page,refresh,pickingTarget]);
  useEffect(() => {
    if (!dirty && !clock) return;
    const warn = event => {event.preventDefault();event.returnValue='';};
    window.addEventListener('beforeunload',warn);
    return () => window.removeEventListener('beforeunload',warn);
  }, [dirty,clock]);
  function change(field,value) {setForm(f => ({...f,[field]:value}));setDirty(true);setError('');}
  function measurement(method,field,value) {
    setForm(f=>({...f,[method]:{...f[method],[field]:value}}));setDirty(true);setError('');
  }
  function load(row) {
    if ((dirty || clock) && !window.confirm('저장하지 않은 관찰 기록을 닫을까요?')) return;
    setClock(null);setForm(row ? structuredClone(row.observation) : newObservation());
    setSaved(row);setOid(row?.observation_id ?? newRequestKey());setDirty(false);setError('');
    if (!row) onNew?.();
  }
  function time(method) {
    if (clock === method) {
      measurement(method,'seconds',Math.max(.1,Math.round((performance.now()-started.current)/100)/10));
      setClock(null);return;
    }
    started.current=performance.now();setClock(method);
  }
  async function save(event) {
    event.preventDefault();
    if (!aid || !version) {setError('관찰한 SafeMate 저장본을 선택해 주세요.');return;}
    if (form.manual.outcome === 'completed' && !form.baseline_reference.trim()) {
      setError('기존 방식의 결과물을 구분할 이름이나 번호를 입력해 주세요.');return;
    }
    if (!form.reviewer.trim() && Object.keys(methods).some(k=>form[k].missed_risks!=null || form[k].unsuitable_measures!=null)) {
      setError('누락·부적절한 대책 건수를 확인한 검토자 코드를 입력해 주세요.');return;
    }
    setBusy(true);setError('');
    try {
      const record = await telemetry.wait(()=>getApi().saveObservation(aid,version,oid,{expected_version:saved?.version ?? 0,observation:form}));
      setSaved(record);setForm(record.observation);setDirty(false);setPage(0);setRefresh(v=>v+1);
    } catch (reason) {
      setError(reason.code==='VERSION_CONFLICT'?'다른 화면에서 바뀐 기록입니다. 입력을 복사하고 기존 기록을 다시 열어 주세요.':errorMessage(reason));
      setRefresh(v=>v+1);
    } finally {setBusy(false);}
  }
  async function exportCsv() {
    setBusy(true);setError('');
    try {downloadFile(await telemetry.wait(()=>getApi().downloadObservations(saved.observation.protocol,saved.observation.scenario)));}
    catch (reason) {setError(errorMessage(reason));} finally {setBusy(false);}
  }
  return <section><h3>작성 방식 비교 관찰</h3>
    <p>같은 참여자가 같은 작업조건으로 작성한 두 결과를 기록하세요. 확인하지 못한 수치는 비워 두세요.</p>
    {!renderTarget && <details><summary>이 버전에 저장한 관찰 기록</summary>
      {listError && <p role="alert">{listError} <button onClick={()=>setRefresh(v=>v+1)}>다시 조회</button></p>}
      {records.length===0 && !listError && <p>표시할 기록이 없습니다.</p>}
      {records.map(row=><button key={row.observation_id} disabled={busy} onClick={()=>load(row)}>{row.observation.participant} · {row.observation.protocol} · {scenarios[row.observation.scenario]} · 기록 {row.version}</button>)}
      {(page>0||hasMore) && <div><button disabled={page===0||busy} onClick={()=>setPage(n=>n-1)}>이전 기록</button>
        <button disabled={!hasMore||busy} onClick={()=>setPage(n=>n+1)}>다음 기록</button></div>}
    </details>}
    <form onSubmit={save}><fieldset disabled={busy} className="api-fields">
      <label>검증 계획 코드<input value={form.protocol} maxLength={100} required onChange={e=>change('protocol',e.target.value)}/></label>
      <label>참여자 코드<input value={form.participant} maxLength={100} required onChange={e=>change('participant',e.target.value)}/></label>
      <label>작업 시나리오<select aria-label="작업 시나리오" required value={form.scenario} onChange={e=>change('scenario',e.target.value)}><option value="">선택</option>
        {Object.entries(scenarios).map(([v,s])=><option key={v} value={v}>{s}</option>)}</select></label>
      <label>공통 작업조건<textarea aria-label="공통 작업조건" required maxLength={3000} value={form.conditions} onChange={e=>change('conditions',e.target.value)}/></label>
      <label>작성 순서<select aria-label="작성 순서" value={form.order} onChange={e=>change('order',e.target.value)}>
        <option value="unrecorded">미기록</option><option value="manual_first">기존 방식 먼저</option><option value="assisted_first">SafeMate 먼저</option></select></label>
      <label>기존 방식 결과물 이름·번호<input value={form.baseline_reference} maxLength={300} onChange={e=>change('baseline_reference',e.target.value)}/></label>
      <label>검토자 코드<input value={form.reviewer} maxLength={100} onChange={e=>change('reviewer',e.target.value)}/></label>
      {Object.entries(methods).map(([method,name])=><fieldset className="study-method" key={method}><legend>{name}</legend>
        <label>작성 결과<select aria-label={name+' 작성 결과'} value={form[method].outcome} onChange={e=>measurement(method,'outcome',e.target.value)}>
          <option value="pending">미기록</option><option value="completed">완료</option><option value="stopped">중단</option></select></label>
        {Object.entries(metrics).map(([metric,label])=><label key={metric}>{label}<input aria-label={name+' '+label}
          type="number" min={metric === 'seconds' ? 0.01 : 0} max={metric==='seconds'?604800:10000} step={metric==='seconds'?'any':'1'}
          disabled={metric==='seconds' && clock===method} value={form[method][metric] ?? ''}
          onChange={e=>measurement(method,metric,e.target.value===''?null:e.target.valueAsNumber)}/></label>)}
        <button type="button" data-telemetry-target={'observation_timer_'+method+'_'+(clock===method?'stop':'start')} disabled={clock!==null && clock!==method} onClick={()=>time(method)}>{name} 시간 측정 {clock===method?'종료':'시작'}</button>
      </fieldset>)}
      <label>반복 입력·보완 요청 등 관찰 메모<textarea aria-label="관찰 메모" maxLength={4000} value={form.notes} onChange={e=>change('notes',e.target.value)}/></label>
      {renderTarget?.(!!saved || busy)}
      <div className="api-actions"><button data-telemetry-target="save_observation" disabled={!dirty || !!clock}>관찰 기록 저장</button><button type="button" data-telemetry-target="new_observation" onClick={()=>load(null)}>새 관찰 기록</button></div>
    </fieldset></form>
    {error && <p className="api-error" role="alert">{error}</p>}
    {saved && !dirty && <section aria-label="저장한 관찰 결과"><h4>저장한 관찰 결과 · 기록 {saved.version}</h4>
      <p>두 작성 방식이 모두 완료된 항목에서 SafeMate 값에서 기존 값을 뺀 차이입니다.</p>
      <dl>{Object.entries(metrics).map(([k,label])=><div key={k}><dt>{label}</dt><dd>{signed(saved.difference[k])}</dd></div>)}</dl>
      <button data-telemetry-target="download_observation_csv" disabled={busy} onClick={exportCsv}>같은 계획·시나리오의 관찰 CSV</button>
    </section>}
  </section>;
}
