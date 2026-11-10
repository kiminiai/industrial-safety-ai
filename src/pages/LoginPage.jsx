import {useState} from "react";
import {useNavigate} from "react-router-dom";
import {User, LockKeyhole, ShieldCheck} from "lucide-react";
import "../styles/loginpage.css";
import logo from "../logo/logo.png"

function LoginPage() {
    const [userId, setUserId] = useState("");
    const [password, setPassword] = useState("");
    const [error, setError] = useState("");

    const navigate = useNavigate();

    const handleLogin = (e) => {
        e.preventDefault();
        setError("");

        if (
            userId === import.meta.env.VITE_ADMIN_ID &&
            password === import.meta.env.VITE_ADMIN_PASSWORD
        ) {
            sessionStorage.setItem("userRole", "admin");
            sessionStorage.setItem("userId", userId);

            navigate("/homepage");
            return;
        }

        if (
            userId === import.meta.env.VITE_WORKER_ID &&
            password === import.meta.env.VITE_WORKER_PASSWORD
        ) {
            sessionStorage.setItem("userRole", "worker");
            sessionStorage.setItem("userId", userId);

            navigate("/homepage");
            return;
        }

        setError("아이디 또는 비밀번호를 확인해 주세요.");
    };

    return (
        <main className="login-page">
            <div className="app-frame login-frame">
                <div className="login-card">
                    {/* 로고 영역 */}
                    <div className="login-logo">
                        <div className="login-logo-icon">
                            <img src={logo} alt={logo} className={"login-logo-image"}/>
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
                                type="text"
                                placeholder="아이디로 입력하세요"
                                value={userId}
                                onChange={(e) => setUserId(e.target.value)}
                            />
                        </label>

                        <label className="login-input">
                            <LockKeyhole size={19}/>
                            <input
                                type="password"
                                placeholder="비밀번호를 입력하세요"
                                value={password}
                                onChange={(e) => setPassword(e.target.value)}
                            />
                        </label>

                        {error && <p className="login-error">{error}</p>}

                        <button type="submit" className="login-button">
                            로그인
                        </button>
                    </form>
                </div>
            </div>
        </main>
    );
}

export default LoginPage;
