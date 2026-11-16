
import { useState } from "react";
import { Bell, UserRound } from "lucide-react";
import Modal from "../common/Modal";
import logo from "../../logo/logo.png";

function Header() {
    const [isModalOpen, setIsModalOpen] = useState(false);
    const [isMyPageOpen, setIsMyPageOpen] = useState(false);

    return (
        <>
            <header className="header">
                <div className="header-title">
                    <img
                        src={logo}
                        className="header-logo"
                        alt="SafeMate"
                    />
                    <span>SafeMate</span>
                </div>

                <div className="header-actions">
                    {/* 알림 */}
                    <button
                        className="icon-button"
                        onClick={() => setIsModalOpen(true)}
                        aria-label="알림"
                    >
                        <Bell size={20} />
                    </button>

                    {/* 마이페이지 */}
                    <button
                        className="icon-button"
                        onClick={() => setIsMyPageOpen(true)}
                        aria-label="마이페이지"
                    >
                        <UserRound size={20} />
                    </button>
                </div>
            </header>

            {/* 알림 모달 */}
            <Modal
                isOpen={isModalOpen}
                title="알림"
                onClose={() => setIsModalOpen(false)}
            >
                <p className="empty-message">
                    새로운 알림이 없습니다.
                </p>
            </Modal>

            {/* 마이페이지 모달 */}
            <Modal
                isOpen={isMyPageOpen}
                title="마이페이지"
                onClose={() => setIsMyPageOpen(false)}
            >
                <div className="mypage-content">
                    <div className="mypage-user-info">
                        <UserRound size={32} />
                        <div>
                            <p className="mypage-label">
                                마이페이지
                            </p>
                            <p className="mypage-id">
                                사용자 정보는 추후 연결 예정입니다.
                            </p>
                        </div>
                    </div>
                </div>
            </Modal>
        </>
    );
}

export default Header;
