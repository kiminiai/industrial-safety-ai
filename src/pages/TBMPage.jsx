import {useEffect, useRef, useState} from 'react';
import {getApi, capabilities, errorMessage, downloadFile} from '../api/connection';
import {newRequestKey} from '../api/risk-api.mjs';
import TbmMessageInput from '../components/TbmMessageInput';
import TbmFormatRequest from '../components/TbmFormatRequest';
import {telemetry} from '../telemetry';
import '../styles/TBMPage.css';

const fieldLabels = {
    work_text: ['당일 작업 내용', 7000], weather: ['확인한 날씨', 1000], changes: ['변경사항', 3000],
    company_rules: ['회사 안전 기준', 5000], work_plan: ['작업계획', 5000], additional_notes: ['추가 안내', 3000],
};

function emptyForm(site = '') {
    return {
        site_id: site,
        title: '',
        work_date: new Date().toLocaleDateString('sv-SE'),
        prepared_by: '',
        assessment_reference: null,
        reference_chunk_ids: [], ...Object.fromEntries(Object.keys(fieldLabels).map(k => [k, '']))
    };
}

function payload(form) {
    const result = {...form};
    for (const field of ['prepared_by', 'weather', 'changes', 'company_rules', 'work_plan', 'additional_notes']) {
        result[field] = result[field] || null;
    }
    return result;
}

