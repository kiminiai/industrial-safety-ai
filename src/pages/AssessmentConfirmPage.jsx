import {useLocation, useNavigate} from 'react-router-dom';
import {useEffect, useRef, useState} from 'react';
import {telemetry} from '../telemetry';
import {getApi, errorMessage} from '../api/connection';
import {newRequestKey} from '../api/risk-api.mjs';
import '../styles/confirm.css';
import {measureStatuses} from '../components/MeasureEditor';

export default function AssessmentConfirmPage() {
    const {state} = useLocation();
    const navigate = useNavigate();
    const pending = useRef(null);

    const [mode, setMode] = useState(
        state?.payload?.document_state || 'draft'
    );
    const [checks, setChecks] = useState(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [ack, setAck] = useState(false);
    const [modalOpen, setModalOpen] = useState(false);
    const [savedResult, setSavedResult] = useState(null);
    const [linkWarning, setLinkWarning] = useState('');

    async function linkSaved(saved, attemptId) {
        if (!attemptId) return;
        await telemetry.flush();
        if (telemetry.status().pending || telemetry.status().lost) {
            throw new Error('측정 이벤트 전송을 확인한 뒤 다시 연결해 주세요.');
        }
        await telemetry.wait(() => getApi().linkAttempt({
            attempt_id: attemptId,
            assessment_id: saved.assessment_id,
            assessment_version: saved.version
        }));
    }

    function showSaved(saved, message = '') {
        navigate('/assessments', {
            state: {
                savedId: saved.assessment_id,
                message: message || '서버에 저장했습니다. 버전 ' + saved.version
            }
        });
    }

    // 퍼널 4단계: 최종 검토 화면 진입
    useEffect(() => {
        if (state?.payload) {
            telemetry.enter('assessment', 'assessment_review');
            telemetry.pageEnter('assessment_review');
        }
    }, [!!state?.payload]);

    if (!state?.payload) {
        return (
            <div className="assessment-confirm-page">
                <p>검토할 내용이 없습니다.</p>
                <button onClick={() => navigate('/assessments')}>
                    목록으로
                </button>
            </div>
        );
    }

    const payload = {
        ...state.payload,
        document_state: mode
    };

    // 저장 전 확인
    async function check() {
        telemetry.buttonClick('check_assessment');

        setBusy(true);
        setError('');
        setChecks(null);
        setAck(false);

        try {
            const result = await telemetry.wait(() =>
                getApi().checkAssessment(payload)
            );

            setChecks(result);
            setModalOpen(true);
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // 최종 저장
    async function save() {
        if (!checks || !ack || busy || savedResult) return;

        setBusy(true);
        setError('');

        telemetry.buttonClick('save_assessment');

        try {
            const body = state.assessmentId
                ? {...payload, expected_version: state.version}
                : payload;

            const signature = JSON.stringify(body);

            if (pending.current?.signature !== signature) {
                pending.current = {
                    signature,
                    key: newRequestKey()
                };
            }

            const saved = await telemetry.wait(() =>
                state.assessmentId
                    ? getApi().updateAssessment(
                        state.assessmentId,
                        body,
                        pending.current.key
                    )
                    : getApi().createAssessment(
                        body,
                        pending.current.key
                    )
            );

            // 저장 결과를 별도로 보관하여 측정 연결 재시도 시 중복 저장 방지
            const attemptId = telemetry.status().attemptId;
            setSavedResult({saved, attemptId});

            try {
                await linkSaved(saved, attemptId);
            } catch (reason) {
                setLinkWarning(
                    '평가표 저장은 완료됐습니다. 측정 연결만 재시도하세요. ' +
                    reason.message
                );
                return;
            }

            // 최종 저장 상태일 때 퍼널 완료
            if (saved.document_state === 'saved') {
                telemetry.finish('assessment');
            }

            showSaved(saved);
        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    function closeModal() {
        if (busy) return;

        setModalOpen(false);
        setAck(false);
    }

    const warnings = checks?.warnings || [];
    const warningCount = checks?.warning_count ?? warnings.length;

    return (
        <div className="assessment-confirm-page">
            <div className="confirm-heading">
                <h2>최종 검토 및 저장</h2>
                <p>
                    위험성 평가 내용을 확인한 후 저장 상태를 선택해 주세요.
                </p>
            </div>

            {linkWarning && (
                <section role="alert" className="api-notice">
                    <p>{linkWarning}</p>

                    <button disabled={busy} onClick={async () => {
                        setBusy(true);
                        try {
                            await linkSaved(
                                savedResult.saved,
                                savedResult.attemptId
                            );
                            if (savedResult.saved.document_state === 'saved') {
                                telemetry.finish('assessment');
                            }
                            showSaved(savedResult.saved);
                        } catch (reason) {
                            setLinkWarning(
                                '평가표는 저장됐습니다. 측정 연결 재시도 실패: ' +
                                reason.message
                            );
                        } finally {
                            setBusy(false);
                        }
                    }}>
                        측정 연결만 재시도
                    </button>

                    <button onClick={() =>
                        showSaved(
                            savedResult.saved,
                            '평가표 저장 완료. 측정 연결은 미완료입니다.'
                        )
                    }>
                        연결 미완료 상태로 목록 이동
                    </button>
                </section>
            )}

            <section className="confirm-info-card">
                <div className="confirm-info-title">
                    <span>평가표 제목</span>
                    <strong>{payload.title || '제목 미입력'}</strong>
                </div>

                <div className="confirm-info-row">
                    <span>평가일</span>
                    <strong>{payload.assessment_date || '미입력'}</strong>
                </div>

                <div className="confirm-info-row">
                    <span>작업 수</span>
                    <strong>{payload.tasks.length}개</strong>
                </div>
            </section>

            <div className="confirm-section-heading">
                <h3>작업 및 위험요인 검토</h3>
                <p>
                    작업별 위험요인과 안전보건조치 내용을 확인해 주세요.
                </p>
            </div>

            {payload.tasks.map((task, taskIndex) => (
                <section className="confirm-task-section" key={taskIndex}>
                    <div className="confirm-task-header">
                        <div>
                            <span className="confirm-task-label">
                                TASK {String(taskIndex + 1).padStart(2, '0')}
                            </span>
                            <h4>{task.name || '작업명 미입력'}</h4>
                        </div>

                        <span className="confirm-count">
                            위험요인 {task.risk_items.length}개
                        </span>
                    </div>

                    {task.description && (
                        <div className="confirm-detail">
                            <span>작업 내용</span>
                            <p>{task.description}</p>
                        </div>
                    )}

                    {task.conditions && (
                        <div className="confirm-detail">
                            <span>작업조건</span>
                            <p>{task.conditions}</p>
                        </div>
                    )}

                    {task.risk_items.length === 0 && (
                        <div className="confirm-empty">
                            등록된 위험요인이 없습니다.
                        </div>
                    )}

                    {task.risk_items.map((risk, riskIndex) => (
                        <article className="confirm-hazard-card" key={riskIndex}>
                            <div className="confirm-hazard-header">
                                <div className="confirm-hazard-title">
                                    <span className="hazard-number">
                                        {riskIndex + 1}
                                    </span>
                                    <strong>
                                        {risk.hazard || '위험요인 미입력'}
                                    </strong>
                                </div>
                            </div>

                            <div className="confirm-hazard-content">
                                <div className="confirm-detail">
                                    <span>현재 안전보건조치</span>
                                    <p>
                                        {risk.current_measures || '미입력'}
                                    </p>
                                </div>

                                <div className="confirm-detail">
                                    <span>채택한 추가 위험 감소 대책</span>

                                    {risk.measures?.length > 0 ? (
                                        <ul className="confirm-measure-list">
                                            {risk.measures.map((measure, index) => (
                                                <li key={index}>
                                                    <p>
                                                        {measure.text || '대책 내용 미입력'}
                                                    </p>

                                                    <span className="measure-status">
                                                        {measureStatuses[
                                                        measure.implementation?.status || 'unconfirmed'
                                                            ]}
                                                    </span>

                                                    {measure.implementation?.status === 'implemented' && (
                                                        <small>
                                                            확인자: {measure.implementation.confirmed_by || '미입력'}
                                                            {' · '}
                                                            확인일: {measure.implementation.confirmed_on || '미입력'}
                                                        </small>
                                                    )}

                                                    {measure.implementation?.note && (
                                                        <small>
                                                            이행 메모: {measure.implementation.note}
                                                        </small>
                                                    )}
                                                </li>
                                            ))}
                                        </ul>
                                    ) : (
                                        <p>등록된 추가 대책이 없습니다.</p>
                                    )}
                                </div>

                                <div className="confirm-risk-level">
                                    <div>
                                        <span>현재 위험성 수준</span>
                                        <strong>
                                            {risk.current_risk_level || '미입력'}
                                        </strong>
                                    </div>

                                    <div>
                                        <span>개선 후 위험성 수준</span>
                                        <strong>
                                            {risk.expected_risk_level || '미입력'}
                                        </strong>
                                    </div>
                                </div>

                                <div className="confirm-detail">
                                    <span>담당 정보</span>
                                    <p>
                                        담당자: {risk.assignee_name || '미입력'}
                                        {' · '}
                                        담당부서: {risk.assignee_department || '미입력'}
                                    </p>
                                    <p>
                                        개선 예정일: {risk.due_date || '미입력'}
                                        {' · '}
                                        완료일: {risk.completed_date || '미입력'}
                                    </p>
                                </div>
                            </div>

                            <button
                                type="button"
                                className="confirm-edit-link"
                                onClick={() => {
                                    telemetry.buttonClick('edit_assessment_item');

                                    navigate('/assessment/draft', {
                                        state: {
                                            ...state,
                                            payload,
                                            draftTaskIndex: taskIndex,
                                            draftRiskIndex: riskIndex,
                                            draftStep: 2
                                        }
                                    });
                                }}
                            >
                                내용 수정하기
                                <span>›</span>
                            </button>
                        </article>
                    ))}
                </section>
            ))}

            <section className="confirm-save-section">
                <h3>저장 설정</h3>

                <label className="confirm-save-label">
                    저장 상태
                    <select
                        disabled={busy}
                        value={mode}
                        onChange={e => {
                            setMode(e.target.value);
                            setChecks(null);
                            setAck(false);
                            setModalOpen(false);
                        }}
                    >
                        <option value="draft">작성중 (임시 저장)</option>
                        <option value="saved">저장본 (파일 출력 가능)</option>
                    </select>
                </label>
            </section>

            {error && (
                <p role="alert" className="confirm-error">
                    {error}
                </p>
            )}

            <div className="confirm-actions">
                <button
                    disabled={busy}
                    onClick={() => {
                        telemetry.buttonClick('edit_assessment');

                        navigate('/assessment/draft', {
                            state: {
                                ...state,
                                payload,
                                draftTaskIndex: 0,
                                draftRiskIndex: 0,
                                draftStep: 1
                            }
                        });
                    }}
                >
                    내용 수정
                </button>

                <button
                    className="confirm-save-button"
                    disabled={busy}
                    onClick={check}
                >
                    {busy ? '확인 중…' : '저장'}
                </button>
            </div>

            {/* 저장 전 확인 팝업 */}
            {modalOpen && checks && (
                <div
                    className="confirm-modal-overlay"
                    onClick={closeModal}
                >
                    <div
                        className="confirm-warning-modal"
                        role="dialog"
                        aria-modal="true"
                        aria-labelledby="confirm-modal-title"
                        onClick={e => e.stopPropagation()}
                    >
                        <div className="confirm-modal-header">
                            <h3 id="confirm-modal-title">
                                저장 전 확인사항
                            </h3>

                            <button
                                type="button"
                                aria-label="닫기"
                                disabled={busy}
                                onClick={closeModal}
                            >
                                ×
                            </button>
                        </div>

                        <div className="confirm-modal-body">
                            {warningCount > 0 ? (

                                <div className="confirm-warning-message">
                                    <span className="confirm-warning-icon">!</span>

                                    <strong className="confirm-warning-title">
                                        입력하지 않은 항목이 있습니다
                                    </strong>

                                    <p>
                                        입력하지 않은 항목이 있습니다. 계속 저장하시겠습니까?
                                    </p>

                                    <small>
                                        저장 후에도 평가표 목록에서 내용을 수정할 수 있습니다.
                                    </small>
                                </div>

                            ) : (
                                <div className="confirm-no-warning">
                                    모든 항목을 확인했습니다. 저장을 진행해 주세요.
                                </div>
                            )}

                            <label className="confirm-ack">
                                <input
                                    type="checkbox"
                                    checked={ack}
                                    disabled={busy}
                                    onChange={e => setAck(e.target.checked)}
                                />
                                확인사항을 검토했으며 저장 내용을 확인했습니다.
                            </label>

                            <div className="warning-modal-actions">
                                <button
                                    type="button"
                                    disabled={busy}
                                    onClick={closeModal}
                                >
                                    취소
                                </button>

                                <button
                                    type="button"
                                    className="warning-modal-save"
                                    disabled={busy || !ack}
                                    onClick={save}
                                >
                                    {busy ? '저장 중…' : '확인 후 저장'}
                                </button>
                            </div>
                        </div>
                    </div>
                </div>
            )}
        </div>
    );
}
