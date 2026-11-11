import {useState} from 'react';
import {Bell,UserRound} from 'lucide-react';
import {useNavigate} from 'react-router-dom';
import Modal from '../common/Modal';
import logo from '../../logo/logo.png';
import {disconnectBackend} from '../../api/connection';
export default function Header(){const [notifications,setNotifications]=useState(false),[profile,setProfile]=useState(false);const navigate=useNavigate();
 function logout(){disconnectBackend();sessionStorage.removeItem('userRole');sessionStorage.removeItem('userId');navigate('/');}
 return <><header className="header"><div className="header-title"><img src={logo} className="header-logo" alt="SafeMate"/></div><div className="header-actions"><button className="icon-button" aria-label="알림" onClick={()=>setNotifications(true)}><Bell size={20}/></button><button className="icon-button" aria-label="사용자 정보" onClick={()=>setProfile(true)}><UserRound size={20}/></button></div></header>
 <Modal isOpen={notifications} title="알림" onClose={()=>setNotifications(false)}><p>서버 알림 기능은 아직 연결되지 않았습니다.</p></Modal>
 <Modal isOpen={profile} title="현재 연결" onClose={()=>setProfile(false)}><p>{sessionStorage.getItem('userId')}</p><p>팀 개발용 연결 · 개별 계정 권한 없음</p><button className="logout-button" onClick={logout}>연결 종료</button></Modal></>;}
