
import { useEffect, useState } from 'react';
import {telemetry} from '../telemetry';
import { useLocation, useNavigate } from 'react-router-dom';
import '../styles/draft.css';

export default function AssessmentDraftPage() {
    const navigate = useNavigate();
    const { state } = useLocation();

    const [payload, setPayload] = useState(() =>
        state?.payload ? structuredClone(state.payload) : null
    );
    const [review, setReview] = useState(state?.review);
    const [taskIndex, setTaskIndex] = useState(0);
    const [riskIndex, setRiskIndex] = useState(0);
    const [measureText, setMeasureText] = useState({});
    const [step, setStep] = useState(1);
    useEffect(()=>{if(payload)telemetry.enter('assessment','c');},[!!payload]);

    if (!payload) {
        return (
            <div>
                <p>편집할 평가표가 없습니다. 서버 목록에서 다시 선택해 주세요.</p>
                <button onClick={() => navigate('/assessments')}>
                    목록으로
                </button>
            </div>
        );
    }

    const task = payload.tasks[taskIndex];
    const risk = task?.risk_items[riskIndex];

    function edit(field, value) {
        setPayload(previous => {
            const next = structuredClone(previous);
            next.tasks[taskIndex].risk_items[riskIndex][field] = value;
            return next;
        });
    }

    function editTask(field, value) {
        setPayload(previous => {
            const next = structuredClone(previous);
            next.tasks[taskIndex][field] = value;
            return next;
        });
    }

    function excludeRisk() {
        setPayload(previous => {
            const next = structuredClone(previous);
            next.tasks[taskIndex].risk_items.splice(riskIndex, 1);
            return next;
        });

        if (taskIndex === 0 && review) {
            setReview({
                ...review,
                items: review.items
                    .filter(item => item.risk_index !== riskIndex)
                    .map(item =>
                        item.risk_index > riskIndex
                            ? { ...item, risk_index: item.risk_index - 1 }
                            : item
                    )
            });
        }

        setRiskIndex(0);
        setMeasureText({});
    }

    function add() {
        setPayload(previous => {
            const next = structuredClone(previous);

            if (!next.tasks.length) {
                next.tasks.push({
                    name: '새 작업',
                    description: '',
                    conditions: '',
                    risk_items: []
                });
            }

            next.tasks[taskIndex].risk_items.push({
                hazard: '',
                measures: []
            });

            return next;
        });

        setRiskIndex(task?.risk_items.length || 0);
    }

    return (
        <div className="assessment-input-page">
            <h2>안전보건조치 및 위험성 수준 입력</h2>

            <p className="api-notice">
                AI 제안과 과거 사례는 참고정보입니다.
                현재 조치와 위험성 수준은 직접 확인해 입력해 주세요.
            </p>

            {/* 단계 표시 */}
            <div className="assessment-step-indicator">
                <div className={`assessment-step ${step === 1 ? 'active' : 'completed'}`}>
                    <span>1</span>
                    <div>
                        <strong>작업 및 위험요인</strong>
                        <small>작업 정보 확인</small>
                    </div>
                </div>

                <div className="assessment-step-line" />

                <div className={`assessment-step ${step === 2 ? 'active' : ''}`}>
                    <span>2</span>
                    <div>
                        <strong>안전보건조치</strong>
                        <small>대책 및 담당자 입력</small>
                    </div>
                </div>
            </div>

            {/* =========================
                1단계: 작업 및 위험요인
            ========================= */}
            {step === 1 && (
                <>
                    <fieldset className="api-fields">
                        <label>
                            평가표 제목
                            <input
                                value={payload.title}
                                onChange={e =>
                                    setPayload({
                                        ...payload,
                                        title: e.target.value
                                    })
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
                                    setPayload({
                                        ...payload,
                                        assessment_date: e.target.value || null
                                    })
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
                                        value={task.name}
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

                                <label>
                                    위험요인 선택
                                    <select
                                        aria-label="위험요인 선택"
                                        value={riskIndex}
                                        onChange={e =>
                                            setRiskIndex(Number(e.target.value))
                                        }
                                    >
                                        {task.risk_items.map((r, i) => (
                                            <option key={i} value={i}>
                                                {i + 1}. {r.hazard || '새 위험요인'}
                                            </option>
                                        ))}
                                    </select>
                                </label>
                            </>
                        )}
                    </fieldset>

                    {risk && (
                        <div className="assessment-hazard-card api-fields">
                            <label>
                                위험요인
                                <textarea
                                    aria-label="위험요인"
                                    value={risk.hazard}
                                    onChange={e =>
                                        edit('hazard', e.target.value)
                                    }
                                    maxLength={10000}
                                />
                            </label>
                        </div>
                    )}

                    <div className="api-actions">
                        <button
                            onClick={add}
                            disabled={(task?.risk_items.length || 0) >= 100}
                        >
                            + 위험요인 추가
                        </button>

                        {risk && (
                            <button onClick={excludeRisk}>
                                위험요인 제외
                            </button>
                        )}

                        <button
                            className="primary-action"
                            onClick={() => setStep(2)}
                        >
                            다음 단계
                        </button>
                    </div>
                </>
            )}

            {/* =========================
                2단계: 안전보건조치 및 위험성
            ========================= */}
            {step === 2 && (
                <>
                    {risk && (
                        <>
                            {taskIndex === 0 &&
                                review?.items?.some(
                                    x => x.risk_index === riskIndex
                                ) && (
                                    <details className="api-reference">
                                        <summary>AI 제안 · 참고 근거 보기</summary>

                                        {review.items
                                            .filter(x => x.risk_index === riskIndex)
                                            .map((x, i) => (
                                                <div key={i}>
                                                    <p>
                                                        과거 조치 참고:{' '}
                                                        {x.suggested_current_measures || '없음'}
                                                    </p>

                                                    <p>
                                                        AI 제안 대책:{' '}
                                                        {(x.proposed_reduction_measures || []).join(' / ') || '없음'}
                                                    </p>

                                                    {(x.evidence || []).map(e => (
                                                        <div key={e.chunk_id}>
                                                            <p>
                                                                {e.source_name} · 행 {e.source_row}
                                                                {' · '}관리번호 {e.management_id}
                                                            </p>
                                                            <pre>{e.text}</pre>
                                                        </div>
                                                    ))}
                                                </div>
                                            ))}
                                    </details>
                                )}

                            <div className="api-fields">
                                <label>
                                    현재 안전보건조치
                                    <textarea
                                        aria-label="현재 안전보건조치"
                                        value={risk.current_measures || ''}
                                        onChange={e =>
                                            edit('current_measures', e.target.value || null)
                                        }
                                        maxLength={10000}
                                        placeholder="현재 현장에서 시행 중인 안전보건조치를 입력해 주세요."
                                    />
                                </label>

                                <label>
                                    추가 위험 감소 대책
                                    <textarea
                                        aria-label="추가 위험 감소 대책"
                                        value={
                                            measureText[taskIndex + ':' + riskIndex] ??
                                            (risk.measures || []).map(m => m.text).join('\n')
                                        }
                                        onChange={e => {
                                            setMeasureText({
                                                ...measureText,
                                                [taskIndex + ':' + riskIndex]: e.target.value
                                            });

                                            edit(
                                                'measures',
                                                e.target.value
                                                    .split('\n')
                                                    .filter(s => s.trim())
                                                    .map(text => ({ text }))
                                            );
                                        }}
                                        placeholder="한 줄에 한 대책씩 입력해 주세요."
                                    />
                                </label>

                                <label>
                                    현재 위험성 수준
                                    <select
                                        aria-label="현재 위험성 수준"
                                        value={risk.current_risk_level || ''}
                                        onChange={e =>
                                            edit('current_risk_level', e.target.value || null)
                                        }
                                    >
                                        <option value="">미입력</option>
                                        {[...new Set(['상', '중', '하', risk.current_risk_level].filter(Boolean))].map(s => (
                                            <option key={s}>{s}</option>
                                        ))}
                                    </select>
                                </label>

                                <label>
                                    개선 후 위험성 수준
                                    <select
                                        aria-label="개선 후 위험성 수준"
                                        value={risk.expected_risk_level || ''}
                                        onChange={e =>
                                            edit('expected_risk_level', e.target.value || null)
                                        }
                                    >
                                        <option value="">미입력</option>
                                        {[...new Set(['상', '중', '하', risk.expected_risk_level].filter(Boolean))].map(s => (
                                            <option key={s}>{s}</option>
                                        ))}
                                    </select>
                                </label>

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
                        </>
                    )}

                    <div className="api-actions">
                        <button onClick={() => setStep(1)}>
                            이전 단계
                        </button>

                        <button
                            className="primary-action"
                            onClick={() =>
                                navigate('/assessment/confirm', {
                                    state: { ...state, review, payload }
                                })
                            }
                        >
                            최종 검토
                        </button>
                    </div>
                </>
            )}
        </div>
    );
}
