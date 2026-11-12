import {useEffect, useRef, useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {getApi, errorMessage, capabilities} from '../api/connection';
import {newRequestKey} from '../api/risk-api.mjs';
import SiteEditor from '../components/SiteEditor';
import WorkConditionQuestion from '../components/WorkConditionQuestion';
import '../styles/pages.css';

export default function TaskInputPage() {
    const navigate = useNavigate(), generation = useRef(null), resultHeading = useRef(null), titleInput = useRef(null),
        workInput = useRef(null);
    const [sites, setSites] = useState([]), [site, setSite] = useState(''), [siteName, setSiteName] = useState('');
    const [title, setTitle] = useState(''), [work, setWork] = useState(''), [conditions, setConditions] = useState('');
    const [author, setAuthor] = useState('');
    const [results, setResults] = useState(null), [selected, setSelected] = useState([]), [draft, setDraft] = useState(null), [picks, setPicks] = useState([]);
    const [busy, setBusy] = useState(false), [error, setError] = useState('');
    useEffect(() => {
        let live = true;
        getApi().listSites({limit: 100}).then(r => {
            if (live) {
                setSites(r.items);
                setSite(r.items[0]?.site_id || '');
            }
        }).catch(e => live && setError(errorMessage(e)));
        return () => {
            live = false;
        };
    }, []);
    useEffect(() => {
        if (results && resultHeading.current) {
            resultHeading.current.focus({preventScroll: true});
            resultHeading.current.scrollIntoView({block: 'start'});
        }
    }, [results]);

    function invalidate() {
        setResults(null);
        setSelected([]);
        setDraft(null);
        setPicks([]);
        generation.current = null;
    }

    async function addSite() {
        if (!siteName.trim()) return;
        setBusy(true);
        setError('');
        try {
            const s = await getApi().createSite({name: siteName});
            setSites(v => [s, ...v]);
            setSite(s.site_id);
            setSiteName('');
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    async function search(e) {
        e.preventDefault();
        if (busy) return;
        if (!site) {
            setError('현장을 선택한 뒤 검색해 주세요.');
            return;
        }
        if (!title.trim()) {
            setError('작업명을 입력해 주세요.');
            titleInput.current?.focus();
            return;
        }
        if (!work.trim()) {
            setError('작업 내용을 입력해 주세요. 예: 수동 대차로 물품을 옮기며 경사면을 통과합니다.');
            workInput.current?.focus();
            return;
        }
        setBusy(true);
        setError('');
        try {
            const query = [title.trim(), work.trim(), conditions.trim()].filter(Boolean).join('\n');
            const next = capabilities()?.risk_candidates?.enabled ? await getApi().searchRiskCandidates({query}) : await getApi().search(query, 5);
            if (!Array.isArray(next?.items)) throw new Error('검색 결과 형식을 확인할 수 없습니다. 다시 검색해 주세요.');
            setResults(next);
            setSelected([]);
            setDraft(null);
            setPicks([]);
            generation.current = null;
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    async function excludeCandidate(candidateId) {
        if (!results || busy) return;
        setBusy(true);
        setError('');
        try {
            const next = await getApi().excludeRiskCandidates(results, [candidateId]);
            const valid = new Set(next.items.flatMap(item => [item, ...(item.supporting_documents || [])]).map(item => item.evidence.chunk_id));
            setResults(next);
            setSelected(old => old.filter(id => valid.has(id)));
            setDraft(null);
            setPicks([]);
            generation.current = null;
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    async function generate() {
        setBusy(true);
        setError('');
        try {
            const input = [title, work, conditions].filter(Boolean).join('\n');
            const refs = [...new Map(results.items.flatMap(x => [x, ...(x.supporting_documents || [])]).filter(x => selected.includes(x.evidence.chunk_id)).map(x => [x.evidence.chunk_id, x])).values()];
            const signature = JSON.stringify([input, selected]);
            if (generation.current?.signature !== signature) generation.current = {signature, key: newRequestKey()};
            const d = await getApi().draftFromSelection(input, refs, generation.current.key);
            setDraft(d);
            setPicks([]);
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    async function edit() {
        setBusy(true);
        setError('');
        try {
            const preview = await getApi().previewAssessment(draft.run_id, {
                site_id: site,
                title: title.trim(),
                task_name: title.trim(),
                conditions,
                author_name: author.trim() || null,
                selected_candidate_indexes: picks
            });
            navigate('/assessment/draft', {state: {payload: preview.payload, review: preview.review}});
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    const toggle = (list, set, id) => set(list.includes(id) ? list.filter(x => x !== id) : [...list, id]);

    function startManualDraft() {
        const payload = {
            site_id: site, title: title.trim(), author_name: author.trim() || null,
            assessment_date: null, document_state: 'draft',
            tasks: [{name: title.trim(), description: work, conditions, risk_items: [{hazard: '', measures: []}]}]
        };
        navigate('/assessment/draft', {state: {payload}});
    }

    return <div className="chat-page">
        <header className="chat-header"><h2>위험요인 탐색</h2></header>
        <form onSubmit={search} noValidate className="api-fields"><label>현장<select aria-label="현장" value={site}
                                                                                   onChange={e => setSite(e.target.value)}
                                                                                   disabled={busy}>
            <option value="">현장을 선택하세요</option>
            {sites.map(s => <option key={s.site_id} value={s.site_id}>{s.name}</option>)}</select></label>
            <label>새 현장명<input value={siteName} onChange={e => setSiteName(e.target.value)} disabled={busy}/></label>
            <button type="button" onClick={addSite} disabled={busy || !siteName.trim()}>현장 등록</button>
            {sites.some(s => s.site_id === site) &&
                <SiteEditor key={site} site={sites.find(s => s.site_id === site)} disabled={busy}
                            onSaved={updated => setSites(rows => rows.map(s => s.site_id === updated.site_id ? updated : s))}/>}
            <label>작업명 (필수)<input aria-label="작업명" ref={titleInput} value={title} required maxLength={300}
                                  disabled={busy} onChange={e => {
                setTitle(e.target.value);
                invalidate();
            }}/></label>
            <label>작성자 이름<input value={author} maxLength={100} disabled={busy}
                                onChange={e => setAuthor(e.target.value)}/></label>
            <label>작업 내용 (필수)<textarea ref={workInput} aria-label="작업 내용" value={work} required maxLength={8000}
                                       disabled={busy} onChange={e => {
                setWork(e.target.value);
                invalidate();
            }}/></label>
            <label>확인한 작업조건<textarea aria-label="확인한 작업조건" value={conditions} maxLength={1000} disabled={busy}
                                     onChange={e => {
                                         setConditions(e.target.value);
                                         invalidate();
                                     }}/></label>
            {capabilities()?.clarification?.available &&
                <WorkConditionQuestion title={title} conditions={conditions} disabled={busy}
                                       onApply={value => {
                                           setConditions(value);
                                           invalidate();
                                       }}/>}
            <div className="api-actions">
                <button disabled={busy || !site}>{busy ? '처리 중…' : '위험요인 검색'}</button>
                <button type="button" disabled={busy || !site || !title.trim()} onClick={startManualDraft}>위험요인 직접 작성
                </button>
            </div>
        </form>
        {error && <p className="api-notice api-error" role="alert">{error}</p>}
        {results && <section className="hazard-recommendations"><h3 ref={resultHeading} tabIndex={-1}>위험요인 검색 결과 ·
            후보 {results.items.length}개</h3><p>사용할 대표·보조 근거를 체크하면 아래 AI 초안 생성 버튼을 사용할 수 있습니다.</p><p
            className="api-notice">선택한 근거 {selected.length}/10개. 초안에는 직접 선택한 대표·보조 근거만 사용합니다.</p><p
            className="api-notice">{results.notice}</p>
            {results.review_status === 'needs_human_review' &&
                <p className="api-notice">추천은 현장 적합성 검토 전입니다. 작업과 맞지 않는 후보는 제외하고, 필요한 위험요인이 빠졌는지도 확인하세요.</p>}
            {results.review_flags?.includes('RAW_POOL_DOMINATED_BY_DUPLICATE_RISKS') &&
                <p className="api-notice" role="status">비슷한 위험요인에 검색 문서가 집중돼 있습니다. 추천 개수가 현장의 모든 위험을 뜻하지 않습니다.</p>}
            {results.review_flags?.includes('FEWER_THAN_FIVE_CANDIDATES') && results.items.length > 0 &&
                <p className="api-notice">현재 검색 범위에서 남은 후보는 {results.items.length}개입니다. 부족한 위험요인은 작업조건을 보완하거나 직접 작성해
                    주세요.</p>}
            {!!results.selection?.excluded_candidate_ids?.length &&
                <div className="api-actions"><p>직접 제외한 후보 {results.selection.excluded_candidate_ids.length}개 · 같은 상위 20개
                    문서 범위</p>
                    <button type="button" disabled={busy} onClick={search}>제외 초기화 후 다시 검색</button>
                </div>}
            {!results.items.length &&
                <p role="status">{results.selection?.excluded_candidate_ids?.length ? '현재 검색 범위에서 남은 후보가 없습니다. 제외를 초기화하거나 작업조건을 바꿔 다시 검색해 주세요.' : '검색 결과가 없습니다. 작업명과 조건을 바꿔 다시 검색해 주세요.'}</p>}
            {results.items.map((r, i) => <div className="api-candidate-group"
                                              key={r.candidate_id || r.evidence.chunk_id}><label
                className="hazard-card"><input aria-label={'후보 ' + (i + 1) + ' 대표 근거 선택'} type="checkbox"
                                               disabled={busy || (!selected.includes(r.evidence.chunk_id) && selected.length >= 10)}
                                               checked={selected.includes(r.evidence.chunk_id)} onChange={() => {
                toggle(selected, setSelected, r.evidence.chunk_id);
                setDraft(null);
                setPicks([]);
            }}/>
                <div className="hazard-info">
                    <strong>후보 {i + 1} · {r.risk_factor || r.metadata?.risk_factor || r.evidence.management_id}</strong>{r.review_flags?.includes('REPRESENTATIVE_CURRENT_MEASURE_MISSING') &&
                    <p className="api-notice">대표 사례에 현재 조치가 미기재돼 있습니다. 현장의 실제 조치를 직접
                        확인하세요.</p>}{r.review_flags?.includes('REPRESENTATIVE_ADDITIONAL_MEASURE_MISSING') &&
                    <p className="api-notice">대표 사례에 추가 대책이 미기재돼 있습니다. 대책이 불필요하다는 뜻은
                        아닙니다.</p>}{r.supporting_documents &&
                    <p>문서 {r.supporting_documents.length}개 · 원본 행 {r.group_source_count}개 / 대표 문서 {r.document_id}</p>}
                    <pre className="api-reference">{r.evidence.text}</pre>
                    <small>{r.evidence.source_name} · 관리번호 {(r.source_ids || [r.evidence.management_id]).join(', ')} ·
                        원본
                        행 {(r.source_records || [{source_row: r.evidence.source_row}]).map(x => x.source_row).join(', ')}</small>
                </div>
            </label>{r.supporting_documents?.length > 1 && <details className="api-reference">
                <summary>보조 문서 {r.supporting_documents.length - 1}개 보기 · 조치는 문서별 확인</summary>
                {r.supporting_documents.filter(s => s.document_id !== r.document_id).map(s => <label
                    className="api-support" key={s.document_id}><input type="checkbox"
                                                                       aria-label={'보조 근거 ' + s.document_id}
                                                                       disabled={busy || (!selected.includes(s.evidence.chunk_id) && selected.length >= 10)}
                                                                       checked={selected.includes(s.evidence.chunk_id)}
                                                                       onChange={() => {
                                                                           toggle(selected, setSelected, s.evidence.chunk_id);
                                                                           setDraft(null);
                                                                           setPicks([]);
                                                                       }}/>
                    <div><strong>{s.document_id}</strong>
                        <pre>{s.evidence.text}</pre>
                        <small>관리번호 {s.source_ids.join(', ')} · 원본
                            행 {s.source_records.map(x => x.source_row).join(', ')}</small></div>
                </label>)}</details>}{capabilities()?.risk_candidates?.human_exclusion && r.candidate_id &&
                <button type="button" disabled={busy} aria-label={'후보 ' + (i + 1) + ' 제외하고 다음 후보 보기'}
                        onClick={() => excludeCandidate(r.candidate_id)}>이 후보 제외하고 다음 후보 보기</button>}</div>)}
            <button className="gen-button" disabled={busy || !selected.length || !capabilities()?.model_connected}
                    onClick={generate}>선택한 근거로 AI 초안 생성
            </button>
            {!capabilities()?.model_connected && <p className="api-notice">서버의 LLM이 연결되어 있지 않습니다. 검색 결과는 유지됩니다.</p>}
            {error && generation.current && <button onClick={() => {
                generation.current = null;
                setError('새 생성 요청을 준비했습니다. 생성 버튼을 눌러 주세요.');
            }} disabled={busy}>새 생성 요청 준비</button>}
        </section>}
        {draft && <section><h3>초안에서 사용할 위험요인 선택</h3><p className="api-notice">{draft.notice}</p>
            {draft.data.candidates.map((c, i) => <label className="hazard-card" key={i}><input type="checkbox"
                                                                                               disabled={busy}
                                                                                               checked={picks.includes(i)}
                                                                                               onChange={() => toggle(picks, setPicks, i)}/>
                <div><strong>{c.hazard}</strong><p>제안 대책: {c.proposed_reduction_measures.join(' / ') || '없음'}</p>
                    <small>근거: {c.citation_chunk_ids.join(', ')}</small></div>
            </label>)}
            {!draft.data.candidates.length && <p>근거에 맞는 초안 후보가 없습니다. 참고자료를 다시 선택해 주세요.</p>}
            <button className="gen-button" onClick={edit} disabled={busy || !picks.length}>선택한 초안 검토·작성</button>
        </section>}</div>;
}
