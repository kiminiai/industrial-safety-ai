
import {useEffect, useRef, useState} from 'react';
import {
    getApi,
    capabilities,
    errorMessage,
    downloadFile
} from '../api/connection';

import {telemetry} from '../telemetry';
import {newRequestKey} from '../api/risk-api.mjs';
import TbmMessageInput from '../components/TbmMessageInput';
import TbmFormatRequest from '../components/TbmFormatRequest';

import '../styles/TBMPage.css';

const fieldLabels = {
    work_text: ['당일 작업 내용', 7000],
    weather: ['확인한 날씨', 1000],
    changes: ['변경사항', 3000],
    company_rules: ['회사 안전 기준', 5000],
    work_plan: ['작업계획', 5000],
    additional_notes: ['추가 안내', 3000],
};

const optionalFields = [
    'weather',
    'changes',
    'company_rules',
    'work_plan',
    'additional_notes'
];

function emptyForm(site = '') {
    return {
        site_id: site,
        title: '',
        work_date: new Date().toLocaleDateString('sv-SE'),
        prepared_by: '',
        assessment_reference: null,
        reference_chunk_ids: [],
        ...Object.fromEntries(
            Object.keys(fieldLabels).map(k => [k, ''])
        )
    };
}

function payload(form) {
    const result = {...form};

    for (const field of [
        'prepared_by',
        'weather',
        'changes',
        'company_rules',
        'work_plan',
        'additional_notes'
    ]) {
        result[field] = result[field] || null;
    }

    return result;
}

