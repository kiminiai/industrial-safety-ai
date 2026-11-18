import {useEffect, useRef, useState} from 'react';
import Modal from './common/Modal';
import {getApi, errorMessage} from '../api/connection';
import {newRequestKey} from '../api/risk-api.mjs';
import "../styles/reminder-dialog.css"

export default function ReminderDialog({item, onClose, onSent}) {
    const [workers, setWorkers] = useState([]);
    const [selected, setSelected] = useState([]);
    const [loading, setLoading] = useState(true);
    const [sending, setSending] = useState(false);
    const [error, setError] = useState('');
    const pending = useRef(null);
    const submitting = useRef(false);
    useEffect(() => {
        const controller = new AbortController();
        let active = true;
        (async () => {
            try {
                const result = [];
                let offset = 0;
                while (true) {
                    const page = await getApi().listWorkers({limit: 100, offset}, {signal: controller.signal});
                    result.push(...page.items);
                    offset += page.items.length;
                    if (offset >= page.total) break;
                    if (!page.items.length) throw new Error('작업자 목록을 끝까지 확인하지 못했습니다. 다시 열어 주세요.');
                }
                if (active) setWorkers(result);
            } catch (e) {
                if (active) {
                    setError('작업자 목록을 불러오지 못했습니다. 잠시 후 다시 시도해 주세요.');
                }
            } finally {
                if (active) setLoading(false);
            }
        })();
        return () => {
            active = false;
            controller.abort();
        };
    }, []);

    async function send() {
        if (submitting.current || !selected.length) return;
        submitting.current = true;
        setSending(true);
        setError('');
        const body = {
            assessment_id: item.assessment_id,
            expected_version: item.version,
            recipient_ids: [...selected].sort()
        };
        const signature = JSON.stringify(body);
        if (pending.current?.signature !== signature) pending.current = {signature, key: newRequestKey()};
        try {
            await getApi().sendReminder(body, pending.current.key);
            onSent(selected.length);
        } catch (e) {
            setError(
                e.code === 'VERSION_CONFLICT'
                    ? '평가표가 변경되었습니다. 목록을 새로고침한 후 다시 시도해 주세요.'
                    : '알림 전송에 실패했습니다. 잠시 후 다시 시도해 주세요.'
            );
        } finally {
            submitting.current = false;
            setSending(false);
        }
    }

   return (
    <Modal
        isOpen
        title="작업 작성 요청"
        onClose={() => {
            if (!submitting.current) onClose();
        }}
    >
        <div className="reminder-dialog-content">

            <p className="reminder-guide">
                작성 요청을 보낼 작업자를 선택해 주세요.
            </p>

            {loading && (
                <p role="status" className="reminder-message">
                    작업자 목록을 불러오는 중...
                </p>
            )}

            {error && (
                <p role="alert" className="reminder-error">
                    {error}
                </p>
            )}

            {!loading && !error && !workers.length && (
                <p className="reminder-empty">
                    등록된 작업자가 없습니다.
                </p>
            )}

            {!loading && workers.length > 0 && (
                <>
                    <div className="reminder-list-header">
                        <span>작업자 목록</span>
                        <span>
                            {selected.length}명 선택
                        </span>
                    </div>

                    <div className="reminder-recipients">
                        {workers.map(worker => (
                            <label
                                key={worker.user_id}
                                className="reminder-recipient"
                            >
                                <input
                                    type="checkbox"
                                    checked={selected.includes(worker.user_id)}
                                    disabled={
                                        sending ||
                                        (!selected.includes(worker.user_id) &&
                                            selected.length >= 100)
                                    }
                                    onChange={e =>
                                        setSelected(previous =>
                                            e.target.checked
                                                ? [...previous, worker.user_id]
                                                : previous.filter(
                                                    id => id !== worker.user_id
                                                )
                                        )
                                    }
                                />

                                <span className="reminder-worker-info">
                                    <strong>{worker.display_name}</strong>
                                    <small>{worker.username}</small>
                                </span>
                            </label>
                        ))}
                    </div>
                </>
            )}

            <button
                type="button"
                className="reminder-send-button"
                disabled={loading || sending || !selected.length}
                onClick={send}
            >
                {sending ? '전송 중...' : '작성 요청 보내기'}
            </button>

        </div>
    </Modal>
);
}
