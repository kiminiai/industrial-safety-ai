import {useEffect, useId, useRef, useState} from 'react';
import {getApi, errorMessage} from '../api/connection';

const fields = {
  equipment: '사용 장비 또는 운반 방법',
  work_location: '작업 장소',
  work_method: '작업 순서',
  work_conditions: '주변 작업조건',
};

export default function WorkConditionQuestion({title, conditions, disabled, onApply}) {
  const [open, setOpen] = useState(false);
  const [field, setField] = useState('equipment');
  const [question, setQuestion] = useState('');
  const [answer, setAnswer] = useState('');
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const taskName = title.trim();
  const panelId=useId(), panel=useRef(null);
  useEffect(()=>{if(open&&panel.current){panel.current.focus({preventScroll:true});panel.current.scrollIntoView({block:'start'});}},[open]);

  useEffect(() => {
    if (!open || !taskName) return;
    const request = new AbortController();
    setQuestion('');
    setAnswer('');
    setError('');
    getApi().clarify({work_text: taskName, requested_fields: [field]}, {signal: request.signal})
      .then(result => {
        if (request.signal.aborted) return;
        const item = result.user_questions.find(item => item.field === field);
        if (!item) throw new Error('작업 확인 질문을 불러올 수 없습니다.');
        setQuestion(item.question);
      })
      .catch(reason => {if (!request.signal.aborted) setError(errorMessage(reason));});
    return () => request.abort();
  }, [open, taskName, field, attempt]);

  function apply() {
    const confirmed = [conditions.trimEnd(), fields[field] + ' · ' + answer.trim()].filter(Boolean).join('\n');
    if (confirmed.length > 1000) {
      setError('기존 작업조건과 답변을 합해 1,000자 이내로 입력해 주세요.');
      return;
    }
    onApply(confirmed);
    setAnswer('');
    setOpen(false);
  }

  return <div>
    <button type="button" disabled={disabled || !taskName} aria-expanded={open} aria-controls={panelId}
      onClick={() => setOpen(value => !value)}>{open?'작업조건 확인 질문 닫기':'작업조건 확인 질문'}</button>
    {open && taskName && <fieldset id={panelId} ref={panel} tabIndex={-1} disabled={disabled} className="api-fields">
      <legend>확인하려는 작업조건</legend>
      <p className="api-notice">선택 사항입니다. 아래 질문에 답변해 작업조건에 반영하거나 건너뛴 뒤, ‘위험요인 검색’ 버튼을 눌러 주세요. 이 질문만 열어서는 검색이 시작되지 않습니다.</p>
      <label>질문 항목<select value={field} onChange={event => {
        setField(event.target.value); setAnswer(''); setQuestion('');
      }}>
        {Object.entries(fields).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {question && <label>{question}<input aria-label="확인한 답변" value={answer}
        maxLength={1000} onChange={event => setAnswer(event.target.value)}
        onKeyDown={event => {if (event.key === 'Enter') event.preventDefault();}}/></label>}
      {error && <p role="alert">{error} {!question && <button type="button" onClick={() => setAttempt(n => n+1)}>다시 조회</button>}</p>}
      {!error && !question && <p role="status">질문을 불러오는 중…</p>}
      <div className="api-actions">
        <button type="button" disabled={!question || !answer.trim()} onClick={apply}>확인한 답변을 작업조건에 반영</button>
        <button type="button" onClick={() => {setOpen(false); setAnswer('');}}>건너뛰기</button>
      </div>
    </fieldset>}
  </div>;
}
