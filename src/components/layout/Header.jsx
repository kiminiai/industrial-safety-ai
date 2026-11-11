import logo from '../../logo/logo.png';
export default function Header() {
  return <header className="header"><div className="header-title">
    <img src={logo} className="header-logo" alt="SafeMate"/>
  </div></header>;
}
