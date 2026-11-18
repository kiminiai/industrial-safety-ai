import {createStepTracker} from './tracker.mjs';
import {createReviewLinks} from './review-links.mjs';

let tracker = null;
let owner = null;
let detach = null;
let reviewLinks = null;

function stopTelemetry() {
    detach?.();
    detach = null;
    tracker = null;
    owner = null;
    reviewLinks = null;
}

export function startTelemetry(enabled, api, userId) {
    if (!enabled || !userId) return;
    if (tracker && owner === userId) return;
    stopTelemetry();
    try {
        const params = new URLSearchParams(window.location.search);
        const requested = params.get('measurement');
        let storage;
        try {
            storage = window.sessionStorage;
        } catch {
        }
        if (['verification', 'internal-roleplay'].includes(requested)) storage?.setItem('safemate-measurement-group', requested);
        const saved = storage?.getItem('safemate-measurement-group');
        const group = ['verification', 'internal-roleplay'].includes(saved) ? saved : 'unclassified';
        tracker = createStepTracker({
            storage, storageKey: 'safemate-step-events-v2-' + userId, group, uiVersion: __UI_COMMIT__,
            uuid: () => crypto.randomUUID(), now: () => performance.now(), utc: () => Date.now(),
            send: events => {
                if (storage?.getItem('safemate-auth-user-id') !== userId || !storage?.getItem('safemate-auth-token')) {
                    throw new Error('Telemetry account changed');
                }
                return api.sendEventBatch(events);
            }
        });
        owner = userId;
        const localTracker=tracker;
        reviewLinks=createReviewLinks({storage,key:'safemate-review-links-v1-'+userId,
            flushEvents:()=>localTracker.flush(),eventStatus:()=>localTracker.snapshot(),
            isOwner:()=>storage?.getItem('safemate-auth-user-id')===userId && !!storage?.getItem('safemate-auth-token'),
            send:value=>api.linkReview(value)});
        const visibility = () => tracker.setActive(document.visibilityState === 'visible' && document.hasFocus());
        document.addEventListener('visibilitychange', visibility);
        window.addEventListener('blur', visibility);
        window.addEventListener('focus', visibility);
        let suspended = null;
        const pagehide = () => {
            suspended = tracker.snapshot();
            tracker.exit('unknown');
        };
        window.addEventListener('pagehide', pagehide);
        const pageshow = event => {
            if (event.persisted && suspended?.flow) tracker.enter(suspended.flow, suspended.current, {resume: true, contract:suspended.contract});
            visibility();
            void tracker.flush();
        };
        window.addEventListener('pageshow', pageshow);
        const online = () => {void tracker?.flush();void reviewLinks?.flush();};
        const authChanged = () => {
            if (storage?.getItem('safemate-auth-user-id') !== userId || !storage?.getItem('safemate-auth-token')) stopTelemetry();
        };
        window.addEventListener('online', online);
        window.addEventListener('safemate-auth-changed', authChanged);
        visibility();
        const timer = setInterval(() => {tracker?.heartbeat();void reviewLinks?.flush();}, 10000);
        detach = () => {
            clearInterval(timer);
            document.removeEventListener('visibilitychange', visibility);
            window.removeEventListener('blur', visibility);
            window.removeEventListener('focus', visibility);
            window.removeEventListener('pagehide', pagehide);
            window.removeEventListener('pageshow', pageshow);
            window.removeEventListener('online', online);
            window.removeEventListener('safemate-auth-changed', authChanged);
        };
        void tracker.flush();
        void reviewLinks.flush();
    } catch {
        stopTelemetry();
    }
}

export const telemetry = {
    enter: (...args) => tracker?.enter(...args),
    advance: (...args) => tracker?.advance(...args),

    pageEnter: (...args) => tracker?.pageEnter(...args),
    buttonClick: (...args) => tracker?.buttonClick(...args),

    leave: () => tracker?.exit('navigated'),
    finish: (...args) => tracker?.finish(...args),

    wait: fn => tracker ? tracker.waitFor(fn) : fn(),

    flush: () => tracker?.flush() ?? Promise.resolve(),
    linkReview: (assessmentId,version) => {
        const state=tracker?.snapshot();
        if(state?.flow!=='service' || state.current!=='saved_review')return Promise.resolve(false);
        return reviewLinks?.enqueue({attempt_id:state.attemptId,assessment_id:assessmentId,assessment_version:version}) ?? Promise.resolve(false);
    },

    status: () => tracker?.snapshot() ?? {
        pending: 0,
        lost: 0,
        current: null
    }
};
