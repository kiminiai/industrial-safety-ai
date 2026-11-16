# 집 PC 원본 E5 연결·실제 HTTPS 검증 · 2026-11-16

## 완료 결과

팀 주소: https://desktop-qtp7f26.tailf0cb1c.ts.net/

`DESKTOP-QTP7F26`에 백엔드 `5d67e1dad57da674c77c451f23850497d762b076`만 배포했다. 기존 프론트 체크아웃 `3760cc6`, 제공 파일 4개, 팀 HTTPS 주소·접근 허용 명단·계정은 유지했다. 비밀번호 로그인은 켜지 않았다. 이후 문서 갱신 커밋과 실행 코드 커밋은 구분한다.

받은 원본을 현재 MySQL에 추가 적재하고 설치된 E5를 연결했다. `capabilities`에서 MySQL·원본 E5 활성화·원본/검색 파일 해시·실행 커밋을 확인했다. 원본·검색 본문·DB·비밀번호는 Git에 넣지 않았다.

| 직접 수행한 검증 | 결과 |
|---|---|
| 수신 ZIP·원본·source bundle·검색 JSONL 해시 | 기존 인계서와 일치 |
| 원본 MySQL 적재 및 재적재 | 원본 2,608행 추가; 같은 자료 재적재 0행 |
| 실제 E5·원본 출처 연결 | 검색 문서 2,501개·원본 행/관리번호/인용 연결 확인 |
| 새 근거 결측 표시 | 실제 HTTPS 응답에서 분석 근거 묶음과 일치 |
| 기존 Chrome 화면 | 검색→AI 초안→검토→평가표 저장·재조회 완료 |
| Excel | 저장된 제목·위험요인·현재 조치 문구 대조 통과 |
| TBM 변경 요청 | 변경안 확인 전 저장 안 됨; 확인 후 v3 저장 |
| PPTX | v2 8장 / v3 10장, 저장본과 본문·버전 대조 통과 |
| 저장 실패 재시도 | 합성 503 후 입력 보존·재저장 성공 |
| 행동 이벤트 | 실제 화면→DB 23건, `verification` 시험 그룹·UI 버전 식별 |
| 기존 자료 보존 | 업무 19개 테이블의 기존 모든 행 보존; 기존 접근 DB 7개 표의 모든 행 불변 |
| 프론트 보존 | 체크아웃·제공 파일 해시 불변 |

업무 자료와 접근 DB를 비공개 폴더에 백업한 뒤 진행했다. 기존 평가표 12건·TBM 14건은 보존됐고 명시적인 배포시험 각 1건만 추가되어 현재 13건·15건이다. 기존 구현에 필요한 이벤트 표 2개만 접근 DB에 추가했다. 계정 생성·비밀번호 변경·알림 발송은 수행하지 않았다.

기존 저장소의 `backend/scripts/deploy_team.ps1 -BackendOnly` 및 `check_team_workflow.cjs`를 그대로 사용했다. 프론트·분석 소스는 수정하지 않았다. 새 경고를 시각적으로 표시하는 프론트 기능을 추가한 결과는 아니다.

## 검증 증거

- 작업 공간: `output/evidence-status-1116/received-e5-verification.json`, `rollout-baseline.json`, `deployment-verification.json`
- 비공개 서버 백업: `source-preparation-checks/original-rollout-803bd8f7f792`
- 실제 Chrome 증거 및 다운로드: `deploy-verifications/verification-jIeHfI/verification.json`, `assessment.xlsx`, `tbm-education-v2.pptx`, `tbm-education-v3.pptx`
- 프론트 제공 파일 SHA-256: `bb6728baa42c5411f89d0d9784506cba3e1f2de27ae6169e558b2158aebdcd79`
- 코드 변경의 관련 회귀 47개 통과·생략 0개: [근거 상태 API](EVIDENCE_STATUS_20261116.md)

## 남은 범위

1. 새 근거 부족 표시의 화면 연결, 분석 담당자의 작업조건 적합성·대책 품질 판정과 보완 전후 평가. 기능 시험을 정확도/안전성 평가로 바꾸지 않는다.
2. 기존 화면의 단일 이벤트 전송은 실제 DB 연결을 확인했다. 묶음 전송 연결, A~D/보조 단계·분모 합의, 실제 사용자의 동일 시나리오 전후 비교는 별도다. 이번 시험 이벤트를 사용자 행동 연구 데이터로 합산하지 않는다.
3. 공식 자료 기반 TBM 시제품은 별도 브랜치/포트이며 주 서비스 통합·최종 자료 양식 검수는 남아 있다.
4. PC 재부팅 후 전체 자동 복구와 현재 업무 DB의 별도 대상 복원 실증, 이전 매장 PC의 과거 업무 DB 전체 이관은 미완료다. 원본 검색 복구와 구분한다.

이 PC가 켜져 있고 Windows/Tailscale 및 실행 서비스가 동작해야 팀이 접속할 수 있다.
