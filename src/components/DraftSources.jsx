import {useEffect, useState} from 'react';
import {getApi, errorMessage} from '../api/connection';
import {telemetry} from '../telemetry';

function RunSources({runId}) {
  const [run,setRun] = useState(null);
  const [error,setError] = useState('');
  const [attempt,setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    telemetry.wait(()=>getApi().getDraft(runId,{signal:controller.signal})).then(value => {
      if (controller.signal.aborted) return;
      if (value.run_id !== runId || value.status !== 'succeeded') throw new Error('원래 초안을 확인할 수 없습니다.');
      setRun(value);
    }).catch(e => {if (!controller.signal.aborted) setError(errorMessage(e));});
    return () => controller.abort();
  }, [runId,attempt]);
  if (error) return <p role="alert">{error} <button type="button" onClick={()=>{setError('');setAttempt(v=>v+1);}}>다시 조회</button></p>;
  if (!run) return <p role="status">초안 근거를 불러오는 중…</p>;
  const evidence = new Map(run.evidence.map(item => [item.chunk_id,item]));
  return <section><p><strong>초안 생성 당시 작업 내용</strong></p><p>{run.work_text}</p>
    {run.data.candidates.map((candidate,index) => <article key={index} className="study-source">
      <h4>{candidate.hazard}</h4>
      {candidate.proposed_reduction_measures.length > 0 && <p>초안에 제안된 대책 · {candidate.proposed_reduction_measures.join(' / ')}</p>}
      {[...new Set(candidate.citation_chunk_ids)].map(id => {
        const item = evidence.get(id);
        return item ? <details key={id}><summary>{item.source_name} · 원본 {item.source_row}행</summary>
          <p>관리번호 {item.management_id || '미기록'}</p><p className="study-original">{item.text}</p>
        </details> : <p key={id}>이 인용의 원문을 조회할 수 없습니다.</p>;
      })}
    </article>)}
  </section>;
}

export default function DraftSources({runId,label='생성 당시 초안과 인용 원문 보기'}) {
  const [open,setOpen] = useState(false);
  return <details className="api-reference" onToggle={e=>{setOpen(e.currentTarget.open);if(e.currentTarget.open)telemetry.buttonClick('review_open_evidence');}}>
    <summary>{label}</summary>
    {open && <RunSources runId={runId}/>}
  </details>;
}
