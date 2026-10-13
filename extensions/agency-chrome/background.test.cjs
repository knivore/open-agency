const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');

function harness() {
    let saved = {bridge: {token: 'test-token', origins: ['https://allowed.example'], stopped: true}};
    const calls = [];
    let listener;
    const chrome = {
        storage: {
            session: {
                get: async () => structuredClone(saved), set: async value => {
                    saved = {...saved, ...structuredClone(value)};
                }
            }
        },
        action: {
            setBadgeText: async () => {
            }
        },
        tabs: {
            query: async () => [{id: 1, url: 'https://allowed.example/x'}, {
                id: 2,
                url: 'https://other.example/'
            }, {id: 3, url: 'https://allowed.example/', incognito: true}],
            get: async () => ({id: 1, url: 'https://allowed.example/x'}),
            create: async x => {
                calls.push(x);
                return {id: 4};
            },
            update: async (...x) => {
                calls.push(x);
                return {id: 1};
            }
        },
        scripting: {
            executeScript: async () => {
                calls.push('script');
                return [{result: {status: 'ok'}}];
            }
        },
        runtime: {
            id: 'extension',
            getURL: path => 'chrome-extension://extension/' + path,
            onMessage: {
                addListener: fn => {
                    listener = fn;
                }
            }
        },
        alarms: {
            create: () => {
            }, onAlarm: {
                addListener: () => {
                }
            }
        },
        permissions: {
            onRemoved: {
                addListener: () => {
                }
            }, contains: async () => true
        }
    };
    const context = vm.createContext({
        chrome,
        URL,
        AbortSignal,
        Date,
        JSON,
        setTimeout: () => 0,
        clearTimeout: () => {
        },
        fetch: async url => ({
            ok: true,
            json: async () => ({status: url.endsWith('/authorize') ? 'authorized' : 'connected'})
        })
    });
    vm.runInContext(fs.readFileSync(__dirname + '/background.js', 'utf8'), context);
    return {
        context,
        calls,
        chrome,
        send: (message, sender = {
            id: 'extension',
            url: 'chrome-extension://extension/popup.html',
            frameId: 0
        }) => new Promise(resolve => {
            if (listener(message, sender, resolve) === false) resolve({denied: true});
        }),
        activate: async () => {
            saved.bridge.stopped = false;
            await new Promise(resolve => setImmediate(resolve));
        },
        run: expression => vm.runInContext(expression, context)
    };
}

test('tab discovery excludes unapproved sites and incognito', async () => {
    const h = harness();
    await h.activate();
    const result = await h.run('(async()=>execute({action:"tabs",expires_at:Date.now()/1000+60},await state(),generation))()');
    assert.equal(result.tabs.length, 1);
    assert.equal(result.tabs[0].tab_id, 1);
});
test('unapproved navigation never reaches Chrome', async () => {
    const h = harness();
    await h.activate();
    await assert.rejects(h.run('(async()=>execute({action:"navigate",url:"https://other.example",expires_at:Date.now()/1000+60},await state(),generation))()'), /not allowed/);
    assert.equal(h.calls.length, 0);
});
test('Stop persists locally and rejects an already captured command', async () => {
    const h = harness();
    await h.activate();
    await h.run('(async()=>{const s=await state();const epoch=generation;await stop();return execute({action:"click",tab_id:1,expires_at:Date.now()/1000+60},s,epoch);})()').then(() => assert.fail('must stop'), e => assert.match(e.message, /stopped/));
    assert.equal(h.calls.length, 0);
    assert.equal((await h.run('state()')).stopped, true);
});
test('expired commands never execute', async () => {
    const h = harness();
    await h.activate();
    await assert.rejects(h.run('(async()=>execute({action:"click",tab_id:1,expires_at:0},await state(),generation))()'), /expired/);
    assert.equal(h.calls.length, 0);
});

test('click waits for extension review and does not execute on receipt', async () => {
    const h = harness();
    await h.activate();
    h.context.fetch = async () => ({
        ok: true,
        json: async () => ({
            status: 'connected',
            command: {id: 'cmd1', action: 'click', tab_id: 1, selector: 'button', expires_at: Date.now() / 1000 + 60}
        })
    });
    await h.run('tick()');
    assert.equal(h.calls.length, 0);
    assert.equal(h.run('pending.command.id'), 'cmd1');
    assert.equal(h.run('pending.command.page_url'), 'https://allowed.example/x');
    await h.run('stop()');
    assert.equal(h.run('pending'), null);
});
test('connection loss latches off rather than replaying actions', async () => {
    const h = harness();
    await h.activate();
    h.context.fetch = async () => {
        throw new Error('offline');
    };
    await h.run('tick()');
    assert.equal((await h.run('state()')).stopped, true);
    assert.equal(h.calls.length, 0);
});

