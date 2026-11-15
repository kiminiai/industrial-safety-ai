# 현재 PC 메인 서버 확인 · 2026-11-16

확인 시각: 2026-11-16 08:19 KST. 현재 PC를 메인 서버로 사용하고 처음 메인 서버였던 매장 PC를 연결하라는 요청에 따른 점검이다.

## 현재 메인 서버

- 기기: `DESKTOP-QTP7F26`
- 팀 접속 주소: <https://desktop-qtp7f26.tailf0cb1c.ts.net/>
- 실제 HTTPS API 응답: 200. MySQL 연결과 로컬 모델 목록 조회 정상.
- Tailscale: 온라인, Windows 서비스 자동 시작. 이번에 `tailscale set --unattended=true`를 적용했고 명령 성공 및 이후 온라인 상태를 확인했다. 실제 로그아웃 시험은 하지 않았다.
- 기존 HTTPS 443 → 로컬 게이트웨이 8040 연결을 확인했다. 공개 Funnel 없이 승인된 본인·팀원 총 3명 설정을 유지했다.
- `SafeMate Team Server` 작업은 Windows **로그인 시** 실행된다. 부팅 후 로그인 전 서비스 실행은 보장하지 않는다. Tailscale의 무인 모드와 앱 자동 시작은 별개다.
- 기존 자동 절전은 전원 연결/배터리 모두 꺼져 있다. 실제 재부팅·로그아웃은 이번 점검에 포함하지 않았다. 서버 PC는 켜져 있고 인터넷에 연결돼 있어야 한다.

실행 중인 백엔드/게이트웨이는 `95523b1f4c3414605443a926866f0a98c2974002`다. 확인 시 승인된 백엔드 브랜치의 로컬/원격 최신은 `bdc8efb7a7a37b15b5cfa06b37c6ff0d8f99768c`이며 차이는 0/0이었다. 후속 검색 자료 준비 CLI는 로컬에 준비돼 있고 이번에는 API 프로세스를 재시작하지 않았다. 이후 인계 문서 커밋과 실행 커밋은 구분한다.

## 처음 메인 서버 / 매장 PC 식별

`SERVER_TRANSFER.md`, `TAILSCALE_NOTIFICATION_HANDOFF.md`, `PAGE_TIME_API.md`, `TBM_INPUT_DRAFTS.md`의 최초 배포 주소를 현재 Tailscale 기기와 대조했다. 사용자 본인과 같은 계정에 등록된 `DESKTOP-DVRJEGP`가 처음 메인 서버다.

- 현재 상태: 오프라인.
- 마지막 연결: 2026-11-13 20:08:01 KST.
- 실제 Tailscale 연결 시험: 두 번 모두 시간 초과, 응답 없음.
- 원격 접속·파일 복사·DB 이관은 수행되지 않았다. 이 PC가 온라인으로 돌아와야 원격 경로를 이어서 확인할 수 있다. 온라인 여부 확인만으로 원격 화면/파일 접근 설정이 있다고 간주하지 않는다.

## GitHub 첨부 재확인

사용자가 다시 연 로그인된 브라우저에서 [이슈 #9](https://github.com/kiminiai/industrail-safety-ai/issues/9)의 `실험 계획서.zip` 첨부를 실제 다운로드했다. 내부 파일 네 개는 실험계획서 PDF, 위험성평가표 양식 XLSX, 작성예시 XLSX, B 실험용 체크리스트 PDF다. 두 XLSX는 각각 22행·13열이며, 검색용 원본 Excel이나 `risk_documents.jsonl`은 포함하지 않는다. 다운로드 성공을 원본 확보로 보고하지 않는다.

## 검증 범위와 남은 조건

운영 점검 22항목 중 19항목 정상. 원본 검색 파일 부재로 `e5_candidates`, `matching_search_identity`, `configured_corpus` 세 항목은 준비되지 않았다. 따라서 전체 `ready`는 false이며, 운영 E5 검색 연결은 미완료다.

업무 DB의 원본 문서·원본 행·검색 청크·위험요인 목록은 각각 0건, 기존 평가표 12건·TBM 14건이다. 이번 점검은 DB에 쓰지 않았다. 이번에는 모델 추론, 평가표 신규 저장, TBM 변경, PPTX 출력 또는 브라우저 전체 흐름을 다시 실행하지 않았다. 이 기능의 이전 검증은 [개발 인계서](INTEGRATION_HANDOFF_20261111.md)의 해당 날짜 기록을 따른다.

프론트·분석 소스와 프론트 빌드는 갱신하지 않았다. 제공 중인 기존 프론트 파일 묶음의 SHA-256은 `c9128b9326e97c741eb0deac941bf33bffa47bf57bf34735e633114f7d3a661b`로 이전 기록과 같다.

현재 작업 공간의 읽기 전용 점검 증거: `output/main-server-check-1116/runtime.json`. 실제 자료를 받으면 [원본 Excel 준비 절차](PREPARE_SEARCH_SOURCE.md) 또는 [이전 PC 이관 절차](SERVER_TRANSFER.md)로 이어간다. 원본 Excel을 별도로 받으면 이전 PC 없이 검색 파일을 재생성할 수 있다.
