import {accessToken, clearSession} from './session.mjs';
/** Frontend handoff only: no UI edits, persistent secrets, auto-save or write retries. */
export class RiskApiError extends Error {
    constructor(message, details = {}) {
        super(message);
        this.name = 'RiskApiError';
        Object.assign(this, {code: 'CLIENT_ERROR', status: 0, requestId: null, retryAfter: null, fields: []}, details);
    }
}

function object(v) {
    if (!v || typeof v !== 'object' || Array.isArray(v)) throw new TypeError('Request object required.');
    return v;
}

function id(v) {
    if (typeof v !== 'string' || !/^[A-Za-z0-9_.:-]{1,120}$/.test(v)) throw new TypeError('Valid backend ID required.');
    return encodeURIComponent(v);
}

function key(v) {
    if (typeof v !== 'string' || !/^[A-Za-z0-9_.:-]{8,100}$/.test(v)) throw new TypeError('Keep one Idempotency-Key per logical write.');
    return v;
}

function integer(v, min, max) {
    if (!Number.isSafeInteger(v) || v < min || v > max) throw new TypeError('Integer outside allowed range.');
    return v;
}

function text(v) {
    if (typeof v !== 'string' || !v.trim() || [...v].length > 10000 || v.includes('\0') ||
        /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(v)) throw new TypeError('Valid nonblank work text required.');
    return v;
}

function page(v = {}) {
    object(v);
    return {...v, limit: integer(v.limit ?? 20, 1, 100), offset: integer(v.offset ?? 0, 0, Number.MAX_SAFE_INTEGER)};
}

export function newRequestKey() {
    if (!globalThis.crypto?.randomUUID) throw new Error('crypto.randomUUID required.');
    return globalThis.crypto.randomUUID();
}

/** DOC-xxxxx is not a chunk ID. Only use explicitly selected reference items. */
export function draftRequestFromSelection(workText, selected) {
    text(workText);
    if (!Array.isArray(selected) || selected.length < 1 || selected.length > 10) throw new TypeError('Select 1–10 references.');
    const ids = selected.map(item => {
        object(item);
        const chunk = item.citation_chunk_id ?? item.evidence?.chunk_id;
        id(chunk);
        if (item.citation_chunk_id && item.evidence?.chunk_id && item.citation_chunk_id !== item.evidence.chunk_id) throw new TypeError('Evidence IDs differ.');
        return chunk;
    });
    return {work_text: workText, chunk_ids: [...new Set(ids)]};
}

/** Preserve author, IDs and provenance; do not PUT the server detail unchanged. */
export function assessmentUpdatePayload(detail, changes = {}) {
    object(detail);
    object(changes);
    integer(detail.version, 1, Number.MAX_SAFE_INTEGER);
    const fields = ['site_id', 'title', 'assessment_date', 'author_name', 'document_state', 'tasks'];
    if (Object.keys(changes).some(k => !fields.includes(k))) throw new TypeError('Unsupported assessment change.');
    if (!Array.isArray(detail.tasks) || detail.tasks.some(t => !Array.isArray(t.risk_items) || t.risk_items.some(r => !Array.isArray(r.measures)))) throw new TypeError('Complete detail required; missing lists must not become deletions.');
    const pick = (o, keys) => Object.fromEntries(keys.filter(k => o[k] !== undefined).map(k => [k, o[k]]));
    const risks = ['risk_item_id', 'catalog_id', 'origin_run_id', 'hazard', 'current_measures', 'current_measure_items', 'current_risk_level', 'expected_risk_level', 'assignee_name', 'assignee_department', 'due_date', 'completed_date'];
    return {
        ...pick(detail, fields), expected_version: detail.version,
        tasks: detail.tasks.map(t => ({
            ...pick(t, ['task_id', 'name', 'description', 'conditions']),
            risk_items: t.risk_items.map(r => ({
                ...structuredClone(pick(r, risks)),
                measures: r.measures.map(m => structuredClone(pick(m, ['text', 'implementation'])))
            }))
        })), ...structuredClone(changes)
    };
}