test('Stop during pairing wins over a late pairing response', async () => {
    const h = harness();
    await h.activate();
    let resolvePair;
    h.context.fetch = async url => url.endsWith('/pair') ? new Promise(resolve => {
        resolvePair = resolve;
    }) : ({ok: true, json: async () => ({status: 'stopped'})});
    const pairing = h.send({action: 'pair', code: 'example-one-time-code', origins: ['https://allowed.example']});
    await new Promise(resolve => setImmediate(resolve));
    assert.ok(resolvePair);
    await h.send({action: 'stop'});
    resolvePair({ok: true, json: async () => ({token: 'new-token'})});
    assert.match((await pairing).error, /stopped/);
    assert.equal((await h.run('state()')).stopped, true);
});


test('server revocation before the next poll prevents a locally approved click', async () => {
    const h = harness();
    await h.activate();
    h.context.fetch = async url => ({
        ok: true,
        json: async () => url.endsWith('/authorize') ? {status: 'stopped'} : {status: 'connected'}
    });
    await assert.rejects(h.run('(async()=>execute({id:"revoked",action:"click",tab_id:1,selector:"button",expires_at:Date.now()/1000+60},await state(),generation))()'), /no longer authorized/);
    assert.equal(h.calls.length, 0);
});

test('lost server authorization check never reaches Chrome', async () => {
    const h = harness();
    await h.activate();
    h.context.fetch = async () => {
        throw new Error('offline');
    };
    await assert.rejects(h.run('(async()=>execute({id:"offline",action:"navigate",url:"https://allowed.example/new",expires_at:Date.now()/1000+60},await state(),generation))()'), /offline/);
    assert.equal(h.calls.length, 0);
});

test('navigation on the same origin invalidates a reviewed click', async () => {
    const h = harness();
    await h.activate();
    await assert.rejects(h.run('(async()=>execute({id:"changed",action:"click",tab_id:1,selector:"button",page_url:"https://allowed.example/old",expires_at:Date.now()/1000+60},await state(),generation))()'), /reviewed page changed/);
    assert.equal(h.calls.length, 0);
});

test('approved unchanged page executes only after fresh server authorization', async () => {
    const h = harness();
    await h.activate();
    let authorizations = 0;
    h.context.fetch = async url => {
        if (url.endsWith('/authorize')) authorizations++;
        return {ok: true, json: async () => ({status: 'authorized'})};
    };
    const result = await h.run('(async()=>execute({id:"live",action:"click",tab_id:1,selector:"button",page_url:"https://allowed.example/x",expires_at:Date.now()/1000+60},await state(),generation))()');
    assert.equal(result.status, 'ok');
    assert.deepEqual(h.calls, ['script']);
    assert.ok(authorizations >= 2);
});


test('screenshot requires the selected allowed tab and returns viewport pixels only', async () => {
    const h = harness();
    await h.activate();
    const tab = {id: 1, windowId: 9, url: 'https://allowed.example/x', title: 'Fixture', active: true};
    h.chrome.tabs.get = async () => tab;
    h.chrome.tabs.query = async () => [tab];
    h.chrome.tabs.captureVisibleTab = async (window, options) => {
        assert.equal(window, 9);
        assert.equal(options.format, 'jpeg');
        h.calls.push('capture');
        return 'data:image/jpeg;base64,/9j/AA==';
    };
    const result = await h.run('(async()=>execute({id:"shot",action:"screenshot",tab_id:1,page_url:"https://allowed.example/x",expires_at:Date.now()/1000+60},await state(),generation))()');
    assert.equal(result.screenshot_base64, '/9j/AA==');
    assert.equal(result.tab_id, 1);
    assert.deepEqual(h.calls, ['capture']);
});

test('screenshot cannot capture another active tab or an incognito tab', async () => {
    const h = harness();
    await h.activate();
    h.chrome.tabs.get = async () => ({id: 1, windowId: 9, url: 'https://allowed.example/x'});
    h.chrome.tabs.query = async () => [{id: 2, windowId: 9, url: 'https://allowed.example/private'}];
    h.chrome.tabs.captureVisibleTab = async () => {
        h.calls.push('capture');
    };
    await assert.rejects(h.run('(async()=>execute({id:"shot",action:"screenshot",tab_id:1,expires_at:Date.now()/1000+60},await state(),generation))()'), /Select the reviewed tab/);
    assert.equal(h.calls.length, 0);
    h.chrome.tabs.get = async () => ({id: 1, windowId: 9, url: 'https://allowed.example/x', incognito: true});
    await assert.rejects(h.run('(async()=>execute({id:"shot",action:"screenshot",tab_id:1,expires_at:Date.now()/1000+60},await state(),generation))()'), /outside allowed sites/);
});

test('changing active tab during capture discards pixels', async () => {
    const h = harness();
    await h.activate();
    let changed = false;
    const tab = {id: 1, windowId: 9, url: 'https://allowed.example/x'};
    h.chrome.tabs.get = async () => tab;
    h.chrome.tabs.query = async () => changed ? [{...tab, id: 2}] : [tab];
    h.chrome.tabs.captureVisibleTab = async () => {
        changed = true;
        return 'data:image/jpeg;base64,/9j/AA==';
    };
    await assert.rejects(h.run('(async()=>execute({id:"shot",action:"screenshot",tab_id:1,expires_at:Date.now()/1000+60},await state(),generation))()'), /Select the reviewed tab/);
});

