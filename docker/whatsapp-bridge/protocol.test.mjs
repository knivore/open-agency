import test from 'node:test';
import assert from 'node:assert/strict';
import {authorized, selfText, sessionId, token} from './protocol.mjs';

test('Bridge authentication and session paths', () => {
    const key = token('x'.repeat(32));
    assert(authorized('Bearer ' + key, key));
    assert(!authorized('Bearer wrong', key));
    assert(!sessionId('../escape'));
    assert(!sessionId('-'.repeat(36)));
    assert(!sessionId('a'.repeat(36)));
    assert(!sessionId(null));
    assert(sessionId('b1b1b1b1-1111-1111-1111-b1b1b1b1b1b1'));
    assert.throws(() => token('short'));
});
test('Only private self messages can reach Agency', () => {
    const normalize = s => s.replace(':1', '');
    const msg = {key: {fromMe: true, remoteJid: '123@s.whatsapp.net'}, message: {conversation: 'confirm'}};
    assert.equal(selfText(msg, '123:1@s.whatsapp.net', normalize), 'confirm');
    assert.equal(selfText({...msg, key: {...msg.key, fromMe: false}}, '123@s.whatsapp.net', normalize), null);
    assert.equal(selfText(msg, '456@s.whatsapp.net', normalize), null);
});
