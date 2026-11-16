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


    if (!open) {
        return (
            <div className="site-editor">
                <button
                    className="site-editor-button"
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
                </button>
            </div>
        );
    }

    return (
        <div className="site-editor">
            <div className="site-editor-fields">
                <label>
                    현장명 수정
                    <input
                        type="text"
                        maxLength={300}
                        value={name}
                        onChange={e => setName(e.target.value)}
                    />
                </label>

                <label>
                    현장 위치
                    <input
                        type="text"
                        maxLength={500}
                        value={location}
                        onChange={e => setLocation(e.target.value)}
                    />
                </label>
            </div>

            <div className="site-editor-actions">
                <button
                    type="button"
                    disabled={!name.trim() || busy || disabled}
                    onClick={save}
                >
                    {busy ? '저장 중...' : '현장 변경 저장'}
                </button>

                <button
                    type="button"
                    disabled={busy}
                    onClick={() => setOpen(false)}
                >
                    취소
                </button>
            </div>

            {error && <p role="alert">{error}</p>}
        </div>
    );
}