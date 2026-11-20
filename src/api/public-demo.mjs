// Only the separately built public judge site enables this mode.
export const publicDemo = import.meta.env?.VITE_PUBLIC_DEMO === '1';
let pending;
export function guestFetch(original, origin, csrf) {
    return (input, options = {}) => {
        const url = new URL(typeof input === 'string' || input instanceof URL ? input : input.url, origin);
        if (url.origin !== origin || !/^\/(?:api\/v1\/|tbm\/api\/)/.test(url.pathname)) return original(input, options);
        const headers = new Headers(options.headers || (input instanceof Request ? input.headers : undefined));
        headers.set('X-Demo-Token', csrf);
        headers.delete('Authorization');
        return original(input, {...options, headers, credentials: 'same-origin'});
    };
}
export function enterPublicDemo() {
    if (!publicDemo) return Promise.resolve(null);
    if (!pending) pending = (async () => {
        const original = globalThis.fetch.bind(globalThis);
        const response = await original('/demo/session', {
            method: 'POST', credentials: 'same-origin',
            headers: {'Content-Type': 'application/json'}, body: '{}'
        });
        if (!response.ok) throw new Error('체험 서버에 연결하지 못했습니다. 다시 접속해 주세요.');
        const session = await response.json();
        globalThis.fetch = guestFetch(original, location.origin, session.csrf);
        return {token: session.csrf, user: {user_id: 'public-judge', username: '심사위원 체험', role: 'worker'}};
    })().catch(error => { pending = null; throw error; });
    return pending;
}
