
import { Routes, Route, Navigate } from "react-router-dom";

import AppLayout from "./components/layout/AppLayout";

import HomePage from "./pages/HomePage";
import TaskInputPage from "./pages/TaskInputPage";
import AssessmentListPage from "./pages/AssessmentListPage";
import SettingsPage from "./pages/SettingsPage";
import AssessmentDraftPage from "./pages/AssessmentDraftPage";

function App() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<HomePage />} />

        <Route
          path="/assessment/new"
          element={<TaskInputPage />}
        />

          <Route
            path="/assessment/draft"
            element={<AssessmentDraftPage/>}
          />

        <Route
          path="/assessments"
          element={<AssessmentListPage />}
        />

        <Route
          path="/settings"
          element={<SettingsPage />}
        />
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}

export default App;
