// Codes and timings only. No work text, document IDs, names or URLs.
export function createStepTracker({storage, send, uuid, now, utc, uiVersion, group='unclassified'}) {
  const key='safemate-step-events-v1';
  let state;
  try { state=JSON.parse(storage?.getItem(key)); } catch {}
  if (!state || state.version!==1 || !Array.isArray(state.queue) || !state.attempts ||
      typeof state.session!=='string') state={version:1,session:uuid(),attempts:{},queue:[],lost:0};
  let current=null, active=true, draining=null;
  const persist=()=>{try{storage?.setItem(key,JSON.stringify(state));}catch{}};
  function tick() {
    if(!current)return;
    const time=now(),delta=Math.max(0,time-current.last);current.last=time;
    current.elapsed=Math.min(86400000,current.elapsed+delta);
    if(active)current.active=Math.min(current.elapsed,current.active+delta);
    if(current.waiting)current.wait=Math.min(current.elapsed,current.wait+delta);
  }
  function emit(type,outcome='open',extra={}) {
    if(!current)return;
    tick();const a=current.attempt;
    const event={event_id:uuid(),session_id:state.session,attempt_id:a.id,
      flow_id:current.flow,flow_version:a.version,ui_version:a.ui,step_id:current.step,
      step_visit_id:current.visit,event_index:++a.index,event_type:type,occurred_at:Math.floor(utc()/1000),
      elapsed_ms:Math.floor(current.elapsed),active_ms:Math.floor(current.active),
      wait_ms:Math.floor(current.wait),outcome,...extra};
    if(state.queue.length>=200){state.queue.shift();state.lost++;}
    state.queue.push(event);persist();
  }
  async function flush() {
    if(draining)return draining;
    draining=(async()=>{
      while(state.queue.length){
        const event=state.queue[0];let response;
        try {response=await send(event);}catch{return;}
        if(!response.ok){
          // Invalid deliveries cannot be repaired by retrying an identical body.
          if([400,409,422].includes(response.status)){state.queue.shift();state.lost++;persist();continue;}
          return;
        }
        if(state.queue[0]?.event_id===event.event_id)state.queue.shift();
        persist();
      }
    })();
    try{await draining;}finally{draining=null;}
  }
  function exit(outcome='navigated') {if(current){emit('step_exit',outcome);current=null;void flush();}}
  function enter(flow,step,{fresh=false,resume=false}={}) {
    if(!fresh&&current?.flow===flow&&current.step===step)return;
    exit();let a=state.attempts[flow];
    const version=flow+'-v1-'+group;
    if(fresh||!a||a.ui!==uiVersion||a.version!==version||(a.closed&&!resume)){
      a={id:uuid(),index:0,version,ui:uiVersion,closed:false};state.attempts[flow]=a;
    }
    current={flow,step,attempt:a,visit:uuid(),last:now(),elapsed:0,active:0,wait:0,waiting:0};
    emit('step_enter');void flush();
  }
  function finish(flow,{whole=true}={}) {
    if(current?.flow!==flow)return;
    emit(whole?'flow_complete':'step_complete','completed');
    if(whole)current.attempt.closed=true;
    current=null;persist();void flush();
  }
  async function waitFor(fn) {
    const visit=current;tick();if(visit)visit.waiting++;
    try{return await fn();}
    catch(error){
      if(current===visit){
        const code=/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(error?.code||'')?error.code:'REQUEST_FAILED';
        const request=/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(error?.requestId||'')?error.requestId:null;
        emit('error','open',{error_code:code,request_id:request});void flush();
      }
      throw error;
    }finally{tick();if(visit)visit.waiting=Math.max(0,visit.waiting-1);}
  }
  return {enter,exit,finish,flush,waitFor,
    heartbeat(){emit('step_progress');void flush();},
    setActive(value){tick();active=!!value;},
    snapshot(){return {pending:state.queue.length,lost:state.lost,current:current?.step??null,flow:current?.flow??null};}};
}
