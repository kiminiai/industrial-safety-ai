# TBM 참고 이미지·영상 링크 API · 2026-11-15

작업계획표 No.75의 허용된 참고 이미지·영상 링크·출처를 PPTX에 넣는 백엔드를 추가했다. 프론트·분석 소스는 읽기만 했다. 사진의 내용을 AI가 판독하거나 새 영상을 만드는 기능은 아니다.

## 보관 방식

운영자가 이용 조건과 적용성을 검토한 목록만 서버 설정으로 연결한다. 사용자 API는 목록의 ID와 지문으로 선택하며, 임의 URL·로컬 경로·허가 문구를 제출해 자료를 등록할 수 없다. PNG/JPEG 원본 바이트와 출처·이용 근거를 해당 TBM 버전의 JSON 스냅샷 안에 보관한다. 영상은 HTTPS 링크만 보관한다. 이미지 재인코딩·외부 이미지/영상 다운로드는 하지 않는다.

새 DB 테이블은 없다. 이미지 포함 자료는 `education.format_version=tbm-education-v3`와 `media` 목록으로 구분한다. AI 제안 포함 여부는 기존 `model_generated`를 별도로 유지한다. 미디어가 없는 v1/v2 자료는 직렬화 형태와 요청 해시를 그대로 유지한다. 사용자 입력·선택 텍스트 근거·이전 버전은 변경하지 않는다.

## 운영자 목록 준비

Git 밖의 비공개 폴더에 JSON 배열 형식으로 manifest를 준비한다. 각 항목은 `media_id`, `kind`(`image` 또는 `video_link`), `caption`, `reviewed_by`, 시간대가 포함된 `reviewed_at`, `source`를 갖는다. 이미지는 `image_file`(manifest 기준 경로 또는 명시적 절대경로), 영상은 `video_url`을 지정한다.

`source`는 기존 PublicSource 규격이다. `usage=common/tbm`, `logistics_applicability=applicable`, `reuse_review=allowed`, 비어 있지 않은 `reuse_basis`가 필요하다. `content_kind`는 각각 `image_dataset` 또는 `video_link`다. 공개 URL이라는 이유만으로 이 값을 허용 처리하지 않는다. 검토자 표시는 운영자가 입력한 이용 검토 기록이며 안전 전문가 승인 증명이 아니다.

```powershell
python -m scripts.tbm_media --manifest C:\private\media-manifest.json --output C:\private\tbm-media-v1.json
```

명시적으로 지정한 로컬 파일을 읽고 지문·형식·크기를 검증한다. 기존 출력 파일은 같은 내용이면 재사용하고 다른 내용으로 덮어쓰지 않는다. 새 목록은 새 파일명으로 작성한다. 앱 설정 `TBM_MEDIA_CATALOG_PATH` 또는 팀 시작 설정 `runtime-paths.json`의 `tbm_media_catalog_path`에 생성한 파일을 지정하고 백엔드를 재시작한다. 앱은 시작 시 전체 목록을 검증하며 실행 중 파일 변경을 자동 반영하지 않는다.

한 이미지는 256KiB·600만 픽셀 이하의 단일 프레임 PNG/JPEG여야 한다. 한 TBM은 참고자료 최대 8개, 이미지 원본 합계 384KiB 이하다. 전체 TBM 저장본의 기존 1MiB 한도도 적용한다. 목록은 최대 32개·8MiB다. 한도를 넘기면 자동 축소·자르기를 하지 않고 거절한다.

## API

기존 API 키 또는 팀 게이트웨이 접근을 사용한다. 별도 로그인 화면은 추가하지 않는다.

| 요청 | 동작 |
|---|---|
| `GET /api/v1/tbm/media` | 검토된 목록의 메타데이터와 지문. 이미지 base64는 목록에서 제외. 미설정이면 `enabled=false`, 빈 목록 |
| `GET /api/v1/tbm/media/{media_id}/image?expected_sha256=…` | 선택 전 이미지 미리보기. 목록 지문이 다르면 409 |
| `PUT /api/v1/tbm/preparations/{tbm_id}/education/media` | 선택/제외 목록을 정확한 교육자료 버전에 저장. 기존 교육자료가 있어야 함 |
| `GET /api/v1/tbm/preparations/{tbm_id}/media/{media_id}/image?version=N` | 저장 버전에 고정된 이미지. 현재 목록·원본 파일 없이도 조회 가능 |
| 기존 `GET …/education.pptx?version=N` | 선택 버전의 문장·이미지·영상 링크·출처 출력 |

