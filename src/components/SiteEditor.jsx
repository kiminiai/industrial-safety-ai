import {useState} from 'react';
import {getApi, errorMessage} from '../api/connection';
import "../styles/pages.css"

export default function SiteEditor({site, onSaved, disabled}) {
    const [open, setOpen] = useState(false);
    const [name, setName] = useState(site.name);
    const [location, setLocation] = useState(site.location || '');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');

    async function save() {
        setBusy(true);
        setError('');
        try {
            const updated = await getApi().updateSite(site.site_id, {
                name: name.trim(), location: location.trim() || null,
                expected_name: site.name, expected_location: site.location ?? null,
            });
            onSaved(updated);
            setOpen(false);
        } catch (reason) {
            setError(errorMessage(reason));
        } finally {
            setBusy(false);
        }
    }

    if (!open) return <button
        className="site-edit-button"
        type="button"
        disabled={disabled}
        onClick={() => {
            setName(site.name);
            setLocation(site.location || '');
            setError('');
            setOpen(true);
        }}
    >
        선택한 현장 수정
    </button>;
    return <fieldset className="api-fields" disabled={busy || disabled}>
        <label>현장명 수정<input maxLength={300} value={name} onChange={e => setName(e.target.value)}/></label>
        <label>현장 위치<input maxLength={500} value={location} onChange={e => setLocation(e.target.value)}/></label>
        <div className="api-actions">
            <button type="button" disabled={!name.trim()} onClick={save}>현장 변경 저장</button>
            <button type="button" onClick={() => setOpen(false)}>취소</button>
        </div>
        {error && <p role="alert">{error}</p>}
    </fieldset>;
}
