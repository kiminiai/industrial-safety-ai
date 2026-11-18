// Codes/timings only. Work text, sources, names and education content never enter events.
export function referenceTelemetry(telemetry) {
  const options={contract:'tbm-reference-v1'};
  const step=name=>{
    telemetry.advance('tbm','tbm_reference_'+name,options);
    telemetry.pageEnter('tbm_reference_'+name);
  };
  return {
    start:()=>step('conditions'), sources:()=>step('sources'), review:()=>step('review'),
    button:name=>telemetry.buttonClick(name.replaceAll('-','_')),
    wait:fn=>telemetry.wait(fn),
    saved:()=>{telemetry.finish('tbm');void telemetry.flush();},
    leave:()=>{telemetry.leave();void telemetry.flush();},
    context:()=>{
      const s=telemetry.status();
      return s.attemptId && s.flowVersion?.startsWith('tbm-reference-v1-')
        ? {attempt_id:s.attemptId,flow_version:s.flowVersion,ui_version:s.uiVersion} : null;
    }
  };
}
