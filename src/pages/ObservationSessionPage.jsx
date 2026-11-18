import {useEffect, useRef, useState} from 'react';
import {Link} from 'react-router-dom';
import ObservationForm from '../components/ObservationForm';
import {capabilities, errorMessage, getApi} from '../api/connection';
import {telemetry} from '../telemetry';
import '../styles/field-review.css';

function TargetPicker({selected, onSelect, locked}) {
    const [query, setQuery] = useState(''), [rows, setRows] = useState([]), [error, setError] = useState('');
    const [busy, setBusy] = useState(false), [total, setTotal] = useState(null), [offset, setOffset] = useState(0);
    const controller = useRef(null), searchText = useRef('');
    useEffect(() => () => controller.current?.abort(), []);

    async function search(start, term) {
        controller.current?.abort();
        const abort = new AbortController();
        controller.current = abort;
        setBusy(true);
        setError('');
        try {
            const result = await telemetry.wait(()=>getApi().listAssessments({
                q: term,
                document_state: 'saved',
                limit: 20,
                offset: start
            }, {signal: abort.signal}));
            if (!abort.signal.aborted) {
                setRows(result.items);
                setTotal(result.total);
                setOffset(start);
                searchText.current = term;
            }
        } catch (reason) {
            if (!abort.signal.aborted) setError(errorMessage(reason));
        } finally {
            if (!abort.signal.aborted) setBusy(false);
        }
    }

    return <fieldset className="study-method" disabled={locked}>
        <legend>관찰한 SafeMate 결과물</legend>
        <label>저장본 검색어<input maxLength={300} value={query} onChange={e => setQuery(e.target.value)}
                             onKeyDown={e => {
                                 if (e.key === 'Enter') {
                                     e.preventDefault();
                                     search(0, query);
                                 }
                             }}/></label>
        <button type="button" data-telemetry-target="find_observation_target" disabled={busy} onClick={() => search(0, query)}>저장본 찾기</button>
        {error && <p role="alert">{error}</p>}
        {rows.map(row => <button type="button" key={row.assessment_id} onClick={() => onSelect(row)}>{row.title} ·
            버전 {row.version} 선택</button>)}
        {total === 0 && <p>일치하는 저장본이 없습니다.</p>}
        {total > 20 && <div>
            <button type="button" disabled={busy || offset === 0}
                    onClick={() => search(offset - 20, searchText.current)}>이전 저장본
            </button>
            <button type="button" disabled={busy || offset + 20 >= total}
                    onClick={() => search(offset + 20, searchText.current)}>다음 저장본
            </button>
        </div>}
        {selected && <p role="status">연결한 저장본 · {selected.title} · 버전 {selected.version}</p>}
    </fieldset>;
}

export default function ObservationSessionPage() {
    const [target, setTarget] = useState(null);
    return <section className="field-review"><Link to="/">← 홈</Link><h2>작업 관찰 시작</h2>
        {capabilities()?.field_observations?.enabled ? <>
            <p>작성을 시작할 때 시간을 재고, 끝난 뒤 아래에서 실제 저장한 평가표를 선택하세요.</p>
            <Link target="_blank" rel="noopener" to="/assessment/new">새 탭에서 평가표 작성 열기</Link>
            <ObservationForm aid={target?.assessment_id} version={target?.version} onNew={() => setTarget(null)}
                             renderTarget={locked => <TargetPicker selected={target} onSelect={setTarget}
                                                                   locked={locked}/>}/>
        </> : <p>이 환경에서는 관찰 기록 저장소가 준비되지 않았습니다.</p>}
    </section>;
}
