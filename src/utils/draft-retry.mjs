// Renew only after a terminal server response. Network/timeout ambiguity must
// retain the key so a completed run can be replayed without duplicate work.
export function renewFailedDraftKey(error) {
    return new Set([
        'PREVIOUS_DRAFT_FAILED', 'MODEL_OUTPUT_TRUNCATED', 'MODEL_TIMEOUT',
        'MODEL_HTTP_ERROR', 'MODEL_PROTOCOL_ERROR', 'MODEL_FAILED',
        'INVALID_MODEL_OUTPUT', 'MODEL_OUTPUT_TOO_LARGE',
    ]).has(error?.code);
}
