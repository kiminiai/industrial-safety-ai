// 작업명, 현장명, 검색어 등 여러 화면에서 사용할 입력창 한번에 관리
function Input({
  label,
  value,
  onChange,
  placeholder,
  type = "text",
  error,
}) {
  return (
    <div className="input-group">
      {label && <label>{label}</label>}

      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="common-input"
      />

      {error && <span className="input-error">{error}</span>}
    </div>
  );
}

export default Input;
