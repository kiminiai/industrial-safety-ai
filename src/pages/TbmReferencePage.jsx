import { useEffect, useRef } from 'react';
import { mountTbmReference } from '../tbm/reference-controller.mjs';
import '../styles/tbm-reference.css';

// JSX lives in the main app: Vite/React Fast Refresh updates this local screen.
export default function TbmReferencePage() {
  const root = useRef(null);
  useEffect(() => mountTbmReference(root.current), [mountTbmReference]);
  return <div ref={root} className="tbm-reference-page" data-tbm-react>

<div className="tbm-page-header">
<a href="/" className="mark">SafeMate 홈</a>
<span>TBM v2</span>
<span>공식 자료로 준비하는 작업 전 안전점검회의</span>
<small>검토자료 준비 · 교육 실시 기록 아님</small>
</div>
<div className="tbm-content">
<div className="intro">
<p className="eyebrow">REFERENCE → REVIEW → PRESENT</p>
<h1>오늘 작업에 맞는 자료부터,<br />확인하고 준비하세요.</h1>
<p>작업조건을 확인하고 공식 원문을 선택한 뒤, 검토한 내용만 저장·출력합니다.</p>
<p id="status">연결 확인 중…</p>
</div>
<p id="feedback" role="status" aria-live="polite">
</p>
<section>
<div className="heading">
<b>01</b>
<h2>작업 설명과 조건 확인</h2>
</div>
<label>작업 내용<textarea id="message" rows="4" placeholder="예: 물류창고에서 지게차로 팔레트를 운반합니다. 보행자와 이동 동선이 겹칩니다.">
</textarea>
</label>
<button id="classify">AI와 작업조건 확인</button>
<p id="classification">
</p>
<div id="intake-panel" className="card hidden" aria-live="polite">
<h3>AI 추가 질문</h3>
<div id="intake-history">
</div>
<p id="intake-question">
</p>
<div id="intake-answer-box">
<label>답변<textarea id="intake-answer" rows="2" maxLength="500" placeholder="실제 작업조건을 답해주세요. 모르는 내용은 모른다고 입력할 수 있습니다.">
</textarea>
</label>
<button id="intake-send" className="primary">답변 보내기</button>
</div>
<p id="intake-feedback" role="status">
</p>
</div>
<div className="grid">
<div>
<label>자료 제목<input id="title" aria-describedby="title-error" maxLength="120" defaultValue="작업 전 안전점검회의 검토자료" />
</label>
<p id="title-error" className="field-error" role="alert">
</p>
</div>
<div>
<label>작업 날짜<input id="date" aria-describedby="date-error" type="date" />
</label>
<p id="date-error" className="field-error" role="alert">
</p>
</div>
</div>
<label>확인한 작업조건<textarea id="work" rows="3" placeholder="분류 결과를 확인하거나 직접 입력해 주세요.">
</textarea>
</label>
<label className="check">
<input id="confirmed" type="checkbox" /> 위 작업조건을 직접 확인했습니다.</label>
<button id="search" className="primary">공식 자료 검색</button>
<p id="search-feedback" role="status" aria-live="polite">
</p>
</section>
<section>
<div className="heading">
<b>02</b>
<h2>원문·출처 확인 및 선택</h2>
</div>
<p>확인한 작업조건으로 공식 자료를 찾습니다. 장비 이름뿐 아니라 작업 대상·방법에 관련된 근거를 찾습니다. 작업별 근거가 부족하면 조건을 추가 확인하고 자료를 보완한 뒤 교육안을 준비합니다.</p>
<div id="results" className="results">
<p className="empty">검색한 공식 자료가 여기에 표시됩니다.</p>
</div>
<p id="preview-help">검색 결과에서 원문을 선택하면 초안을 준비할 수 있습니다.</p>
<button id="preview" disabled>교육자료 생성</button>
<p id="preview-feedback" role="status" aria-live="polite">
</p>
</section>
<section>
<div className="heading">
<b>03</b>
<h2>내용 검토와 저장</h2>
</div>
<p>
<strong>공식 원문과 사용자 답변으로 준비한 교육안</strong>의 현장 적합성을 확인해 주세요. LLM이 작성한 위험 설명과 원문 수칙의 연결을 검토합니다. 근거가 부족한 안내문은 교육자료로 출력하지 않습니다. 직접 수정한 내용과 공식 출처·질문·답변은 구분해서 보존합니다.</p>
<div id="source-review" aria-live="polite">
</div>
<label>교육 내용 · 직접 수정 가능<textarea id="review" rows="14" placeholder="원문을 선택한 뒤 위의 교육자료 생성 버튼을 눌러 주세요.">
</textarea>
</label>
<label className="check">
<input id="reviewed" type="checkbox" disabled /> 원문·작업 적합성·수정 내용을 검토했습니다. 실제 교육 실시·조치 완료를 뜻하지 않습니다.</label>
<button id="save" className="primary" disabled>검토한 버전 저장</button>
<a id="download" className="button hidden">저장본 PPTX 다운로드</a>
<p id="saved">
</p>
<p id="save-feedback" role="status" aria-live="polite">
</p>
</section>
<section>
<div className="heading">
<b>04</b>
<h2>저장한 자료 다시 열기</h2>
</div>
<button id="refresh">목록 새로고침</button>
<div id="documents">
</div>
</section>
<section id="logistics-library">
<div className="heading">
<b>05</b>
<h2>물류 공식자료 연결 목록</h2>
</div>
<p>생성에 사용하는 검토된 본문과 원문 열람 링크를 구분합니다. 링크만 있는 자료는 자동 생성 근거로 간주하지 않습니다.</p>
<div id="resource-library">자료 목록 확인 중…</div>
</section>
</div>
<footer>공식 자료: 고용노동부 · 대한민국 정책브리핑 · 국가법령정보센터 | 외부 자료는 텍스트만 인용 · 설명도는 자체 제작 | 준비자료 저장과 실제 교육 실시를 구분합니다</footer>
</div>;
}
