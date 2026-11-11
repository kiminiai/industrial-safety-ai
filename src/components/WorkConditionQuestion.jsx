import {useEffect, useState} from 'react';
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

  useEffect(() => {
    if (!open || !taskName) return;
    const request = new AbortController();
    setQuestion('');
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
    <button type="button" disabled={disabled || !taskName} aria-expanded={open}
      onClick={() => setOpen(value => !value)}>작업조건 확인 질문</button>
    {open && taskName && <fieldset disabled={disabled} className="api-fields">
      <legend>확인하려는 작업조건</legend>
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
