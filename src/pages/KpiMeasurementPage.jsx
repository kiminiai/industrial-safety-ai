import {useState} from 'react';
import {getApi, errorMessage} from '../api/connection';
import {telemetry} from '../telemetry';
import '../styles/kpi.css';

export default function KpiMeasurementPage() {
    const [input, setInput] = useState('');
    const [packetId, setPacketId] = useState('');
    const [report, setReport] = useState(null);
    const [error, setError] = useState('');
    const [busy, setBusy] = useState(false);
    const [saved, setSaved] = useState(false);
    const isDeveloper = sessionStorage.getItem('userRole') === 'developer';
    if (!isDeveloper) return <main><p role="alert">개발자 전용 측정 기능입니다.</p></main>;
    async function run(save = false) {
        setError(''); setBusy(true); setSaved(false); setReport(null);
        try {
            const packet = JSON.parse(input);
            const result = await telemetry.wait(()=>save ? getApi().saveKpiPacket(packetId, packet) : getApi().calculateKpi(packet));
            setReport(save ? result.report : result); setSaved(save);
        } catch (e) {setError(errorMessage(e));} finally {setBusy(false);}
    }
    function exportReport() {
        if (!report) return;
        const rows = [['KPI','이름','값','단위','측정건수','분모','상태'], ...report.results.map(r =>
            [r.id,r.name,r.value ?? '',r.unit,r.measured_count,r.denominator ?? '',r.status])];
        const csv = '\ufeff' + rows.map(row => row.map(v => '"' + String(v).replaceAll('"','""') + '"').join(',')).join('\r\n');
        const url = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}));
        const a = document.createElement('a'); a.href = url; a.download = 'kpi-measurement.csv'; a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    return <section className="kpi-page">
        <h2>KPI 측정·검증</h2>
        <p>시험 기록을 불러와 17개 지표를 계산합니다. 채점·관찰 근거가 없는 값은 미측정입니다.
            계산 결과는 제출된 관찰 기록 기준이며 현장 효과가 입증됐다는 의미가 아닙니다.</p>
        <label>측정 기록 JSON 파일 <input type="file" accept=".json,application/json" disabled={busy}
            onChange={async e => {const f=e.target.files?.[0]; if (!f) return;
                setReport(null); setSaved(false); setError('');
                if (f.size>2*1024*1024) {setError('2MB 이하 파일을 선택해 주세요.'); return;}
                try {setInput(await f.text());} catch {setError('파일을 읽지 못했습니다.');}}}/></label>
        <details className="kpi-input-details"><summary>측정 기록 직접 입력·수정</summary>
            <label>측정 기록 <textarea aria-label="측정 기록 JSON" rows={8} value={input} disabled={busy}
                style={{width:'100%'}} onChange={e => {setInput(e.target.value);setReport(null);setSaved(false);}}/></label>
        </details>
        <label>보관 ID <input value={packetId} disabled={busy} onChange={e => setPacketId(e.target.value)}
            placeholder="예: verification-1117-01"/></label>
        <button data-telemetry-target="calculate_kpi" disabled={busy || !input} onClick={() => run(false)}>계산</button>
        <button data-telemetry-target="save_kpi_packet" disabled={busy || !input || !/^[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}$/.test(packetId)}
            onClick={() => run(true)}>측정 기록 보관</button>
        <button data-telemetry-target="load_kpi_packet" disabled={busy || !packetId} onClick={async () => {
            setBusy(true);setError('');setReport(null);setSaved(false);
            try {const r=await telemetry.wait(()=>getApi().getKpiPacket(packetId));setInput(JSON.stringify(r.packet,null,2));setReport(r.report);setSaved(true);}
            catch(e){setError(errorMessage(e));}finally{setBusy(false);}
        }}>보관 기록 불러오기</button>
        {error && <p role="alert">{error}</p>}
        {report && <>
            <p role="status">{saved ? '보관 완료' : '계산 완료 · 아직 보관하지 않음'} · 집단 {report.cohort} · 기준 {report.protocol_version}</p>
            <button data-telemetry-target="download_kpi_csv" onClick={exportReport}>CSV 내려받기</button>
            <div className="kpi-table-scroll"><table><thead><tr>{['번호','KPI','값','단위','측정건수','분모','상태'].map(x=><th key={x}>{x}</th>)}</tr></thead>
                <tbody>{report.results.map(r=><tr key={r.id}><td>{r.id}</td><td>{r.name}</td><td>{r.value ?? '미측정'}</td>
                    <td>{r.unit==='seconds'?'초':r.unit==='count'?'건':r.unit}</td><td>{r.measured_count}</td><td>{r.denominator ?? '—'}</td><td>{r.status==='measured'?'측정':'미측정'}</td></tr>)}</tbody></table></div>
            <details><summary>제외된 시험·미측정 사유·세부 기록</summary><pre style={{whiteSpace:'pre-wrap'}}>{JSON.stringify(report,null,2)}</pre></details>
        </>}
    </section>;
}
