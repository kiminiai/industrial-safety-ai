
import { CheckCircle, AlertCircle, X } from "lucide-react";

// 저장 완료, 입력 오류 등의 메세지를 화면에 잠깐 표시할때 사용
function Toast({ message, type = "success", onClose }) {
  if (!message) return null;

  const Icon = type === "error" ? AlertCircle : CheckCircle;

  return (
    <div className={`toast-message ${type}`}>
      <Icon size={19} />

      <span>{message}</span>

      <button onClick={onClose} aria-label="알림 닫기">
        <X size={16} />
      </button>
    </div>
  );
}

export default Toast;
