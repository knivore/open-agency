const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

test('page bridge ignores foreign windows/origins and forwards setup only', async () => {
    const calls = [];
    let listener;
    const win = {
        top: null,
        addEventListener: (_type, fn) => listener = fn,
        postMessage: (m, origin) => calls.push({m, origin})
    };
    win.top = win;
    const chrome = {
        runtime: {
            getManifest: () => ({version: '0.3.0'}), sendMessage: async m => {
                calls.push(m);
                return {status: 'awaiting_site_approval'};
            }
        }
    };
    const ctx = {
        window: win,
        location: {pathname: '/integrations/local-access', origin: 'http://localhost:3000'},
        chrome
    };
    vm.runInNewContext(fs.readFileSync(__dirname + '/setup-bridge.js', 'utf8'), ctx);
    const data = {source: 'agency-connect-page', action: 'connect', code: 'synthetic-code', request_id: 'request-1'};
    await listener({source: {}, origin: ctx.location.origin, data});
    await listener({source: win, origin: 'https://evil.example', data});
    await listener({source: win, origin: ctx.location.origin, data: {...data, action: 'approve'}});
    assert.equal(calls.length, 0);
    await listener({source: win, origin: ctx.location.origin, data});
    assert.equal(calls[0].action, 'connect-offer');
    assert.equal(calls[1].origin, ctx.location.origin);
    assert.equal(calls[1].m.status, 'awaiting_site_approval');
});

async function consent(granted) {
    const elements = Object.fromEntries(['connect', 'cancel', 'message', 'request', 'origins'].map(id => [id, {
        value: '',
        disabled: true,
        textContent: ''
    }]));
    const messages = [];
    const permissions = [];
    const chrome = {
        runtime: {
            sendMessage: async m => {
                messages.push(m);
                return m.action === 'connect-state' ? {
                    status: 'awaiting_site_approval',
                    site: 'http://localhost:3000',
                    request_id: 'request-1'
                } : {status: 'paired'};
            }
        }, permissions: {
            request: async m => {
                permissions.push(m);
                return granted;
            }
        }
    };
    vm.runInNewContext(fs.readFileSync(__dirname + '/connect.js', 'utf8'), {
        document: {getElementById: id => elements[id]},
        chrome,
        URL,
        window: {
            close: () => {
            }
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    return {elements, messages, permissions};
}

test('consent screen never pairs until a click and granted exact-site permissions', async () => {
    const h = await consent(true);
    assert.deepEqual(h.messages.map(m => m.action), ['connect-state']);
    assert.equal(h.permissions.length, 0);
    h.elements.origins.value = 'https://allowed.example';
    await h.elements.connect.onclick();
    assert.equal(h.permissions[0].origins[0], 'https://allowed.example/*');
    assert.equal(h.messages[1].action, 'connect-approve');
    assert.equal(h.messages[1].request_id, 'request-1');
    assert.match(h.elements.message.textContent, /Connected/);
});
test('declined permission and invalid site input cannot approve pairing', async () => {
    const h = await consent(false);
    await h.elements.connect.onclick();
    assert.deepEqual(h.messages.map(m => m.action), ['connect-state']);
    assert.match(h.elements.message.textContent, /declined/);
    const bad = await consent(true);
    bad.elements.origins.value = 'https://example.com/private';
    await bad.elements.connect.onclick();
    assert.equal(bad.permissions.length, 0);
    assert.deepEqual(bad.messages.map(m => m.action), ['connect-state']);
});


test('setup bridge follows app navigation and remains unavailable on other paths', async () => {
    const calls = [];
    let listener;
    const win = {top: null, addEventListener: (_type, fn) => listener = fn, postMessage: m => calls.push(m)};
    win.top = win;
    const location = {pathname: '/integrations', origin: 'http://localhost:3000'};
    const chrome = {
        runtime: {
            getManifest: () => ({version: '0.3.1'}), sendMessage: async () => {
                throw new Error('Detection must not offer pairing');
            }
        }
    };
    vm.runInNewContext(fs.readFileSync(__dirname + '/setup-bridge.js', 'utf8'), {window: win, location, chrome});
    const event = {
        source: win,
        origin: location.origin,
        data: {source: 'agency-connect-page', action: 'detect', request_id: 'request-1'}
    };
    await listener(event);
    assert.equal(calls.length, 0);
    location.pathname = '/integrations/local-access';
    await listener(event);
    assert.equal(calls.length, 1);
    assert.equal(calls[0].version, '0.3.1');
    location.pathname = '/integrations/local-access-other';
    await listener(event);
    assert.equal(calls.length, 1);
    location.pathname = '/assistant';
    await listener(event);
    assert.equal(calls.length, 1);
});


test('missing consent-state response keeps access disabled and explains recovery', async () => {
    const elements = Object.fromEntries(['connect', 'cancel', 'message', 'request', 'origins'].map(id => [id, {
        value: '',
        disabled: true,
        textContent: ''
    }]));
    let permissionCalls = 0;
    const chrome = {
        runtime: {sendMessage: async () => undefined}, permissions: {
            request: async () => {
                permissionCalls++;
                return true;
            }
        }
    };
    vm.runInNewContext(fs.readFileSync(__dirname + '/connect.js', 'utf8'), {
        document: {getElementById: id => elements[id]},
        chrome,
        URL,
        window: {
            close: () => {
            }
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    assert.match(elements.message.textContent, /extension did not respond/);
    assert.equal(elements.connect.disabled, true);
    assert.equal(permissionCalls, 0);
    await elements.cancel.onclick();
    assert.match(elements.message.textContent, /Use Stop connection/);
});

test('lost approval reply never claims success or automatically retries pairing', async () => {
    const elements = Object.fromEntries(['connect', 'cancel', 'message', 'request', 'origins'].map(id => [id, {
        value: '',
        disabled: true,
        textContent: ''
    }]));
    const messages = [];
    const chrome = {
        runtime: {
            sendMessage: async m => {
                messages.push(m);
                return m.action === 'connect-state' ? {
                    status: 'awaiting_site_approval',
                    site: 'http://localhost:3000',
                    request_id: 'request-1'
                } : undefined;
            }
        }, permissions: {request: async () => true}
    };
    vm.runInNewContext(fs.readFileSync(__dirname + '/connect.js', 'utf8'), {
        document: {getElementById: id => elements[id]},
        chrome,
        URL,
        window: {
            close: () => {
            }
        }
    });
    await new Promise(resolve => setImmediate(resolve));
    await elements.connect.onclick();
    assert.match(elements.message.textContent, /extension did not respond/);
    assert.equal(elements.connect.disabled, true);
    assert.equal(messages.filter(m => m.action === 'connect-approve').length, 1);
});
