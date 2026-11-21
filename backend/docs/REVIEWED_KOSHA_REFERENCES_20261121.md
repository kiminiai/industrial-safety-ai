# 공단 사고사례 참고자료 — 백엔드 연동 인계

## 확인한 자료와 현재 상태

[분석11/21 00:58 인계](https://discord.com/channels/1562636089225642105/1562636089678630965/1573366905362849943)의 ZIP을 읽었다. 원본 ZIP SHA256 `c759d8b50198d508cb55d1236834d077044c91a4e766237ce35754d0e0aa87f3`, 후보 계약 JSON SHA256 `0bbdc911c2164892e728b974ae3b2a204648fd69483a5f1b7565c3d7d9332783`.

29기업 사례·87공단 후보를 K01 원본 CSV1,136건과 직접 대조했다. 후보ID·행·제목·출처URL 모두 일치하며 **인적 승인0건**이다. 부분 관련44·불일치40·정보 부족3은 분석의1차 문면 판정이며 직접 적합성 확정/현업 판정이 아니다. 현재 공란29건은 DB 누락이 아니다. 원문·후보 JSON·CSV·기업ID는 공개 저장소에 복제하지 않았다.

## 구현한 요청·응답

기존 인증을 사용한 `POST /api/v1/search/risk-candidates`에 다음 선택 필드를 추가했다.

```json
{"query":"작업 설명", "include_external_reference_cases":true}
```

- 필드를 생략하면 기존 응답·기본 snapshot_id 계산 결과를 유지한다.
- true일 때 각 `items[]`에 `external_reference_cases: []`를 추가한다. 대표 문서뿐 아니라 같은 카드의 `group_source_ids` 전체를 대조한다.
- 인적 검토 기록·원본 해시·후보 연결이 모두 확인된 `approved_for_reference` 쌍만 반환한다. `rejected`·`deferred`·미검토는 반환하지 않는다. 같은 기업ID 중복으로 조회해도 같은 쌍을 반복하지 않는다.
- `external_reference_case_review`는 ready/not_configured/unavailable 상태와 고정 자료 지문을 제공한다. 설정 오류는 빈 목록과 REFERENCE_REVIEW_INVALID로 제한하고 기존 Top5 검색은 정상 반환한다.
- 참고 필드를 요청한 응답의 snapshot_id는 추가된 전체 본문을 반영하므로 기본 응답과 다르다. 기존 후보ID·검색 지문·Top5 순서·선택/제외 규칙을 변경하지 않는다.
- 참고는 이력 자료다. 현재 시행조치 확인·위험등급 재판정·안전전문가 인증을 의미하지 않는다. 현재조치/추가대책·LLM 입력·저장/출력에 자동 반영하는 경로는 추가하지 않았다.

## 비공개 설정·검토 기록

서비스 환경변수3개는 권한 있는 운영자가 기존 비공개 파일을 지정할 때만 사용한다. 이번 작업에서 운영 환경변수를 바꾸거나 서버를 재시작하지 않았다.

- `SAFEMATE_KOSHA_CANDIDATES`: 분석의 원본 미승인 계약 JSON.
- `SAFEMATE_KOSHA_SOURCE_CSV`: K01 CP949 원본. 고정 SHA256 `c33663ff811cc9571a318ff119632c51115f5af5de76c324d608402a3fd1eff5` 검증.
- `SAFEMATE_KOSHA_REVIEWS`: 별도 인적 검토 기록. 후보 JSON을 승인 상태로 고쳐서 대체하지 않는다.

검토 파일은 아래 구조다. 실제 검토 전 `reviews`는 빈 배열이다. 팀이 지정한 검토자의 실제 결정·시각·적용조건을 그대로 기록하며, 코드가 심사자를 인증하거나 검토 기록의 진위를 전자서명으로 보장하는 것은 아니다. 파일 관리 권한과 실제 검토자 확인은 운영·팀 절차로 유지한다.

```json
{
  "contract_version":"reviewed-kosha-references-v1",
  "handoff_sha256":"원본 후보 JSON의 SHA256",
  "source_sha256":"K01 원본 CSV의 SHA256",
  "reviews":[]
}
```

실제 검토 후 각 reviews 항목에는 `source_id`, `source_case_id`, `decision`(approved_for_reference/rejected/deferred), `reviewer`, `reviewed_at`(시간대 포함 실제 시각), `applicability_note`가 필요하다. 파일 해시 불일치·출처 불일치·알 수 없는 쌍·중복 검토·검토자/이유 누락·미래 시각은 거절한다. API에는 검토자 이름을 반환하지 않는다. 참고 출력에는 출처/행/사례ID·적용조건·검토시각과 auto_apply=false, auto_append_to_llm_context=false를 보존한다.

## 프론트 전달

새 선택 필드로 요청했을 때 `items[].external_reference_cases`만 기존 ‘관련 근거’ 아래 별도 ‘공단 사고사례 참고’로 표시할 수 있다. 목록이 비어 있으면 참고영역은 숨기고 기존 카드는 유지한다. 자동 선택·현재조치 채움·AI 초안 근거 추가는 하지 않는다. 현재 실제 승인0건이므로 표시되는 참고자료도0건이다. 이 변경에서 프론트·분석 코드는 수정하지 않았다.

## 검증과 남은 조건

관련 **147 passed, 1 skipped**. 스킵1건은 읽기 전용 분석 체크아웃을 지정해야 실행되는 기존 그룹화 정확 일치 시험이다. 이번 실행은 실제 E5 추론·전문가 적합성·운영 반영 시험이 아니다. 합성 자료로 HTTP 인증·미승인 차단·보조문서 연결·기본 응답/스냅샷·현재조치 보존·설정 실패 시 Top5 유지·초안 검토·평가표 워크플로·Excel/CSV·검색 증거 보존을 검증했다. 별도로 실제 인계29/87을 원본 CSV와 대조해 승인0건/모두 빈 반환을 확인했다.

다음은 실제 인적 검토, 프론트의 opt-in 요청/별도표시 합의, 승인된 파일 연결 후 운영 회귀다. 기존 Top5 밖의 과거 ‘상’ 사례 노출 기능은 이번 근거 매핑과 다른 범위이며 구현하지 않았다. 이 인계로 검색 품질 개선율·현장 안전성·멘토 승인·WBS 부모 업무 완료를 주장하지 않는다.
