import {logout, errorMessage} from '../../api/connection';
import {useEffect, useState} from "react";
import {Bell, UserRound} from "lucide-react";
import {useNavigate} from "react-router-dom";
import Modal from "../common/Modal";
import logo from "../../logo/logo.png";

function Header() {

    const [logoutError, setLogoutError] = useState('');
    const [loggingOut, setLoggingOut] = useState(false);
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [notifications, setNotifications] = useState([]);
    const [isMyPageOpen, setIsMyPageOpen] = useState(false);

    const navigate = useNavigate();

    // 현재 로그인한 사용자 권한
    const userRole = sessionStorage.getItem("userRole");
    const userId = sessionStorage.getItem("userId");

    // 알림 목록 불러오기
    const loadNotifications = () => {
        const savedNotifications = JSON.parse(
            localStorage.getItem("notifications") || "[]"
        );

        const userRole = sessionStorage.getItem("userRole");

        const userNotifications = savedNotifications
            .filter(notification => notification.recipient === userRole)
            .sort((a, b) =>
                new Date(b.createdAt) - new Date(a.createdAt)
            );

        setNotifications(userNotifications);
    };

    // 모달을 열 때 알림 불러오기
    useEffect(() => {

        if (isModalOpen) {
            loadNotifications();
        }

    }, [isModalOpen]);

    // 알림 클릭
    const handleNotificationClick = (notification) => {

        const allNotifications = JSON.parse(
            localStorage.getItem("notifications") || "[]"
        );

        // 읽음 처리
        const updatedNotifications = allNotifications.map((item) =>
            item.id === notification.id
                ? {...item, isRead: true}
                : item
        );

        localStorage.setItem(
            "notifications",
            JSON.stringify(updatedNotifications)
        );

        loadNotifications();

        setIsModalOpen(false);

        // 해당 평가표 작성 화면으로 이동
        const assessments = JSON.parse(
            localStorage.getItem("assessments") || "[]"
        );

        const assessment = assessments.find(
            (item) => item.id === notification.assessmentId
        );

        if (assessment) {

            navigate("/assessment/draft", {
                state: {
                    assessmentId: assessment.id,
                    selectedHazards: assessment.selectedHazards,
                    measurements: assessment.measurements,
                    currentIndex: 0,
                    workName: assessment.workName
                }
            });

        }
    };

    // 로그아웃
    const handleLogout = async () => {
        if (loggingOut) return;
        setLoggingOut(true); setLogoutError('');
        try { await logout(); }
        catch (error) { setLogoutError(errorMessage(error)); setLoggingOut(false); }
    };

    // 읽지 않은 알림 개수
    const unreadCount = notifications.filter(
        (notification) => !notification.isRead
    ).length;

    return (
        <>
            <header className="header">

                <div className="header-title">
                    <img src={logo} className="header-logo" alt="SafeMate"/>
                    <span>SafeMate</span>
                </div>

                <div className="header-actions">

                    <button
                        className="icon-button"
                        onClick={() => setIsModalOpen(true)}
                        aria-label="알림"
                    >
                        <Bell size={20}/>

                        {unreadCount > 0 && (
                            <span className="notification-count">
                                {unreadCount}
                            </span>
                        )}

                    </button>

                    <button
                        className="icon-button"
                        onClick={() => setIsMyPageOpen(true)}
                        aria-label="마이페이지"
                    >
                        <UserRound size={20}/>
                    </button>

                </div>

            </header>

            <Modal
                isOpen={isModalOpen}
                title="알림"
                onClose={() => setIsModalOpen(false)}
            >

                {notifications.length > 0 ? (

                    <div className="notification-list">

                        {notifications.map((notification) => (

                            <div
                                key={notification.id}
                                className={`notification-item ${
                                    notification.isRead ? "read" : "unread"
                                }`}
                                onClick={() =>
                                    handleNotificationClick(notification)
                                }
                            >

                                <Bell size={18}/>

                                <div className="notification-content">

                                    <p>{notification.message}</p>

                                    <span>
                                        {new Date(
                                            notification.createdAt
                                        ).toLocaleString("ko-KR")}
                                    </span>

                                </div>

                                {!notification.isRead && (
                                    <span className="new-badge">NEW</span>
                                )}

                            </div>

                        ))}

                    </div>

                ) : (

                    <p className="empty-message">
                        새로운 알림이 없습니다.
                    </p>

                )}

            </Modal>

            <Modal
                isOpen={isMyPageOpen}
                title="마이페이지"
                onClose={() => setIsMyPageOpen(false)}
            >
                <div className="mypage-content">

                    <div className="mypage-user-info">
                        <UserRound size={32}/>

                        <div>
                            <p className="mypage-label">사용자 아이디</p>
                            <p className="mypage-id">
                                {userId || "아이디 정보 없음"}
                            </p>
                        </div>
                    </div>

                    {logoutError && <p role="alert">{logoutError}</p>}
                    <button
                        className="logout-button" disabled={loggingOut}
                        onClick={handleLogout}
                    >
                        로그아웃
                    </button>

                </div>
            </Modal>
        </>
    );
}

export default Header;