선택 저장 예시:

```json
{"expected_version":2,"selections":[{"media_id":"reviewed-image-01","sha256":"목록에서 받은 64자리 지문"}]}
```

`Idempotency-Key`가 필요하다. 같은 요청 재전송은 같은 저장 버전을 반환하며, 목록이 나중에 없어져도 이미 저장한 응답을 복원한다. 키를 다른 선택에 쓰거나 오래된 버전에서 새 저장을 요청하면 409다. `selections:[]`는 해당 새 버전에서 모두 제외한다. 과거 버전의 이미지는 지우지 않는다. 미선택 ID 404, 중복/과도한 크기 422, 새 선택 시 목록 미설정 503을 반환한다.

기존 교육자료 문장 편집·AI 생성안 저장·템플릿 재구성은 선택한 미디어를 보존한다. 작업 입력을 바꾸며 교육자료 자체를 초기화하는 기존 동작은 유지한다. 일반 TBM 수정 API로 새 미디어 스냅샷이나 허가 문구를 위조해 넣는 요청은 거절한다. 생성 모델에는 이미지 base64를 전달하지 않는다.

백엔드 제공 JS 클라이언트는 `listTbmMedia()`와 `setTbmEducationMedia(tbmId, body, requestKey)`를 추가했다. 실제 화면에서 목록·이미지 미리보기·선택을 연결하는 프론트 작업은 포함하지 않았다.

## 출력과 복원

기존 문장 장표 다음에 이미지를 비율 유지하여 배치하고 출처 장표를 붙인다. 긴 출처·이용 조건은 여러 장으로 나누고 생략하지 않는다. 영상은 출처 장표의 클릭 가능한 링크로 넣으며 자동 재생·영상 파일 포함은 하지 않는다. 원문/영상 접속에는 인터넷과 해당 제공처의 접근 권한이 필요하다.

발표자 노트에는 자료 ID·지문·이미지 원본 지문·메타데이터·TBM 버전을 보관한다. 이미지도 일반 그림 개체로 들어가고 문장과 링크는 편집 가능하다. 선택한 이미지 바이트가 DB 백업 안에 있으므로 별도 이미지 폴더를 옮기지 않아도 같은 저장본을 복원할 수 있다. 향후 새 자료 선택을 위한 목록 설정은 별도로 이전해야 한다.

v3 자료 저장 후에는 v3를 해석하지 못하는 구형 백엔드로 단순 되돌리지 않는다. 목록 연결만 해제하면 새 선택은 중단되고, 이미 저장한 자료의 조회·다운로드와 전체 제외는 계속 가능하다.

## 검증 결과

백엔드 전체 회귀검사 1,053개 통과, Windows 심볼릭 링크 권한 조건부 2개 생략이다. 목록 위조·형식·해시·크기·중복 선택·버전 충돌·재전송·문장 수정 시 미디어 보존·과거 버전·목록 없는 복원·PPTX 이미지 원본/링크/출처 대조를 검사했다.

별도 실제 MySQL에서 직접 제작한 합성 이미지와 시험용 영상 URL을 선택해 v3 5장 PPTX를 만들었다. 실제 로컬 Qwen2.5 7B로 제목·문장을 변경하고 v4 5장 PPTX의 이미지·링크·출처 보존을 확인했다. DB 백업을 별도 `risk_stage_media_1115_e648a941`에 복원하고 목록을 연결하지 않은 앱에서 같은 이미지와 PPTX를 조회했다. 운영 DB는 이 시험에서 변경하지 않았다.

비공개 증거는 `tbm-media-checks/stage-609c7ada538f`, 작업공간 요약은 `output/tbm-media-1115/stage-verification.json`이다. 실제 기업 이미지의 이용 허가 확보·안전 전문가 검수·외부 영상 재생·프론트 화면 연결을 완료한 결과는 아니다.
