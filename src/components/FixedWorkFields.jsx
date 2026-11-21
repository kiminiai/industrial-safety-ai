import '../styles/fixed-work-fields.css';

export default function FixedWorkFields({values, onChange, busy, onSend}) {
    const fields = [['name', '작업명', '예: 물품 운반'], ['description', '작업 내용', '예: 대차로 물품 이동'], ['conditions', '작업 조건', '예: 보행자와 동선 겹침']];
    return <div className="fixed-work-fields">
        {fields.map(([key, label, placeholder]) => <label className="fixed-work-row" key={key}>
            <span className="fixed-work-label">{label}</span><span aria-hidden="true">:</span>
            <input aria-label={label} value={values[key]} disabled={busy} placeholder={placeholder}
                onChange={event => onChange({...values, [key]: event.target.value})}
                onKeyDown={event => {
                    if (event.key === 'Enter' && !event.nativeEvent.isComposing && event.keyCode !== 229) {
                        event.preventDefault();
                        if (!busy && Object.values(values).some(value => value.trim())) onSend();
                    }
                }}/>
        </label>)}
        <button type="button" onClick={onSend} disabled={busy || !Object.values(values).some(value => value.trim())}>위험요인 검색</button>
    </div>;
}
