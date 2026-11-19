import {useEffect, useState} from 'react';
import {telemetry} from '../telemetry';
import {useLocation, useNavigate} from 'react-router-dom';
import '../styles/draft.css';
import MeasureEditor from '../components/MeasureEditor';
import AiMeasureSuggestions from '../components/AiMeasureSuggestions';
import {
    addProposedMeasure,
    reviewForRisk
} from '../utils/aiMeasureAdoption.mjs';

export default function AssessmentDraftPage() {
    const navigate = useNavigate();
    const {state} = useLocation();

    const [payload, setPayload] = useState(() =>
        state?.payload ? structuredClone(state.payload) : null
    );

    const [review, setReview] = useState(state?.review);

    const [taskIndex, setTaskIndex] = useState(
        () => state?.draftTaskIndex ?? 0
    );

    const [riskIndex, setRiskIndex] = useState(
        () => state?.draftRiskIndex ?? 0
    );

    const [expandedRiskIndex, setExpandedRiskIndex] = useState(
        () => state?.draftRiskIndex ?? 0
    );

    const [step, setStep] = useState(
        () => state?.draftStep ?? 1
    );

    // 위험요인 아코디언 내부 단계
    const [riskStep, setRiskStep] = useState(1);

    // 위험요인 추가 입력 상태
    const [isAddingRisk, setIsAddingRisk] = useState(false);
    const [newRiskHazard, setNewRiskHazard] = useState('');

    useEffect(() => {
        if (payload) {
            telemetry.enter('assessment', 'draft_review');
            telemetry.pageEnter('assessment_draft');
        }
    }, [!!payload]);

    if (!payload) {
        return (
            <div className="assessment-input-page">
                <p>
                    편집할 평가표가 없습니다.
                    서버 목록에서 다시 선택해 주세요.
                </p>
                <button onClick={() => navigate('/assessments')}>
                    목록으로
                </button>
            </div>
        );
    }

    const task = payload.tasks?.[taskIndex];
    const riskItems = task?.risk_items ?? [];

    // 위험요인 아코디언 열기 / 닫기
    function toggleRiskAccordion(index) {
        if (expandedRiskIndex === index) {
            setExpandedRiskIndex(null);
            return;
        }

        setRiskIndex(index);
        setExpandedRiskIndex(index);
        setRiskStep(1);
    }

    // AI 제안 대책 적용
    function adoptAiProposal(index, proposalIndex) {
        setPayload(previous => {
            const selected =
                previous.tasks?.[taskIndex]?.risk_items?.[index];

            const item = reviewForRisk(
                review,
                taskIndex,
                index,
                selected
            );

            const measures = item && addProposedMeasure(
                selected,
                item.proposed_reduction_measures?.[proposalIndex]
            );

            if (!measures) return previous;

            const next = structuredClone(previous);

            next.tasks[taskIndex].risk_items[index].measures = measures;

            return next;
        });
    }

    // 개별 위험요인 수정
    function editRiskAt(index, field, value) {
        setPayload(previous => {
            const next = structuredClone(previous);

            next.tasks[taskIndex].risk_items[index][field] = value;

            return next;
        });
    }

    // 작업 정보 수정
    function editTask(field, value) {
        setPayload(previous => {
            const next = structuredClone(previous);

            next.tasks[taskIndex][field] = value;

            return next;
        });
    }

    // 위험요인 추가 입력창 열기
    function addRisk() {
        if (riskItems.length >= 100) return;

        setNewRiskHazard('');
        setIsAddingRisk(true);
    }

    // 위험요인 등록
    function submitNewRisk() {
        const hazard = newRiskHazard.trim();

        if (!hazard || riskItems.length >= 100) return;

        const newIndex = riskItems.length;

        setPayload(previous => {
            const next = structuredClone(previous);

            next.tasks[taskIndex].risk_items ??= [];

            const previousRisk =
                next.tasks[taskIndex].risk_items[
                next.tasks[taskIndex].risk_items.length - 1
                    ];

            next.tasks[taskIndex].risk_items.push({
                hazard,
                measures: [],
                current_risk_level: null,
                expected_risk_level: null,
                assignee_name: previousRisk?.assignee_name || null,
                assignee_department: previousRisk?.assignee_department || null,
                due_date: null,
                completed_date: null
            });

            return next;
        });

        // 새로 추가한 위험요인 자동 펼치기
        setRiskIndex(newIndex);
        setExpandedRiskIndex(newIndex);
        setRiskStep(1);

        setNewRiskHazard('');
        setIsAddingRisk(false);
    }

    // 위험요인 삭제
    function removeRisk(index) {
        const remainingCount = riskItems.length - 1;

        setPayload(previous => {
            const next = structuredClone(previous);

            next.tasks[taskIndex].risk_items.splice(index, 1);

            return next;
        });

        // AI 참고자료 인덱스 조정
        setReview(previous => {
            if (!previous?.items) return previous;

            return {
                ...previous,
                items: previous.items
                    .filter(item => item.risk_index !== index)
                    .map(item => ({
                        ...item,
                        risk_index: item.risk_index > index
                            ? item.risk_index - 1
                            : item.risk_index
                    }))
            };
        });

        // 선택 및 펼쳐진 위험요인 인덱스 조정
        if (index === riskIndex) {
            const nextIndex = Math.max(
                0,
                Math.min(index, remainingCount - 1)
            );

            setRiskIndex(nextIndex);
        } else if (index < riskIndex) {
            setRiskIndex(previous => previous - 1);
        }

        if (index === expandedRiskIndex) {
            const nextIndex = remainingCount > 0
                ? Math.max(0, Math.min(index, remainingCount - 1))
                : null;

            setExpandedRiskIndex(nextIndex);

            if (nextIndex !== null) {
                setRiskIndex(nextIndex);
            }
        } else if (
            expandedRiskIndex !== null &&
            index < expandedRiskIndex
        ) {
            setExpandedRiskIndex(previous => previous - 1);
        }

        setRiskStep(1);
    }

    // 위험요인별 안전보건조치 데이터 수정
    function updateRiskAt(index, patch) {
        setPayload(previous => {
            const next = structuredClone(previous);

            Object.assign(
                next.tasks[taskIndex].risk_items[index],
                patch
            );

            return next;
        });
    }

    // 위험성 수준 입력 여부
    function isRiskLevelComplete(item) {
        return Boolean(
            item.current_risk_level &&
            item.expected_risk_level
        );
    }

    // 다음 위험요인 또는 최종 검토로 이동
    function goToNextRisk() {
        if (!riskItems.length) {
            window.alert(
                '등록된 위험요인이 없습니다. 위험요인을 추가해 주세요.'
            );
            return;
        }

        const currentIndex = expandedRiskIndex ?? riskIndex;
        const currentItem = riskItems[currentIndex];

        // 1단계 → 2단계 이동
        if (riskStep === 1) {
            setRiskStep(2);

            requestAnimationFrame(() => {
                document
                    .getElementById(`risk-accordion-${currentIndex}`)
                    ?.scrollIntoView({
                        behavior: 'smooth',
                        block: 'start'
                    });
            });

            return;
        }

        // 다음 위험요인으로 이동

// 다음 위험요인으로 이동
        const nextIndex = currentIndex + 1;

        if (nextIndex < riskItems.length) {
            // 현재 위험요인의 담당자 정보를 다음 위험요인에 전달
            const currentRisk = riskItems[currentIndex];

            setPayload(previous => {
                const next = structuredClone(previous);

                const nextRisk = next.tasks[taskIndex].risk_items[nextIndex];

                // 다음 위험요인에 기존 값이 없을 때만 자동 적용
                if (!nextRisk.assignee_name) {
                    nextRisk.assignee_name = currentRisk.assignee_name || null;
                }

                if (!nextRisk.assignee_department) {
                    nextRisk.assignee_department =
                        currentRisk.assignee_department || null;
                }

                return next;
            });

            setRiskIndex(nextIndex);
            setExpandedRiskIndex(nextIndex);
            setRiskStep(1);

            requestAnimationFrame(() => {
                document
                    .getElementById(`risk-accordion-${nextIndex}`)
                    ?.scrollIntoView({
                        behavior: 'smooth',
                        block: 'center'
                    });
            });

            return;
        }


        // 마지막 위험요인 작성 완료
// 최종 검토는 아코디언 바깥 버튼에서 진행
        setExpandedRiskIndex(null);
        setRiskStep(1);
    }

    // 최종 검토 페이지 이동
    function goToConfirm() {
        telemetry.buttonClick('go_to_review');

        telemetry.advance(
            'assessment',
            'assessment_review'
        );

        navigate('/assessment/confirm', {
            state: {
                ...state,
                review,
                payload,
                draftTaskIndex: taskIndex,
                draftRiskIndex: riskIndex,
                draftStep: step
            }
        });
    }

    return (
        <div className="assessment-input-page">

            {/* 페이지 제목 */}
            <div className="draft-heading">
                <h2>안전조치 및 위험 수준 설정</h2>
            </div>

            {/* 전체 2단계 진행 표시 */}
            <div className="assessment-step-indicator">

                <div className={`assessment-step ${
                    step === 1 ? 'active' : 'completed'
                }`}>
                    <span>1</span>
                    <div>
                        <strong>작업 및 위험요인</strong>
                        <small>작업 정보 확인</small>
                    </div>
                </div>

                <div className="assessment-step-line"/>

                <div className={`assessment-step ${
                    step === 2 ? 'active' : ''
                }`}>
                    <span>2</span>
                    <div>
                        <strong>안전보건조치</strong>
                        <small>대책 및 담당자 입력</small>
                    </div>
                </div>

            </div>

            {/* STEP 1. 작업 및 위험요인 */}
            {step === 1 && (
                <>
                    <section className="draft-section">

                        <div className="draft-section-heading">
                            <h3>작업 정보</h3>
                            <p>
                                평가 대상 작업의 기본 정보를 확인해 주세요.
                            </p>
                        </div>

                        <fieldset className="api-fields">

                            <label>
                                평가표 제목
                                <input
                                    value={payload.title || ''}
                                    onChange={e =>
                                        setPayload(previous => ({
                                            ...previous,
                                            title: e.target.value
                                        }))
                                    }
                                    maxLength={300}
                                />
                            </label>

                            <label>
                                평가일
                                <input
                                    type="date"
                                    value={payload.assessment_date || ''}
                                    onChange={e =>
                                        setPayload(previous => ({
                                            ...previous,
                                            assessment_date: e.target.value || null
                                        }))
                                    }
                                />
                            </label>

                            <label>
                                작업 선택
                                <select
                                    aria-label="작업 선택"
                                    value={taskIndex}
                                    onChange={e => {
                                        setTaskIndex(Number(e.target.value));
                                        setRiskIndex(0);
                                        setExpandedRiskIndex(0);
                                        setRiskStep(1);
                                        setIsAddingRisk(false);
                                    }}
                                >
                                    {payload.tasks.map((t, i) => (
                                        <option key={i} value={i}>
                                            {t.name}
                                        </option>
                                    ))}
                                </select>
                            </label>

                            {task && (
                                <>
                                    <label>
                                        작업명
                                        <input
                                            value={task.name || ''}
                                            onChange={e =>
                                                editTask('name', e.target.value)
                                            }
                                        />
                                    </label>

                                    <label>
                                        작업 내용
                                        <textarea
                                            aria-label="작업 내용"
                                            value={task.description || ''}
                                            onChange={e =>
                                                editTask('description', e.target.value)
                                            }
                                        />
                                    </label>

                                    <label>
                                        작업조건
                                        <textarea
                                            aria-label="작업조건"
                                            value={task.conditions || ''}
                                            onChange={e =>
                                                editTask('conditions', e.target.value)
                                            }
                                        />
                                    </label>
                                </>
                            )}

                        </fieldset>
                    </section>

                    {/* STEP 1 하단 버튼 */}
                    <div className="api-actions">
                        <button type="button" disabled>
                            이전
                        </button>

                        <button
                            type="button"
                            className="primary-action"
                            onClick={() => {
                                telemetry.buttonClick('next_draft_section');
                                setStep(2);
                            }}
                        >
                            다음 단계
                        </button>
                    </div>
                </>
            )}

            {/* STEP 2. 위험요인별 안전보건조치 */}
            {step === 2 && (
                <>
                    <section className="draft-section">

                        <div className="draft-section-heading">
                            <h3>위험요인별 안전보건조치</h3>
                            <p>
                                위험요인을 선택하여 안전보건조치와
                                위험성 수준을 순서대로 입력해 주세요.
                            </p>
                        </div>

                        {/* 위험요인 아코디언 목록 */}
                        <div className="risk-accordion-list">

                            {riskItems.map((item, index) => {
                                const isExpanded =
                                    expandedRiskIndex === index;

                                const isComplete =
                                    isRiskLevelComplete(item);

                                const aiReview = reviewForRisk(
                                    review,
                                    taskIndex,
                                    index,
                                    item
                                );

                                return (
                                    <article
                                        key={index}
                                        id={`risk-accordion-${index}`}
                                        className={`risk-accordion-item ${
                                            isExpanded ? 'expanded guided' : ''
                                        }`}
                                    >

                                        {/* 아코디언 헤더 */}
                                        <div className="risk-accordion-header">

                                            <button
                                                type="button"
                                                className="risk-accordion-toggle"
                                                onClick={() =>
                                                    toggleRiskAccordion(index)
                                                }
                                                aria-expanded={isExpanded}
                                            >
                                                <div className="risk-accordion-title">

                                                    <span className="risk-edit-number">
                                                        위험요인 {index + 1}
                                                    </span>

                                                    <strong>
                                                        {item.hazard ||
                                                            '위험요인을 입력해 주세요.'}
                                                    </strong>

                                                </div>

                                                <div className="risk-accordion-meta">

                                                    <span className={`risk-completion-status ${
                                                        isComplete ? 'complete' : 'incomplete'
                                                    }`}>
                                                        {isComplete
                                                            ? '입력 완료'
                                                            : isExpanded
                                                                ? `작성 중 · ${riskStep}/2`
                                                                : '작성 대기'}
                                                    </span>

                                                    <span className="risk-measure-count">
                                                        추가 대책 {(item.measures || []).length}건
                                                    </span>

                                                    <span className={`risk-accordion-arrow ${
                                                        isExpanded ? 'open' : ''
                                                    }`}>
                                                        ▼
                                                    </span>

                                                </div>
                                            </button>

                                            {/* 위험요인 삭제 */}
                                            <button
                                                type="button"
                                                className="risk-delete-button"
                                                onClick={() => removeRisk(index)}
                                                aria-label={`위험요인 ${index + 1} 삭제`}
                                                title="위험요인 삭제"
                                            >
                                                ×
                                            </button>

                                        </div>

                                        {/* 아코디언 상세 입력 */}
                                        {isExpanded && (
                                            <div className="risk-accordion-content">

                                                {/* 위험요인별 내부 단계 표시 */}

                                                {/* 위험요인별 내부 단계 표시 */}
                                                <div className="risk-substep-indicator">

                                                    <div className="risk-substep-progress">
                                                        <span className={riskStep >= 1 ? 'active' : ''}/>
                                                        <span className={riskStep >= 2 ? 'active' : ''}/>
                                                    </div>

                                                    <div className="risk-substep-info">
                                                    </div>

                                                </div>

                                                {/* 위험요인별 1단계 */}
                                                {riskStep === 1 && (
                                                    <>
                                                        {/* AI 제안 및 참고 근거 */}
                                                        <AiMeasureSuggestions
                                                            item={aiReview}
                                                            risk={item}
                                                            riskNumber={index + 1}
                                                            onAdopt={proposalIndex =>
                                                                adoptAiProposal(
                                                                    index,
                                                                    proposalIndex
                                                                )
                                                            }
                                                        />

                                                        {/* 안전보건조치 */}
                                                        <section className="draft-section">

                                                            <div className="draft-section-heading">
                                                                <h3>안전보건조치</h3>
                                                                <p>
                                                                    현재 시행 중인 조치와 추가 위험 감소
                                                                    대책을 구분해 입력해 주세요.
                                                                </p>
                                                            </div>

                                                            <div className="measure-editor-card">
                                                                <MeasureEditor
                                                                    key={`${taskIndex}:${index}`}
                                                                    risk={item}
                                                                    onChange={patch =>
                                                                        updateRiskAt(index, patch)
                                                                    }
                                                                />
                                                            </div>

                                                        </section>
                                                    </>
                                                )}

                                                {/* 위험요인별 2단계 */}
                                                {riskStep === 2 && (
                                                    <section className="draft-section">

                                                        <div className="draft-section-heading">
                                                            <h3>위험성 수준 및 담당 정보</h3>
                                                            <p>
                                                                현재 위험성과 개선 후 위험성을 확인하고
                                                                담당 정보를 입력해 주세요.
                                                            </p>
                                                        </div>

                                                        <div className="api-fields">

                                                            {/* 현재 위험성 수준 */}
                                                            <div className="risk-level-field">
                                                                <span className="risk-level-label">
                                                                    현재 위험성 수준
                                                                </span>

                                                                <div className="risk-level-buttons">
                                                                    {['상', '중', '하'].map(level => (
                                                                        <button
                                                                            key={level}
                                                                            type="button"
                                                                            className={`risk-level-button ${
                                                                                item.current_risk_level === level
                                                                                    ? 'active'
                                                                                    : ''
                                                                            }`}
                                                                            onClick={() =>
                                                                                editRiskAt(
                                                                                    index,
                                                                                    'current_risk_level',
                                                                                    level
                                                                                )
                                                                            }
                                                                            aria-pressed={
                                                                                item.current_risk_level === level
                                                                            }
                                                                        >
                                                                            {level}
                                                                        </button>
                                                                    ))}
                                                                </div>
                                                            </div>

                                                            {/* 개선 후 위험성 수준 */}
                                                            <div className="risk-level-field">
                                                                <span className="risk-level-label">
                                                                    개선 후 위험성 수준
                                                                </span>

                                                                <div className="risk-level-buttons">
                                                                    {['상', '중', '하'].map(level => (
                                                                        <button
                                                                            key={level}
                                                                            type="button"
                                                                            className={`risk-level-button ${
                                                                                item.expected_risk_level === level
                                                                                    ? 'active'
                                                                                    : ''
                                                                            }`}
                                                                            onClick={() =>
                                                                                editRiskAt(
                                                                                    index,
                                                                                    'expected_risk_level',
                                                                                    level
                                                                                )
                                                                            }
                                                                            aria-pressed={
                                                                                item.expected_risk_level === level
                                                                            }
                                                                        >
                                                                            {level}
                                                                        </button>
                                                                    ))}
                                                                </div>
                                                            </div>

                                                            {/* 담당자 */}
                                                            <label>
                                                                담당자
                                                                <input
                                                                    value={item.assignee_name || ''}
                                                                    maxLength={100}
                                                                    onChange={e =>
                                                                        editRiskAt(
                                                                            index,
                                                                            'assignee_name',
                                                                            e.target.value || null
                                                                        )
                                                                    }
                                                                />
                                                            </label>

                                                            {/* 담당부서 */}
                                                            <label>
                                                                담당부서
                                                                <input
                                                                    value={item.assignee_department || ''}
                                                                    maxLength={150}
                                                                    onChange={e =>
                                                                        editRiskAt(
                                                                            index,
                                                                            'assignee_department',
                                                                            e.target.value || null
                                                                        )
                                                                    }
                                                                />
                                                            </label>

                                                            {/* 개선 예정일 */}
                                                            <label>
                                                                개선 예정일
                                                                <input
                                                                    type="date"
                                                                    value={item.due_date || ''}
                                                                    onChange={e =>
                                                                        editRiskAt(
                                                                            index,
                                                                            'due_date',
                                                                            e.target.value || null
                                                                        )
                                                                    }
                                                                />
                                                            </label>

                                                            {/* 완료일 */}
                                                            <label>
                                                                완료일 (직접 확인한 경우)
                                                                <input
                                                                    type="date"
                                                                    value={item.completed_date || ''}
                                                                    onChange={e =>
                                                                        editRiskAt(
                                                                            index,
                                                                            'completed_date',
                                                                            e.target.value || null
                                                                        )
                                                                    }
                                                                />
                                                            </label>

                                                        </div>
                                                    </section>
                                                )}

                                                {/* 위험요인 내부 단계 이동 */}

                                                {/* 위험요인 내부 단계 이동 */}
                                                <div className="risk-substep-actions">

                                                    <button
                                                        type="button"
                                                        className="risk-substep-prev"
                                                        onClick={() => setRiskStep(1)}
                                                        disabled={riskStep === 1}
                                                    >
                                                        이전 단계
                                                    </button>

                                                    <button
                                                        type="button"
                                                        className="risk-substep-next"
                                                        onClick={() => {
                                                            if (riskStep === 1) {
                                                                setRiskStep(2);
                                                            } else {
                                                                goToNextRisk();
                                                            }
                                                        }}
                                                    >
                                                        {riskStep === 1
                                                            ? '다음 단계'
                                                            : index < riskItems.length - 1
                                                                ? '다음 위험요인'
                                                                : '작성 완료'}
                                                    </button>

                                                </div>
                                            </div>

                                        )}

                                    </article>
                                );
                            })}

                        </div>

                        {/* 위험요인 추가 버튼 */
                        }
                        {
                            isAddingRisk ? (
                                <div className="risk-add-editor">

                                <textarea
                                    autoFocus
                                    value={newRiskHazard}
                                    onChange={e =>
                                        setNewRiskHazard(e.target.value)
                                    }
                                    onKeyDown={e => {
                                        if (
                                            e.key === 'Enter' &&
                                            !e.shiftKey
                                        ) {
                                            e.preventDefault();
                                            submitNewRisk();
                                        }

                                        if (e.key === 'Escape') {
                                            setIsAddingRisk(false);
                                            setNewRiskHazard('');
                                        }
                                    }}
                                    placeholder="추가할 위험요인을 입력해 주세요."
                                    rows={3}
                                    maxLength={1000}
                                />

                                    <div className="risk-add-editor-actions">

                                        <button
                                            type="button"
                                            onClick={() => {
                                                setIsAddingRisk(false);
                                                setNewRiskHazard('');
                                            }}
                                        >
                                            취소
                                        </button>

                                        <button
                                            type="button"
                                            className="primary-action"
                                            onClick={submitNewRisk}
                                            disabled={!newRiskHazard.trim()}
                                        >
                                            추가하기
                                        </button>

                                    </div>
                                </div>
                            ) : (
                                <button
                                    type="button"
                                    className="risk-add-button"
                                    onClick={addRisk}
                                    disabled={riskItems.length >= 100}
                                >
                                    <span>+</span>
                                    위험요인 추가
                                </button>
                            )
                        }

                    </section>

                    {/* 위험요인이 없을 경우 */
                    }
                    {
                        !riskItems.length && (
                            <div className="draft-empty">
                                등록된 위험요인이 없습니다.
                                위험요인 추가 버튼을 눌러 등록해 주세요.
                            </div>
                        )
                    }


                    {/* STEP 2 하단 버튼 */}
                    <div className="api-actions risk-final-actions">

                        <button
                            type="button"
                            onClick={() => {
                                telemetry.buttonClick('previous_draft_section');
                                setStep(1);
                            }}
                        >
                            이전 단계
                        </button>

                        <button
                            type="button"
                            className="primary-action"
                            onClick={goToConfirm}
                        >
                            최종 검토
                        </button>

                    </div>

                </>
            )
            }

        </div>
    );
}
