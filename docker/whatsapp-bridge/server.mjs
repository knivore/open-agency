import http from 'node:http';
import {mkdir, readdir, rm} from 'node:fs/promises';
import {join} from 'node:path';
import {createHmac} from 'node:crypto';
import makeWASocket, {
    Browsers,
    DisconnectReason,
    jidNormalizedUser,
    useMultiFileAuthState
} from '@whiskeysockets/baileys';
import QRCode from 'qrcode';
import pino from 'pino';
import {authorized, selfText, sessionId, token} from './protocol.mjs';

const key = token(process.env.WHATSAPP_BRIDGE_SIGNING_SECRET);
const root = process.env.WHATSAPP_SESSION_DIR || '/sessions';
const backend = process.env.AGENCY_BACKEND_URL || 'http://backend:8000';
const sessions = new Map();
const logger = pino({level: 'silent'}); // QR codes and session keys must never enter logs.

async function emit(id, payload) {
    const body = JSON.stringify({installation_id: id, ...payload});
    for (let attempt = 0; attempt < 4; attempt++) {
        const timestamp = String(Math.floor(Date.now() / 1000));
        const signature = createHmac('sha256', key).update(timestamp + '.' + body).digest('hex');
        try {
            const response = await fetch(backend + '/integrations/connectors/personal-whatsapp/events', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'x-agency-bridge-timestamp': timestamp,
                    'x-agency-bridge-signature': signature
                },
                body,
                signal: AbortSignal.timeout(15000),
            });
            if (response.ok) return;
        } catch { /* Retry a transient backend outage without logging private data. */
        }
        await new Promise(resolve => setTimeout(resolve, (attempt + 1) * 1000));
    }
    console.error('WhatsApp callback delivery failed; confirmation can be retried.');
}

async function start(id) {
    const prior = sessions.get(id);
    if (prior && ['starting', 'qr', 'connected'].includes(prior.status)) return prior;
    const current = {status: 'starting', qr: null, account_id: null, socket: null, stopped: false};
    sessions.set(id, current);
    const folder = join(root, id);
    let state, saveCreds, sock;
    try {
        // Include filesystem failures in recovery so a retry never stays "starting".
        // A logged-out device must receive fresh keys and a new QR on retry.
        if (prior?.status === 'relink_required') await rm(folder, {recursive: true, force: true});
        await mkdir(folder, {recursive: true, mode: 0o700});
        ({state, saveCreds} = await useMultiFileAuthState(folder));
        sock = makeWASocket({
            auth: state,
            logger,
            browser: Browsers.ubuntu('Chrome'),
            markOnlineOnConnect: false,
            syncFullHistory: false
        });
    } catch (error) {
        current.status = 'unavailable';
        throw error;
    }
    current.socket = sock;
    sock.ev.on('creds.update', saveCreds);
    sock.ev.on('connection.update', async update => {
        if (sessions.get(id) !== current || current.stopped) return;
        if (update.qr) {
            current.status = 'qr';
            current.qr = await QRCode.toDataURL(update.qr, {margin: 2, width: 280});
        }
        if (update.connection === 'open') {
            current.status = 'connected';
            current.qr = null;
            current.account_id = jidNormalizedUser(sock.user.id);
            await emit(id, {event: 'connected', account_id: current.account_id});
        }
        if (update.connection === 'close') {
            current.qr = null;
            const loggedOut = update.lastDisconnect?.error?.output?.statusCode === DisconnectReason.loggedOut;
            current.status = loggedOut ? 'relink_required' : 'disconnected';
            if (!loggedOut) setTimeout(() => {
                if (sessions.get(id) === current && !current.stopped) start(id).catch(() => {
                    current.status = 'unavailable';
                });
            }, 3000);
        }
    });
    sock.ev.on('messages.upsert', async ({messages, type}) => {
        if (type !== 'notify' || current.status !== 'connected') return;
        for (const message of messages) {
            const text = selfText(message, current.account_id, jidNormalizedUser);
            if (text) await emit(id, {account_id: current.account_id, message_id: message.key.id, text});
        }
    });
    return current;
}

