
import { useEffect, useState } from 'react';
import { telemetry } from '../telemetry';
import { useLocation, useNavigate } from 'react-router-dom';
import '../styles/draft.css';
import MeasureEditor from '../components/MeasureEditor';
import AiMeasureSuggestions from '../components/AiMeasureSuggestions';
import {addProposedMeasure, reviewForRisk} from '../utils/aiMeasureAdoption.mjs';
import {reviewKey,reviewSignature,reviewSteps,nextUnconfirmed,removeReviewAt} from '../utils/riskReviewNavigation.mjs';

export default function AssessmentDraftPage() {
    const navigate = useNavigate();
    const { state } = useLocation();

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
    const [step, setStep] = useState(
        () => state?.draftStep ?? 1
    );

    // 위험요인 추가 입력 상태
    const [isAddingRisk, setIsAddingRisk] = useState(false);
    const [newRiskHazard, setNewRiskHazard] = useState('');
    const [confirmedRisks,setConfirmedRisks]=useState(()=>state?.draftConfirmedRisks||{});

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
    const risk = riskItems[riskIndex];
    const aiReview = reviewForRisk(review, taskIndex, riskIndex, risk);
    const steps=reviewSteps(payload,confirmedRisks);
    const nextRisk=nextUnconfirmed(steps,taskIndex,riskIndex);
    const position=steps.findIndex(s=>s.taskIndex===taskIndex&&s.riskIndex===riskIndex);
    function selectRisk(t,r) {
        setTaskIndex(t);setRiskIndex(r);
        requestAnimationFrame(()=>document.getElementById(`risk-card-${t}-${r}`)?.scrollIntoView({block:'start'}));
    }
    function confirmRiskAndContinue() {
        if(!risk)return;
        const confirmed={...confirmedRisks,[reviewKey(taskIndex,riskIndex)]:reviewSignature(task,risk)};
        setConfirmedRisks(confirmed);
        if(nextRisk){
            telemetry.buttonClick('next_risk_review');
            selectRisk(nextRisk.taskIndex,nextRisk.riskIndex);
        }else goToConfirm(confirmed);
    }

    function adoptAiProposal(proposalIndex) {
        setPayload(previous => {
            const selected = previous.tasks?.[taskIndex]?.risk_items?.[riskIndex];
            const item = reviewForRisk(review, taskIndex, riskIndex, selected);
            const measures = item && addProposedMeasure(selected, item.proposed_reduction_measures?.[proposalIndex]);
            if (!measures) return previous;
            const next = structuredClone(previous);
            next.tasks[taskIndex].risk_items[riskIndex].measures = measures;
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

    // 현재 선택한 위험요인 수정
    function edit(field, value) {
        editRiskAt(riskIndex, field, value);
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

            next.tasks[taskIndex].risk_items.push({
                hazard,
                measures: [],
                current_risk_level: null,
                expected_risk_level: null,
                assignee_name: null,
                assignee_department: null,
                due_date: null,
                completed_date: null
            });

            return next;
        });

        setRiskIndex(newIndex);
        setNewRiskHazard('');
        setIsAddingRisk(false);
    }

    // 위험요인 삭제
    function removeRisk(index) {
        setConfirmedRisks(previous=>removeReviewAt(previous,taskIndex,index));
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

        // 선택된 위험요인 인덱스 조정
        if (index < riskIndex) {
            setRiskIndex(riskIndex - 1);
        } else if (index === riskIndex) {
            setRiskIndex(
                Math.max(0, Math.min(index, riskItems.length - 2))
            );
        }
    }

    // 안전보건조치 데이터 수정
    function updateRisk(patch) {
        setPayload(previous => {
            const next = structuredClone(previous);

            Object.assign(
                next.tasks[taskIndex].risk_items[riskIndex],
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

    // 최종 검토 페이지 이동
    function goToConfirm(confirmed=confirmedRisks) {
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
                ,draftConfirmedRisks:confirmed
            }
        });
    }

    const selectedRiskEditor = risk ? (
<>
                            <AiMeasureSuggestions item={aiReview} risk={risk} riskNumber={riskIndex + 1} onAdopt={adoptAiProposal}/>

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
                                        key={`${taskIndex}:${riskIndex}`}
                                        risk={risk}
                                        onChange={updateRisk}
                                    />
                                </div>
                            </section>

                            {/* 위험성 수준 및 담당 정보 */}
                            <section className="draft-section">
                                <div className="draft-section-heading">
                                    <h3>위험성 수준 및 담당 정보</h3>
                                    <p>
                                        현재 위험성과 개선 후 위험성을 확인하고
                                        담당 정보를 입력해 주세요.
                                    </p>
                                </div>

                                <div className="api-fields">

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
                                                        risk.current_risk_level === level
                                                            ? 'active'
                                                            : ''
                                                    }`}
                                                    onClick={() =>
                                                        edit('current_risk_level', level)
                                                    }
                                                    aria-pressed={
                                                        risk.current_risk_level === level
                                                    }
                                                >
                                                    {level}
                                                </button>
                                            ))}
                                        </div>
                                    </div>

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
                                                        risk.expected_risk_level === level
                                                            ? 'active'
                                                            : ''
                                                    }`}
                                                    onClick={() =>
                                                        edit('expected_risk_level', level)
                                                    }
                                                    aria-pressed={
                                                        risk.expected_risk_level === level
                                                    }
                                                >
                                                    {level}
                                                </button>
                                            ))}
                                        </div>
                                    </div>

                                    <label>
                                        담당자
                                        <input
                                            value={risk.assignee_name || ''}
                                            maxLength={100}
                                            onChange={e =>
                                                edit('assignee_name', e.target.value || null)
                                            }
                                        />
                                    </label>

                                    <label>
                                        담당부서
                                        <input
                                            value={risk.assignee_department || ''}
                                            maxLength={150}
                                            onChange={e =>
                                                edit('assignee_department', e.target.value || null)
                                            }
                                        />
                                    </label>

                                    <label>
                                        개선 예정일
                                        <input
                                            type="date"
                                            value={risk.due_date || ''}
                                            onChange={e =>
                                                edit('due_date', e.target.value || null)
                                            }
                                        />
                                    </label>

                                    <label>
                                        완료일 (직접 확인한 경우)
                                        <input
                                            type="date"
                                            value={risk.completed_date || ''}
                                            onChange={e =>
                                                edit('completed_date', e.target.value || null)
                                            }
                                        />
                                    </label>

                                </div>
                            </section>
                        </>
    ) : null;

    return (
        <div className="assessment-input-page">

            {/* 페이지 제목 */}
            <div className="draft-heading">
                <h2>안전조치 및 위험 수준 설정</h2>
            </div>

            {/* 2단계 진행 표시 */}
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

                <div className="assessment-step-line" />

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
                                setRiskIndex(0);
                            }}
                        >
                            다음 단계
                        </button>
                    </div>
                </>
            )}

            {/* STEP 2. 안전보건조치 */}
            {step === 2 && (
                <>
                    {/* 위험요인 선택 및 추가 */}
                    <section className="draft-section" id="risk-review-start">

                        <div className="draft-section-heading">
                            <h3>위험요인별 안전보건조치</h3>
                            <p>
                                다음 버튼으로 각 위험요인을 순서대로 확인해 주세요. 카드를 눌러 이동할 수도 있습니다.
                            </p>
                            <p role="status">위험요인 확인 {steps.filter(s=>s.confirmed).length}/{steps.length} · 다음 버튼으로 현재 항목을 확인합니다.</p>
                            <p>작업 {taskIndex + 1}: {task?.name} · 위험요인 {riskIndex + 1}/{riskItems.length}</p>
                        </div>

                        <div className="risk-edit-list">
                            {riskItems.map((item, index) => (
                                <div
                                    key={index}
                                    id={`risk-card-${taskIndex}-${index}`}
                                    className={`risk-edit-item ${
                                        riskIndex === index ? 'active' : ''
                                    }`}
                                >
                                    {/* 위험요인 선택 */}
                                    <button
                                        type="button"
                                        className="risk-edit-select"
                                        aria-pressed={riskIndex === index}
                                        aria-expanded={riskIndex === index}
                                        aria-controls={`risk-panel-${taskIndex}-${index}`}
                                        onClick={() => selectRisk(taskIndex,index)}
                                    >
                                        <div className="risk-edit-item-top">
                                            <span className="risk-edit-number">
                                                위험요인 {index + 1}
                                            </span>
                                            {riskIndex === index && <span className="risk-selected-badge">선택됨</span>}
                                            <span>{steps.find(s=>s.taskIndex===taskIndex&&s.riskIndex===index)?.confirmed?'확인함':'미확인'}</span>
                                            <span>추가 대책 {(item.measures || []).length}건</span>
                                            <span aria-hidden="true">{riskIndex === index ? '▴' : '▾'}</span>
                                        </div>

                                        <strong>
                                            {item.hazard || '위험요인을 입력해 주세요.'}
                                        </strong>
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
                                    {riskIndex === index && <div className="risk-inline-editor" id={`risk-panel-${taskIndex}-${index}`} role="region" aria-label={`위험요인 ${index + 1} 조치 편집`}>
                                        {selectedRiskEditor}
                                    </div>}
                                </div>
                            ))}
                        </div>

                        {/* 위험요인 추가 입력 */}
                        {isAddingRisk ? (
                            <div className="risk-add-editor">
                                <textarea
                                    autoFocus
                                    value={newRiskHazard}
                                    onChange={e =>
                                        setNewRiskHazard(e.target.value)
                                    }
                                    onKeyDown={e => {
                                        if (e.key === 'Enter' && !e.shiftKey) {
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
                        )}

                    </section>

                    {!risk && (
                        <div className="draft-empty">
                            등록된 위험요인이 없습니다.
                            위험요인 추가 버튼을 눌러 등록해 주세요.
                        </div>
                    )}

                    {/* STEP 2 하단 버튼 */}
                    <div className="api-actions">
                        <button
                            type="button"
                            onClick={() => {
                                telemetry.buttonClick('previous_draft_section');
                                if(position>0){const previous=steps[position-1];selectRisk(previous.taskIndex,previous.riskIndex);}
                                else setStep(1);
                            }}
                        >
                            {position>0?'이전 위험요인':'이전 단계'}
                        </button>

                        <button
                            type="button"
                            className="primary-action"
                            onClick={confirmRiskAndContinue}
                            disabled={!risk}
                        >
                            {nextRisk?'다음 위험요인':'최종 검토'}
                        </button>
                    </div>
                </>
            )}

        </div>
    );
}
