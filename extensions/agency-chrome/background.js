const endpoint = "http://127.0.0.1:8000/desktop-browser/extension";
let busy = false;
let generation = 0;
let pending = null;
let timer;
const state = async () => (await chrome.storage.session.get("bridge")).bridge || {stopped: true};

async function api(path, body, token) {
    const response = await fetch(endpoint + path, {
        method: "POST",
        headers: {"Content-Type": "application/json", ...(token ? {Authorization: "Bearer " + token} : {})},
        body: JSON.stringify(body || {}),
        signal: AbortSignal.timeout(5000)
    });
    if (!response.ok) throw new Error("Agency connection failed (" + response.status + "). Pair again if it expired.");
    return response.json();
}

function allowed(url, origins) {
    try {
        return origins.includes(new URL(url).origin);
    } catch {
        return false;
    }
}

async function badge(text) {
    await chrome.action.setBadgeText({text});
}

async function stop() {
    generation++;
    const s = await state();
    await chrome.storage.session.set({bridge: {...s, stopped: true}});
    pending = null;
    await chrome.storage.session.set({connectOffer: null});
    await badge("STOP");
    if (s.token) api("/stop", {}, s.token).catch(() => {
    });
}

async function execute(command, s, epoch) {
    const check = async () => {
        if (epoch !== generation || (await state()).stopped || Date.now() / 1000 >= command.expires_at) throw new Error("Command stopped or expired.");
        // A popup approval can race with server Stop before the next polling tick.
        const permission = await api("/authorize", {command_id: command.id}, s.token);
        if (permission.status !== "authorized") throw new Error("Command is no longer authorized. Read again before retrying.");
        if (epoch !== generation || (await state()).stopped || Date.now() / 1000 >= command.expires_at) throw new Error("Command stopped or expired.");
    };
    await check();
    if (command.action === "tabs") {
        const tabs = await chrome.tabs.query({});
        return {
            status: "ok",
            tabs: tabs.filter(t => !t.incognito && allowed(t.url, s.origins)).map(t => ({
                tab_id: t.id,
                window_id: t.windowId,
                title: t.title,
                url: t.url,
                active: t.active
            }))
        };
    }
    if (command.action === "navigate") {
        if (!allowed(command.url, s.origins)) throw new Error("Destination site is not allowed. Change site access in the extension.");
        if (command.tab_id !== undefined) {
            const tab = await chrome.tabs.get(command.tab_id);
            if (tab.incognito || !allowed(tab.url, s.origins)) throw new Error("Tab is outside allowed sites.");
        }
        await check();
        const tab = command.tab_id === undefined ? await chrome.tabs.create({url: command.url}) : await chrome.tabs.update(command.tab_id, {url: command.url});
        return {
            status: "navigation_started",
            tab_id: tab.id,
            message: "Read the tab to verify the destination after loading."
        };
    }
    const tab = await chrome.tabs.get(command.tab_id);
    if (command.page_url && tab.url !== command.page_url) throw new Error("The reviewed page changed. Read again and request a new action.");
    if (tab.incognito || !allowed(tab.url, s.origins)) throw new Error("Tab is outside allowed sites.");
    await check();
    if (command.action === "screenshot") {
        const selected = async () => {
            const active = await chrome.tabs.query({active: true, windowId: tab.windowId});
            if (active.length !== 1 || active[0].id !== tab.id || active[0].url !== tab.url || active[0].incognito || !allowed(active[0].url, s.origins)) throw new Error("Select the reviewed tab before allowing its screenshot.");
        };
        await selected();
        await check();
        const image = await chrome.tabs.captureVisibleTab(tab.windowId, {format: "jpeg", quality: 60});
        await selected();
        await check();
        if (!image.startsWith("data:image/jpeg;base64,") || image.length > 2800023) throw new Error("Browser snapshot is too large or invalid.");
        return {status: "ok", tab_id: tab.id, url: tab.url, title: tab.title, screenshot_base64: image.split(",")[1]};
    }
    const results = await chrome.scripting.executeScript({
        target: {tabId: tab.id},
        func: pageAction,
        args: [command, s.origins, tab.url]
    });
    await check();
    return results[0]?.result || {status: "error", message: "No page result."};
}

