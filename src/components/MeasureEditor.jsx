import { useState } from 'react';

export const measureStatuses = {
    unconfirmed: '이행 미확인',
    not_started: '미착수',
    in_progress: '진행 중',
    implemented: '이행 완료'
};

export default function MeasureEditor({ risk, onChange }) {
    const [current, setCurrent] = useState(risk.current_measures || '');

    function currentChange(value) {
        setCurrent(value);

        const items = value.split('\n').map(s => s.trim()).filter(Boolean);

        onChange({
            current_measures: items.join('\n'),
            current_measure_items: items
        });
    }

    function update(index, patch) {
        onChange({
            measures: risk.measures.map((m, i) =>
                i === index ? { ...m, ...patch } : m
            )
        });
    }

    function implementation(index, patch) {
        const old = risk.measures[index].implementation || {
            status: 'unconfirmed'
        };

        const next = { ...old, ...patch };

        // 메모 입력 기능 제거
        delete next.note;

        if (next.status !== 'implemented') {
            delete next.confirmed_by;
            delete next.confirmed_on;
        }

        update(index, { implementation: next });
    }

    return (
        <div className="measure-editor">

            {/* 현재 시행 중인 조치 */}
            <div className="measure-current-section">
                <label>
                    현재 시행 중인 조치
                    <textarea
                        aria-label="현재 시행 중인 조치"
                        value={current}
                        maxLength={10000}
                        onChange={e => currentChange(e.target.value)}
                        placeholder="현재 현장에서 시행하고 있는 안전조치를 입력해 주세요."
                    />
                </label>
                <small>
                    여러 조치는 줄을 바꿔 입력할 수 있습니다.
                </small>
            </div>

            {/* 추가 위험 감소 대책 */}
            <div className="measure-additional-section">
                <div className="measure-section-title">
                    <h3>추가 위험 감소 대책</h3>
                    <p>앞으로 시행할 조치와 이행 상태를 관리합니다.</p>
                </div>

                {risk.measures.map((measure, index) => (
                    <div key={index} className="measure-item">

                        <div className="measure-item-heading">
                            <strong>대책 {index + 1}</strong>

                            <button
                                type="button"
                                className="measure-delete-button"
                                onClick={() =>
                                    onChange({
                                        measures: risk.measures.filter(
                                            (_, i) => i !== index
                                        )
                                    })
                                }
                            >
                                삭제
                            </button>
                        </div>

                        <div className="measure-input-row">
                            <textarea
                                aria-label={`추가 위험 감소 대책 ${index + 1}`}
                                value={measure.text || ''}
                                maxLength={10000}
                                placeholder="추가로 필요한 안전조치를 입력해 주세요."
                                onChange={e =>
                                    update(index, {
                                        text: e.target.value,
                                        ...(measure.implementation
                                            ? {
                                                implementation: {
                                                    status: 'unconfirmed'
                                                }
                                            }
                                            : {})
                                    })
                                }
                            />

                            <select
                                className="measure-status-select"
                                aria-label={`이행 상태 ${index + 1}`}
                                value={
                                    measure.implementation?.status ||
                                    'unconfirmed'
                                }
                                onChange={e =>
                                    implementation(index, {
                                        status: e.target.value
                                    })
                                }
                            >
                                {Object.entries(measureStatuses).map(
                                    ([value, name]) => (
                                        <option key={value} value={value}>
                                            {name}
                                        </option>
                                    )
                                )}
                            </select>
                        </div>

                        {measure.implementation?.status === 'implemented' && (
                            <div className="measure-confirm-info">
                                <label>
                                    확인자
                                    <input
                                        aria-label={`확인자 ${index + 1}`}
                                        maxLength={300}
                                        value={
                                            measure.implementation.confirmed_by || ''
                                        }
                                        onChange={e =>
                                            implementation(index, {
                                                confirmed_by: e.target.value || null
                                            })
                                        }
                                    />
                                </label>

                                <label>
                                    확인일
                                    <input
                                        type="date"
                                        aria-label={`확인일 ${index + 1}`}
                                        value={
                                            measure.implementation.confirmed_on || ''
                                        }
                                        onChange={e =>
                                            implementation(index, {
                                                confirmed_on: e.target.value || null
                                            })
                                        }
                                    />
                                </label>
                            </div>
                        )}

                        {measure.implementation?.status === 'implemented' && (
                            <small className="measure-help">
                                이행 완료 기록에는 확인자와 확인일을 입력해 주세요.
                            </small>
                        )}
                    </div>
                ))}

                <button
                    type="button"
                    className="measure-add-button"
                    disabled={risk.measures.length >= 30}
                    onClick={() =>
                        onChange({
                            measures: [
                                ...risk.measures,
                                {
                                    text: '',
                                    implementation: {
                                        status: 'unconfirmed'
                                    }
                                }
                            ]
                        })
                    }
                >
                    + 추가 대책 입력
                </button>
            </div>
        </div>
    );
}
