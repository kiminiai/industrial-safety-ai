import {useEffect, useState} from 'react';
import {Link, useNavigate, useLocation} from 'react-router-dom';
import {getApi, errorMessage, editableAssessment, capabilities, downloadFile} from '../api/connection';
import '../styles/assessment-list.css';

export default function AssessmentListPage() {
    const navigate = useNavigate(), {state} = useLocation();
    const [items, setItems] = useState([]), [total, setTotal] = useState(0), [page, setPage] = useState(0), [q, setQ] = useState(''), [filter, setFilter] = useState(''), [from, setFrom] = useState(''), [to, setTo] = useState('');
    const [busy, setBusy] = useState(false), [error, setError] = useState('');

    async function load() {
        setBusy(true);
        setError('');
        try {
            const r = await getApi().listAssessments({
                q,
                document_state: filter || undefined,
                date_from: from || undefined,
                date_to: to || undefined,
                limit: 10,
                offset: page * 10
            });
            setItems(r.items);
            setTotal(r.total);
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    useEffect(() => {
        let active = true;
        setBusy(true);
        setError('');
        getApi().listAssessments({
            q,
            document_state: filter || undefined,
            date_from: from || undefined,
            date_to: to || undefined,
            limit: 10,
            offset: page * 10
        }).then(r => {
            if (active) {
                setItems(r.items);
                setTotal(r.total);
            }
        }).catch(e => active && setError(errorMessage(e))).finally(() => active && setBusy(false));
        return () => {
            active = false;
        };
    }, [page, q, filter, from, to]);

    async function edit(item) {
        setBusy(true);
        setError('');
        try {
            const d = await getApi().getAssessment(item.assessment_id);
            navigate('/assessment/draft', {
                state: {
                    payload: editableAssessment(d),
                    assessmentId: d.assessment_id,
                    version: d.version
                }
            });
        } catch (e) {
            setError(errorMessage(e));
            setBusy(false);
        }
    }

    async function download(item, csv) {
        setBusy(true);
        setError('');
        try {
            downloadFile(await (csv ? getApi().downloadAssessmentCsv(item.assessment_id, item.version) : getApi().downloadAssessment(item.assessment_id, item.version)));
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    return <div className="assessment-list-page">
        <div className="assessment-list-header"><h2>평가표 목록</h2></div>
        {state?.message && <p role="status" className="api-notice">{state.message}</p>}
        <p className="api-notice">서버 저장본을 조회합니다. 작성중·저장본은 제출·승인·조치 완료와 다릅니다.</p>
        <div className="assessment-filter-area"><input aria-label="검색어" value={q} placeholder="제목·현장·작업명 검색"
                                                       onChange={e => {
                                                           setQ(e.target.value);
                                                           setPage(0);
                                                       }}/><select aria-label="문서 상태" value={filter} onChange={e => {
            setFilter(e.target.value);
            setPage(0);
        }}>
            <option value="">전체 상태</option>
            <option value="draft">작성중</option>
            <option value="saved">저장본</option>
        </select><label>평가 시작일<input type="date" value={from} onChange={e => {
            setFrom(e.target.value);
            setPage(0);
        }}/></label><label>평가 종료일<input type="date" value={to} onChange={e => {
            setTo(e.target.value);
            setPage(0);
        }}/></label>
            <button onClick={load} disabled={busy}>새로고침</button>
        </div>
        {error && <p role="alert" className="api-notice api-error">{error}</p>}
        {busy && <p role="status">서버 처리 중…</p>}
        <div className="assessment-table-wrapper">
            <table className="assessment-table">
                <thead>
                <tr>
                    <th>평가표</th>
                    <th>평가일</th>
                    <th>상태</th>
                    <th>버전</th>
                    <th>파일 다운로드</th>
                </tr>
                </thead>
                <tbody>{items.map(a => <tr key={a.assessment_id}>
                    <td>
                        <button className="work-name-button" disabled={busy} onClick={() => edit(a)}>{a.title}</button>
                    </td>
                    <td>{a.assessment_date || '미입력'}</td>
                    <td>{a.document_state === 'saved' ? '저장본' : '작성중'}</td>
                    <td><Link className="revision-link" aria-label={a.title + ' 수정 이력'} state={{title: a.title}}
                              to={'/assessments/' + encodeURIComponent(a.assessment_id) + '/history'}>버전 {a.version} ·
                        이력</Link><br/><Link className="revision-link" aria-label={a.title + ' 저장본 현장 검토'}
                                            to={'/assessments/' + encodeURIComponent(a.assessment_id) + '/reviews/' + a.version}>현장
                        검토</Link></td>
                    <td>
                        <div className="api-actions">
                            <button
                                disabled={busy || a.document_state !== 'saved' || !capabilities()?.assessment_excel?.enabled}
                                onClick={() => download(a, false)}>Excel 다운로드
                            </button>
                            <button
                                disabled={busy || a.document_state !== 'saved' || !capabilities()?.assessment_csv?.enabled}
                                onClick={() => download(a, true)}>CSV 다운로드
                            </button>
                        </div>
                    </td>
                </tr>)}</tbody>
            </table>
            {!busy && !items.length && <p>저장된 평가표가 없습니다.</p>}</div>
        <div className="api-pagination">
            <button disabled={busy || page === 0} onClick={() => setPage(page - 1)}>이전</button>
            <span>{page + 1}페이지 · 총 {total}건</span>
            <button disabled={busy || (page + 1) * 10 >= total} onClick={() => setPage(page + 1)}>다음</button>
        </div>
    </div>;
}