function pageAction(command, origins, expectedUrl) {
    if (!origins.includes(location.origin) || location.href !== expectedUrl || Date.now() / 1000 >= command.expires_at) return {
        status: "blocked",
        message: "Page changed or command expired. Read it again."
    };
    const visible = el => el.getClientRects().length && getComputedStyle(el).visibility !== "hidden";

    function selector(el) {
        const parts = [];
        while (el && el.nodeType === 1) {
            const tag = el.tagName.toLowerCase();
            const siblings = el.parentElement ? [...el.parentElement.children].filter(x => x.tagName === el.tagName) : [el];
            parts.unshift(tag + ":nth-of-type(" + (siblings.indexOf(el) + 1) + ")");
            el = el.parentElement;
        }
        return parts.join(" > ");
    }

    if (command.action === "read") return {
        status: "ok",
        url: location.href,
        title: document.title,
        text: document.body.innerText.slice(0, 20000),
        elements: [...document.querySelectorAll("a,button,input,textarea,select,[role=button]")].filter(visible).slice(0, 100).map(el => ({
            selector: selector(el),
            tag: el.tagName.toLowerCase(),
            type: el.getAttribute("type"),
            label: (el.getAttribute("aria-label") || el.innerText || el.getAttribute("placeholder") || "").slice(0, 160)
        }))
    };
    const matches = document.querySelectorAll(command.selector);
    if (matches.length !== 1 || !visible(matches[0])) return {
        status: "blocked",
        message: "Target is missing, ambiguous or hidden. Read the page again."
    };
    const el = matches[0];
    if (command.action === "click") {
        el.click();
        return {status: "ok", message: "Click dispatched; read the page to verify its effect."};
    }
    if (command.action === "type") {
        if (!(el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement) || el.disabled || el.readOnly || el.type === "password" || /password|one-time-code|cc-/.test(el.autocomplete)) return {
            status: "blocked",
            message: "This field requires manual entry or is not editable."
        };
        const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
        Object.getOwnPropertyDescriptor(proto, "value").set.call(el, command.text || "");
        el.dispatchEvent(new Event("input", {bubbles: true}));
        el.dispatchEvent(new Event("change", {bubbles: true}));
        return {status: "ok", message: "Text entered; no form submission was requested."};
    }
    return {status: "error", message: "Unsupported action."};
}

async function complete(command, s, epoch) {
    let result;
    try {
        result = await execute(command, s, epoch);
    } catch (error) {
        result = {status: "error", message: error.message};
    }
    if (epoch !== generation || (await state()).stopped) return;
    await api("/result", {command_id: command.id, result}, s.token);
}

async function tick() {
    if (busy) return;
    busy = true;
    try {
        const s = await state();
        if (!s.token || s.stopped) return;
        const epoch = generation;
        const response = await api("/poll", {}, s.token);
        if (epoch !== generation || (await state()).stopped) return;
        if (response.status === "stopped") {
            await stop();
            return;
        }
        if (pending && Date.now() / 1000 >= pending.command.expires_at) {
            pending = null;
            await badge("ON");
        }
        if (response.command) {
            if (["click", "type", "screenshot"].includes(response.command.action)) {
                const tab = await chrome.tabs.get(response.command.tab_id);
                pending = {command: {...response.command, page_url: tab.url, page_title: tab.title}, s, epoch};
                await badge("ASK");
            } else await complete(response.command, s, epoch);
        }
    } catch (error) {
        // A lost connection always latches off. Never replay uncertain commands.
        await stop();
    } finally {
        busy = false;
        clearTimeout(timer);
        timer = setTimeout(tick, 1000);
    }
}

