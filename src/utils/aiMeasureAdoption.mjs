// AI suggestions remain separate until the user explicitly adds one.
export function reviewForRisk(review, taskIndex, riskIndex, risk) {
    if (taskIndex !== 0 || !risk || !review?.run_id || risk.origin_run_id !== review.run_id) return null;
    const matches = (review.items || []).filter(item => item.risk_index === riskIndex);
    return matches.length === 1 ? matches[0] : null;
}

function normalized(value) {
    return typeof value === 'string' ? value.trim().replace(/\s+/g, ' ') : '';
}

export function containsMeasure(risk, text) {
    const key = normalized(text);
    return Boolean(key && (risk.measures || []).some(item => normalized(item.text) === key));
}

export function addProposedMeasure(risk, text) {
    if (typeof text !== 'string' || !text.trim() || text.trim().length > 10000 ||
        (risk.measures || []).length >= 30 || containsMeasure(risk, text)) return null;
    return [...(risk.measures || []), {text: text.trim(), implementation: {status: 'unconfirmed'}}];
}
