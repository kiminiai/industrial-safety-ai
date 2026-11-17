const KEY = 'safemate-auth-token';
export function accessToken() { return sessionStorage.getItem(KEY); }
export function clearSession() {
    for (const key of [KEY, 'userRole', 'userId']) sessionStorage.removeItem(key);
    window.dispatchEvent(new Event('safemate-auth-changed'));
}
export function storeSession(token, user) {
    if (typeof token !== 'string' || !token || !['admin', 'worker'].includes(user?.role)) throw new Error('로그인 응답을 확인해 주세요.');
    sessionStorage.setItem(KEY, token);
    sessionStorage.setItem('userRole', user.role);
    sessionStorage.setItem('userId', user.username);
    window.dispatchEvent(new Event('safemate-auth-changed'));
}
