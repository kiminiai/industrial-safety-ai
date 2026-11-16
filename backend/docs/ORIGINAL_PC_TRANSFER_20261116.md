# 이전 PC에서 원본 검색 자료 확보·전송 · 2026-11-16

이 기록은 이전 서버 DESKTOP-DVRJEGP에서 수행한 작업이다. 집 PC DESKTOP-QTP7F26의 적재·검색 완료 기록이 아니다.

## 확보한 자료

- 기존 Downloads의 비식별 재구성 Excel을 읽었다. 원본 2,608행, 고정 분석 전처리 결과 2,501문서, 동일 내용 통합 107행이다.
- `scripts.prepare_search_source`로 원본 사본, source-bundle.json, risk_documents.jsonl, manifest.json을 생성하고 모든 원본 행·검색 문서 연결을 검증했다.
- 원본 SHA-256: `7c5f6a55203208c17cd56ed3ad9917b32021fd6421b2a6111b0536a79bbcf90e`
- 코퍼스 SHA-256: `2410c5c3efe14da3635fb690b0d2a4c5208735c62cd5616a820e1de13408e28b`
- 고정 분석 커밋: `ce3a14b99a5c6aa85190bb3fb8f16226e20ed4e2`
- `SafeMate-original-search-2608-20261116.zip`을 집 PC에 Tailscale file cp로 전송했고 종료코드 0을 확인했다. ZIP SHA-256은 `933f7202d7eab04408ff58b0c473dee3e4e4d045cb89e27b6bc93c4da4b9ef4c`이다. 집 PC의 실제 수신 폴더 저장은 별도 확인해야 한다.

## 직접 확인한 집 PC 상태

- 사설 HTTPS /ready 응답 정상. capabilities에서 storage=mysql, model_connected=true, search_connected=false를 확인했다.
- 실행 백엔드는 `95523b1f4c3414605443a926866f0a98c2974002`였다.
- 원격 실행 22/5985 포트에 연결할 수 없었다. 445 포트는 응답하지만 기존 공유 목록 접근은 거부됐다. 접근 설정을 변경하거나 자격증명을 추측하지 않았다.

## 기존 DB와 구분

이전 작업 기록의 AppData/Local/SafeMateRuntime 및 SafeMate/TeamServer 폴더를 현재 조회에서 찾지 못했다. 프로젝트 local-runtime/mysql-data에는 시스템 스키마만 확인됐고 실제 업무 DB·계정 DB를 확보하지 못했다. 실행 중인 mysqld 프로세스도 확인하지 못했다. 이 시스템 데이터 폴더를 업무 백업으로 보내거나, 과거 평가표 파일을 DB 백업으로 바꾸어 취급하지 않는다.

## 집 PC에서 이어갈 순서

1. 전송 파일을 수신하고 ZIP 및 내부 manifest 해시를 대조한다. 기존 기록이 있는 운영 DB를 백업한다.
2. 원본 파일은 Git 밖의 비공개 폴더에 보관하고 source-bundle.json으로 원본을 적재한다. 기존 평가표·TBM·접근 DB를 삭제하거나 덮어쓰지 않는다.
3. 기존 설정의 corpus_path와 source_sha256을 준비된 파일에 맞추고 data_mode=prepared로 사용한다. 기존 모델·사용자·포트·팀 주소는 보존한다.
4. 고정 E5·분석 모듈로 검색 및 출처 연결을 검사하고 관리 중인 API/게이트웨이를 정상 배포 절차로 재시작한다.
5. 실제 HTTPS capabilities의 search_connected=true, 원본 수·출처·검색 문서를 확인한다. 검색→근거 선택→검토·저장→Excel→TBM/PPTX 흐름을 확인한 뒤 이전 완료로 기록한다.

DB/원문/비밀번호/키는 이 커밋에 포함하지 않았다. 원본 준비·전송은 완료했으나 집 PC DB 적재·검색 활성화와 이전 업무 DB의 전체 이전은 아직 완료되지 않았다.