/** Use the exact previous query/version and accumulate only human-rejected candidates. */
export function riskCandidateExclusionRequest(snapshot, rejectedIds) {
    object(snapshot);
    text(snapshot.query);
    if (snapshot.contract_version !== 'risk-candidates-v1' || !Array.isArray(snapshot.items) ||
        !/^[0-9a-f]{64}$/.test(snapshot.search_fingerprint)) throw new TypeError('Complete candidate snapshot required.');
    if (!Array.isArray(rejectedIds) || !rejectedIds.length) throw new TypeError('Choose candidates to exclude.');
    const previous = snapshot.selection?.excluded_candidate_ids ?? [];
    if (!Array.isArray(previous)) throw new TypeError('Invalid previous exclusions.');
    const visible = new Set(snapshot.items.map(item => item.candidate_id));
    if (rejectedIds.some(value => !visible.has(value))) throw new TypeError('Reject only candidates in the current response.');
    const excluded = [...new Set([...previous, ...rejectedIds])];
    if (excluded.length > 20 || excluded.some(value => typeof value !== 'string' || !/^[0-9a-f]{64}$/.test(value))) throw new TypeError('Invalid candidate exclusions.');
    return {
        query: snapshot.query,
        expected_search_fingerprint: snapshot.search_fingerprint,
        excluded_candidate_ids: excluded
    };
}

