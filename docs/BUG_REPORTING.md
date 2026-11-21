# SafeMate 오류 신고·처리 현황

[**오류 신고 작성하기**](https://github.com/kiminiai/industrail-safety-ai/issues/new?template=01-bug-report.yml) · [양식 선택](https://github.com/kiminiai/industrail-safety-ai/issues/new/choose) · [전체 오류](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3Abug)

저장소 접근 권한과 GitHub 로그인이 필요합니다. 비밀번호·인증키·쿠키·기업 원문·개인정보는 신고에 넣지 마세요.

## 등록된 오류 보고 — 2026-11-21

|오류|등록 시 처리 상태|확인 결과|
|---|---|---|
|[#16 워커 AI 생성 중단·재시도 차단](https://github.com/kiminiai/industrail-safety-ai/issues/16)|재검증완료 / 최종 검토 대기|동일 입력 실제 AI 5건 생성·저장·재조회·Excel/CSV 대조 통과|
|[#17 QR 세정제 검색의 다른 작업 사례 노출](https://github.com/kiminiai/industrail-safety-ai/issues/17)|재검증완료 / 최종 검토 대기|불일치 후보 5건 차단. 적합한 신규 근거 확보는 별도 필요|

위 표는 등록 당시 기록입니다. 최신 상태와 상세 검증 범위는 각 이슈를 확인하세요. 두 이슈는 최종 검토를 위해 열린 상태로 유지했습니다.

### QR 오류 수정 후 합성 시험 화면

기업 원문·계정정보가 없는 합성 입력의 검증 화면입니다. 적합한 근거가 없는 경우 다른 장비의 사례를 대신 제시하지 않습니다.

![QR 세정제 희석 검색의 불일치 후보 차단 후 화면](bug-report-assets/20261121-qr-no-matching-results.jpg)

## 신고 방법

1. 오류 하나당 이슈 하나를 작성합니다.
2. 접속 방식(관리자·워커·QR), 기능, 실행 환경, 시각, 기기·브라우저를 선택·입력합니다.
3. 재현 순서와 기대·실제 결과를 적습니다. 오류 추적번호가 있으면 함께 적습니다.
4. 캡처를 캡처 입력란에 끌어 놓거나 붙여 넣습니다. 비밀정보와 기업 원문은 미리 가립니다.
5. 등록하면 `bug`, `status:접수`가 붙습니다. 자동 분류가 실행되면 역할·기능 라벨도 붙습니다.

## 처리 상태

|상태|완료 기준 및 다음 행동|현황|
|---|---|---|
|접수|재현 여부·영향·담당자를 확인합니다.|[보기](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22status%3A접수%22)|
|수정중|원인·수정 범위를 기록하고 개발합니다.|[보기](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22status%3A수정중%22)|
|수정완료|수정 커밋·PR과 개발 테스트 결과를 기록합니다. 아직 운영 완료가 아닙니다.|[보기](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22status%3A수정완료%22)|
|운영반영|운영에 반영한 버전·시각을 기록합니다. 실제 재검증이 남아 있습니다.|[보기](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22status%3A운영반영%22)|
|재검증완료|동일 오류 시나리오를 운영에서 다시 실행하고 결과·증거·제약을 기록합니다.|[보기](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22status%3A재검증완료%22)|
|보류|추가 자료·의사결정·환경 등 막힌 이유와 재개 조건을 기록합니다.|[보기](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22status%3A보류%22)|

담당자는 우측 **Assignees**에 담당자를 지정하고 **Labels**에서 현재 `status:` 라벨 하나를 선택합니다. 자동화가 다른 처리 상태 라벨을 정리합니다. 이미 끝난 오류를 사후 등록한다면 실제 기록을 적고 현재 상태부터 표시하며 과거 GitHub 처리 시각을 꾸며내지 않습니다.

재검증 완료 후에도 자동으로 닫히지 않습니다. 신고자 또는 팀 검토자가 기록을 확인한 뒤 종료합니다. 재발해 다시 열면 접수 상태로 돌아갑니다. 양식의 체크리스트와 커밋·운영·검증 기록도 함께 갱신하세요. 라벨 변경만으로 실제 배포·시험이 수행되는 것은 아닙니다.

## 접속 방식별

[관리자](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3Abug%20label%3A%22role%3A관리자%22) · [워커](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3Abug%20label%3A%22role%3A워커%22) · [QR](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3Abug%20label%3A%22role%3AQR%22)

## 기능별

[로그인·접속](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22area%3A로그인·접속%22) · [위험요인 검색](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22area%3A위험요인검색%22) · [AI 생성](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22area%3AAI초안생성%22) · [평가표 편집·저장](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22area%3A평가표편집·저장%22) · [다운로드](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22area%3A다운로드%22) · [TBM](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22area%3ATBM%22) · [이벤트·KPI](https://github.com/kiminiai/industrail-safety-ai/issues?q=is%3Aissue%20label%3A%22area%3A이벤트·KPI%22)

## 관리 기록 예시

```text
담당자:
원인:
수정 브랜치·커밋 또는 PR:
개발 테스트 결과:
운영 반영 일시·버전:
재검증 일시·접속 방식·시나리오·결과:
남은 제약 또는 후속 작업:
```

자동화는 오류 내용의 정답·안전성이나 실제 배포 성공을 판정하지 않습니다. 첨부·검증 자료를 사람이 확인해야 합니다.