export default function TBMPage() {
    const [form, setForm] = useState(emptyForm);
    const [sites, setSites] = useState([]), [assessments, setAssessments] = useState([]), [saved, setSaved] = useState([]);
    const [doc, setDoc] = useState(null), [sections, setSections] = useState([]);
    const [busy, setBusy] = useState(false), [error, setError] = useState('');
    const pending = useRef(null);
    const features = capabilities()?.tbm_preparation;
    useEffect(()=>{if(features?.enabled)telemetry.enter('tbm','a');},[features?.enabled]);
    const formDirty = doc && JSON.stringify(payload(form)) !== JSON.stringify(payload({...emptyForm(), ...doc.input}));
    const edits = JSON.stringify(sections) !== JSON.stringify(doc?.education?.sections || []);
    useEffect(() => {
        if (!features?.enabled) return;
        let active = true;
        Promise.all([getApi().listSites({limit: 100}), getApi().listTbmPreparations({limit: 100})])
            .then(([s, t]) => {
                if (active) {
                    setSites(s.items);
                    setSaved(t.items);
                    setForm(v => v.site_id ? v : {...v, site_id: s.items[0]?.site_id || ''});
                }
            })
            .catch(e => active && setError(errorMessage(e)));
        return () => {
            active = false;
        };
    }, [features?.enabled]);
    useEffect(() => {
        let active = true;
        setAssessments([]);
        if (form.site_id) getApi().listAssessments({site_id: form.site_id, document_state: 'saved', limit: 100})
            .then(r => active && setAssessments(r.items)).catch(e => active && setError(errorMessage(e)));
        return () => {
            active = false;
        };
    }, [form.site_id]);

    function field(name, value) {
        setForm(prev => ({...prev, [name]: value}));
    }

    function keyFor(input) {
        const signature = JSON.stringify(input);
        if (pending.current?.signature !== signature) pending.current = {signature, key: newRequestKey()};
        return pending.current.key;
    }

    function show(d) {
        setDoc(d);
        setForm({...emptyForm(), ...d.input});
        setSections(structuredClone(d.education?.sections || []));
        pending.current = null;
    }

    async function operation(fn) {
        if (busy) return;
        setBusy(true);
        setError('');
        try {
            await fn();
        } catch (reason) {
            setError(errorMessage(reason));
        } finally {
            setBusy(false);
        }
    }

    function saveInput(e) {
        e.preventDefault();
        if (edits && !window.confirm('교육자료의 미저장 문구를 닫고 준비 정보를 저장할까요?')) return;
        return operation(async () => {
            const input = payload(form);
            const update = doc && {...input, expected_version: doc.version};
            const d = await telemetry.wait(()=>doc ? getApi().updateTbmPreparation(doc.tbm_id, update, keyFor([doc.tbm_id, update]))
                : getApi().createTbmPreparation(input, keyFor(input)));
            show(d);
            telemetry.enter('tbm','b');
            setSaved((await getApi().listTbmPreparations({limit: 100})).items);
        });
    }

    const open = id => operation(async () => {
        if ((formDirty || edits || (!doc && (form.title || form.work_text))) && !window.confirm('저장하지 않은 입력을 닫고 기존 자료를 열까요?')) return;
        const opened=await telemetry.wait(()=>getApi().getTbmPreparation(id));
        show(opened);
        telemetry.enter('tbm',opened.education?'c':'b',{fresh:true});
    });
    const saveSections = (version, context, items) => operation(async () => {
        telemetry.enter('tbm','c');
        const data = {expected_version: version, context_sha256: context, sections: items};
        show(await telemetry.wait(()=>getApi().editTbmEducation(doc.tbm_id, data, keyFor([doc.tbm_id, data]))));
    });
    if (!features?.enabled) return <p className="api-notice">TBM 자료 준비 기능이 비활성화되어 있습니다.</p>;
    return <div className="tbm-page"><h2>TBM 교육자료 준비</h2>
        {features.conversational_input && <TbmMessageInput key={doc?.tbm_id || 'new'} disabled={busy}
                                                           values={Object.fromEntries(Object.keys(fieldLabels).map(k => [k, form[k]]))}
                                                           onApply={field}/>}
        <form className="api-fields" onSubmit={saveInput}>
            <fieldset disabled={busy} className="api-fields">
                <label>현장<select required aria-label="현장" value={form.site_id} onChange={e => setForm(v => ({
                    ...v,
                    site_id: e.target.value,
                    assessment_reference: null
                }))}>
                    <option value="">현장 선택</option>
                    {sites.map(s => <option key={s.site_id} value={s.site_id}>{s.name}</option>)}</select></label>
                <label>자료 제목<input required maxLength={300} value={form.title}
                                   onChange={e => field('title', e.target.value)}/></label>
                <label>작업일<input required type="date" value={form.work_date}
                                 onChange={e => field('work_date', e.target.value)}/></label>
                <label>작성자<input maxLength={100} value={form.prepared_by || ''}
                                 onChange={e => field('prepared_by', e.target.value)}/></label>
                {Object.entries(fieldLabels).map(([key, [label, max]]) => <label key={key}>{label}<textarea
                    aria-label={label}
                    required={key === 'work_text'} maxLength={max} value={form[key] || ''}
                    onChange={e => field(key, e.target.value)}/></label>)}
                <label>참고할 저장 평가표<select aria-label="참고할 저장 평가표" value={form.assessment_reference?.assessment_id || ''}
                                         onChange={e => {
                                             const a = assessments.find(a => a.assessment_id === e.target.value);
                                             field('assessment_reference', a ? {
                                                 assessment_id: a.assessment_id,
                                                 version: a.version
                                             } : null);
                                         }}>
                    <option value="">선택 안 함</option>
                    {form.assessment_reference && !assessments.some(a => a.assessment_id === form.assessment_reference.assessment_id) &&
                        <option value={form.assessment_reference.assessment_id}>기존 참조 ·
                            버전 {form.assessment_reference.version}</option>}
                    {assessments.map(a => <option key={a.assessment_id} value={a.assessment_id}>{a.title} ·
                        버전 {a.version}</option>)}</select></label>
                {form.assessment_reference && <small>연결된 버전 {form.assessment_reference.version}</small>}
                <button disabled={!form.site_id || (doc && !formDirty)}>TBM 준비 정보 저장</button>
            </fieldset>
        </form>
        {error && <p role="alert" className="api-notice api-error">{error}</p>}
        <details>
            <summary>기존 TBM 자료 열기</summary>
            {saved.map(d => <button key={d.tbm_id} disabled={busy}
                                    onClick={() => open(d.tbm_id)}>{d.title} · {d.work_date}</button>)}</details>
        {doc && <section><h3>{doc.input.title} · 버전 {doc.version}</h3><p>{doc.notice}</p>{doc.warnings.map((w, i) => <p
            key={i}>{w}</p>)}
            <button disabled={busy || formDirty || !!doc.education}
                    onClick={() => operation(async () => {
                        telemetry.enter('tbm','b');
                        show(await telemetry.wait(()=>getApi().generateTbmEducation(doc.tbm_id, doc.version, keyFor(['education', doc.tbm_id, doc.version]))));
                        telemetry.enter('tbm','c');
                    })}>교육자료
                템플릿 구성
            </button>
            {features.request_adaptation && doc.education && !formDirty && !edits &&
                <TbmFormatRequest key={doc.tbm_id + ':' + doc.version} doc={doc} busy={busy} operation={operation}
                                  onSave={p => saveSections(p.expected_version, p.context_sha256, p.sections)}/>}
            {sections.map((s, i) => <label className="api-fields" key={i}>{s.title}<textarea aria-label={s.title}
                                                                                             value={s.text}
                                                                                             disabled={busy || formDirty}
                                                                                             onChange={e => setSections(prev => prev.map((x, j) => j === i ? {
                                                                                                 ...x,
                                                                                                 text: e.target.value
                                                                                             } : x))}/></label>)}
            {doc.education && <div className="api-actions">
                <button disabled={busy || formDirty || !edits}
                        onClick={() => saveSections(doc.version, doc.education.context_sha256, sections)}>검토한 교육자료 저장
                </button>
                <button disabled={busy || formDirty || edits || !features.pptx}
                        onClick={() => operation(async () => {
                            telemetry.enter('tbm','d');
                            downloadFile(await telemetry.wait(()=>getApi().downloadTbmEducation(doc.tbm_id, doc.version)));
                            telemetry.finish('tbm');
                        })}>PPTX
                    다운로드
                </button>
            </div>}
            <button disabled={busy} onClick={() => {
                if ((formDirty || edits) && !window.confirm('저장하지 않은 입력을 닫을까요?')) return;
                setDoc(null);
                setSections([]);
                setForm(emptyForm(form.site_id));
                setError('');
                pending.current = null;
                telemetry.enter('tbm','a',{fresh:true});
            }}>새 자료 작성
            </button>
        </section>}
    </div>;
}
