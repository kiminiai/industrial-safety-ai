/** Pure preview conversion. Does not save, approve, grade, or infer site facts. */
function object(value) {
  if (!value || typeof value!=='object' || Array.isArray(value)) throw new TypeError('Object required.');
  return value;
}
function string(value,max,{blank=false}={}) {
  if (typeof value!=='string' || (!blank&&!value.trim()) || [...value].length>max ||
      value.includes('\0') || /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/u.test(value)) {
    throw new TypeError('Valid text required.');
  }
  return value;
}
function identifier(value) {
  string(value,120);
  if (!/^[A-Za-z0-9_.:-]+$/.test(value)) throw new TypeError('Backend ID required.');
  return value;
}
const NOTICE='AI 참고 초안입니다. 과거 사례와 제안은 현재 현장의 조치 이행 사실이 아닙니다. 현장 적합성과 위험성 수준은 사람이 확인해야 합니다.';

/**
 * candidateIndexes are explicit zero-based selections from one returned run.
 * Context: site_id, title, task_name, work_text, optional conditions/author_name.
 * Only payload is sent to checkAssessment/createAssessment. review stays separate.
 */
export function assessmentDraftFromSelection(draft,candidateIndexes,context) {
  object(draft);object(context);identifier(draft.run_id);
  if (!['draft','succeeded'].includes(draft.status)) throw new TypeError('Successful draft required.');
  const candidates=object(draft.data).candidates;
  if (!Array.isArray(candidates) || candidates.length<1 || candidates.length>30 ||
      !Array.isArray(candidateIndexes) || candidateIndexes.length<1 || candidateIndexes.length>30 ||
      new Set(candidateIndexes).size!==candidateIndexes.length ||
      candidateIndexes.some(i=>!Number.isSafeInteger(i)||i<0||i>=candidates.length)) {
    throw new TypeError('Select distinct candidate indexes from this draft.');
  }
  const allowed=['site_id','title','task_name','work_text','conditions','author_name'];
  if (Object.keys(context).some(k=>!allowed.includes(k))) throw new TypeError('Unsupported draft context.');
  identifier(context.site_id);string(context.title,300);string(context.task_name,300);string(context.work_text,10000);
  const conditions=context.conditions??'';string(conditions,5000,{blank:true});
  const author=context.author_name??null;if (author!==null) string(author,100,{blank:true});
  if (!Array.isArray(draft.evidence) || draft.evidence.length<1 || draft.evidence.length>10) throw new TypeError('Draft evidence required.');
  const evidence=new Map();
  for (const item of draft.evidence) {
    object(item);identifier(item.chunk_id);
    if (evidence.has(item.chunk_id)) throw new TypeError('Ambiguous duplicate evidence.');
    evidence.set(item.chunk_id,item);
  }
  const risks=[],reviews=[];
  candidateIndexes.forEach((candidateIndex,riskIndex)=>{
    const candidate=object(candidates[candidateIndex]);string(candidate.hazard,10000);
    const citations=candidate.citation_chunk_ids;
    if (!Array.isArray(citations) || citations.length<1 || citations.length>10 ||
        citations.some(cid=>!evidence.has(cid))) throw new TypeError('Candidate citations must belong to this run.');
    const suggestion=candidate.suggested_current_measures??null;
    if (suggestion!==null) string(suggestion,10000,{blank:true});
    const proposed=candidate.proposed_reduction_measures??[];
    if (!Array.isArray(proposed)||proposed.length>20) throw new TypeError('Invalid proposed measures.');
    proposed.forEach(value=>string(value,10000));
    risks.push({origin_run_id:draft.run_id,hazard:candidate.hazard,
      current_measures:null,current_risk_level:null,expected_risk_level:null,
      assignee_name:null,assignee_department:null,due_date:null,completed_date:null,measures:[]});
    const uniqueCitations=[...new Set(citations)];
    reviews.push({risk_index:riskIndex,candidate_index:candidateIndex,
      citation_chunk_ids:uniqueCitations,evidence:uniqueCitations.map(cid=>structuredClone(evidence.get(cid))),
      suggested_current_measures:suggestion,proposed_reduction_measures:[...proposed]});
  });
  return {payload:{site_id:context.site_id,title:context.title,author_name:author,document_state:'draft',
    tasks:[{name:context.task_name,description:context.work_text,conditions,risk_items:risks}]},
    review:{run_id:draft.run_id,status:'needs_human_review',notice:NOTICE,items:reviews}};
}
