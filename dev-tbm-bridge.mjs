// Development-only navigation. The team gateway owns the actual TBM service.
export const TEAM_TBM_URL = 'https://desktop-dvrjegp.tailf0cb1c.ts.net/tbm/';

export function tbmNavigationScript() {
  return `(() => {
    const destination = ${JSON.stringify(TEAM_TBM_URL)};
    function target(value) {
      try {
        const url = new URL(value, location.href);
        return url.origin === location.origin && /^\\/tbm\\/?$/.test(url.pathname)
          ? destination + url.search + url.hash : null;
      } catch { return null; }
    }
    document.addEventListener('click', event => {
      const anchor = event.target.closest?.('a[href]');
      if (!anchor || event.defaultPrevented || event.button !== 0 ||
          event.ctrlKey || event.metaKey || event.shiftKey || event.altKey ||
          anchor.hasAttribute('download') || (anchor.target && anchor.target !== '_self')) return;
      const next = target(anchor.href);
      if (next) { event.preventDefault(); event.stopImmediatePropagation(); location.assign(next); }
    }, true);
    const push = history.pushState.bind(history);
    history.pushState = function(state, title, url) {
      const next = url != null && target(url);
      if (next) { location.assign(next); return; }
      return push(state, title, url);
    };
    addEventListener('popstate', () => {
      const next = target(location.href);
      if (next) location.replace(next);
    });
    const next = target(location.href);
    if (next) location.replace(next);
  })();`;
}

export function localTbmBridge() {
  return {
    name: 'local-team-tbm-navigation',
    apply: 'serve',
    transformIndexHtml() {
      return [{tag: 'script', attrs: {'data-team-tbm-bridge': 'dev'},
        children: tbmNavigationScript(), injectTo: 'head-prepend'}];
    },
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        if (req.method !== 'GET' && req.method !== 'HEAD') return next();
        const url = new URL(req.url || '/', 'http://localhost');
        if (!/^\/tbm\/?$/.test(url.pathname)) return next();
        res.writeHead(307, {Location: TEAM_TBM_URL + url.search, 'Cache-Control': 'no-store'});
        res.end();
      });
    },
  };
}
