import {createStepTracker} from './tracker.mjs';
let tracker=null;
export function startTelemetry(enabled) {
  if(tracker||!enabled)return;
  try {
    const params=new URLSearchParams(window.location.search);
    const requested=params.get('measurement');
    let storage;try{storage=window.sessionStorage;}catch{}
    if(['verification','internal-roleplay'].includes(requested))storage?.setItem('safemate-measurement-group',requested);
    const saved=storage?.getItem('safemate-measurement-group');
    const group=['verification','internal-roleplay'].includes(saved)?saved:'unclassified';
    tracker=createStepTracker({storage,group,uiVersion:__UI_COMMIT__,
      uuid:()=>crypto.randomUUID(),now:()=>performance.now(),utc:()=>Date.now(),
      send:event=>fetch('/api/v1/telemetry/events',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify(event),credentials:'omit',cache:'no-store',redirect:'error',keepalive:true,
        signal:AbortSignal.timeout(10000)})});
    const visibility=()=>tracker.setActive(document.visibilityState==='visible'&&document.hasFocus());
    document.addEventListener('visibilitychange',visibility);
    window.addEventListener('blur',visibility);window.addEventListener('focus',visibility);
    let suspended=null;
    window.addEventListener('pagehide',()=>{suspended=tracker.snapshot();tracker.exit('unknown');});
    window.addEventListener('pageshow',event=>{
      if(event.persisted&&suspended?.flow)tracker.enter(suspended.flow,suspended.current,{resume:true});
      visibility();void tracker.flush();
    });
    window.addEventListener('online',()=>void tracker.flush());
    visibility();setInterval(()=>tracker.heartbeat(),10000);void tracker.flush();
  }catch{tracker=null;}
}
export const telemetry={
  enter:(...args)=>tracker?.enter(...args),leave:()=>tracker?.exit('navigated'),
  finish:(...args)=>tracker?.finish(...args),
  wait:fn=>tracker?tracker.waitFor(fn):fn(),
  flush:()=>tracker?.flush()??Promise.resolve(),
  status:()=>tracker?.snapshot()??{pending:0,lost:0,current:null},
};
