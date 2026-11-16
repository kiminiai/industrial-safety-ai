import {useState} from 'react';
import {getApi, errorMessage} from '../api/connection';
import "../styles/TBMPage.css"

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
            setResult(await getApi().suggestTbmFields({message: message.trim(), filled_fields: filled}));
        } catch (reason) {
            setError(errorMessage(reason));
        } finally {
            setPending(false);
        }
    }

    return (
        <section className="api-fields tbm-assistant">
            <div className="tbm-assistant-header">
                <div>
                    <h3>대화로 입력하기</h3>
                    <p>작업 내용을 입력하면 필요한 항목을 제안해 드립니다.</p>
                </div>
            </div>

            <label className="tbm-assistant-label">
                작업조건 메시지
                <textarea
                    className="tbm-assistant-textarea"
                    maxLength={2000}
                    disabled={pending || disabled}
                    value={message}
                    placeholder="예: 오전에는 지게차로 원자재를 운반하고, 오후에는 컨베이어 벨트 점검 작업을 진행합니다."
                    onChange={event => {
                        setMessage(event.target.value);
                        setResult(null);
                    }}
                />
                <span className="tbm-assistant-hint">
                작업 내용, 장소, 사용 장비 등을 자유롭게 입력해 주세요.
            </span>
            </label>

            <div className="tbm-assistant-action">
            <span className="tbm-assistant-count">
                {message.length} / 2000
            </span>

                <button
                    type="button"
                    className="tbm-assistant-submit"
                    disabled={pending || disabled || !message.trim()}
                    onClick={suggest}
                >
                    {pending ? '입력 내용 확인 중…' : '입력 항목 제안받기'}
                </button>
            </div>

            {error && (
                <p className="tbm-assistant-error" role="alert">
                    {error}
                </p>
            )}

            {result && (
                <div className="tbm-assistant-result">
                    <div className="tbm-assistant-result-header">
                        <span>AI 입력 항목 제안</span>
                        <span className="tbm-assistant-result-badge">
                        제안 결과
                    </span>
                    </div>

                    <p className="tbm-assistant-reply">
                        {result.reply}
                    </p>

                    <div className="tbm-assistant-proposals">
                        {result.proposals.map(item => (
                            <div
                                className="tbm-assistant-proposal"
                                key={item.field}
                            >
                                <div className="tbm-assistant-proposal-content">
                                    <strong>{item.label}</strong>
                                    <p>{item.text}</p>
                                </div>

                                <button
                                    type="button"
                                    className="tbm-assistant-apply"
                                    disabled={disabled}
                                    onClick={() => {
                                        const current = values[item.field];

                                        if (
                                            !current ||
                                            current === item.text ||
                                            window.confirm(
                                                item.label + '의 기존 내용을 바꿀까요?'
                                            )
                                        ) {
                                            onApply(item.field, item.text);
                                        }
                                    }}
                                >
                                    반영하기
                                </button>
                            </div>
                        ))}
                    </div>
                </div>
            )}
        </section>
    );
}