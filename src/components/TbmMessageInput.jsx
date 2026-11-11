import {useState} from 'react';
import {getApi, errorMessage} from '../api/connection';

export default function TbmMessageInput({onApply, values, disabled}) {
  const [message, setMessage] = useState('');
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [pending, setPending] = useState(false);

  async function suggest() {
    if (pending || !message.trim()) return;
    setPending(true);
    setError('');
    setResult(null);
    try {
      const filled = Object.keys(values).filter(field => values[field]?.trim());
      setResult(await getApi().suggestTbmFields({message:message.trim(), filled_fields:filled}));
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPending(false);
    }
  }

  return <section className="api-fields"><h3>대화로 입력하기</h3>
    <label>작업조건 메시지<textarea maxLength={2000} disabled={pending || disabled} value={message}
      onChange={event => {setMessage(event.target.value); setResult(null);}}/></label>
    <button type="button" disabled={pending || disabled || !message.trim()} onClick={suggest}>
      {pending ? '입력 내용 확인 중…' : '입력 항목 제안받기'}
    </button>
    {error && <p role="alert">{error}</p>}
    {result && <div><p>{result.reply}</p>
      {result.proposals.map(item => <button type="button" key={item.field} disabled={disabled}
        onClick={() => {
          const current = values[item.field];
          if (!current || current === item.text || window.confirm(item.label + '의 기존 내용을 바꿀까요?')) onApply(item.field, item.text);
        }}>{item.label}에 반영 · {item.text}</button>)}
    </div>}
  </section>;
}
