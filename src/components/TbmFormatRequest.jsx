import {useState} from 'react';
import {getApi} from '../api/connection';
import {telemetry} from '../telemetry';

export default function TbmFormatRequest({doc, busy, operation, onSave}) {
    const [instruction, setInstruction] = useState('');
    const [preview, setPreview] = useState(null);
    const changed = preview && JSON.stringify(preview.sections) !== JSON.stringify(doc.education.sections);

    function propose() {
        telemetry.enter('tbm', 'tbm_education_review');
        setPreview(null);
        return operation(async () => {
            setPreview(await telemetry.wait(() => getApi().previewTbmFormat(doc.tbm_id, doc.version, instruction.trim())));
        });
    }

    return <section className="api-fields" aria-label="교육자료 변경 요청">
        <h3>교육자료 변경 요청</h3>
        <label>원하는 구성<textarea value={instruction} disabled={busy} maxLength={1000}
                               placeholder="예: 위험요인과 현재 조치를 먼저 보여주고 마지막에 작업자 질문을 넣어 줘."
                               onChange={e => {
                                   setInstruction(e.target.value);
                                   setPreview(null);
                               }}/></label>
        <p>평가표의 위험·조치 묶음, 작업 전 체크리스트, 작업자 확인 질문을 요청할 수 있습니다.</p>
        <button type="button" disabled={busy || !instruction.trim()} onClick={propose}>변경안 미리보기</button>
        {preview && <section aria-label="교육자료 변경안">
            <h4>제안된 교육 순서</h4>
            <ol>{preview.sections.map((s, i) => <li key={i}>
                <details>
                    <summary>{s.title}</summary>
                    <p style={{whiteSpace: 'pre-wrap'}}>{s.text}</p></details>
            </li>)}</ol>
            <p>구성 참고 자료</p>
            <ul>{preview.patterns.map(p => <li key={p.label}>{p.label} · <a href={p.url} target="_blank"
                                                                            rel="noreferrer">{p.source}</a></li>)}</ul>
            {changed ? <button type="button" disabled={busy} onClick={() => onSave(preview)}>확인한 변경안 저장</button>
                : <p role="status">이미 같은 구성이 저장돼 있습니다.</p>}
            <button type="button" disabled={busy} onClick={() => setPreview(null)}>변경안 닫기</button>
        </section>}
    </section>;
}
