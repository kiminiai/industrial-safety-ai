# 실제 UI와 배포 버전 경로 일치

WBS 53·76·TL-21: 운영 배포 확인 중 service-release는 API 게이트웨이8045에서, HTML/자산은 기존TBM8041에서 제공되는 경로 차이를 확인했다. 프론트 경로를 한 곳만 바꾸면 ready가 참이어도 브라우저에는 이전 빌드가 보일 수 있다.

create_router(frontend_from_api=True) 및 --frontend-from-api를 추가했다. 명시적으로 켠 경우 HTML·SPA 경로·정적 자산·service-release가 같은 검토된 API 게이트웨이를 사용한다. 기본값은 기존 동작을 유지한다. TBM API는 별도8047 및 기존 토큰별8040/8041 연결을 보존한다. 접근권한·Host/Authorization·쿼리 전달·리다이렉트 비추적을 유지하며 새 외부 대상 주소를 허용하지 않는다.

지속 실행 설정 frontend_from_api:true를 supervisor가 라우터 재실행 시 CLI에 전달한다. 새로운 백엔드 전체를 재배포할 필요 없이 router_backend만 해당 체크아웃을 가리키도록 구성할 수 있다. API·DB·모델·TBM 생성 프로세스는 별개로 보존한다.

관련50시험 통과. 기본 라우팅, HTML/SPA/JS/CSS와 버전 동일 경로, TBM 구토큰, 403, 외부 리다이렉트 비추적, 재시작 인자 보존 포함. 현업 품질·참가자 KPI·OS 재부팅 실증으로 확대 해석하지 않는다.