function publicState(current) {
    return current ? {
        status: current.status,
        qr_data_url: current.qr,
        account_id: current.account_id
    } : {status: 'not_started'};
}

async function send(id, text) {
    const current = sessions.get(id);
    if (current?.status !== 'connected') throw new Error('Link WhatsApp first');
    if (typeof text !== 'string' || !text.trim() || text.length > 4096) throw new Error('A message of 1 to 4096 characters is required');
    const message = await current.socket.sendMessage(current.account_id, {text});
    return {ok: true, message_id: message.key.id};
}

const tools = [
    {
        name: 'connection_status',
        description: 'Inspect this managed personal WhatsApp session; QR handoff is available only in Agency setup.',
        inputSchema: {type: 'object', properties: {}, additionalProperties: false}
    },
    {
        name: 'send_self_message',
        description: 'Send an approved notification to the linked account itself. No third-party recipients.',
        inputSchema: {
            type: 'object',
            properties: {text: {type: 'string', maxLength: 4096}},
            required: ['text'],
            additionalProperties: false
        }
    },
];

async function mcp(id, payload) {
    let result;
    if (payload.method === 'initialize') result = {
        protocolVersion: payload.params?.protocolVersion || '2024-11-05',
        capabilities: {tools: {}},
        serverInfo: {name: 'open-agency-whatsapp-personal', version: '1.0.0'}
    };
    else if (payload.method === 'tools/list') result = {tools};
    else if (payload.method === 'tools/call') {
        const name = payload.params?.name;
        let value;
        if (name === 'connection_status') {
            const state = publicState(sessions.get(id));
            delete state.qr_data_url;
            value = state;
        } else if (name === 'send_self_message') value = await send(id, payload.params.arguments?.text);
        else throw new Error('Unknown MCP tool');
        result = {content: [{type: 'text', text: JSON.stringify(value)}], isError: false};
    } else if (payload.method?.startsWith('notifications/')) return null;
    else return {jsonrpc: '2.0', id: payload.id, error: {code: -32601, message: 'Method not found'}};
    return {jsonrpc: '2.0', id: payload.id, result};
}

const server = http.createServer(async (req, res) => {
    const reply = (status, payload) => {
        res.writeHead(status, {'Content-Type': 'application/json', 'Cache-Control': 'no-store'});
        res.end(JSON.stringify(payload));
    };
    if (req.url === '/health') return reply(200, {ok: true});
    if (!authorized(req.headers.authorization, key)) return reply(401, {error: 'Unauthorized'});
    const match = /^\/sessions\/([^/]+)(?:\/(start|send|mcp))?$/.exec(req.url || '');
    if (!match || !sessionId(match[1])) return reply(404, {error: 'Not found'});
    const [, id, action] = match;
    try {
        let raw = '';
        for await(const chunk of req) {
            raw += chunk;
            if (raw.length > 32768) return reply(413, {error: 'Too large'});
        }
        const payload = raw ? JSON.parse(raw) : {};
        if (req.method === 'POST' && action === 'start') return reply(200, publicState(await start(id)));
        if (req.method === 'GET' && !action) return reply(200, publicState(sessions.get(id)));
        if (req.method === 'POST' && action === 'send') return reply(200, await send(id, payload.text));
        if (req.method === 'POST' && action === 'mcp') {
            const response = await mcp(id, payload);
            return reply(response ? 200 : 202, response);
        }
        if (req.method === 'DELETE' && !action) {
            const current = sessions.get(id);
            if (current) {
                current.stopped = true;
                await current.socket?.logout().catch(() => {
                });
                current.socket?.end();
                sessions.delete(id);
            }
            await rm(join(root, id), {recursive: true, force: true});
            return reply(200, {ok: true});
        }
        reply(405, {error: 'Method not allowed'});
    } catch {
        reply(400, {error: 'WhatsApp operation failed. Check connection and retry.'});
    }
});
await mkdir(root, {recursive: true, mode: 0o700});
// Restore only durable session directories; browser/model arguments cannot select paths.
for (const id of await readdir(root)) if (sessionId(id)) start(id).catch(() => {
});
server.listen(8020, '0.0.0.0');
