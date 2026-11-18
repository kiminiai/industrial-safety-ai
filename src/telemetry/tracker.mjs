// Codes and timings only. No work text, document IDs, names or URLs.
export function createStepTracker({storage, send, uuid, now, utc, uiVersion, group = 'unclassified', storageKey = 'safemate-step-events-v1'}) {
    const key = storageKey;
    let state;
    try {
        state = JSON.parse(storage?.getItem(key));
    } catch {
    }
    if (!state || state.version !== 1 || !Array.isArray(state.queue) || !state.attempts ||
        typeof state.session !== 'string') state = {version: 1, session: uuid(), attempts: {}, queue: [], lost: 0};
    let current = null, active = true, draining = null;
    const persist = () => {
        try {
            storage?.setItem(key, JSON.stringify(state));
        } catch {
        }
    };

    function tick() {
        if (!current) return;
        const time = now(), delta = Math.max(0, time - current.last);
        current.last = time;
        current.elapsed = Math.min(86400000, current.elapsed + delta);
        if (active && !current.waiting) current.active = Math.min(current.elapsed, current.active + delta);
        if (current.waiting) current.wait = Math.min(current.elapsed, current.wait + delta);
    }

    function emit(type, outcome = 'open', extra = {}) {
        if (!current) return;
        tick();
        const a = current.attempt;
        const event = {
            event_id: uuid(),
            session_id: state.session,
            attempt_id: a.id,
            flow_id: current.flow,
            flow_version: a.version,
            ui_version: a.ui,
            step_id: current.step,
            step_visit_id: current.visit,
            event_index: ++a.index,
            event_type: type,
            occurred_at: Math.floor(utc() / 1000),
            elapsed_ms: Math.floor(current.elapsed),
            active_ms: Math.floor(current.active),
            wait_ms: Math.floor(current.wait),
            outcome, ...extra
        };
        if (state.queue.length >= 200) {
            state.queue.shift();
            state.lost++;
        }
        state.queue.push(event);
        persist();
    }


    async function flush() {
        if (draining) {
            const completed=await draining;
            if (completed && state.queue.length) return flush();
            return;
        }
        if (!state.queue.length) return;

        draining = (async () => {
            while (state.queue.length) {
                const batch = state.queue.slice(0, 100);
                let result;

                try {
                    result = await send(batch);
                } catch (error) {
                    // 오류가 발생하면 큐를 유지하고 전송을 중단한다.
                    // 409/422도 다음 단계에서 오류 항목을 확인할 때까지 보존한다.
                    return false;
                }

                if (
                    !result ||
                    result.success !== true ||
                    result.atomic !== true ||
                    !Array.isArray(result.items) ||
                    result.items.length !== batch.length
                ) {
                    return false;
                }

                const confirmed = new Set(
                    result.items
                        .filter(item =>
                            item &&
                            typeof item.event_id === 'string' &&
                            typeof item.duplicate === 'boolean'
                        )
                        .map(item => item.event_id)
                );

                if (batch.some(event => !confirmed.has(event.event_id))) {
                    return false;
                }

                const sentIds = new Set(batch.map(event => event.event_id));

                state.queue = state.queue.filter(
                    event => !sentIds.has(event.event_id)
                );

                persist();
            }
            return true;
        })();

        let completed;
        try {
            completed=await draining;
        } finally {
            draining = null;
        }
        if (completed && state.queue.length) return flush();
    }


    function exit(outcome = 'navigated') {
        if (current) {
            if (current.pageId) emit('page_exit', outcome, {page_id:current.pageId});
            emit('step_exit', outcome);
            current = null;
            void flush();
        }
    }

    function enter(flow, step, {fresh = false, resume = false, contract = null} = {}) {
        if (contract !== null && (flow !== 'tbm' || contract !== 'tbm-reference-v1')) throw Error('Unknown flow contract');
        const version = (contract ? contract + '-' : flow === 'tbm' ? 'tbm-v4-' : flow + '-v3-') + group;
        if (!fresh && current?.flow === flow && current.step === step && current.attempt.version === version) return;
        exit();
        let a = state.attempts[flow];
        // v4 changes TBM step names only; v3 nonwaiting activity semantics stay unchanged.
        if (fresh || !a || a.ui !== uiVersion || a.version !== version || (a.closed && !resume)) {
            a = {id: uuid(), index: 0, version, ui: uiVersion, closed: false, contract};
            state.attempts[flow] = a;
        }
        current = {flow, step, attempt: a, visit: uuid(), last: now(), elapsed: 0, active: 0, wait: 0, waiting: 0};
        emit('step_enter');
        void flush();
    }

    function advance(flow, step, options) {
        if (current?.flow === flow && current.step !== step) {
            emit('step_complete', 'completed');
            exit('navigated');
        }

        enter(flow, step, options);
    }

    function pageEnter(pageId) {
        if (!current) return;

        if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(pageId)) {
            return;
        }

        if (current.pageId === pageId) return;

        current.pageId = pageId;

        emit('page_enter', 'open', {
            page_id: pageId
        });

        void flush();
    }

    function buttonClick(target) {
        if (!current || !current.pageId) return;

        if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(target)) {
            return;
        }

        emit('button_click', 'open', {
            page_id: current.pageId,
            target
        });

        void flush();
    }

    function finish(flow, {whole = true} = {}) {
        if (current?.flow !== flow) return;
        if (current.pageId) emit('page_exit','navigated',{page_id:current.pageId});
        emit(whole ? 'flow_complete' : 'step_complete', 'completed');
        if (whole) current.attempt.closed = true;
        current = null;
        persist();
        void flush();
    }

    async function waitFor(fn) {
        const visit = current;
        tick();
        if (visit) visit.waiting++;
        try {
            return await fn();
        } catch (error) {
            if (current === visit && error?.name !== 'AbortError' && error?.code !== 'REQUEST_CANCELLED') {
                const code = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(error?.code || '') ? error.code : 'REQUEST_FAILED';
                const request = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(error?.requestId || '') ? error.requestId : null;
                emit('error', 'open', {error_code: code, request_id: request});
                void flush();
            }
            throw error;
        } finally {
            tick();
            if (visit) visit.waiting = Math.max(0, visit.waiting - 1);
        }
    }

    return {
        enter,
        advance,
        pageEnter,
        buttonClick,
        exit,
        finish,
        flush,
        waitFor,

        heartbeat() {
            emit('step_progress');
            void flush();
        },

        setActive(value) {
            tick();
            active = !!value;
        },

        snapshot() {
            return {
                pending: state.queue.length,
                lost: state.lost,
                current: current?.step ?? null,
                flow: current?.flow ?? null
                ,attemptId: current?.attempt?.id ?? null
                ,flowVersion: current?.attempt?.version ?? null
                ,uiVersion: current?.attempt?.ui ?? null
                ,contract: current?.attempt?.contract ?? null
            };
        }
    };
}
