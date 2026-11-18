import {test} from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import {TEAM_TBM_URL, localTbmBridge, tbmNavigationScript} from '../dev-tbm-bridge.mjs';

function browser(path = '/homepage') {
  const listeners = {};
  const navigations = [];
  const pushes = [];
  const context = {
    URL,
    location: {href: 'http://127.0.0.1:5173' + path, origin: 'http://127.0.0.1:5173',
      assign: url => navigations.push(url), replace: url => navigations.push(url)},
    document: {addEventListener: (name, callback) => {listeners[name] = callback;}},
    addEventListener: (name, callback) => {listeners[name] = callback;},
    history: {pushState: (...args) => pushes.push(args)},
  };
  vm.runInNewContext(tbmNavigationScript(), context);
  function click(path, overrides = {}) {
    let prevented = false;
    const anchor = {href: new URL(path, context.location.href).href, target: '', hasAttribute: () => false};
    listeners.click({target: {closest: () => anchor}, button: 0,
      preventDefault: () => {prevented = true;}, stopImmediatePropagation() {}, ...overrides});
    return prevented;
  }
  return {context, listeners, navigations, pushes, click};
}

test('TBM menu reaches the team service and preserves query/hash', () => {
  const b = browser();
  assert.equal(b.click('/tbm?source=local#input'), true);
  assert.deepEqual(b.navigations, [TEAM_TBM_URL + '?source=local#input']);
});
test('assessment/login and external links keep normal navigation', () => {
  const b = browser();
  for (const path of ['/assessment/new', '/', '/tbm-other', 'https://example.com/tbm'])
    assert.equal(b.click(path), false);
  b.context.history.pushState({}, '', '/assessments');
  assert.equal(b.pushes.length, 1);
  assert.equal(b.navigations.length, 0);
});
test('modified clicks are left to browser; new tab direct request uses redirect', () => {
  const b = browser();
  assert.equal(b.click('/tbm', {ctrlKey: true}), false);
  assert.equal(b.click('/tbm', {button: 1}), false);
  assert.equal(b.navigations.length, 0);
});
test('programmatic navigation and initial TBM path reach new service', () => {
  const b = browser();
  b.context.history.pushState({}, '', '/tbm');
  assert.deepEqual(b.navigations, [TEAM_TBM_URL]);
  assert.equal(b.pushes.length, 0);
  assert.deepEqual(browser('/tbm/?x=1#check').navigations, [TEAM_TBM_URL + '?x=1#check']);
});
test('direct requests redirect only TBM GET/HEAD without caching', () => {
  let middleware;
  const plugin = localTbmBridge();
  assert.equal(plugin.apply, 'serve');
  plugin.configureServer({middlewares: {use: callback => {middleware = callback;}}});
  for (const method of ['GET', 'HEAD']) {
    let result;
    middleware({method, url: '/tbm?x=1'}, {writeHead: (status, headers) => {result = {status, headers};}, end() {}},
      () => assert.fail('unexpected pass-through'));
    assert.equal(result.status, 307);
    assert.equal(result.headers.Location, TEAM_TBM_URL + '?x=1');
    assert.equal(result.headers['Cache-Control'], 'no-store');
  }
  for (const req of [{method:'POST', url:'/tbm'}, {method:'GET', url:'/api/v1/tbm'}, {method:'GET', url:'/tbm/api/status'}]) {
    let passed = false;
    middleware(req, {writeHead: () => assert.fail('unexpected redirect')}, () => {passed = true;});
    assert.equal(passed, true);
  }
});
