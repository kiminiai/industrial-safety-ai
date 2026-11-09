import {Routes, Route, Navigate, Outlet} from "react-router-dom";

import AppLayout from "./components/layout/AppLayout";
import LoginPage from "./pages/LoginPage";

import HomePage from "./pages/HomePage";
import TaskInputPage from "./pages/TaskInputPage";
import AssessmentDraftPage from "./pages/AssessmentDraftPage";
import AssessmentListPage from "./pages/AssessmentListPage";
import SettingsPage from "./pages/SettingsPage";
import AssessmentConfirmPage from "./pages/AssessmentConfirmPage";

// 로그인 여부 확인
function RequireAuth() {
    const userRole = sessionStorage.getItem("userRole");

    if (!userRole) {
        return <Navigate to="/" replace/>;
    }

    return <Outlet/>;
}

function App() {
    return (
        <Routes>
            {/* 첫 접속 화면: 로그인 */}
            <Route path="/" element={<LoginPage/>}/>

            {/* 로그인한 사용자만 접근 가능 */}
            <Route element={<RequireAuth/>}>
                <Route element={<AppLayout/>}>
                    <Route path="/homepage" element={<HomePage/>}/>
                    <Route path="/assessment/new" element={<TaskInputPage/>}/>
                    <Route path="/assessment/draft" element={<AssessmentDraftPage/>}/>
                    <Route path="/assessment/confirm" element={<AssessmentConfirmPage/>}/>
                    <Route path="/assessments" element={<AssessmentListPage/>}/>
                    <Route path="/settings" element={<SettingsPage/>}/>
                </Route>
            </Route>

            {/* 잘못된 주소는 로그인 화면으로 */}
            <Route path="*" element={<Navigate to="/" replace/>}/>
        </Routes>
    );
}

export default App;