/** baseUrl is a server root. Temporary team key is not production user authentication. */
export function createRiskApi({
                                  baseUrl,
                                  getProjectKey,
                                  sameOriginProxy = false,
                                  timeoutMs = 45000,
                                  fetchImpl = globalThis.fetch
                              } = {}) {
    const base = new URL(baseUrl), local = ['localhost', '127.0.0.1', '[::1]'].includes(base.hostname);
    if (!['http:', 'https:'].includes(base.protocol) || (base.protocol === 'http:' && !local) || base.username || base.password || base.search || base.hash || base.pathname !== '/') throw new TypeError('Use HTTPS root or HTTP loopback; no credentials in URL.');
    integer(timeoutMs, 1, 300000);
    if (sameOriginProxy && base.origin !== globalThis.location?.origin) throw new TypeError('The proxy must be on this origin.');
    if (typeof fetchImpl !== 'function' || (!sameOriginProxy && typeof getProjectKey !== 'function')) throw new TypeError('fetch and temporary key provider required.');

    async function request(method, path, {query, body, requestKey, signal, authenticated = true, binary = false} = {}) {
        // Model execution allows 180s; the gateway allows 190s. Keep this
        // request alive until either layer can return its structured error.
        const requestTimeoutMs = method === 'POST' && path === '/api/v1/drafts'
            ? 200000 : timeoutMs;
        const url = new URL(path, base);
        for (const [k, v] of Object.entries(query ?? {})) if (v !== null && v !== undefined) url.searchParams.set(k, String(v));
        const headers = {Accept: binary ? binary.mimeType : 'application/json'};
        if (authenticated && !sameOriginProxy) {
            const token = await getProjectKey();
            if (typeof token !== 'string' || token.length < 32 || !/^[\x21-\x7e]+$/.test(token)) throw new RiskApiError('개발용 접근 키를 확인하세요.', {code: 'PROJECT_KEY_REQUIRED'});
            headers['X-Project-Key'] = token;
        }
        if (authenticated && sameOriginProxy && accessToken()) headers.Authorization = 'Bearer ' + accessToken();
        if (requestKey !== undefined) headers['Idempotency-Key'] = key(requestKey);
        let encoded;
        if (body !== undefined) {
            headers['Content-Type'] = 'application/json';
            try {
                encoded = JSON.stringify(body);
            } catch {
                throw new RiskApiError('요청 JSON 변환에 실패했습니다.', {code: 'INVALID_REQUEST_BODY'});
            }
        }
        if (signal?.aborted) throw new RiskApiError('요청을 취소했습니다.', {code: 'REQUEST_CANCELLED'});
        const controller = new AbortController();
        let timedOut = false;
        const cancel = () => controller.abort();
        signal?.addEventListener('abort', cancel, {once: true});
        const timer = setTimeout(() => {
            timedOut = true;
            controller.abort();
        }, requestTimeoutMs);
        try {
            const response = await fetchImpl(url.toString(), {
                method,
                headers, ...(encoded === undefined ? {} : {body: encoded}),
                signal: controller.signal,
                credentials: 'omit',
                cache: 'no-store',
                redirect: 'error'
            });
            const requestId = response.headers.get('X-Request-ID') || response.headers.get('X-Team-Request-ID');
            let data;
            if (response.ok && binary) {
                if (response.headers.get('Content-Type')?.split(';')[0] !== binary.mimeType) {
                    throw new RiskApiError('파일 응답 형식을 확인하세요.', {
                        code: 'INVALID_RESPONSE',
                        status: response.status,
                        requestId
                    });
                }
                return {blob: await response.blob(), fileName: binary.fileName, requestId};
            }
            try {
                data = await response.json();
            } catch (e) {
                if (controller.signal.aborted) throw e;
                const status = response.status;
                const message = [502,503,504].includes(status)
                    ? `연결 서버가 일시적으로 응답하지 않습니다 (HTTP ${status}). 입력과 선택은 유지됩니다. 잠시 후 다시 시도해 주세요.`
                    : status === 401 ? '체험 연결이 만료됐습니다. 현재 입력을 보관한 뒤 다시 접속해 주세요.'
                    : status === 403 ? '요청 권한 또는 체험 연결을 확인할 수 없습니다 (HTTP 403). 입력과 선택은 유지됩니다.'
                    : `서버 응답을 확인할 수 없습니다 (HTTP ${status}). 입력과 선택은 유지됩니다.`;
                throw new RiskApiError(message, {
                    code: [502,503,504].includes(status) ? 'UPSTREAM_UNAVAILABLE' : 'INVALID_RESPONSE',
                    status: response.status,
                    requestId
                });
            }
            if (response.status === 401 && authenticated && sameOriginProxy) clearSession();
            if (!response.ok) throw new RiskApiError(typeof data?.error?.message === 'string' ? data.error.message : 'API 요청 실패', {
                code: typeof data?.error?.code === 'string' ? data.error.code : 'HTTP_ERROR',
                status: response.status,
                requestId,
                retryAfter: response.headers.get('Retry-After'),
                fields: Array.isArray(data?.error?.fields) ? data.error.fields : []
            });
            return data;
        } catch (e) {
            if (e instanceof RiskApiError) throw e;
            if (controller.signal.aborted) throw new RiskApiError(timedOut ? '시간 초과입니다. 입력과 요청 키를 보존하세요.' : '요청을 취소했습니다.', {code: timedOut ? 'REQUEST_TIMEOUT' : 'REQUEST_CANCELLED'});
            throw new RiskApiError('API 주소·권한·CORS를 확인하세요.', {code: 'NETWORK_ERROR'});
        } finally {
            clearTimeout(timer);
            signal?.removeEventListener('abort', cancel);
        }
    }

    const p = '/api/v1';
    return Object.freeze({
        login: (username, password) => request('POST', `${p}/auth/login`, {body: {username, password}, authenticated: false}),
        currentUser: () => request('GET', `${p}/auth/me`),
        listWorkers: (q = {}, o = {}) => request('GET', `${p}/admin/users`, {...o, query: {...page(q), role: 'worker'}}),
        sendReminder: (v, requestKey, o = {}) => request('POST', `${p}/notifications/reminders`, {...o, body: object(v), requestKey}),
        listNotifications: (q = {}, o = {}) => request('GET', `${p}/notifications`, {...o, query: page(q)}),
        markNotificationRead: (notificationId, o = {}) => request('PUT', `${p}/notifications/${id(notificationId)}/read`, o),
        logout: () => request('POST', `${p}/auth/logout`),
        health: (o = {}) => request('GET', '/health', {...o, authenticated: false}),
        sendEventBatch: (events, o = {}) => {
            if (!Array.isArray(events) || events.length < 1 || events.length > 100) {
                throw new TypeError('Batch must contain 1–100 events.');
            }

            if (events.some(event =>
                !event || typeof event !== 'object' || Array.isArray(event)
            )) {
                throw new TypeError('Invalid telemetry event.');
            }

            return request('POST', `${p}/telemetry/events/batch`, {
                ...o,
                body: {events},
            });
        },
        ready: (o = {}) => request('GET', '/ready', {...o, authenticated: false}),
        linkAttempt: (v, o = {}) => request('POST', `${p}/telemetry/attempt-links`, {...o, body: object(v)}),
        linkReview: (v, o = {}) => request('POST', `${p}/telemetry/review-links`, {...o, body: object(v)}),
        calculateKpi: (v, o = {}) => request('POST', `${p}/admin/kpi/calculate`, {...o, body: object(v)}),
        saveKpiPacket: (i, v, o = {}) => request('PUT', `${p}/admin/kpi/packets/${id(i)}`, {...o, body: object(v)}),
        getKpiPacket: (i, o = {}) => request('GET', `${p}/admin/kpi/packets/${id(i)}`, o),
        capabilities: (o = {}) => request('GET', `${p}/capabilities`, o),
        summary: (o = {}) => request('GET', `${p}/data/summary`, o),
        listSites: (q = {}, o = {}) => request('GET', `${p}/sites`, {...o, query: page(q)}),
        createSite: (v, o = {}) => request('POST', `${p}/sites`, {...o, body: object(v)}),
        getSite: (i, o = {}) => request('GET', `${p}/sites/${id(i)}`, o),
        updateSite: (i, v, o = {}) => request('PUT', `${p}/sites/${id(i)}`, {...o, body: object(v)}),
        listHazards: (q = {}, o = {}) => request('GET', `${p}/hazards`, {...o, query: page(q)}),
        getHazard: (i, o = {}) => request('GET', `${p}/hazards/${id(i)}`, o),
        getEvidence: (i, o = {}) => request('GET', `${p}/sources/chunks/${id(i)}`, o),
        search: (q, k = 5, o = {}) => request('GET', `${p}/search`, {
            ...o,
            query: {q: text(q), limit: integer(k, 1, 20)}
        }),
        searchCandidates: (v, o = {}) => request('POST', `${p}/search/candidates`, {...o, body: object(v)}),
        searchRiskCandidates: (v, o = {}) => request('POST', `${p}/search/risk-candidates`, {...o, body: object(v)}),
        excludeRiskCandidates: (snapshot, rejected, o = {}) => request('POST', `${p}/search/risk-candidates`, {
            ...o,
            body: riskCandidateExclusionRequest(snapshot, rejected)
        }),
        clarify: (v, o = {}) => request('POST', `${p}/search/clarify`, {...o, body: object(v)}),
        refine: (v, o = {}) => request('POST', `${p}/search/refine`, {...o, body: object(v)}),
        createDraft: (v, k, o = {}) => request('POST', `${p}/drafts`, {...o, body: object(v), requestKey: key(k)}),
        draftFromSelection: (q, selected, k, o = {}) => request('POST', `${p}/drafts`, {
            ...o,
            body: draftRequestFromSelection(q, selected),
            requestKey: key(k)
        }),
        getDraft: (i, o = {}) => request('GET', `${p}/drafts/${id(i)}`, o),
        listObservations: (i, v, q = {}, o = {}) => request('GET', `${p}/assessments/${id(i)}/revisions/${integer(v, 1, 2147483647)}/observations`, {
            ...o,
            query: page(q)
        }),
        saveObservation: (i, v, oid, data, o = {}) => request('PUT', `${p}/assessments/${id(i)}/revisions/${integer(v, 1, 2147483647)}/observations/${id(oid)}`, {
            ...o,
            body: object(data)
        }),
        downloadObservations: (protocol, scenario, o = {}) => request('GET', `${p}/field-observations/export.csv`, {
            ...o,
            query: {protocol, scenario},
            binary: {mimeType: 'text/csv', fileName: 'field-observations.csv'}
        }),
        previewAssessment: (i, v, o = {}) => request('POST', `${p}/drafts/${id(i)}/assessment-preview`, {
            ...o,
            body: object(v)
        }),
        createAssessment: (v, k, o = {}) => request('POST', `${p}/assessments`, {
            ...o,
            body: object(v),
            requestKey: key(k)
        }),
        updateAssessment: (i, v, k, o = {}) => {
            object(v);
            integer(v.expected_version, 1, Number.MAX_SAFE_INTEGER);
            return request('PUT', `${p}/assessments/${id(i)}`, {...o, body: v, requestKey: key(k)});
        },
        listAssessments: (q = {}, o = {}) => request('GET', `${p}/assessments`, {...o, query: page(q)}),
        getAssessment: (i, o = {}) => request('GET', `${p}/assessments/${id(i)}`, o),
        checkAssessment: (v, o = {}) => request('POST', `${p}/assessment-checks`, {...o, body: object(v)}),
        assessmentChecks: (i, v, o = {}) => request('GET', `${p}/assessments/${id(i)}/checks`, {
            ...o,
            query: {version: integer(v, 1, 2147483647)}
        }),
        downloadAssessment: (i, v, o = {}) => request('GET', `${p}/assessments/${id(i)}/export.xlsx`, {
            ...o,
            query: {expected_version: integer(v, 1, 2147483647)},
            binary: {
                mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                fileName: `risk-assessment-v${v}.xlsx`
            }
        }),
        revisions: (i, o = {}) => request('GET', `${p}/assessments/${id(i)}/revisions`, o),
        downloadAssessmentCsv: (i, v, o = {}) => request('GET', `${p}/assessments/${id(i)}/export.csv`, {
            ...o,
            query: {expected_version: integer(v, 1, 2147483647)},
            binary: {mimeType: 'text/csv', fileName: `risk-assessment-v${v}.csv`}
        }),
        revision: (i, v, o = {}) => request('GET', `${p}/assessments/${id(i)}/revisions/${integer(v, 1, Number.MAX_SAFE_INTEGER)}`, o),
        createTbmPreparation: (v, k, o = {}) => request('POST', `${p}/tbm/preparations`, {
            ...o,
            body: object(v),
            requestKey: key(k)
        }),
        suggestTbmFields: (v, o = {}) => request('POST', `${p}/tbm/assistant`, {...o, body: object(v)}),
        listTbmPreparations: (q = {}, o = {}) => request('GET', `${p}/tbm/preparations`, {
            ...o,
            query: {...page(q), offset: integer(q.offset ?? 0, 0, 100000)}
        }),
        getTbmPreparation: (i, o = {}) => request('GET', `${p}/tbm/preparations/${id(i)}`, o),
        updateTbmPreparation: (i, v, k, o = {}) => {
            object(v);
            integer(v.expected_version, 1, 2147483646);
            return request('PUT', `${p}/tbm/preparations/${id(i)}`, {...o, body: v, requestKey: key(k)});
        },
        tbmRevisions: (i, o = {}) => request('GET', `${p}/tbm/preparations/${id(i)}/revisions`, o),
        tbmRevision: (i, v, o = {}) => request('GET', `${p}/tbm/preparations/${id(i)}/revisions/${integer(v, 1, 2147483647)}`, o),
        tbmReferenceStatus: (i, o = {}) => request('GET', `${p}/tbm/preparations/${id(i)}/reference-status`, o),
        generateTbmEducation: (i, v, k, o = {}) => request('POST', `${p}/tbm/preparations/${id(i)}/education`, {
            ...o,
            body: {expected_version: integer(v, 1, 2147483646)},
            requestKey: key(k)
        }),
        previewTbmFormat: (i, version, instruction, o = {}) => request('POST', `${p}/tbm/preparations/${id(i)}/education/adapt-preview`, {
            ...o,
            body: {expected_version: integer(version, 1, 2147483647), instruction}
        }),
        editTbmEducation: (i, v, k, o = {}) => {
            object(v);
            integer(v.expected_version, 1, 2147483646);
            return request('PUT', `${p}/tbm/preparations/${id(i)}/education`, {...o, body: v, requestKey: key(k)});
        },
        downloadTbmEducation: (i, v, o = {}) => request('GET', `${p}/tbm/preparations/${id(i)}/education.pptx`, {
            ...o,
            query: {version: integer(v, 1, 2147483647)},
            binary: {
                mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
                fileName: `tbm-education-v${v}.pptx`
            }
        }),
    });
}
