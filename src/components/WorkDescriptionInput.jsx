export default function WorkDescriptionInput({value, busy, onChange, onSend}) {
    return <div className="chat-input-area work-free-input mentor-work-editor">
        <label className="mentor-work-label">
            작업 설명 직접 작성
            <textarea aria-label="작업 설명 직접 작성" value={value} disabled={busy}
                onChange={event => onChange(event.target.value)} rows={6}
                placeholder={'작업명:\n작업 내용:\n작업 조건:'}
                onKeyDown={event => {
                    if (event.key === 'Enter' && !event.shiftKey &&
                        !event.nativeEvent.isComposing && event.keyCode !== 229) {
                        event.preventDefault();
                        if (!busy && value.trim()) onSend();
                    }
                }}/>
            <small>줄바꿈은 Shift + Enter · 전송 버튼으로도 보낼 수 있습니다.</small>
        </label>
        <button type="button" onClick={onSend} disabled={busy || !value.trim()}>전송</button>
    </div>;
}
