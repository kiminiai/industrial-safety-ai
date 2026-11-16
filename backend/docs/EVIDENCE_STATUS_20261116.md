# 근거 부족 표시 보완 · 2026-11-16

## 배경과 변경

[이슈 #12](https://github.com/kiminiai/industrail-safety-ai/issues/12)와 11/16 파이널 프로젝트 회의를 대조했다. E5는 유지하고, 원본 참고 대책·AI 제안·사용자 검토/실제 이행을 분리한다. 분석 모듈은 `미기재`, 공백, `NaN`, `none`, `null`을 결측으로 정리하지만 기존 백엔드의 대표 문서 경고는 문자열의 유무만 검사해 서로 다른 결과를 줄 수 있었다.

`POST /api/v1/search/risk-candidates`의 `items[].review_flags`가 고정 분석 근거 모듈의 정규화 결과를 사용하도록 수정했다. 원본 `metadata`는 그대로 보존한다.

| 항목 | 의미 |
|---|---|
| `REPRESENTATIVE_CURRENT_MEASURE_MISSING` | 대표 문서의 현재 조치가 결측 |
| `REPRESENTATIVE_ADDITIONAL_MEASURE_MISSING` | 대표 문서의 추가 대책이 결측 |
| `CURRENT_MEASURE_NOT_FOUND_IN_POOL` | 이번 후보 그룹의 검색된 문서에 현재 조치 근거가 없음 |
| `ADDITIONAL_MEASURE_NOT_FOUND_IN_POOL` | 이번 후보 그룹의 검색된 문서에 추가 대책 근거가 없음 |

대표 문서가 결측이어도 같은 그룹의 다른 문서에 대책이 있으면 그룹 전체 결측으로 표시하지 않는다. `NOT_FOUND_IN_POOL`은 전체 기업 자료에 대책이 없다는 뜻이 아니다.

응답 상위에 `no_results_reason`을 추가했다. 결과가 있으면 `null`, 검색 문서 자체가 없으면 `no_retrieved_documents`, 사용자가 현재 검색 풀의 모든 후보를 제외했으면 `all_candidates_excluded`, 그 외 후보 그룹이 없으면 `no_candidate_groups`다. 후보 제외를 원본 자료 부족으로 집계하지 않는다.

기존 필드, 검색 모델·순위, 공백 기준 그룹화, 후보 ID, 원본 출처 연결은 유지한다. `approved=false`, `needs_human_review`, 비어 있는 자동 채택 초안을 유지하며 새 LLM 차단 정책이나 프론트 표시를 임의로 추가하지 않는다. 새 경고를 화면에 표시하는 작업은 프론트 담당 연결이 필요하다.

## 직접 수행한 검증

- 관련 백엔드 회귀 **47개 통과, 생략 0개**. 고정 분석 코드 대조, API 인증·기존 경로 호환, 결측/보조 근거/후보 제외/출처·순위 보존을 포함한다. 기본 제한 실행에서 HTTP 시험이 대기해 중단한 뒤 로컬 실행 환경에서 전체 대상 시험을 다시 통과했다.
- 수신 ZIP 및 내부 원본·검색 문서·source bundle을 인계서의 SHA-256과 대조했다. 모두 일치한다.
- 원본을 **별도 SQLite 시험 DB**에 적재하고 설치된 실제 E5로 3개 작업 질의를 실행했다. 각 검색 문서의 DB 출처 연결, 대표/그룹 결측 표시와 분석 모듈의 일치, 자동 승인·자동 채택 금지를 확인했다.
- 이 검증은 검색 연결·응답 정합성 시험이다. 검색 정확도, 대책 적합성 또는 안전 전문가의 품질 검증 수치가 아니다.

명령:

```powershell
$env:BACKEND_E5_ANALYSIS_TEST_ROOT='<기존 고정 분석 코드 사본>'
python -X utf8 -m pytest -q tests/test_candidate_evidence_flags.py tests/test_retrieval_evidence.py tests/test_e5_candidates.py --tb=short
```

실행 증거는 작업 공간의 `output/evidence-status-1116/received-e5-verification.json`에 있다. 원본과 검색 본문, 시험 DB는 Git 밖의 기존 비공개 실행 폴더에 보관한다.

## 확인한 최신 공동 작업

- 백엔드 기준 `3996fde`: 선택한 위험요인 5개 저장·재조회·Excel 검증과 모델이 생략한 원본 위험요인 보존. 프론트 통합 브랜치 `3760cc6`, 분석 브랜치 `e0a5850`는 읽기만 했다.
- [이슈 #3](https://github.com/kiminiai/industrail-safety-ai/issues/3): 분석 근거 모듈 `95ac1fc` 연결 및 실제 E5/DB 검증 기록. 새 근거 묶음이 곧 화면 표시 완료라는 뜻은 아니다.
- [이슈 #11](https://github.com/kiminiai/industrail-safety-ai/issues/11): `976198b`의 원자적 이벤트 묶음 저장 API. 프론트의 묶음 전송과 A~D/보조 단계·이탈 분모 합의는 별도다.
- [이슈 #13](https://github.com/kiminiai/industrail-safety-ai/issues/13): 별도 `feature/tbm-reference-mvp-1116` 시제품 `b558dfc`의 공식 자료 기반 TBM 기능 검증. 별도 포트 서비스이며 기존 주 서비스 통합이나 전문가 적합성 판정으로 계산하지 않는다.
- [11/16 퀵미팅](https://discord.com/channels/1562636089225642105/1567077497647144990/1571805215647211551): 품질 쟁점 정리, 팀 내 사용성 시험, TBM 방식 검토, 역할 로그인 논의. 다른 대화에서 반영된 로그인 코드·계정 운영 기록은 읽었으며 이번 변경에서 로그인이나 계정을 새로 설정하지 않았다.
- [11/16 일반방 후속 논의](https://discord.com/channels/1562636089225642105/1562636089678630965/1571837025735409705): 11/17 근거 보완 전후 비교 제안. 기존 9개 평가와 신규 진단을 구분하고 개선이 확인된 범위만 반영한다. 아직 추가 자료의 주 서비스 적용·전후 품질 평가 완료로 기록하지 않는다.
- 이어드림스쿨 팀 채널의 11/16 피드백: 단계별 체류시간·완료를 기록하고, 이탈 원인을 자동 단정하지 않으며 한 단계씩 개선 전후를 비교한다.

## 서버 구분과 다음 작업

23:33 KST에 직접 확인한 집 PC `DESKTOP-QTP7F26`은 HTTPS·MySQL·모델 정상, 실행 백엔드 `95523b1`, 검색 비활성이었다. 원본 ZIP 수신은 이후 확인했으므로 과거 인계서의 '원본 미확보'는 최신 상태가 아니다. 매장 PC `DESKTOP-DVRJEGP`의 11/16 Git 검증 기록을 집 PC의 완료 기록으로 옮기지 않는다.

이후 집 PC 업무 DB 백업·원본 추가 적재·검색 활성화·백엔드 배포·실제 HTTPS 저장/출력 재검증까지 완료했다. 기존 평가표/TBM·접근 계정·프론트 제공 파일을 보존했다. [집 PC 직접 검증 결과](HOME_E5_DEPLOYMENT_20261116.md)를 따른다. 과거 매장 업무 DB 전체 이관은 원본 검색 자료 연결과 별개이며 아직 미완료다.

## WBS 반영 완료 · 11/16 23:49 KST

[공유 시트의 WBS 탭](https://docs.google.com/spreadsheets/d/18kSq5qEN11qTe1cbc4baklQsGDjF8-L6XnXUng2T0Eo/edit#gid=111600116)을 실제 수정했다. 백엔드 담당 49개 행의 상태(AA열)·근거 링크(AB열)와 오래된 완료율 메모를 갱신했다. 숨겨진 과거 작업계획표나 프론트·분석·공통 담당 행은 수정하지 않았다.

근거 부족 검수 BE-1116-03(Z83), 실제 이벤트 연결 검수 BE-UX-04(Z87)는 명시한 4단계 중 1단계 확인으로 25%를 기록했다. 중복 타임라인 참조 Z96은 `=Z87`을 사용한다. 그 외 완료율, 작업 일정·달력 수식·기존 시각 서식은 유지했다. 이 수치는 개발 단계 진척이며 검색 정확도·안전성 또는 실사용 개선 효과가 아니다.

수정 전 최신 셀을 다시 읽어 동시 변경을 검사했고, 수정 후 2,184개 셀의 값·메모·수식·검증·시각 서식을 대조했다. 근거 링크 자체의 대상 주소 변경을 제외하면 계획하지 않은 변경이 없다. Google Sheets 실제 화면에서도 81~87행의 상태·25%·완료 표시·근거 링크가 잘리는 오류 없이 보이는 것을 확인했다. 변경 전후 기록은 작업 공간의 `output/evidence-status-1116/wbs-update-audit.json`, 검증 결과는 `wbs-verification.json`에 보관했다.
