import {login, errorMessage} from '../api/connection';
import {useState} from "react";
import {useNavigate} from "react-router-dom";
import {User, LockKeyhole} from "lucide-react";
import "../styles/loginpage.css";
import logo from "../logo/logo.png"

function LoginPage() {
    const [userId, setUserId] = useState("");
    const [password, setPassword] = useState("");
    const [error, setError] = useState("");

    const navigate = useNavigate();
    const [pending, setPending] = useState(false);

    const handleLogin = async (e) => {
        e.preventDefault();
        if (pending) return;
        setError(''); setPending(true);
        try {
            await login(userId.trim(), password);
            setPassword('');
            navigate('/homepage', {replace: true});
        } catch (error) {
            setError(errorMessage(error));
        } finally { setPending(false); }
    };

    return (
        <main className="login-page">
            <div className="app-frame login-frame">
                <div className="login-card">
                    {/* 로고 영역 */}
                    <div className="login-logo">
                        <div className="login-logo-icon">
                            <img src={logo} alt="SafeMate 로고" className="login-logo-image"/>
                        </div>

                        <h1>SafeMate</h1>
                        <p>
                            산업 현장의 안전을
                            <br/>
                            더 스마트하게
                        </p>
                    </div>

                    {/* 로그인 입력 영역 */}
                    <form className="login-form" onSubmit={handleLogin}>
                        <label className="login-input">
                            <User size={19}/>
                            <input
                                type="text" autoComplete="username" required
                                placeholder="아이디로 입력하세요"
                                value={userId}
                                onChange={(e) => setUserId(e.target.value)}
                            />
                        </label>

                        <label className="login-input">
                            <LockKeyhole size={19}/>
                            <input
                                type="password" autoComplete="current-password" required
                                placeholder="비밀번호를 입력하세요"
                                value={password}
                                onChange={(e) => setPassword(e.target.value)}
                            />
                        </label>

                        {error && <p className="login-error">{error}</p>}

                        <button type="submit" disabled={pending} className="login-button">
                            로그인
                        </button>
                    </form>
                </div>
            </div>
        </main>
    );
}

export default LoginPage;