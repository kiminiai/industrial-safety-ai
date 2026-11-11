import {useEffect,useRef,useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {getApi,errorMessage,capabilities} from '../api/connection';
import {newRequestKey} from '../api/risk-api.mjs';
import '../styles/pages.css';
export default function TaskInputPage(){
 const navigate=useNavigate(),generation=useRef(null);
 const [sites,setSites]=useState([]),[site,setSite]=useState(''),[siteName,setSiteName]=useState('');
 const [title,setTitle]=useState(''),[work,setWork]=useState(''),[conditions,setConditions]=useState('');
 const [results,setResults]=useState(null),[selected,setSelected]=useState([]),[draft,setDraft]=useState(null),[picks,setPicks]=useState([]);
 const [busy,setBusy]=useState(false),[error,setError]=useState('');
 useEffect(()=>{let live=true;getApi().listSites({limit:100}).then(r=>{if(live){setSites(r.items);setSite(r.items[0]?.site_id||'');}}).catch(e=>live&&setError(errorMessage(e)));return()=>{live=false;};},[]);
 function invalidate(){setResults(null);setSelected([]);setDraft(null);setPicks([]);generation.current=null;}
 async function addSite(){if(!siteName.trim())return;setBusy(true);setError('');try{const s=await getApi().createSite({name:siteName});setSites(v=>[s,...v]);setSite(s.site_id);setSiteName('');}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
 async function search(e){e.preventDefault();invalidate();setBusy(true);setError('');try{setResults(await getApi().search([title,work,conditions].filter(Boolean).join('\n'),5));}catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
 async function generate(){setBusy(true);setError('');try{
 const input=[title,work,conditions].filter(Boolean).join('\n'),refs=results.items.filter(x=>selected.includes(x.evidence.chunk_id));
 const signature=JSON.stringify([input,selected]);if(generation.current?.signature!==signature)generation.current={signature,key:newRequestKey()};
 const d=await getApi().draftFromSelection(input,refs,generation.current.key);setDraft(d);setPicks([]);
 }catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
 async function edit(){setBusy(true);setError('');try{
 const preview=await getApi().previewAssessment(draft.run_id,{site_id:site,title:title.trim(),task_name:title.trim(),conditions,author_name:sessionStorage.getItem('userId')||null,selected_candidate_indexes:picks});
 navigate('/assessment/draft',{state:{payload:preview.payload,review:preview.review}});
 }catch(e){setError(errorMessage(e));}finally{setBusy(false);}}
 const toggle=(list,set,id)=>set(list.includes(id)?list.filter(x=>x!==id):[...list,id]);
 return <div className="chat-page"><header className="chat-header"><h2>위험요인 탐색</h2></header>
 <form onSubmit={search} className="api-fields"><label>현장<select aria-label="현장" value={site} onChange={e=>setSite(e.target.value)} disabled={busy}><option value="">현장을 선택하세요</option>{sites.map(s=><option key={s.site_id} value={s.site_id}>{s.name}</option>)}</select></label>
 <label>새 현장명<input value={siteName} onChange={e=>setSiteName(e.target.value)} disabled={busy}/></label><button type="button" onClick={addSite} disabled={busy||!siteName.trim()}>현장 등록</button>
 <label>작업명<input value={title} required maxLength={300} disabled={busy} onChange={e=>{setTitle(e.target.value);invalidate();}}/></label>
 <label>작업 내용<textarea aria-label="작업 내용" value={work} required maxLength={8000} disabled={busy} onChange={e=>{setWork(e.target.value);invalidate();}}/></label>
 <label>확인한 작업조건<textarea aria-label="확인한 작업조건" value={conditions} maxLength={1000} disabled={busy} onChange={e=>{setConditions(e.target.value);invalidate();}}/></label>
 <button disabled={busy||!site}>{busy?'처리 중…':'위험요인 검색'}</button></form>
 {error&&<p className="api-notice api-error" role="alert">{error}</p>}
 {results&&<section className="hazard-recommendations"><h3>참고자료 선택</h3><p className="api-notice">{results.notice}</p>
 {!results.items.length&&<p>검색 결과가 없습니다. 작업명과 조건을 바꿔 다시 검색해 주세요.</p>}
 {results.items.map((r,i)=><label className="hazard-card" key={r.evidence.chunk_id}><input type="checkbox" disabled={busy} checked={selected.includes(r.evidence.chunk_id)} onChange={()=>{toggle(selected,setSelected,r.evidence.chunk_id);setDraft(null);setPicks([]);}}/><div className="hazard-info"><strong>참고 {i+1} · {r.metadata?.risk_factor||r.evidence.management_id}</strong><pre className="api-reference">{r.evidence.text}</pre><small>{r.evidence.source_name} · 행 {r.evidence.source_row} · 관리번호 {r.evidence.management_id}</small></div></label>)}
 <button className="gen-button" disabled={busy||!selected.length||!capabilities()?.model_connected} onClick={generate}>선택한 근거로 AI 초안 생성</button>
 {!capabilities()?.model_connected&&<p className="api-notice">서버의 LLM이 연결되어 있지 않습니다. 검색 결과는 유지됩니다.</p>}
 {error&&generation.current&&<button onClick={()=>{generation.current=null;setError('새 생성 요청을 준비했습니다. 생성 버튼을 눌러 주세요.');}} disabled={busy}>새 생성 요청 준비</button>}
 </section>}
 {draft&&<section><h3>초안에서 사용할 위험요인 선택</h3><p className="api-notice">{draft.notice}</p>
 {draft.data.candidates.map((c,i)=><label className="hazard-card" key={i}><input type="checkbox" disabled={busy} checked={picks.includes(i)} onChange={()=>toggle(picks,setPicks,i)}/><div><strong>{c.hazard}</strong><p>제안 대책: {c.proposed_reduction_measures.join(' / ')||'없음'}</p><small>근거: {c.citation_chunk_ids.join(', ')}</small></div></label>)}
 {!draft.data.candidates.length&&<p>근거에 맞는 초안 후보가 없습니다. 참고자료를 다시 선택해 주세요.</p>}
 <button className="gen-button" onClick={edit} disabled={busy||!picks.length}>선택한 초안 검토·작성</button>
 </section>}</div>;
}