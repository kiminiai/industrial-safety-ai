import {useState} from "react";
import mockHazards from "../mocks/mockHazards";
import { useNavigate } from "react-router-dom";
import "../styles/pages.css";

function TaskInputPage() {

    const [input, setInput] = useState("");
    const [messages, setMessages] = useState([
        {
            id: 1,
            role: "assistant",
            content: "안녕하세요, 위험성 평가 작성을 도와드릴게요. \n\n작업명, 작업장소, 작업 내용을 입력해주세요."
        }
    ]);
    const [hazards, setHazards] = useState([]);
    const [selecthaz, setselecthaz] = useState([]);

    const navigate = useNavigate();

    const handleSend = () => {
        // 입력 내용이 비어있으면 전송하지 않음
        if (!input.trim()) return;

        setMessages((prev) => [
            ...prev,
            // 사용자 메세지 채팅 목록에 추가
            {
                id: Date.now(),
                role: "user",
                content: input
            },
            // 임시 응답
            {
                id: Date.now() + 1,
                role: "assistant",
                content: "입력하신 작업 정보를 확인했습니다. 관련 위험요인을 추천합니다."
            }
        ]);

        // 임시 위험요인 표시
        setHazards(mockHazards);
        // 선택 초기화
        setselecthaz([]);
        // 입력창 초기화
        setInput("");

    };

    const handleNext = ()=>{
        const selected = hazards.filter((haz)=>selecthaz.includes(haz.id));

        navigate("/assessment/draft", {
            state:{
                selectedHazards: selected
            }
        });
    };

    return (
        <div className={"chat-page"}>
            <header className="chat-header">
                <div className="chat-profile">
                    <div>
                        <h2>SafeMate AI</h2>
                        <p>위험성 평가 도우미</p>
                    </div>
                </div>
            </header>

            {/* 대화 내용 영역 */}
            <div className="chat-messages">
                {messages.map((message) => (
                    <div key={message.id} className={`chat-message ${message.role}`}>
                        {message.content}
                    </div>
                ))}

                {/*위험 요인 추천*/}
                {hazards.length > 0 && (
                    <div className={"hazard-recommendations"}>
                        <h3>추천 위험요인</h3>

                        <p className={"hazard-guide"}>위험성 평가에 포함할 항목을 선택해 주세요</p>

                        {hazards.map((haz) => (
                            <label key={haz.id} className={"hazard-card"}>
                                <input
                                    type={"checkbox"}
                                    checked={selecthaz.includes(haz.id)}
                                    onChange={(e) => {
                                        if (e.target.checked) {
                                            setselecthaz((prev) => [...prev, haz.id])
                                        } else {
                                            setselecthaz((prev) =>
                                                prev.filter((id) => id !== haz.id)
                                            );
                                        }
                                    }}/>
                                <div className="hazard-info">
                                    <strong>{haz.hazard}</strong>
                                    <p>{haz.description}</p>
                                    <span>{haz.accident_type}</span>
                                </div>
                            </label>
                        ))}
                        <div className="hazard-count">
                            {selecthaz.length}개 항목 선택됨
                        </div>
                        <button
                        type={"button"}
                        className={"gen-button"}
                        disabled={selecthaz.length === 0}
                        onClick={handleNext}>위험성 평가표 초안 작성</button>
                    </div>
                )}
            </div>

            {/* 메시지 입력 영역 */}
            <div className="chat-input-area">
                    <textarea
                        placeholder="예) 물류창고에서 지게차를 이용해 물품을 적재하고 운반한 후 하역하는 작업입니다."
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        onKeyDown={(e) => {
                            if (e.key === "Enter" && !e.shiftKey) {
                                e.preventDefault();
                                handleSend();
                            }
                        }}
                        rows={4}
                    />

                <button type="button" onClick={handleSend}>
                    전송
                </button>
            </div>

            <p className="chat-guide">
                작업 정보를 입력하면 AI가 위험요인을 추천합니다.
            </p>
        </div>
    );
}

export default TaskInputPage;