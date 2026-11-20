import {logout, errorMessage, getApi, editableAssessment} from '../../api/connection';
import {useCallback, useEffect, useRef, useState} from 'react';
import {Bell, UserRound, RotateCcw} from 'lucide-react';
import {useNavigate} from 'react-router-dom';
import Modal from '../common/Modal';
import logo from '../../logo/logo_icon.png';
import logo_text from "../../logo/logo_text.png"

function Header() {
    const [logoutError, setLogoutError] = useState('');
    const [loggingOut, setLoggingOut] = useState(false);
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [isMyPageOpen, setIsMyPageOpen] = useState(false);
    const [notifications, setNotifications] = useState([]);
    const [unreadCount, setUnreadCount] = useState(0);
    const [total, setTotal] = useState(0);
    const [nextOffset, setNextOffset] = useState(0);
    const [notificationError, setNotificationError] = useState('');
    const [loading, setLoading] = useState(false);
    const [opening, setOpening] = useState(false);
    const mounted = useRef(false);
    const request = useRef(null);
    const openingRef = useRef(false);
    const navigate = useNavigate();
    const userId = sessionStorage.getItem('userId');
    const loadNotifications = useCallback(async (offset = 0, append = false) => {
        request.current?.abort();
        const controller = new AbortController();
        request.current = controller;
        setLoading(true);
        setNotificationError('');
        try {
            const data = await getApi().listNotifications({limit: 50, offset}, {signal: controller.signal});
            if (!mounted.current || controller.signal.aborted) return;
            setNotifications(previous => append
                ? [...new Map([...previous, ...data.items].map(n => [n.notification_id, n])).values()]
                : data.items);
            setUnreadCount(data.unread_count);
            setTotal(data.total);
            setNextOffset(data.offset + data.items.length);
        } catch (error) {
            if (mounted.current && !controller.signal.aborted) setNotificationError(errorMessage(error));
        } finally {
            if (mounted.current && !controller.signal.aborted) setLoading(false);
        }
    }, []);
    useEffect(() => {
        mounted.current = true;
        void loadNotifications();
        const refresh = () => {
            if (!isModalOpen && document.visibilityState === 'visible') void loadNotifications();
        };
        const timer = setInterval(refresh, 15000);
        document.addEventListener('visibilitychange', refresh);
        return () => {
            mounted.current = false;
            clearInterval(timer);
            document.removeEventListener('visibilitychange', refresh);
            request.current?.abort();
        };
    }, [isModalOpen, loadNotifications]);

    async function handleNotificationClick(notification) {
        if (openingRef.current) return;
        openingRef.current = true;
        setOpening(true);
        setNotificationError('');
        try {
            const doc = await getApi().getAssessment(notification.assessment_id);
            await getApi().markNotificationRead(notification.notification_id);
            await loadNotifications();
            setIsModalOpen(false);
            navigate('/assessment/draft', {
                state: {
                    payload: editableAssessment(doc),
                    assessmentId: doc.assessment_id,
                    version: doc.version
                }
            });
        } catch (error) {
            setNotificationError(errorMessage(error));
        } finally {
            openingRef.current = false;
            if (mounted.current) setOpening(false);
        }
    }

    // 로그아웃
    const handleLogout = async () => {
        if (loggingOut) return;
        setLoggingOut(true);
        setLogoutError('');
        try {
            await logout();
        } catch (error) {
            setLogoutError(errorMessage(error));
            setLoggingOut(false);
        }
    };


    return <>
        <header className="header">
            <div className="header-title">
                <img src={logo} className="header-logo" alt="SafeMate 아이콘"/>
                <img
                    src={logo_text}
                    className="header-logo-text"
                    alt="SafeMate"
                />
            </div>
            <div className="header-actions">
                <button className="icon-button" onClick={() => setIsModalOpen(true)} aria-label="알림">
                    <Bell size={20}/>{unreadCount > 0 && <span className="notification-count">{unreadCount}</span>}
                </button>
                <button className="icon-button" onClick={() => setIsMyPageOpen(true)} aria-label="마이페이지"><UserRound
                    size={20}/></button>
            </div>
        </header>
        <Modal
            isOpen={isModalOpen}
            title="알림"
            onClose={() => {
                if (!opening) setIsModalOpen(false);
            }}
        >
            <div className="notification-toolbar">
                <span>받은 알림</span>

                <button
                    type="button"
                    className="notification-refresh"
                    onClick={() => loadNotifications()}
                    disabled={loading || opening}
                    aria-label="알림 새로고침"
                    title="알림 새로고침"
                >
                    <RotateCcw
                        size={16}
                        className={loading ? 'refresh-spinning' : ''}
                    />
                </button>
            </div>

            {loading &&
                <p role="status" className={"notification-loading"}>알림을 불러오는 중...</p>}
            {notificationError && <p role="alert">{notificationError}</p>}

            <div className="notification-list">
                {notifications.map(notification => (
                    <button
                        type="button"
                        key={notification.notification_id}
                        disabled={opening}
                        className={`notification-item ${notification.read_at ? 'read' : 'unread'}`}
                        onClick={() => handleNotificationClick(notification)}
                    >
                        <Bell size={18}/>

                        <div className="notification-content">
                            <strong>위험성 평가 작성 요청</strong>

                            <p>
                                요청받은 위험성 평가표를 확인하고 작성해 주세요
                            </p>

                            <span>
                    {new Date(notification.created_at * 1000).toLocaleString('ko-KR')}
                </span>
                        </div>

                        {!notification.read_at && (
                            <span className="new-badge">NEW</span>
                        )}
                    </button>
                ))}
            </div>

            {!loading && !notificationError && !notifications.length && (
                <p className="empty-message">새로운 알림이 없습니다.</p>
            )}

            {nextOffset < total && (
                <button
                    type="button"
                    disabled={loading || opening}
                    onClick={() => loadNotifications(nextOffset, true)}
                >
                    이전 알림 더 보기
                </button>
            )}
        </Modal>
        <Modal isOpen={isMyPageOpen} title="마이페이지" onClose={() => setIsMyPageOpen(false)}>
            <div className="mypage-content">
                <div className="mypage-user-info"><UserRound size={32}/>
                    <div><p className="mypage-label">사용자 아이디</p><p className="mypage-id">{userId || '아이디 정보 없음'}</p>
                    </div>
                </div>
                {logoutError && <p role="alert">{logoutError}</p>}
                <button className="logout-button" disabled={loggingOut} onClick={handleLogout}>로그아웃</button>
            </div>
        </Modal>
    </>;
}

export default Header;
