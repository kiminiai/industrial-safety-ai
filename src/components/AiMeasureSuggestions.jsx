import {containsMeasure} from '../utils/aiMeasureAdoption.mjs';

export default function AiMeasureSuggestions({item, risk, riskNumber=1, onAdopt}) {
    if (!item) return null;
    const proposals = item.proposed_reduction_measures || [];
    return <section className="draft-section" aria-label="AI 제안·참고 근거">
        <h3>AI 제안·참고 근거</h3>
        <p id="ai-measure-target" className="ai-adoption-target">
            <strong>적용 대상: 위험요인 {riskNumber}</strong> · {risk.hazard}
            <br/>다른 위험요인의 대책을 추가하려면 위에서 해당 위험요인 카드를 선택해 주세요.
        </p>
        <p>작업조건과 근거를 확인한 제안만 추가해 주세요. 추가한 대책은 아래에서 수정할 수 있으며,
            저장·출력에는 직접 추가한 대책만 반영됩니다. 대책 추가는 실제 이행 완료를 뜻하지 않습니다.</p>
        {proposals.length ? <ul>{proposals.map((text, index) => {
            const added = containsMeasure(risk, text);
            return <li key={index}>
                <p style={{whiteSpace: 'pre-wrap'}}>{text}</p>
                <button type="button" data-telemetry-target="adopt_ai_measure" disabled={added || (risk.measures || []).length >= 30}
                    aria-label={`AI 제안 ${index + 1} 검토 후 대책에 추가`}
                    aria-describedby="ai-measure-target"
                    onClick={() => onAdopt(index)}>{added ? '대책에 추가됨' : `검토 후 위험요인 ${riskNumber} 대책에 추가`}</button>
            </li>;
        })}</ul> : <p>이 위험요인에 생성된 추가 대책이 없습니다. 근거를 확인하고 직접 작성해 주세요.</p>}
        {item.suggested_current_measures && <details>
            <summary>참고자료의 현재 안전조치</summary>
            <p>과거 사례의 참고 내용입니다. 우리 현장에서 실제 시행 중인지는 직접 확인해 주세요.</p>
            <p style={{whiteSpace: 'pre-wrap'}}>{item.suggested_current_measures}</p>
        </details>}
        <details><summary>관련 근거 {item.evidence?.length || 0}건 확인</summary>
            {(item.evidence || []).map((evidence, index) => <article key={index}>
                <strong>{evidence.source_name || `참고자료 ${index + 1}`}</strong>
                {evidence.management_id && <p>관리번호: {evidence.management_id}</p>}
                <p style={{whiteSpace: 'pre-wrap'}}>{evidence.text}</p>
            </article>)}
        </details>
    </section>;
}
