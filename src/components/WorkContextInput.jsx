import {useId, useState} from 'react';
import {OPTIONS, emptyContext, toggleChoice, buildWorkContext, saveContext, loadContext} from '../work-input/work-context.mjs';
import '../styles/work-context-input.css';

export default function WorkContextInput({purpose, busy = false, onSubmit, onEdit}) {
  const id = useId();
  const [draft, setDraft] = useState(emptyContext);
  const [notice, setNotice] = useState('');
  const [customFields, setCustomFields] = useState({});
  const result = buildWorkContext(draft);
  const changeDraft = value => {
    setDraft(value);
    setNotice(purpose === 'tbm' ? '선택한 내용이 바뀌었습니다. 작업정보 반영 버튼을 눌러 주세요.' : '');
    onEdit?.();
  };
  const update = (key, value) => changeDraft(previous => ({...previous, [key]:value}));
  const chips = (key, label) => <fieldset><legend>{label}</legend><div className="work-context-chips">{OPTIONS[key].map(option => <button key={option} type="button" disabled={busy} aria-pressed={key === 'location' ? draft.location === option : draft[key].includes(option)} onClick={() => {
    if (key === 'location') changeDraft(previous => ({...previous, location:previous.location === option ? '' : option, customLocation:''}));
    else changeDraft(previous => toggleChoice(previous, key, option));
  }}>{option}</button>)}</div></fieldset>;
  const text = (key, label, maxLength) => <div className="work-context-custom"><button type="button" disabled={busy || (key === 'customEquipment' && draft.equipment.includes('장비 없음'))} aria-expanded={!!customFields[key] || !!draft[key]} aria-controls={`${id}-${key}-field`} onClick={() => setCustomFields(previous => ({...previous, [key]:!previous[key]}))}>{label}</button><div id={`${id}-${key}-field`} hidden={!customFields[key] && !draft[key]}><label className="work-context-field" htmlFor={`${id}-${key}`}><span>{label}</span><input id={`${id}-${key}`} value={draft[key]} maxLength={maxLength} disabled={busy || (key === 'customEquipment' && draft.equipment.includes('장비 없음'))} onChange={event => {
    const value = event.target.value;
    changeDraft(previous => ({...previous, [key]:value, ...(key === 'customLocation' && value ? {location:''} : {})}));
  }}/></label></div></div>;
  return <section className="work-context-input" aria-label="작업정보 선택 입력">
    <div className="work-context-heading"><div><h3>오늘 어떤 작업을 하나요?</h3><p>해당하는 항목만 선택하세요. 모르는 정보는 비워둘 수 있습니다.</p></div><button type="button" disabled={busy} onClick={() => {
      const saved = loadContext(sessionStorage, sessionStorage.getItem('safemate-auth-user-id'));
      if (saved) { changeDraft(saved); setNotice('이전 입력을 불러왔습니다. 오늘의 작업조건에 맞게 수정해 주세요.'); }
      else setNotice('불러올 작업정보가 없습니다. 먼저 작업정보를 입력해 주세요.');
    }}>이전 작업정보 불러오기</button></div>
    {chips('tasks', '작업 · 하나 이상 선택하거나 직접 입력')}
    {text('customTask', '다른 작업 직접 입력', 120)}
    <details className="work-context-details"><summary>장비·장소·작업조건 · 선택</summary>
      {chips('equipment', '사용 장비 · 여러 개 선택 가능')}
      {text('customEquipment', '다른 장비 직접 입력', 80)}
      {chips('location', '작업 장소 · 한 곳 선택 또는 직접 입력')}
      {text('customLocation', '다른 장소 직접 입력', 80)}
      {chips('conditions', '오늘 해당하는 작업조건 · 여러 개 선택 가능')}
      <label className="work-context-field" htmlFor={`${id}-notes`}><span>추가 설명 · 선택</span><textarea id={`${id}-notes`} rows={2} maxLength={800} disabled={busy} value={draft.notes} onChange={event => update('notes', event.target.value)} placeholder="예: 박스 크기와 무게가 일정하지 않습니다."/></label>
    </details>
    <div className="work-context-preview"><strong>{purpose === 'tbm' ? 'TBM에 반영할 작업정보' : 'AI에 전달할 작업정보'}</strong><pre>{result.title ? result.contextText : '작업을 선택하거나 직접 입력하면 전달할 내용이 표시됩니다.'}</pre><p>선택 내용은 위에서 바로 수정할 수 있습니다. 안전조치 시행 여부는 자동으로 채우지 않습니다.</p></div>
    <p role="status" className="work-context-notice">{notice}</p>
    <button className="work-context-submit" type="button" disabled={busy || !result.title} onClick={async () => {
      saveContext(sessionStorage, sessionStorage.getItem('safemate-auth-user-id'), result.draft);
      await onSubmit(result);
      if (purpose === 'tbm') setNotice('작업정보를 반영했습니다. 아래 내용을 확인하고 작업조건 확인란을 체크해 주세요.');
    }}>{busy ? '처리 중…' : purpose === 'tbm' ? '이 내용으로 작업정보 반영' : '이 내용으로 위험요인 검색'}</button>
  </section>;
}
