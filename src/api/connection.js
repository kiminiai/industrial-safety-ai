import {createRiskApi, RiskApiError, assessmentUpdatePayload} from './risk-api.mjs';
let connection=null;
export async function connectBackend(baseUrl,key){
  const secret={key};const api=createRiskApi({baseUrl,getProjectKey:()=>secret.key,timeoutMs:180000});
  const capabilities=await api.capabilities();const ready=await api.ready();
  if(ready.status!=='ready')throw new RiskApiError('서버 저장소 준비 상태를 확인해 주세요.');
  disconnectBackend();connection={api,secret,capabilities};return capabilities;
}
export function disconnectBackend(){if(connection)connection.secret.key='';connection=null;}
export function isConnected(){return connection!==null;}
export function getApi(){if(!connection)throw new RiskApiError('서버에 먼저 접속해 주세요.');return connection.api;}
export function capabilities(){return connection?.capabilities;}
export function editableAssessment(detail){const {expected_version,...payload}=assessmentUpdatePayload(detail);return payload;}
export function errorMessage(error){
  if(error?.code==='VERSION_CONFLICT')return '다른 수정이 먼저 저장되었습니다. 현재 입력을 보존하고 목록에서 최신 버전을 확인해 주세요.';
  return error?.message||'처리에 실패했습니다. 입력을 보존하고 다시 확인해 주세요.';
}
export function downloadFile(file){const url=URL.createObjectURL(file.blob),a=document.createElement('a');
  a.href=url;a.download=file.fileName;document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}
