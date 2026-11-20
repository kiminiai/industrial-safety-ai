import test from 'node:test';
import assert from 'node:assert/strict';
import {guestFetch, publicDemo} from '../src/api/public-demo.mjs';

test('ordinary builds leave login enabled', () => assert.equal(publicDemo, false));
test('public API requests retain isolated cookie and CSRF instead of login bearer', async () => {
    const calls = [];
    const fetch = guestFetch(async (...args) => { calls.push(args); return new Response('{}'); }, 'https://judge.example', 'guest-csrf');
    for (const path of ['/api/v1/sites', '/tbm/api/preview']) {
        await fetch('https://judge.example' + path, {method: 'POST', credentials: 'omit', headers: {Authorization: 'Bearer private', 'Content-Type': 'application/json'}, body: '{}'});
    }
    for (const [,options] of calls) {
        assert.equal(options.credentials, 'same-origin');
        assert.equal(options.headers.get('X-Demo-Token'), 'guest-csrf');
        assert.equal(options.headers.has('Authorization'), false);
        assert.equal(options.body, '{}');
    }
});
test('guest token is never added to external links or non-API requests', async () => {
    const calls = [];
    const fetch = guestFetch(async (...args) => calls.push(args), 'https://judge.example', 'guest-csrf');
    const options = {headers: {'X-Test': 'unchanged'}};
    await fetch('https://other.example/api/v1/sites', options);
    await fetch('/assets/logo.png', options);
    assert.equal(calls[0][1], options);
    assert.equal(calls[1][1], options);
});
