
// 버튼 한번에 관리
function Button({
    children,
    onClick,
    variant='primary',
    disabled=false,
    type='button',
    className="",
    'data-telemetry-target': telemetryTarget}){
    return(
        <button type={type}
        className={`common-button ${variant} ${className}`}
        onClick={onClick}
        data-telemetry-target={telemetryTarget}
        disabled={disabled}>{children}</button>
    );
}

export default Button;
