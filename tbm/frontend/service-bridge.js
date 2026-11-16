/* Read-only enhancement; existing React sources, payloads and save logic are untouched. */
(function(root) {
  'use strict';
  function reviewModel(review, sources) {
    if (!review || !sources || !review.run_id || review.run_id !== sources.run_id ||
        !Array.isArray(review.items) || !Array.isArray(sources.items)) {
      throw Error('초안과 원본의 실행 번호를 확인하지 못했습니다. 다시 조회해 주세요.');
    }
    return review.items.map(item => {
      const ids = new Set(item.citation_chunk_ids || []);
      const refs = sources.items.filter(row => ids.has(row.evidence?.chunk_id));
      return {hazard: item.hazard, aiCurrent: item.suggested_current_measures,
        aiAdditional: item.proposed_reduction_measures, references: refs,
        missing: refs.length !== ids.size || !refs.length ||
          refs.some(row => !row.source_additional_measures || !row.source_current_measures),
        notice: '참고 사례와 AI 제안입니다. 현재 현장 조치·채택·이행 완료로 자동 반영하지 않습니다.'};
    });
  }
  if (typeof module !== 'undefined') module.exports = {reviewModel};
  if (!root.document || root.__safeMateTbmBridge) return;
  root.__safeMateTbmBridge = true;
  const doc = root.document, nativeFetch = root.fetch.bind(root);
  let latestRun = null, generation = 0;
  const panel = doc.createElement('aside');
  panel.id = 'tbm-source-review'; panel.hidden = true;
  panel.setAttribute('aria-label', '원본 대책과 AI 제안 비교');
  panel.style.cssText = 'position:fixed;inset:8% 3% 4% auto;width:min(680px,94vw);overflow:auto;background:white;color:#183348;border:2px solid #007d75;border-radius:12px;padding:20px;z-index:10000;box-shadow:0 8px 30px #0003;';
  const heading = doc.createElement('h2'); heading.textContent = '원본 대책 · AI 제안 비교';
  const close = doc.createElement('button'); close.textContent = '비교창 닫기';
  close.onclick = () => {panel.hidden = true; launch.focus();};
  const notice = doc.createElement('p');
  notice.textContent = '읽기 전용입니다. AI가 제안한 현재 조치는 현장의 실제 조치가 아니며, 저장은 승인·이행 완료가 아닙니다.';
  const status = doc.createElement('p'); status.setAttribute('role', 'status');
  const content = doc.createElement('div');
  const launch = doc.createElement('button'); launch.textContent = '원본·AI 제안 비교';
  launch.setAttribute('aria-controls', panel.id);
  launch.style.cssText = 'position:fixed;bottom:16px;right:16px;z-index:9999;background:#007d75;color:white;padding:12px;border-radius:8px;border:0;';
  panel.append(heading, close, notice, status, content);
  function field(parent, title, value) {
    const label = doc.createElement('h4'); label.textContent = title;
    const body = doc.createElement('p'); body.style.whiteSpace = 'pre-wrap';
    body.textContent = value || '미기재 · 원문 또는 사용자 확인 필요';
    parent.append(label, body);
  }
  async function show() {
    panel.hidden = false; close.focus(); content.replaceChildren();
    const ticket = ++generation, run = latestRun;
    if (!run) {status.textContent = 'AI 초안을 생성하거나 기존 초안을 다시 조회하면 원본과 제안을 비교할 수 있습니다.'; return;}
    status.textContent = '원본과 실제 AI 제안을 조회하고 있습니다…';
    try {
      const base = '/api/v1/drafts/' + encodeURIComponent(run);
      const responses = await Promise.all([nativeFetch(base+'/review', {cache:'no-store'}),
        nativeFetch(base+'/source-measures', {cache:'no-store'})]);
      if (responses.some(r => !r.ok)) throw Error('근거를 조회하지 못했습니다. 접근 권한·연결 또는 원본 변경 여부를 확인하고 다시 시도해 주세요.');
      const [review,sources] = await Promise.all(responses.map(r=>r.json()));
      const rows = reviewModel(review,sources);
      if (ticket !== generation || run !== latestRun) return;
      status.textContent = '현재 적재된 참고 원본과 비교합니다. 생성 당시 원본 스냅샷이나 현장 적합성 판정이 아닙니다.';
      for (const row of rows) {
        const card = doc.createElement('section'); card.style.cssText='border-top:1px solid #ccc;margin-top:16px;padding-top:12px;';
        field(card, '위험요인', row.hazard);
        if (row.missing) field(card, '근거 부족 · 추가 확인 필요', '선택된 검색 근거에 현재 조치 또는 추가 대책이 없거나 인용 연결이 부족합니다. 전체 자료에 대책이 없다는 뜻은 아닙니다. 원문·작업조건을 재확인하고 필요하면 재검색하거나 직접 작성해 주세요.');
        for (const ref of row.references) {
          field(card, '원본 작업조건', ref.work_step);
          field(card, '원본 현재 조치 · 참고값', ref.source_current_measures);
          field(card, '원본 추가 대책 · 참고값', ref.source_additional_measures);
          const evidence=ref.evidence || {};
          field(card, '원본 출처', [evidence.source_name || evidence.document_id,
            evidence.source_row!=null ? '원본 행 '+evidence.source_row : null,
            evidence.management_id ? '관리번호 '+evidence.management_id : null,
            '인용 근거 '+evidence.chunk_id].filter(Boolean).join(' · '));
          const flags={STRUCTURED_FIELDS_UNAVAILABLE:'원본 조치 필드를 확인할 수 없습니다.',
            SOURCE_ADDITIONAL_MEASURE_MISSING:'선택된 원본에 추가 대책이 미기재입니다.',
            EXACT_SOURCE_CURRENT_ADDITIONAL_REPEAT:'원본 현재 조치와 추가 대책의 문장이 같습니다.',
            SOURCE_AVAILABLE_MODEL_PROPOSAL_EMPTY:'원본 대책은 있지만 연결된 AI 제안이 비어 있습니다.'};
          if (ref.review_flags?.length) field(card, '확인할 사항', ref.review_flags.map(code=>flags[code] || '추가 확인이 필요한 원본 항목입니다.').join('\n'));
        }
        field(card, 'AI 제안 현재 조치 · 현장 사실 미확인', row.aiCurrent);
        field(card, 'AI 추가 대책 · 미검증 제안', row.aiAdditional);
        field(card, '사용자 확인', row.notice);
        content.append(card);
      }
      if (!rows.length) status.textContent='비교할 AI 제안이 없습니다. 대책 불필요나 안전 판정이 아닙니다.';
    } catch (error) {if (ticket===generation) status.textContent=error.message;}
  }
  launch.onclick=show;
  doc.body.append(launch,panel);
  function reset() {generation++; latestRun=null; panel.hidden=true; content.replaceChildren();}
  root.fetch = function(input, init) {
    const raw = typeof input==='string' ? input : input instanceof URL ? input.href : input.url;
    let url; try {url=new URL(raw,root.location.href);} catch {return nativeFetch(input,init);}
    const method=(init?.method || input?.method || 'GET').toUpperCase();
    const generationCall=url.origin===root.location.origin && method==='POST' &&
      /^\/api\/v1\/(drafts|search\/risk-candidates)$/.test(url.pathname);
    if(generationCall) reset();
    const ticket=generation;
    const result=nativeFetch(input,init);
    if(url.origin===root.location.origin && /^\/api\/v1\/drafts(?:\/[A-Za-z0-9_-]+)?$/.test(url.pathname)) {
      result.then(response=>{
        if(!response.ok)return;
        response.clone().json().then(data=>{
          if(ticket===generation && typeof data.run_id==='string' && /^[A-Za-z0-9_-]{1,100}$/.test(data.run_id)) {
            latestRun=data.run_id;
            launch.textContent='원본·AI 제안 비교';
          }
        }).catch(()=>{});
      }).catch(()=>{});
    }
    return result;
  };
  function route(path) {
    try {const url=new URL(path,root.location.href);
      if(url.origin===root.location.origin && /^\/tbm\/?$/.test(url.pathname)) {
        root.location.assign('/tbm/'+url.search+url.hash); return true;
      }
    } catch {} return false;
  }
  doc.addEventListener('click',event=>{
    const link=event.target.closest?.('a[href]');
    if(link && !event.defaultPrevented && event.button===0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey && !link.download && (!link.target || link.target==='_self')) {
      const url=new URL(link.href,root.location.href);
      if(url.origin===root.location.origin && /^\/tbm\/?$/.test(url.pathname)) {event.preventDefault();event.stopImmediatePropagation();route(link.href);}
    }
  },true);
  const push=root.history.pushState.bind(root.history);
  root.history.pushState=function(state,title,url){
    if(url && route(url))return;
    // The generated run must survive React's input -> draft -> confirm navigation.
    const path=new URL(url || root.location.href,root.location.href).pathname;
    if(!/^\/assessment\/(draft|confirm)$/.test(path))reset();
    return push(state,title,url);
  };
  root.addEventListener('popstate',()=>{reset();route(root.location.href);});
  route(root.location.href);
})(typeof window!=='undefined'?window:globalThis);
