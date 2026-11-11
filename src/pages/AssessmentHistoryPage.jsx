import {useEffect, useState} from 'react';
import {Link, useLocation, useParams} from 'react-router-dom';
import {getApi, errorMessage} from '../api/connection';
import {compareAssessments} from '../utils/assessmentHistory.mjs';
import '../styles/assessment-history.css';

function FieldValue({value}) {
  if (Array.isArray(value) && value.length) return <ol>{value.map((line,index) => <li key={index}>{line}</li>)}</ol>;
  if (!value || Array.isArray(value)) return <span className="revision-empty">미입력</span>;
  return <span>{value}</span>;
}

function Comparison({id, before, after}) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const api = getApi();
    Promise.all([before, after].map(version => api.revision(id, version, {signal:controller.signal})))
      .then(([older, newer]) => {
        if (controller.signal.aborted) return;
        if (older.version !== before || newer.version !== after || older.assessment_id !== id || newer.assessment_id !== id) {
          throw new Error('선택한 저장본과 서버 응답이 다릅니다. 다시 조회해 주세요.');
        }
        setResult({changes:compareAssessments(older, newer), title:newer.title});
      }).catch(reason => {if (!controller.signal.aborted) setError(errorMessage(reason));});
    return () => controller.abort();
  }, [id, before, after, attempt]);
  if (error) return <div role="alert">{error} <button onClick={() => {setError(''); setAttempt(n=>n+1);}}>다시 조회</button></div>;
  if (!result) return <p role="status">두 저장본을 불러오는 중…</p>;
  return <section aria-label="비교 결과"><h3>{result.title} · 버전 {before} → {after}</h3>
    <div className="api-actions"><Link to={'/assessments/'+encodeURIComponent(id)+'/reviews/'+before}>버전 {before} 현장 검토</Link>
      <Link to={'/assessments/'+encodeURIComponent(id)+'/reviews/'+after}>버전 {after} 현장 검토</Link></div>
    {!result.changes.length && <p>두 버전의 작성 내용이 같습니다.</p>}
    {result.changes.map((group,index) => <article key={index} className="revision-group">
      <h4><span>{group.kind}</span> {group.title}</h4>
      {group.fields.map(field => <section key={field.label} className="revision-field">
        <h5>{field.label}</h5><dl>
          {group.kind!=='추가' && <div><dt>버전 {before}</dt><dd><FieldValue value={field.before}/></dd></div>}
          {group.kind!=='제외' && <div><dt>버전 {after}</dt><dd><FieldValue value={field.after}/></dd></div>}
        </dl>
      </section>)}
    </article>)}
  </section>;
}

function History({id}) {
  const {state} = useLocation();
  const [versions, setVersions] = useState(null);
  const [pair, setPair] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    getApi().revisions(id,{signal:controller.signal}).then(({items}) => {
      if (controller.signal.aborted) return;
      const sorted = [...items].sort((a,b) => a.version - b.version);
      setVersions(sorted);
      if (sorted.length >= 2) setPair({before:sorted.at(-2).version, after:sorted.at(-1).version});
    }).catch(reason => {if (!controller.signal.aborted) setError(errorMessage(reason));});
    return () => controller.abort();
  }, [id, attempt]);
  function selectAfter(after) {
    const before = pair.before < after ? pair.before : versions.filter(v => v.version < after).at(-1).version;
    setPair({before, after});
  }
  function options(rows) {
    return rows.map(row => <option key={row.version} value={row.version}>버전 {row.version}</option>);
  }
  return <section className="revision-page"><Link to="/assessments">← 평가표 목록</Link>
    <h2>수정 이력</h2>
    {error ? <div role="alert">{error} <button onClick={() => {setError(''); setAttempt(n=>n+1);}}>다시 조회</button></div>
      : !versions ? <p role="status">저장 이력을 불러오는 중…</p>
      : versions.length === 0 ? <p>저장 이력이 없습니다.</p>
      : versions.length === 1 ? <p>{state?.title && state.title+' · '}버전 {versions[0].version}만 저장되어 있습니다. 다음 저장본부터 변경 내용을 비교할 수 있습니다.</p>
      : pair && <><div className="revision-selectors">
        <label>이전 버전<select value={pair.before} onChange={e=>setPair({...pair,before:Number(e.target.value)})}>{options(versions.filter(v=>v.version<pair.after))}</select></label>
        <label>이후 버전<select value={pair.after} onChange={e=>selectAfter(Number(e.target.value))}>{options(versions.slice(1))}</select></label>
      </div><Comparison key={pair.before+':'+pair.after} id={id} {...pair}/></>}
  </section>;
}

export default function AssessmentHistoryPage() {
  const {id} = useParams();
  return <History key={id} id={id}/>;
}
