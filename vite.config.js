import {defineConfig, loadEnv} from 'vite';
import react from '@vitejs/plugin-react';
import {execFileSync} from 'node:child_process';
import {tbmProxyOptions} from './tbm-dev-proxy.mjs';

function protectLocalProxy(server) {
  server.middlewares.use((req, res, next) => {
    if (!/^\/(api\/|tbm\/api(?:\/|\?|$)|ready(?:\?|$)|health(?:\?|$))/.test(req.url || '')) return next();
    const host = req.headers.host || '';
    const origin = req.headers.origin;
    const local = /^(localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/i.test(host);
    if (!local || req.headers['sec-fetch-site'] === 'cross-site' || (origin && origin !== 'http://' + host)) {
      res.writeHead(403).end();
      return;
    }
    next();
  });
}

export default defineConfig(({mode}) => {
  const env = {...loadEnv(mode, process.cwd(), ['BACKEND_', 'TBM_']), ...process.env};
  const target = new URL(env.BACKEND_URL || 'http://127.0.0.1:8000');
  if (target.protocol !== 'http:' || target.hostname !== '127.0.0.1' ||
      target.username || target.password || target.pathname !== '/' || target.search || target.hash) {
    throw new Error('BACKEND_URL must be a local HTTP server root.');
  }
  const upstream = {target: target.origin, changeOrigin: true, proxyTimeout: 190000};
  const proxy = {
    '^/tbm/api(?:/|\\?|$)': tbmProxyOptions(env.TBM_BACKEND_URL),
    '^/api/v1/': {...upstream, configure(proxyServer) {
      proxyServer.on('proxyReq', request => {
        request.removeHeader('X-Project-Key');
        if (env.BACKEND_API_KEY) request.setHeader('X-Project-Key', env.BACKEND_API_KEY);
      });
    }},
    '^/ready$': upstream,
    '^/health$': upstream,
  };
  const local = {host: '127.0.0.1', port: 5173, strictPort: true, cors: false, proxy};
  return {
    define:{__UI_COMMIT__:JSON.stringify(execFileSync('git',['rev-parse','HEAD'],{encoding:'utf8'}).trim()+
      (execFileSync('git',['status','--porcelain','--untracked-files=normal'],{encoding:'utf8'}).trim()?'-dirty':''))},
    plugins: [react(), {name:'local-api', configureServer:protectLocalProxy, configurePreviewServer:protectLocalProxy}],
    server: local,
    preview: local,
  };
});
