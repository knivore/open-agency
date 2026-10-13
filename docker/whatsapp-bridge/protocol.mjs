import {createHash, timingSafeEqual} from 'node:crypto';

export const sessionId = value => typeof value === 'string' && /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/.test(value);

export function token(secret) {
    if (!secret || secret.length < 32) throw new Error('Bridge signing secret needs at least 32 characters');
    return createHash('sha256').update('open-agency-whatsapp-bridge:' + secret).digest('hex');
}

export function authorized(header, expected) {
    const actual = Buffer.from(header || '');
    const target = Buffer.from('Bearer ' + expected);
    return actual.length === target.length && timingSafeEqual(actual, target);
}

export function selfText(message, ownJid, normalize) {
    const remote = normalize(message.key?.remoteJid || '');
    if (!message.key?.fromMe || remote !== normalize(ownJid || '')) return null;
    const text = message.message?.conversation || message.message?.extendedTextMessage?.text;
    return typeof text === 'string' && text.length <= 4096 ? text : null;
}
