import { useState } from "react";
import { Bell, UserRound } from "lucide-react";
import Modal from "../common/Modal";
import logo from "../../logo/logo.png"


function Header(){
    const [isModalOpen, setIsModalOpen] = useState(false)

    return(
        <>
        <header className={'header'}>
            <div className={'header-title'}>
                <img src={logo} className={'header-logo'}/>
                <span>SafeMate</span>
            </div>

            <div className={'header-actions'}>
                <button
                className={'icon-button'}
                onClick={()=>{setIsModalOpen(true)}}
                aria-label={"알림"}>
                    <Bell size={20}/>
                </button>

                <button
                className={'icon-button'}
                onClick={()=> alert('마이페이지 준비 중입니다.')}
                aria-label={"마이페이지"}>
                    <UserRound size={20}/>
                </button>
            </div>
        </header>
            <Modal
            isOpen={isModalOpen}
            title={"알림"}
            onClose={()=> setIsModalOpen(false)}>
                <p className={"empty-message"}>새로운 알림이 없습니다.</p>
            </Modal>
        </>
    );
}

export default Header;