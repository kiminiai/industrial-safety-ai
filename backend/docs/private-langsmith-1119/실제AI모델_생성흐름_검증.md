# 실제 AI 모델 호출 · 위험성평가와 TBM 추적 검증

2026-11-19 · **실제 AI 모델 호출 및 LangSmith 화면 확인 완료 / 운영 미반영**

## 이전 시험과 이번 시험의 차이

- 이전 시험: 준비한 합성 모델 응답에 약 80ms 대기를 넣어 기록 기능을 검사했다. 0.10초·0.28초는 실제 AI 생성속도가 아니었다.
- 이번 시험: 합성 입력·합성 참고자료만 사용하되, **실제 Qwen2.5-7B-Instruct Q4_K_M 모델**을 실행해 답변을 생성했다. 준비된 답변이나 인위적인 대기를 사용하지 않았다.
- 기존 운영 모델을 호출하거나 재시작하지 않았다. 검증된 기존 공개 모델 파일을 읽어 별도 로컬 전용 포트에 CPU 2스레드·GPU 0레이어의 개발 프로세스를 실행했다. 시험 종료 후 해당 개발 프로세스만 종료했다.

## 실제 실행 결과

| 흐름 | 확인한 과정 | 결과 |
|---|---|---|
| 위험성평가 | 합성 근거 검색 → 실제 AI 초안 생성 → 검증·미리보기 → 임시 DB 저장 → 재조회 | 성공 |
| TBM | 합성 근거 검색 → 실제 AI 수칙 선택·교육안 구성·근거 검토 → 임시 DB 저장 → PPTX 출력 및 슬라이드 열기 | 성공 |

## 실제 소요시간

| 흐름 | 단계 | 실제 기록(초) |
|---|---|---:|
| assessment | `assessment.synthetic_flow` | 70.416 |
| assessment | `retrieval.search` | 0.001 |
| assessment | `assessment.generate` | 70.393 |
| assessment | `model.chat` | 70.380 |
| assessment | `assessment.preview` | 0.002 |
| assessment | `assessment.save` | 0.010 |
| tbm | `tbm.reference.synthetic_flow` | 146.841 |
| tbm | `tbm.reference.search` | 0.002 |
| tbm | `tbm.reference.preview` | 146.784 |
| tbm | `model.chat` | 14.400 |
| tbm | `model.chat` | 89.759 |
| tbm | `model.chat` | 42.618 |
| tbm | `tbm.reference.save` | 0.005 |

- 위험성평가 생성은 약 **70.39초**. TBM 생성은 약 **146.78초(2분 27초)**였다.
- TBM의 실제 모델 호출 3회는 실행 순서대로 약 14.40초·89.76초·42.62초였다. 이번 경로의 수칙 선택·교육안 구성·근거 검토에 해당한다.
- 상위 시간은 하위 시간을 포함하므로 모두 합산하면 안 된다.
- **개발 PC의 CPU 2스레드 환경에서 사례별 1회 실행한 값**이다. 운영 서버 평균, 사용자 KPI, 모델 간 성능 비교나 생성 품질 점수로 사용할 수 없다.

## LangSmith 실제 화면 확인

- 로그인한 Chrome에서 새 위험성평가 추적의 `assessment.generate 70.39s`, `model.chat 70.38s`, 전체 `70.42s` 표시를 직접 확인했다.
- 새 TBM 추적의 `tbm.reference.preview 146.78s`, 하위 호출 `14.40s / 89.76s / 42.62s`, 전체 `2.45m` 표시를 직접 확인했다.
- 양쪽 화면의 `No inputs / No outputs` 표시를 확인했다. 화면 관찰 근거는 `real-model-ui-verified.json`에 계정정보를 제외한 관련 행만 기록했다.
- 총 13개 단계, 생성·종료 요청 **26건 모두 HTTP 202**, 실패·유실 0건. 시간 필드 일치와 부모/자식 연결도 자동 검증했다.

## 데이터·운영 보호

- 회사 엑셀·원본 문서·운영 DB·실제 계정을 사용하지 않았다. 임시 SQLite DB와 직접 만든 합성 참고자료만 사용했으며 종료 후 임시 자료를 삭제했다.
- 회사 원문·프롬프트·작업정보·AI 답변·계정정보·예외 원문은 LangSmith에 전송하지 않았다. 고정 단계명·시간·성공 여부·무작위 추적 ID만 보냈다.
- LangSmith 키는 기존 Git·OneDrive 밖의 개발 전용 파일에서 실행 프로세스 메모리로 읽었고, 출력하거나 Git에 저장하지 않았다.
- 운영 배포·설정 변경·운영 DB 변경·운영 프로세스 재시작은 하지 않았다. 시험 종료 후 기존 서버 프로세스가 계속 실행 중인 것도 읽기 전용으로 확인했다.

## 개발 코드 및 검증

- `backend/scripts/verify_private_trace_flows.py`에 명시적인 개발 모델 URL 옵션을 추가했다. 기본 실행은 계속 모의 응답·모의 전송이다. 실제 호출은 별도 옵션을 지정해야 한다.
- 관련 회귀시험 **104개 통과**. 기존 경로의 저장·정보 차단 동작을 함께 확인했다.
- 증거: `real-model-flows.json`, `real-model-ui-verified.json`, `real-model-regression-tests.xml`.

## 이번 실행의 추적 ID

- assessment: `56bf5a05-c42d-4052-b58a-79f722602795`
- tbm: `993ea846-473a-41a5-8c89-b445cac0fc5e`
