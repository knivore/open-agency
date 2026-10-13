/** Agency owns the context; Microsoft MCP supplies the browser tool protocol.
 * A separate process/context per retained session preserves owner isolation.
 * Network callbacks go to Agency's Python policy before any request proceeds.
 */
import fs from 'node:fs/promises';
import {chromium} from 'playwright';
import {createConnection} from '@playwright/mcp';
import {StdioServerTransport} from '@modelcontextprotocol/sdk/server/stdio.js';
import {z} from 'zod';

const config = JSON.parse(await fs.readFile(process.argv[2], 'utf8'));
await fs.unlink(process.argv[2]); // credentials never become persistent config artifacts
let browser;
let context;
let closing = false;
let lastStatus = null;
let lastHeaders = {};
let server;
const resultSchema = z.object({allowed: z.boolean()});

async function permitted(url) {
    if (/^(data:|blob:|about:)/.test(url)) return true;
    try {
        const result = await server.request({method: 'agency/validate-url', params: {url}}, resultSchema);
        return result.allowed;
    } catch {
        return false;
    }
}

async function getContext() {
    if (context) return context;
    browser = await chromium.launch(config.launch);
    context = await browser.newContext(config.context);
    // Service workers can bypass request routing. Disable them in context options.
    await context.route('**/*', async route => {
        if (await permitted(route.request().url())) await route.continue();
        else await route.abort('blockedbyclient');
    });
    await context.routeWebSocket('**/*', async route => {
        const url = route.url().replace(/^ws:/, 'http:').replace(/^wss:/, 'https:');
        if (await permitted(url)) route.connectToServer();
        else route.close();
    });
    context.on('page', page => {
        page.on('download', download => download.cancel().catch(() => {
        }));
        page.on('response', response => {
            if (response.request().resourceType() === 'document' && response.frame() === page.mainFrame()) {
                lastStatus = response.status();
                lastHeaders = response.headers();
            }
        });
    });
    if (config.traceMode !== 'off') await context.tracing.start({screenshots: true, snapshots: true, sources: false});
    return context;
}

async function close(failed = false) {
    if (closing) return;
    closing = true;
    if (context) {
        if (config.traceMode === 'on' || (config.traceMode === 'retain-on-failure' && failed))
            await context.tracing.stop({path: config.tracePath}).catch(() => {
            });
        else if (config.traceMode !== 'off') await context.tracing.stop().catch(() => {
        });
        await context.close().catch(() => {
        });
    }
    await browser?.close().catch(() => {
    });
}

server = await createConnection({
    capabilities: ['core', 'devtools', 'vision'], webmcp: false,
    outputDir: config.outputDir, timeouts: {action: 5000, navigation: 45000},
    imageResponses: 'allow', snapshot: {mode: 'none'}
}, getContext);
// These private methods carry lifecycle/evidence, never model-provided code.
server.setRequestHandler(z.object({method: z.literal('agency/state')}), async () => ({lastStatus, lastHeaders}));
server.setRequestHandler(z.object({
    method: z.literal('agency/close'),
    params: z.object({failed: z.boolean()})
}), async request => {
    await close(request.params.failed);
    return {closed: true};
});
process.on('SIGTERM', async () => {
    await close(true);
    process.exit(0);
});
await server.connect(new StdioServerTransport());
