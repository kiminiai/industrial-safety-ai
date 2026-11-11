import {useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {connectBackend} from '../api/connection';
import '../styles/loginpage.css';
import logo from '../logo/logo.png';
export default function LoginPage(){
 const [base,setBase]=useState(import.meta.env.VITE_API_BASE_URL||'http://127.0.0.1:8000');
 const [key,setKey]=useState(''),[name,setName]=useState(''),[busy,setBusy]=useState(false),[error,setError]=useState('');
 const navigate=useNavigate();
 async function connect(e){e.preventDefault();setBusy(true);setError('');try{
 await connectBackend(base,key);setKey('');sessionStorage.setItem('userRole','worker');sessionStorage.setItem('userId',name||'개발 사용자');navigate('/homepage');
 }catch(e){setError(e.message);}finally{setBusy(false);}}
 return <main className="login-page"><div className="app-frame login-frame"><div className="login-card">
 <div className="login-logo"><img src={logo} alt="SafeMate" className="login-logo-image"/><h1>SafeMate</h1><p>개발 서버 연결</p></div>
 <form className="login-form" onSubmit={connect}>
 <label>서버 주소<input value={base} onChange={e=>setBase(e.target.value)} required/></label>
 <label>작성자 이름<input value={name} onChange={e=>setName(e.target.value)} maxLength={100}/></label>
 <label>프로젝트 접근키<input type="password" autoComplete="off" value={key} onChange={e=>setKey(e.target.value)} required/></label>
 <p>팀 개발용 연결입니다. 개인 계정 로그인·관리자 권한은 제공하지 않습니다. 접근키는 현재 창의 메모리에만 유지됩니다.</p>
 {error&&<p role="alert" className="login-error">{error}</p>}
 <button className="login-button" disabled={busy}>{busy?'연결 확인 중…':'서버 연결'}</button>
 </form></div></div></main>;
}