import {containsMeasure} from '../utils/aiMeasureAdoption.mjs';

export default function AiMeasureSuggestions({item, risk, riskNumber = 1, onAdopt}) {
    if (!item) return null;
    const proposals = item.proposed_reduction_measures || [];
    return (

        <div className="ai-suggestions-wrapper">
            <h3 className="ai-suggestions-heading">
                AI 제안·참고 근거
            </h3>

            <section
                className="draft-section ai-suggestions-section"
                aria-label="AI 제안·참고 근거"
            >
                {/* 적용 대상 위험요인 */}
                <div className="ai-adoption-target">
                    <span>위험요인 {riskNumber}</span>
                    <p>{risk.hazard}</p>
                </div>

                {/* AI 추천 대책 */}
                <div className="ai-proposals">
                    <h4>AI 추천 대책</h4>

                    {proposals.length ? (
                        <ul>
                            {proposals.map((text, index) => {
                                const added = containsMeasure(risk, text);

                                return (
                                    <li key={index}>
                                        <p style={{whiteSpace: 'pre-wrap'}}>
                                            {text}
                                        </p>

                                        <button
                                            type="button"
                                            data-telemetry-target="adopt_ai_measure"
                                            disabled={
                                                added ||
                                                (risk.measures || []).length >= 30
                                            }
                                            aria-label={`AI 제안 ${index + 1} 검토 후 대책에 추가`}
                                            aria-describedby="ai-measure-target"
                                            onClick={() => onAdopt(index)}
                                        >
                                            {added
                                                ? '추가 완료'
                                                : '＋ 대책에 추가'}
                                        </button>
                                    </li>
                                );
                            })}
                        </ul>
                    ) : (
                        <p className="ai-empty-message">
                            생성된 추가 대책이 없습니다.
                        </p>
                    )}
                </div>

                {/* 참고자료 */}
                {item.suggested_current_measures && (
                    <details className="ai-reference-details">
                        <summary>참고자료의 현재 안전조치</summary>
                        <div className="ai-reference-content">
                            <p>
                                과거 사례의 참고 내용입니다.
                                우리 현장에서 실제 시행 중인지는 직접 확인해 주세요.
                            </p>
                            <p style={{whiteSpace: 'pre-wrap'}}>
                                {item.suggested_current_measures}
                            </p>
                        </div>
                    </details>
                )}

                {/* 관련 근거 */}
                <details className="ai-reference-details">
                    <summary>
                        관련 근거 ({item.evidence?.length || 0}건)
                    </summary>

                    <div className="ai-reference-content">
                        {(item.evidence || []).map((evidence, index) => (
                            <article key={index}>
                                <strong>
                                    {evidence.source_name || `참고자료 ${index + 1}`}
                                </strong>

                                {evidence.management_id && (
                                    <p>관리번호: {evidence.management_id}</p>
                                )}

                                <p style={{whiteSpace: 'pre-wrap'}}>
                                    {evidence.text}
                                </p>
                            </article>
                        ))}
                    </div>
                </details>
            </section>
        </div>

    );
}
