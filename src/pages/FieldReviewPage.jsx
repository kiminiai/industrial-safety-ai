import {useEffect, useState} from 'react';
import {Link, useParams} from 'react-router-dom';
import {getApi, capabilities, errorMessage} from '../api/connection';
import DraftSources from '../components/DraftSources';
import ObservationForm from '../components/ObservationForm';
import {telemetry} from '../telemetry';
import '../styles/field-review.css';

function SavedReview({id, version}) {
    const [doc, setDoc] = useState(null), [error, setError] = useState('');
    const [attempt, setAttempt] = useState(0);
    useEffect(() => {
        const controller = new AbortController();
        telemetry.wait(()=>getApi().revision(id, version, {signal: controller.signal})).then(record => {
            if (controller.signal.aborted) return;
            if (record.assessment_id !== id || record.version !== version) throw new Error('선택한 저장본을 확인할 수 없습니다.');
            setDoc(record);
            if(record.document_state==='saved')void telemetry.linkReview(id,version);
        }).catch(reason => {
            if (!controller.signal.aborted) setError(errorMessage(reason));
        });
        return () => controller.abort();
    }, [id, version, attempt]);
    const runs = new Map();
    for (const task of doc?.tasks ?? []) {
        for (const risk of task.risk_items) {
            if (!risk.origin_run_id) continue;
            const names = runs.get(risk.origin_run_id) ?? [];
            names.push(risk.hazard);
            runs.set(risk.origin_run_id, names);
        }
    }
    return <section className="field-review"><Link data-telemetry-target="review_back_list" to="/assessments">← 평가표 목록</Link><h2>저장본 현장 검토</h2>
        {error ? <p role="alert">{error}
                <button data-telemetry-target="retry_saved_review" onClick={() => {
                    setError('');
                    setAttempt(n => n + 1);
                }}>다시 조회
                </button>
            </p>
            : !doc ? <p role="status">저장본을 불러오는 중…</p>
                : <><h3>{doc.title} · 버전 {doc.version}</h3>
                    <p>{[doc.site_name, doc.assessment_date, doc.author_name].filter(Boolean).join(' · ')}</p>
                    {doc.tasks.map(task => <details key={task.task_id} onToggle={e=>{if(e.currentTarget.open)telemetry.buttonClick('review_expand_task');}}>
                        <summary>{task.name} · 위험요인 {task.risk_items.length}개</summary>
                        {task.description && <p>{task.description}</p>}{task.conditions &&
                        <p>작업조건 · {task.conditions}</p>}
                        {task.risk_items.map(r => <article key={r.risk_item_id} className="study-source">
                            <h4>{r.hazard}</h4>
                            <dl>
                                <dt>현재 안전조치</dt>
                                <dd>{r.current_measures || '미입력'}</dd>
                                <dt>추가 대책</dt>
                                <dd>{r.measures.length ?
                                    <ol>{r.measures.map((m, i) => <li key={i}>{m.text}</li>)}</ol> : '미입력'}</dd>
                                <dt>위험성 수준 (현재 → 개선 후)</dt>
                                <dd>{r.current_risk_level || '미입력'} → {r.expected_risk_level || '미입력'}</dd>
                            </dl>
                        </article>)}</details>)}
                    <h3>참고한 AI 초안</h3>
                    {runs.size === 0 && <p>이 버전에 연결된 AI 초안이 없습니다.</p>}
                    {[...runs.entries()].map(([runId, hazards], i) => <section key={runId}>
                        <p>초안 {i + 1}을 사용한 저장 항목 · {hazards.join(' / ')}</p>
                        <DraftSources runId={runId} label={'초안 ' + (i + 1) + '의 전체 제안과 인용 원문 보기'}/>
                    </section>)}
                    {sessionStorage.getItem('userRole') === 'developer' && doc.document_state === 'saved' && capabilities()?.field_observations?.enabled &&
                        <ObservationForm aid={id} version={version}/>}
                </>}
    </section>;
}

export default function FieldReviewPage() {
    const {id, version: text} = useParams();
    const version = Number(text);
    if (!/^[1-9]\d*$/.test(text) || !Number.isSafeInteger(version) || version > 2147483647) {
        return <section><p role="alert">올바른 저장 버전을 선택해 주세요.</p><Link to="/assessments">평가표 목록</Link></section>;
    }
    return <SavedReview key={id + ':' + version} id={id} version={version}/>;
}
