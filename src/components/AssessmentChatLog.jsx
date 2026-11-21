import {useEffect, useRef} from 'react';

export default function AssessmentChatLog({messages}) {
    const box = useRef(null);
    useEffect(() => {
        if (box.current) box.current.scrollTop = box.current.scrollHeight;
    }, [messages]);
    if (!messages.length) return null;
    return <section className="assessment-conversation" aria-label="작업정보 대화">
        <h3 className="assessment-conversation-title">작업정보 안내 · 대화</h3>
        <div ref={box} className="assessment-conversation-log" role="log"
             aria-live="polite" aria-relevant="additions text" tabIndex={0}>
            {messages.map(message => <div key={message.id}
                className={`chat-message ${message.role === 'user' ? 'user' : 'assistant'}`}>
                {message.content}
            </div>)}
        </div>
    </section>;
}
