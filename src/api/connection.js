import {createRiskApi, RiskApiError, assessmentUpdatePayload} from './risk-api.mjs';
import {startTelemetry} from '../telemetry';

let connection = null;
let connecting = null;

export function connectBackend() {
    if (connection) return Promise.resolve(connection.capabilities);
    if (connecting) return connecting;
    const api = createRiskApi({baseUrl: window.location.origin, sameOriginProxy: true, timeoutMs: 180000});
    connecting = Promise.all([api.capabilities(), api.ready()]).then(([capabilities, ready]) => {
        if (ready.status !== 'ready') throw new RiskApiError('저장 서버가 준비 중입니다.');
        connection = {api, capabilities};
        startTelemetry(capabilities.user_access?.configured === true, api);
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