async function pairChrome(code, origins, expectedGeneration = generation) {
    if (expectedGeneration !== generation) throw new Error("Pairing was stopped. Start again in Agency.");
    const pairingEpoch = expectedGeneration + 1;
    await stop();
    if (pairingEpoch !== generation) throw new Error("Pairing was stopped. Start again in Agency.");
    if (!Array.isArray(origins) || !origins.length || origins.length > 20 || origins.some(o => {
        try {
            const u = new URL(o);
            return !["http:", "https:"].includes(u.protocol) || u.origin !== o || u.username || u.password;
        } catch {
            return true;
        }
    })) throw new Error("Enter exact HTTP(S) site origins.");
    if (!await chrome.permissions.contains({origins: origins.map(o => o + "/*")})) throw new Error("Site access has not been granted.");
    const paired = await api("/pair", {code: code});
    if (pairingEpoch !== generation) throw new Error("Pairing was stopped. Request a new code.");
    await chrome.storage.session.set({bridge: {token: paired.token, origins, stopped: false}});
    if (pairingEpoch !== generation) {
        await stop();
        throw new Error("Pairing was stopped.");
    }
    await badge("ON");
    tick();
    return {status: "paired"};
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
    if (sender.id !== chrome.runtime.id) return false;
    // Extension approval pages opened as tabs also have sender.tab. Identify
    // packaged UI by its browser-supplied URL, not by the absence of a tab.
    const ownPage = [chrome.runtime.getURL("connect.html"), chrome.runtime.getURL("popup.html")].includes(sender.url) &&
        (sender.frameId === undefined || sender.frameId === 0);
    if (!ownPage) {
        if (!sender.tab) return false;
        // A setup content script may only open a local consent page. It cannot pair,
        // stop, inspect state or authorize a browser command.
        let url;
        try {
            url = new URL(sender.url);
        } catch {
            return false;
        }
        if (sender.frameId !== 0 || !["http://localhost:3000", "http://127.0.0.1:3000"].includes(url.origin) ||
            url.pathname !== "/integrations/local-access" || message.action !== "connect-offer") return false;
        (async () => {
            if (typeof message.code !== "string" || !/^[A-Za-z0-9_-]{20,100}$/.test(message.code) ||
                typeof message.request_id !== "string" || !/^[A-Za-z0-9_-]{1,100}$/.test(message.request_id)) throw new Error("Invalid connection request.");
            await chrome.storage.session.set({
                connectOffer: {
                    code: message.code,
                    request_id: message.request_id,
                    site: url.origin,
                    generation,
                    expires: Date.now() + 300000
                }
            });
            await chrome.tabs.create({url: chrome.runtime.getURL("connect.html")});
            return {status: "awaiting_site_approval"};
        })().then(reply, () => reply({error: "Could not prepare Chrome approval. Try again."}));
        return true;
    }
    (async () => {
        if (message.action === "stop") {
            await stop();
            return {status: "stopped"};
        }
        if (message.action === "state") {
            const s = await state();
            return {stopped: s.stopped, paired: !!s.token, origins: s.origins || [], pending: pending?.command || null};
        }
        if (message.action === "connect-state") {
            const offer = (await chrome.storage.session.get("connectOffer")).connectOffer;
            if (!offer || offer.generation !== generation || offer.expires <= Date.now()) throw new Error("Connection request expired. Click Connect Chrome in Agency again.");
            return {status: "awaiting_site_approval", site: offer.site, request_id: offer.request_id};
        }
        if (message.action === "connect-cancel") {
            await chrome.storage.session.set({connectOffer: null});
            return {status: "cancelled"};
        }
        if (message.action === "connect-approve") {
            const offer = (await chrome.storage.session.get("connectOffer")).connectOffer;
            if (!offer || offer.generation !== generation || offer.request_id !== message.request_id || offer.expires <= Date.now()) throw new Error("Connection request expired. Start again in Agency.");
            await chrome.storage.session.set({connectOffer: null});
            return pairChrome(offer.code, message.origins, offer.generation);
        }
        if (message.action === "pair") return pairChrome(message.code, message.origins);
        if (message.action === "approve") {
            const current = pending;
            pending = null;
            if (!current || current.command.id !== message.command_id) throw new Error("No matching pending command.");
            await complete(current.command, current.s, current.epoch);
            await badge((await state()).stopped ? "STOP" : "ON");
            return {status: "completed"};
        }
        if (message.action === "reject") {
            const current = pending;
            pending = null;
            if (current) await api("/result", {
                command_id: current.command.id,
                result: {status: "rejected", message: "User rejected this action."}
            }, current.s.token);
            await badge("ON");
            return {status: "rejected"};
        }
        throw new Error("Unknown extension action.");
    })().then(reply, error => reply({error: error.message}));
    return true;
});
chrome.alarms.create("agency-browser", {periodInMinutes: 0.5});
chrome.alarms.onAlarm.addListener(() => tick());
chrome.permissions.onRemoved.addListener(() => stop());
tick();
