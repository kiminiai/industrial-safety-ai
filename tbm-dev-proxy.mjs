// Server-side API proxy only. React owns /tbm; no HTML forwarding or redirects.
export const TEAM_TBM_ORIGIN = 'https://desktop-dvrjegp.tailf0cb1c.ts.net';

export function tbmProxyOptions(value = TEAM_TBM_ORIGIN) {
  const target = new URL(value);
  const local = target.protocol === 'http:' && target.hostname === '127.0.0.1';
  if ((!local && target.origin !== TEAM_TBM_ORIGIN) || target.username || target.password ||
      target.pathname !== '/' || target.search || target.hash) {
    throw new Error('TBM_BACKEND_URL must be the approved team origin or a loopback HTTP root.');
  }
  return {target: target.origin, changeOrigin: true, followRedirects: false,
    secure: true, proxyTimeout: 450000, timeout: 450000,
    configure(proxy) {
      proxy.on('proxyReq', request => {
        // Local origin was verified before proxying. Never forward main-app credentials
        // or forged Tailscale identity; the team's trusted ingress supplies identity.
        for (const name of ['authorization', 'cookie', 'x-project-key',
          'tailscale-user-login', 'tailscale-user-name', 'tailscale-user-profile-pic']) {
          request.removeHeader(name);
        }
        request.setHeader('Origin', target.origin);
      });
    }};
}
