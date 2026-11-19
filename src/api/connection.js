import {accessToken, clearSession, storeSession} from './session.mjs';
import {createRiskApi, RiskApiError, assessmentUpdatePayload} from './risk-api.mjs';
import {startTelemetry} from '../telemetry';
import {publicDemo, enterPublicDemo} from './public-demo.mjs';

let connection = null;
let connecting = null;

export async function connectBackend() {
    if (publicDemo) await enterPublicDemo();
    if (connection) return Promise.resolve(connection.capabilities);
    if (connecting) return connecting;
    const api = createRiskApi({baseUrl: window.location.origin, sameOriginProxy: true, timeoutMs: 180000});
    connecting = Promise.all([api.capabilities(), api.ready()]).then(([capabilities, ready]) => {
        if (ready.status !== 'ready') throw new RiskApiError('저장 서버가 준비 중입니다.');
        connection = {api, capabilities};

        return capabilities;
    }).finally(() => {
        connecting = null;
    });
    return connecting;
}

export function getApi() {
    if (!connection) throw new RiskApiError('서버에 먼저 접속해 주세요.');
    return connection.api;
}

export function capabilities() {
    return connection?.capabilities;
}

export function editableAssessment(detail) {
    const {expected_version, ...payload} = assessmentUpdatePayload(detail);
    return payload;
}

export function errorMessage(error) {
    if (error?.code === 'VERSION_CONFLICT') return '다른 수정이 먼저 저장되었습니다. 현재 입력을 보존하고 목록에서 최신 버전을 확인해 주세요.';
    const message = error?.message || '처리에 실패했습니다. 입력을 보존하고 다시 확인해 주세요.';
    return error?.requestId ? message + ' · 오류 추적번호: ' + error.requestId : message;
}

export function downloadFile(file) {
    const url = URL.createObjectURL(file.blob), a = document.createElement('a');
    a.href = url;
    a.download = file.fileName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function restoreSession() {
    if (publicDemo) {
        const guest = await enterPublicDemo();
        storeSession(guest.token, guest.user);
        return guest.user;
    }
    if (!accessToken()) { clearSession(); return null; }
    try {
        const user = await getApi().currentUser();
        storeSession(accessToken(), user);
        startTelemetry(true, getApi(), user.user_id);
        return user;
    } catch (error) {
        if (error.status === 401) { clearSession(); return null; }
        throw error;
    }
}
export async function login(username, password) {
    const result = await getApi().login(username, password);
    storeSession(result.access_token, result.user);
    try { if (!await restoreSession()) throw new Error('로그인 세션을 확인할 수 없습니다. 다시 로그인해 주세요.'); } catch (error) { clearSession(); throw error; }
}
export async function logout() {
    if (publicDemo) { clearSession(); window.location.replace('/'); return; }
    try { await getApi().logout(); }
    catch (error) { if (error.status !== 401) throw error; }
    clearSession();
    window.location.replace('/');
}