test('screenshot receipt asks for local review before capture', async () => {
    const h = harness();
    await h.activate();
    h.context.fetch = async () => ({
        ok: true,
        json: async () => ({
            status: 'connected',
            command: {id: 'shot', action: 'screenshot', tab_id: 1, expires_at: Date.now() / 1000 + 60}
        })
    });
    await h.run('tick()');
    assert.equal(h.run('pending.command.id'), 'shot');
    assert.equal(h.calls.length, 0);
});


test('setup offer opens consent without pairing, and only exact top-level setup pages may offer', async () => {
    const h = harness();
    const sender = {id: 'extension', tab: {id: 7}, frameId: 0, url: 'http://localhost:3000/integrations/local-access'};
    const message = {action: 'connect-offer', code: 'synthetic-setup-code-123456', request_id: 'request-1'};
    assert.equal((await h.send(message, sender)).status, 'awaiting_site_approval');
    assert.equal(h.calls[0].url, 'chrome-extension://extension/connect.html');
    assert.equal((await h.send({action: 'state'})).paired, true); // Existing synthetic session is unchanged.
    assert.equal((await h.send({action: 'state'})).stopped, true);
    const consent = await h.send({action: 'connect-state'});
    assert.equal(consent.site, 'http://localhost:3000');
    assert.equal(consent.code, undefined);
    for (const bad of [{...sender, url: 'https://evil.example/integrations/local-access'}, {
        ...sender,
        url: 'http://localhost:3000/integrations/local-access-evil'
    }, {...sender, frameId: 1}]) {
        assert.equal((await h.send(message, bad)).denied, true);
    }
    assert.equal((await h.send({
        action: 'pair',
        code: message.code,
        origins: ['https://allowed.example']
    }, sender)).denied, true);
});

test('consent requests expire, are single-use, and Stop revokes a prepared offer', async () => {
    const h = harness();
    const sender = {id: 'extension', tab: {id: 7}, frameId: 0, url: 'http://localhost:3000/integrations/local-access'};
    const offer = {action: 'connect-offer', code: 'synthetic-setup-code-123456', request_id: 'request-1'};
    await h.send(offer, sender);
    assert.match((await h.send({
        action: 'connect-approve',
        request_id: 'wrong',
        origins: ['https://allowed.example']
    })).error, /expired/);
    h.context.fetch = async url => ({
        ok: true,
        json: async () => url.endsWith('/pair') ? {token: 'new-synthetic-token'} : {status: 'connected'}
    });
    assert.equal((await h.send({
        action: 'connect-approve',
        request_id: 'request-1',
        origins: ['https://allowed.example']
    })).status, 'paired');
    assert.match((await h.send({
        action: 'connect-approve',
        request_id: 'request-1',
        origins: ['https://allowed.example']
    })).error, /expired/);
    await h.send(offer, sender);
    await h.run('(async()=>{const v=(await chrome.storage.session.get("connectOffer")).connectOffer;v.expires=0;await chrome.storage.session.set({connectOffer:v});})()');
    assert.match((await h.send({action: 'connect-state'})).error, /expired/);
    await h.send(offer, sender);
    await h.send({action: 'stop'});
    assert.match((await h.send({
        action: 'connect-approve',
        request_id: 'request-1',
        origins: ['https://allowed.example']
    })).error, /expired/);
});


test('packaged consent tab can inspect and approve its offer while webpage tabs remain denied', async () => {
    const h = harness();
    const web = {id: 'extension', tab: {id: 7}, frameId: 0, url: 'http://localhost:3000/integrations/local-access'};
    const consent = {id: 'extension', tab: {id: 8}, frameId: 0, url: 'chrome-extension://extension/connect.html'};
    await h.send({action: 'connect-offer', code: 'synthetic-setup-code-123456', request_id: 'request-1'}, web);
    const state = await h.send({action: 'connect-state'}, consent);
    assert.equal(state.status, 'awaiting_site_approval');
    assert.equal(state.request_id, 'request-1');
    assert.equal(state.code, undefined);
    assert.equal(state.token, undefined);
    for (const sender of [web, {...consent, id: 'other-extension'}, {
        ...consent,
        url: 'chrome-extension://other/connect.html'
    }, {...consent, frameId: 1}, {id: 'extension', url: web.url}]) {
        assert.equal((await h.send({action: 'connect-state'}, sender)).denied, true);
    }
    h.context.fetch = async url => ({
        ok: true,
        json: async () => url.endsWith('/pair') ? {token: 'new-synthetic-token'} : {status: 'connected'}
    });
    assert.equal((await h.send({
        action: 'connect-approve',
        request_id: 'request-1',
        origins: ['https://allowed.example']
    }, consent)).status, 'paired');
});