export default function TBMPage() {
    const [step, setStep] = useState(1);

    const [form, setForm] = useState(emptyForm);

    const [sites, setSites] = useState([]);
    const [assessments, setAssessments] = useState([]);
    const [saved, setSaved] = useState([]);

    const [doc, setDoc] = useState(null);
    const [sections, setSections] = useState([]);

    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');

    const [expandedFields, setExpandedFields] = useState([]);
    const [validationErrors, setValidationErrors] = useState({});

    const pending = useRef(null);

    const features = capabilities()?.tbm_preparation;

    useEffect(() => {
        if (features?.enabled) {
            telemetry.enter('tbm', 'tbm_basic_info');
            telemetry.pageEnter('tbm_basic_info');
        }
    }, [features?.enabled]);

    const formDirty = !!doc &&
        JSON.stringify(payload(form)) !==
        JSON.stringify(payload({...emptyForm(), ...doc.input}));

    const edits = JSON.stringify(sections) !==
        JSON.stringify(doc?.education?.sections || []);

    // 현장 및 기존 TBM 자료 불러오기
    useEffect(() => {
        if (!features?.enabled) return;

        let active = true;

        Promise.all([
            getApi().listSites({limit: 100}),
            getApi().listTbmPreparations({limit: 100})
        ])
            .then(([s, t]) => {
                if (!active) return;

                setSites(s.items);
                setSaved(t.items);

                setForm(v => v.site_id
                    ? v
                    : {...v, site_id: s.items[0]?.site_id || ''}
                );
            })
            .catch(e => active && setError(errorMessage(e)));

        return () => {
            active = false;
        };
    }, [features?.enabled]);

    // 선택한 현장의 위험성 평가표 불러오기
    useEffect(() => {
        let active = true;

        setAssessments([]);

        if (form.site_id) {
            getApi().listAssessments({
                site_id: form.site_id,
                document_state: 'saved',
                limit: 100
            })
                .then(r => active && setAssessments(r.items))
                .catch(e => active && setError(errorMessage(e)));
        }

        return () => {
            active = false;
        };
    }, [form.site_id]);

    // 입력값 변경
    function field(name, value) {
        setForm(prev => ({
            ...prev,
            [name]: value
        }));

        setValidationErrors(prev => ({
            ...prev,
            [name]: ''
        }));
    }

    // 필수 입력값 확인
    function validateFields(fields) {
        const errors = {};

        fields.forEach(([name, label]) => {
            if (!String(form[name] || '').trim()) {
                errors[name] = `${label}을(를) 입력해 주세요.`;
            }
        });

        setValidationErrors(errors);

        return Object.keys(errors).length === 0;
    }

    // 중복 요청 방지 키
    function keyFor(input) {
        const signature = JSON.stringify(input);

        if (pending.current?.signature !== signature) {
            pending.current = {
                signature,
                key: newRequestKey()
            };
        }

        return pending.current.key;
    }

    // 문서 불러오기 및 단계 이동
    function show(d) {
        telemetry.enter('tbm', 'tbm_education_review');
        telemetry.pageEnter('tbm_education_review');

        setDoc(d);
        setForm({...emptyForm(), ...d.input});
        setSections(structuredClone(d.education?.sections || []));
        setStep(3);
        setExpandedFields([]);
        setValidationErrors({});
        pending.current = null;
    }

    // 공통 비동기 처리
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

    // STEP 01 → STEP 02
    function goNext(e) {
        e.preventDefault();

        const valid = validateFields([
            ['site_id', '현장'],
            ['title', '자료 제목'],
            ['work_date', '작업일']
        ]);

        if (!valid) return;

        setError('');

        telemetry.buttonClick('next_basic_info');
        telemetry.advance('tbm', 'tbm_work_info');
        telemetry.pageEnter('tbm_work_info');

        setStep(2);
    }

    // STEP 02 → 서버 저장 → STEP 03
    function saveInput(e) {
        e.preventDefault();

        const valid = validateFields([
            ['work_text', '당일 작업 내용']
        ]);

        if (!valid) return;

        setValidationErrors({});

        if (edits && !window.confirm(
            '교육자료의 미저장 문구를 닫고 준비 정보를 저장할까요?'
        )) return;

        telemetry.buttonClick('prepare_education');

        return operation(async () => {
            const input = payload(form);

            const update = doc && {
                ...input,
                expected_version: doc.version
            };

            const d = await telemetry.wait(() => doc
                ? getApi().updateTbmPreparation(
                    doc.tbm_id,
                    update,
                    keyFor([doc.tbm_id, update])
                )
                : getApi().createTbmPreparation(
                    input,
                    keyFor(input)
                ));

            show(d);

            setSaved(
                (await getApi().listTbmPreparations({limit: 100})).items
            );
        });
    }

    // 기존 TBM 자료 열기
    const open = id => operation(async () => {
        if (
            (formDirty || edits || (!doc && (form.title || form.work_text))) &&
            !window.confirm('저장하지 않은 입력을 닫고 기존 자료를 열까요?')
        ) return;

        telemetry.buttonClick('open_saved_tbm');
        show(await getApi().getTbmPreparation(id));
    });

    // 교육자료 수정 저장
    const saveSections = (version, context, items) => {
        telemetry.buttonClick('save_education');

        return operation(async () => {
            const data = {
                expected_version: version,
                context_sha256: context,
                sections: items
            };

            show(
                await telemetry.wait(() => getApi().editTbmEducation(
                    doc.tbm_id,
                    data,
                    keyFor([doc.tbm_id, data])
                ))
            );
        });
    };

    // 교육자료 생성
    function generateEducation() {
        telemetry.buttonClick('generate_education');

        return operation(async () => {
            show(
                await telemetry.wait(() => getApi().generateTbmEducation(
                    doc.tbm_id,
                    doc.version,
                    keyFor(['education', doc.tbm_id, doc.version])
                ))
            );
        });
    }

    // 새 자료 작성
    function newDocument() {
        if (
            (formDirty || edits || (!doc && (form.title || form.work_text))) &&
            !window.confirm('저장하지 않은 입력을 닫고 새 자료를 작성할까요?')
        ) return;

        telemetry.buttonClick('new_tbm_document');
        telemetry.enter('tbm', 'tbm_basic_info', {fresh: true});
        telemetry.pageEnter('tbm_basic_info');

        setDoc(null);
        setSections([]);
        setForm(emptyForm(form.site_id));
        setExpandedFields([]);
        setValidationErrors({});
        setStep(1);
        setError('');
        pending.current = null;
    }

    // 추가 정보 접기 / 펼치기
    function toggleField(name) {
        setExpandedFields(prev =>
            prev.includes(name)
                ? prev.filter(item => item !== name)
                : [...prev, name]
        );
    }

    if (!features?.enabled) {
        return (
            <p className="api-notice">
                TBM 자료 준비 기능이 비활성화되어 있습니다.
            </p>
        );
    }

    return (
        <div className="tbm-page">

            {/* 페이지 헤더 */}
            <div className="tbm-header">
                <div>
                    <h1>TBM 교육자료 준비</h1>
                    <p>작업 정보를 입력하고 현장 교육자료를 준비합니다.</p>
                </div>
            </div>

            {/* 단계 진행 표시 */}
            <div className="assessment-step-indicator tbm-step-indicator">

                <div className={`assessment-step ${step === 1 ? 'active' : ''} ${step > 1 ? 'completed' : ''}`}>
                    <span>{step > 1 ? '✓' : '1'}</span>
                    <div>
                        <strong>기본 정보</strong>
                        <small>현장 및 자료 정보</small>
                    </div>
                </div>

                <div className="assessment-step-line"/>

                <div className={`assessment-step ${step === 2 ? 'active' : ''} ${step > 2 ? 'completed' : ''}`}>
                    <span>{step > 2 ? '✓' : '2'}</span>
                    <div>
                        <strong>작업 정보</strong>
                        <small>당일 작업 내용 입력</small>
                    </div>
                </div>

                <div className="assessment-step-line"/>

                <div className={`assessment-step ${step === 3 ? 'active' : ''}`}>
                    <span>3</span>
                    <div>
                        <strong>교육자료</strong>
                        <small>생성 및 검토</small>
                    </div>
                </div>

            </div>

            {/* 오류 메시지 */}
            {error && (
                <p role="alert" className="api-notice api-error">
                    {error}
                </p>
            )}

            {/* STEP 01. 기본 정보 */}
            {step === 1 && (
                <section className="tbm-card">

                    <div className="tbm-section-title">
                        <div className="tbm-icon">01</div>
                        <div>
                            <h2>기본 정보를 입력해 주세요.</h2>
                            <p>TBM 교육자료의 기본 정보를 입력합니다.</p>
                        </div>
                    </div>

                    <form
                        className="tbm-wizard-form"
                        onSubmit={goNext}
                        noValidate
                    >
                        <fieldset disabled={busy} className="tbm-fieldset">

                            <div className="tbm-form-group">
                                <label>
                                    현장 선택
                                    <span className="required">*</span>
                                </label>

                                <select
                                    aria-label="현장"
                                    required
                                    value={form.site_id}
                                    onChange={e => {
                                        setForm(v => ({
                                            ...v,
                                            site_id: e.target.value,
                                            assessment_reference: null
                                        }));

                                        setValidationErrors(prev => ({
                                            ...prev,
                                            site_id: ''
                                        }));
                                    }}
                                >
                                    <option value="">
                                        현장을 선택해 주세요.
                                    </option>

                                    {sites.map(s => (
                                        <option
                                            key={s.site_id}
                                            value={s.site_id}
                                        >
                                            {s.name}
                                        </option>
                                    ))}
                                </select>

                                {validationErrors.site_id && (
                                    <small className="tbm-validation-error">
                                        {validationErrors.site_id}
                                    </small>
                                )}
                            </div>

                            <div className="tbm-form-group">
                                <label>
                                    자료 제목
                                    <span className="required">*</span>
                                </label>

                                <input
                                    aria-label="자료 제목"
                                    required
                                    maxLength={300}
                                    placeholder="예: 물류창고 지게차 작업 TBM"
                                    value={form.title}
                                    onChange={e => field('title', e.target.value)}
                                />

                                {validationErrors.title && (
                                    <small className="tbm-validation-error">
                                        {validationErrors.title}
                                    </small>
                                )}
                            </div>

                            <div className="tbm-form-row">
                                <div className="tbm-form-group">
                                    <label>
                                        작업일
                                        <span className="required">*</span>
                                    </label>

                                    <input
                                        aria-label="작업일"
                                        required
                                        type="date"
                                        value={form.work_date}
                                        onChange={e => field('work_date', e.target.value)}
                                    />

                                    {validationErrors.work_date && (
                                        <small className="tbm-validation-error">
                                            {validationErrors.work_date}
                                        </small>
                                    )}
                                </div>

                                <div className="tbm-form-group">
                                    <label>작성자</label>

                                    <input
                                        aria-label="준비자"
                                        maxLength={100}
                                        placeholder="작성자 이름"
                                        value={form.prepared_by || ''}
                                        onChange={e => field('prepared_by', e.target.value)}
                                    />
                                </div>
                            </div>

                        </fieldset>

                        <div className="tbm-wizard-actions next-only">
                            <button
                                type="submit"
                                className="tbm-wizard-btn primary"
                                disabled={busy}
                            >
                                다음 단계 <span>→</span>
                            </button>
                        </div>
                    </form>
                </section>
            )}

            {/* STEP 02. 작업 정보 */}
            {step === 2 && (
                <section className="tbm-card">

                    <div className="tbm-section-title">
                        <div className="tbm-icon">02</div>
                        <div>
                            <h2>오늘 진행할 작업에 대해 알려주세요.</h2>
                            <p>
                                작업 내용을 구체적으로 입력하면 AI가
                                교육자료 준비에 활용할 수 있습니다.
                            </p>
                        </div>
                    </div>

                    {features.conversational_input &&
                        <TbmMessageInput
                            key={doc?.tbm_id || 'new'}
                            disabled={busy}
                            values={Object.fromEntries(Object.keys(fieldLabels).map(k => [k, form[k]]))}
                            onApply={field}
                        />
                    }

                    <form onSubmit={saveInput} noValidate>
                        <fieldset disabled={busy} className="tbm-fieldset">

                            {/* 당일 작업 내용 */}
                            <div className="tbm-form-group tbm-work-text">
                                <label>
                                    오늘 어떤 작업을 진행하나요?
                                    <span className="required">*</span>
                                </label>

                                <p className="tbm-help">
                                    작업 종류, 작업 장소, 작업 인원 등을
                                    구체적으로 작성해 주세요.
                                </p>

                                <textarea
                                    aria-label="당일 작업 내용"
                                    required
                                    maxLength={fieldLabels.work_text[1]}
                                    placeholder={
                                        '예: 오늘 물류창고에서 지게차를 이용해 자재를 이동하고 적재할 예정입니다. 실내 작업이며 작업자는 3명입니다.'
                                    }
                                    value={form.work_text || ''}
                                    onChange={e => field('work_text', e.target.value)}
                                />

                                {validationErrors.work_text && (
                                    <small className="tbm-validation-error">
                                        {validationErrors.work_text}
                                    </small>
                                )}
                            </div>

                            {/* 추가 작업 정보 */}
                            <div className="tbm-extra-info">
                                <div className="tbm-extra-heading">
                                    <div>
                                        <h3>추가 정보 입력</h3>
                                        <p>
                                            더 정확한 교육자료를 만들고 싶다면
                                            추가 정보를 입력해 주세요.
                                        </p>
                                    </div>
                                    <span>선택 입력</span>
                                </div>

                                {optionalFields.map(name => {
                                    const [label, max] = fieldLabels[name];
                                    const expanded = expandedFields.includes(name);

                                    return (
                                        <div className="tbm-extra-item" key={name}>
                                            <button
                                                type="button"
                                                className="tbm-extra-toggle"
                                                onClick={() => toggleField(name)}
                                                aria-expanded={expanded}
                                            >
                                                <span>{label}</span>
                                                <span className="tbm-toggle-icon">
                                                    {expanded ? '−' : '+'}
                                                </span>
                                            </button>

                                            {expanded && (
                                                <div className="tbm-extra-content">
                                                    <textarea
                                                        maxLength={max}
                                                        value={form[name] || ''}
                                                        placeholder={`${label}을(를) 입력해 주세요.`}
                                                        onChange={e => field(name, e.target.value)}
                                                    />
                                                </div>
                                            )}
                                        </div>
                                    );
                                })}
                            </div>

                            {/* 참고 위험성 평가표 */}
                            <div className="tbm-form-group tbm-assessment-select">
                                <label>참고할 위험성평가표</label>

                                <p className="tbm-help">
                                    저장된 평가표를 선택하면 참고 자료로 활용할 수 있습니다.
                                </p>

                                <select
                                    aria-label="참고할 저장 평가표"
                                    value={form.assessment_reference?.assessment_id || ''}
                                    onChange={e => {
                                        const a = assessments.find(
                                            a => a.assessment_id === e.target.value
                                        );

                                        field(
                                            'assessment_reference',
                                            a ? {
                                                assessment_id: a.assessment_id,
                                                version: a.version
                                            } : null
                                        );
                                    }}
                                >
                                    <option value="">선택 안 함</option>

                                    {form.assessment_reference &&
                                        !assessments.some(
                                            a => a.assessment_id === form.assessment_reference.assessment_id
                                        ) && (
                                            <option value={form.assessment_reference.assessment_id}>
                                                기존 참조 · 버전 {form.assessment_reference.version}
                                            </option>
                                        )}

                                    {assessments.map(a => (
                                        <option
                                            key={a.assessment_id}
                                            value={a.assessment_id}
                                        >
                                            {a.title} · 버전 {a.version}
                                        </option>
                                    ))}
                                </select>

                                {form.assessment_reference && (
                                    <small>
                                        연결된 버전 {form.assessment_reference.version}
                                    </small>
                                )}
                            </div>

                        </fieldset>

                        <div className="tbm-wizard-actions">
                            <button
                                type="button"
                                className="tbm-wizard-btn secondary"
                                disabled={busy}
                                onClick={() => {
                                    telemetry.buttonClick('back_to_basic_info');
                                    telemetry.advance('tbm', 'tbm_basic_info');
                                    telemetry.pageEnter('tbm_basic_info');

                                    setError('');
                                    setValidationErrors({});
                                    setStep(1);
                                }}
                            >
                                ← 이전 단계
                            </button>

                            <button
                                type="submit"
                                className="tbm-wizard-btn primary"
                                disabled={busy || !form.site_id}
                            >
                                {busy ? '저장 중...' : '교육자료 준비하기 →'}
                            </button>
                        </div>
                    </form>
                </section>
            )}

            {/* STEP 03. 교육자료 */}
            {step === 3 && doc && (
                <section className="tbm-card">

                    <div className="tbm-section-title">
                        <div className="tbm-icon">03</div>
                        <div>
                            <h2>교육자료를 생성하고 검토해 주세요.</h2>
                            <p>
                                생성된 내용을 확인하고 현장 상황에 맞게 수정합니다.
                            </p>
                        </div>
                    </div>

                    {/* 작업 정보 저장 완료 */}
                    <div className="tbm-saved-info">
                        <div className="tbm-saved-heading">
                            <h3>작업 정보</h3>
                            <span className="tbm-status">저장 완료</span>
                        </div>

                        <div className="tbm-info-row">
                            <span>현장</span>
                            <strong>
                                {sites.find(s => s.site_id === doc.input.site_id)?.name || doc.input.site_id}
                            </strong>
                        </div>

                        <div className="tbm-info-row">
                            <span>자료 제목</span>
                            <strong>{doc.input.title}</strong>
                        </div>

                        <div className="tbm-info-row">
                            <span>작업일</span>
                            <strong>{doc.input.work_date}</strong>
                        </div>

                        <div className="tbm-info-row">
                            <span>작업 내용</span>
                            <strong>{doc.input.work_text}</strong>
                        </div>
                    </div>

                    {/* 서버 안내 및 경고 */}
                    {doc.notice && (
                        <p className="tbm-document-notice">
                            {doc.notice}
                        </p>
                    )}

                    {doc.warnings?.map((w, i) => (
                        <p key={i} className="tbm-document-warning">
                            {w}
                        </p>
                    ))}

                    {/* 교육자료 생성 전 */}
                    {!doc.education && (
                        <div className="tbm-generation-area">
                            <div className="tbm-generation-icon">✦</div>

                            <h3>TBM 교육자료</h3>

                            <p>
                                아직 교육자료가 생성되지 않았습니다.
                                <br/>
                                입력한 작업 정보를 바탕으로 교육자료를 구성합니다.
                            </p>

                            <button
                                className="tbm-wizard-btn primary full"
                                disabled={busy || formDirty}
                                onClick={generateEducation}
                            >
                                {busy ? '교육자료 구성 중...' : '교육자료 템플릿 구성'}
                            </button>
                        </div>
                    )}

                    {/* 교육자료 생성 후 */}
                    {doc.education && (
                        <>
                            {features.request_adaptation && !formDirty && !edits &&
                                <TbmFormatRequest
                                    key={doc.tbm_id + ':' + doc.version}
                                    doc={doc}
                                    busy={busy}
                                    operation={operation}
                                    onSave={p => saveSections(p.expected_version, p.context_sha256, p.sections)}
                                />
                            }

                            <div className="tbm-education-heading">
                                <div>
                                    <h3>TBM 교육자료 검토</h3>
                                    <p>
                                        생성된 내용을 확인하고 필요한 부분을 수정해 주세요.
                                    </p>
                                </div>

                                <span className="tbm-status">생성 완료</span>
                            </div>

                            {formDirty && (
                                <p className="tbm-document-warning">
                                    작업 정보가 변경되었습니다.
                                    기존 교육자료의 저장 및 다운로드가 제한됩니다.
                                    작업 정보를 다시 저장해 주세요.
                                </p>
                            )}

                            {/* 실제 API 응답 sections 렌더링 */}
                            <div className="tbm-sections">
                                {sections.map((s, i) => (
                                    <div className="tbm-section-card" key={i}>
                                        <div className="tbm-section-card-title">
                                            <span>
                                                SECTION {String(i + 1).padStart(2, '0')}
                                            </span>
                                            <h4>{s.title}</h4>
                                        </div>

                                        <textarea
                                            aria-label={s.title}
                                            value={s.text}
                                            disabled={busy || formDirty}
                                            onChange={e => setSections(prev =>
                                                prev.map((x, j) =>
                                                    j === i
                                                        ? {...x, text: e.target.value}
                                                        : x
                                                )
                                            )}
                                        />
                                    </div>
                                ))}
                            </div>

                            <div className="tbm-document-actions">
                                <button
                                    className="tbm-wizard-btn primary"
                                    disabled={busy || formDirty || !edits}
                                    onClick={() => saveSections(
                                        doc.version,
                                        doc.education.context_sha256,
                                        sections
                                    )}
                                >
                                    교육자료 저장
                                </button>

                                <button
                                    className="tbm-wizard-btn download"
                                    disabled={
                                        busy ||
                                        formDirty ||
                                        edits ||
                                        !features.pptx
                                    }
                                    onClick={() => {
                                        telemetry.buttonClick('download_tbm_pptx');

                                        operation(async () => {
                                            downloadFile(
                                                await telemetry.wait(() =>
                                                    getApi().downloadTbmEducation(
                                                        doc.tbm_id,
                                                        doc.version
                                                    )
                                                )
                                            );

                                            telemetry.finish('tbm');
                                        });
                                    }}
                                >
                                    ↓ PPTX 다운로드
                                </button>
                            </div>
                        </>
                    )}

                    {/* 이전 단계 및 새 자료 작성 */}
                    <div className="tbm-wizard-actions">
                        <button
                            className="tbm-wizard-btn secondary"
                            disabled={busy}
                            onClick={() => {
                                telemetry.buttonClick('back_to_work_info');
                                telemetry.advance('tbm', 'tbm_work_info');
                                telemetry.pageEnter('tbm_work_info');

                                setError('');
                                setStep(2);
                            }}
                        >
                            ← 작업 정보로 돌아가기
                        </button>

                        <button
                            className="tbm-wizard-btn text-btn"
                            disabled={busy}
                            onClick={newDocument}
                        >
                            새 자료 작성
                        </button>
                    </div>
                </section>
            )}

            {/* 기존 TBM 자료 열기 */}
            <details className="tbm-saved-list">
                <summary>기존 TBM 자료 열기 ({saved.length})</summary>

                {saved.length === 0 ? (
                    <p>저장된 TBM 자료가 없습니다.</p>
                ) : (
                    <div className="tbm-saved-items">
                        {saved.map(d => (
                            <button
                                type="button"
                                key={d.tbm_id}
                                disabled={busy}
                                onClick={() => open(d.tbm_id)}
                            >
                                <span>{d.title}</span>
                                <small>{d.work_date}</small>
                            </button>
                        ))}
                    </div>
                )}
            </details>

        </div>
    );
}
