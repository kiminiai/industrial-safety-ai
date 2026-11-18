# 476afab 프론트와 TBM 저장 계약

프론트 476afab의 저장 요청은 reviewed=false, review_text=""를 보낸다. 이전 API는 검토문 필수/검토 완료만 허용하므로 해당 요청이 422로 거절됐다.

## 백엔드 호환

- reviewed=false와 빈 review_text 조합은 서버에 보관한 검증 통과 생성본을 초안으로 저장한다. 클라이언트가 임의로 입력한 본문을 검토 없이 저장하지 않는다.
- 초안은 education.mode=generated_draft, reviewed=false, review_status=not_reviewed, meeting_completed=false로 구분한다. 정확한 생성 원문과 근거 스냅샷을 유지한다.
- 검토 완료 클라이언트는 기존 reviewed=true/비어 있지 않은 review_text로 저장하며 이전 중복 요청 해시는 유지한다.
- 조건/근거 변경, 빈 본문, 검증 불충분 생성본, 검토 없이 수정한 본문은 거절한다. 저장 버전·시도 연결·PPTX 경로를 유지한다.

## 별도 프론트 확인 필요

476afab의 reference-controller는 생성 성공 뒤 measurement.review()를 호출하지 않는다. 따라서 기존 3단계 퍼널 계약에서 검토 단계 진입이 빠질 수 있다. 백엔드는 없는 클라이언트 이벤트를 만들거나 순서 기반 완료율을 임의로 통과시키지 않는다. 프론트 담당자가 자료 확인 화면 진입 시 기존 review 이벤트 호출을 복원해야 한다.

프론트 소스는 요청된 476afab 그대로 유지한다. 이 백엔드 변경은 사람의 검토·승인·실제 교육 실시를 자동으로 인정하지 않는다.
