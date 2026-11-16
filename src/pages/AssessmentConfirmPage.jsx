
import { useLocation, useNavigate } from 'react-router-dom';
import { useRef, useState } from 'react';

import { getApi, errorMessage } from '../api/connection';
import { newRequestKey } from '../api/risk-api.mjs';
import Modal from '../components/common/Modal';

import '../styles/confirm.css';

export default function AssessmentConfirmPage() {
    const { state } = useLocation();
    const navigate = useNavigate();
    const pending = useRef(null);

    const [payload, setPayload] = useState(() =>
        state?.payload ? structuredClone(state.payload) : null
    );

    const [review, setReview] = useState(state?.review || null);

    const [mode, setMode] = useState(
        state?.payload?.document_state || 'draft'
    );

    const [checks, setChecks] = useState(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const [ack, setAck] = useState(false);

    // 경고사항 모달 상태
    const [isWarningModalOpen, setIsWarningModalOpen] = useState(false);
    const [modalError, setModalError] = useState('');

    if (!payload) {
        return (
            <div className="assessment-confirm-page">
                <p>검토할 내용이 없습니다.</p>
                <button onClick={() => navigate('/assessments')}>
                    목록으로
                </button>
            </div>
        );
    }

    const currentPayload = {
        ...payload,
        document_state: mode
    };

    // 검증 결과 초기화
    function invalidateCheck() {
        setChecks(null);
        setAck(false);
        setError('');
        setModalError('');
    }

    // 위험요인 추가
    function addHazard(taskIndex) {
        const task = payload.tasks[taskIndex];

        if (!task || (task.risk_items || []).length >= 100) {
            return;
        }

        setPayload(previous => {
            const next = structuredClone(previous);

            next.tasks[taskIndex].risk_items.push({
                hazard: '',
                current_measures: null,
                current_risk_level: null,
                expected_risk_level: null,
                measures: [],
                assignee_name: null,
                assignee_department: null,
                due_date: null,
                completed_date: null
            });

            return next;
        });

        invalidateCheck();
    }

    // 위험요인 삭제
    function deleteHazard(taskIndex, riskIndex) {
        const confirmed = window.confirm(
            '이 위험요인을 삭제하시겠습니까?'
        );

        if (!confirmed) return;

        setPayload(previous => {
            const next = structuredClone(previous);

            next.tasks[taskIndex].risk_items.splice(riskIndex, 1);

            return next;
        });

        // AI 참고자료의 위험요인 인덱스도 함께 조정
        if (taskIndex === 0 && review?.items) {
            setReview(previous => ({
                ...previous,
                items: previous.items
                    .filter(item => item.risk_index !== riskIndex)
                    .map(item =>
                        item.risk_index > riskIndex
                            ? {
                                ...item,
                                risk_index: item.risk_index - 1
                            }
                            : item
                    )
            }));
        }

        invalidateCheck();
    }

    // 위험요인 수정: 기존 작성 페이지로 이동
    function editHazard(taskIndex, riskIndex) {
        navigate('/assessment/draft', {
            state: {
                ...state,
                payload,
                review,
                draftTaskIndex: taskIndex,
                draftRiskIndex: riskIndex,
                draftStep: 2
            }
        });
    }

    // 평가표 제목 수정
    function changeTitle(value) {
        setPayload(previous => ({
            ...previous,
            title: value
        }));

        invalidateCheck();
    }

    // 서버에 실제 저장
    async function saveToServer() {
        const body = state.assessmentId
            ? {
                ...currentPayload,
                expected_version: state.version
            }
            : currentPayload;

        const signature = JSON.stringify(body);

        if (pending.current?.signature !== signature) {
            pending.current = {
                signature,
                key: newRequestKey()
            };
        }

        const saved = state.assessmentId
            ? await getApi().updateAssessment(
                state.assessmentId,
                body,
                pending.current.key
            )
            : await getApi().createAssessment(
                body,
                pending.current.key
            );

        navigate('/assessments', {
            state: {
                savedId: saved.assessment_id,
                message: '서버에 저장했습니다. 버전 ' + saved.version
            }
        });
    }

    // 서버 검증 후 저장 또는 모달 표시
    async function save() {
        setBusy(true);
        setError('');
        setModalError('');

        try {
            const result = await getApi().checkAssessment(currentPayload);

            setChecks(result);
            setAck(false);

            // 누락 또는 경고사항이 있으면 모달 표시
            if (result.warning_count > 0) {
                setIsWarningModalOpen(true);
                return;
            }

            // 경고사항이 없으면 바로 저장
            await saveToServer();

        } catch (e) {
            setError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // 모달에서 확인 체크 후 최종 저장
    async function confirmSave() {
        if (!ack || busy) return;

        setBusy(true);
        setModalError('');

        try {
            await saveToServer();
        } catch (e) {
            setModalError(errorMessage(e));
        } finally {
            setBusy(false);
        }
    }

    // 모달 닫기
    function closeWarningModal() {
        if (busy) return;

        setIsWarningModalOpen(false);
        setAck(false);
        setModalError('');
    }

    return (
        <div className="assessment-confirm-page">

            <div className="confirm-heading">
                <div>
                    <h2>최종 검토</h2>
                    <p>입력한 위험요인과 안전보건조치를 확인해 주세요.</p>
                </div>
            </div>

            {/* 평가표 제목 */}
            <section className="confirm-info-card">
                <label>
                    평가표 제목
                    <input
                        value={payload.title || ''}
                        maxLength={300}
                        disabled={busy}
                        onChange={e => changeTitle(e.target.value)}
                    />
                </label>

                <div className="confirm-info-row">
                    <span>평가일</span>
                    <strong>{payload.assessment_date || '미입력'}</strong>
                </div>
            </section>

            {/* 작업 및 위험요인 카드 */}
            <div className="confirm-section-heading">
                <div>
                    <h3>위험요인 검토</h3>
                    <p>위험요인별 입력 내용을 확인하고 수정할 수 있습니다.</p>
                </div>
            </div>

            {payload.tasks.map((task, taskIndex) => (
                <section className="confirm-task-section" key={taskIndex}>
                    <div className="confirm-task-header">
                        <div>
                            <span className="confirm-task-label">
                                작업 {taskIndex + 1}
                            </span>
                            <h4>{task.name || '작업명 미입력'}</h4>
                        </div>

                        <span className="confirm-count">
                            {(task.risk_items || []).length}개 위험요인
                        </span>
                    </div>

                    {task.description && (
                        <p className="confirm-task-description">
                            {task.description}
                        </p>
                    )}

                    {(task.risk_items || []).length === 0 ? (
                        <div className="confirm-empty">
                            등록된 위험요인이 없습니다.
                        </div>
                    ) : (
                        task.risk_items.map((risk, riskIndex) => (
                            <article
                                className="confirm-hazard-card"
                                key={riskIndex}
                            >
                                <div className="confirm-hazard-header">
                                    <div className="confirm-hazard-title">
                                        <span className="hazard-number">
                                            {riskIndex + 1}
                                        </span>

                                        <strong>
                                            {risk.hazard || '위험요인 미입력'}
                                        </strong>
                                    </div>

                                    <div className="hazard-actions">
                                        <button
                                            type="button"
                                            className="edit-button"
                                            disabled={busy}
                                            onClick={() =>
                                                editHazard(taskIndex, riskIndex)
                                            }
                                            aria-label="위험요인 수정"
                                        >
                                            ✎
                                        </button>

                                        <button
                                            type="button"
                                            className="delete-button"
                                            disabled={busy}
                                            onClick={() =>
                                                deleteHazard(taskIndex, riskIndex)
                                            }
                                            aria-label="위험요인 삭제"
                                        >
                                            ×
                                        </button>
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
                                        <span>추가 위험 감소 대책</span>
                                        <p>
                                            {(risk.measures || [])
                                                .map(item => item.text)
                                                .filter(Boolean)
                                                .join(' / ') || '미입력'}
                                        </p>
                                    </div>

                                    <div className="confirm-risk-level">
                                        <div>
                                            <span>현재 위험성</span>
                                            <strong>
                                                {risk.current_risk_level || '미입력'}
                                            </strong>
                                        </div>

                                        <div>
                                            <span>개선 후 위험성</span>
                                            <strong>
                                                {risk.expected_risk_level || '미입력'}
                                            </strong>
                                        </div>
                                    </div>

                                    <div className="confirm-detail">
                                        <span>담당자 / 담당부서</span>
                                        <p>
                                            {risk.assignee_name || '미입력'}
                                            {' / '}
                                            {risk.assignee_department || '미입력'}
                                        </p>
                                    </div>

                                    <div className="confirm-detail">
                                        <span>개선 예정일</span>
                                        <p>{risk.due_date || '미입력'}</p>
                                    </div>

                                    {risk.completed_date && (
                                        <div className="confirm-detail">
                                            <span>완료일</span>
                                            <p>{risk.completed_date}</p>
                                        </div>
                                    )}
                                </div>
                            </article>
                        ))
                    )}

                    <button
                        type="button"
                        className="add-hazard-button"
                        disabled={
                            busy ||
                            (task.risk_items || []).length >= 100
                        }
                        onClick={() => addHazard(taskIndex)}
                    >
                        + 이 작업에 위험요인 추가
                    </button>
                </section>
            ))}

            {/* 저장 설정 */}
            <section className="confirm-save-section">
                <h3>저장 설정</h3>

                <label className="confirm-save-label">
                    저장 상태
                    <select
                        value={mode}
                        disabled={busy}
                        onChange={e => {
                            setMode(e.target.value);
                            invalidateCheck();
                        }}
                    >
                        <option value="draft">작성중 (임시 저장)</option>
                        <option value="saved">저장본 (파일 출력 가능)</option>
                    </select>
                </label>

                <p className="confirm-save-notice">
                    저장은 제출·승인이나 안전조치 완료를 뜻하지 않습니다.
                </p>
            </section>

            {/* 서버 검증 오류 */}
            {error && (
                <div className="confirm-error" role="alert">
                    {error}
                </div>
            )}

            {/* 하단 버튼 */}
            <div className="confirm-actions">
                <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                        navigate('/assessment/draft', {
                            state: {
                                ...state,
                                payload,
                                review
                            }
                        })
                    }
                >
                    이전 단계
                </button>

                <button
                    type="button"
                    className="confirm-save-button"
                    disabled={busy}
                    onClick={save}
                >
                    {busy ? '확인 중...' : '서버에 저장'}
                </button>
            </div>

            {/* 입력 누락 및 경고사항 모달 */}
            <Modal
                isOpen={isWarningModalOpen}
                title="입력 확인이 필요합니다"
                onClose={closeWarningModal}
            >
                <div className="confirm-warning-modal">

                    <p className="warning-modal-description">
                        저장 전에 아래 확인사항을 검토해 주세요.
                    </p>

                    <div className="warning-modal-count">
                        <span>확인이 필요한 항목</span>
                        <strong>{checks?.warning_count || 0}건</strong>
                    </div>

                    <ul className="warning-modal-list">
                        {checks?.warnings?.map((warning, index) => (
                            <li key={index}>
                                <span>{warning.message}</span>
                                <small>{warning.field}</small>
                            </li>
                        ))}
                    </ul>

                    {checks?.notice && (
                        <p className="warning-modal-notice">
                            {checks.notice}
                        </p>
                    )}

                    {/* 확인 체크박스: 모달 안에 배치 */}
                    <label className="confirm-ack">
                        <input
                            type="checkbox"
                            checked={ack}
                            disabled={busy}
                            onChange={e => setAck(e.target.checked)}
                        />
                        <span>확인사항을 검토했습니다.</span>
                    </label>

                    {/* 모달 내부 저장 오류 */}
                    {modalError && (
                        <div className="confirm-error" role="alert">
                            {modalError}
                        </div>
                    )}

                    <div className="warning-modal-actions">
                        <button
                            type="button"
                            className="warning-modal-save"
                            disabled={busy || !ack}
                            onClick={confirmSave}
                        >
                            {busy ? '저장 중...' : '확인 후 저장'}
                        </button>
                    </div>
                </div>
            </Modal>

        </div>
    );
}
