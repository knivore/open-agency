const $ = id => document.getElementById(id);
let pendingId;

async function send(message) {
    const result = await chrome.runtime.sendMessage(message);
    if (!result || typeof result !== "object") throw new Error("The extension did not respond. Reload it and try again.");
    if (result.error) throw new Error(result.error);
    return result;
}

async function refresh() {
    const s = await send({action: "state"});
    $("status").textContent = s.stopped ? "Stopped — Agency cannot control Chrome." : "Connected — selected sites only.";
    $("review").hidden = !s.pending;
    pendingId = s.pending?.id;
    $("preview").textContent = s.pending ? JSON.stringify(s.pending, null, 2) : "";
    if (!$("origins").value && s.origins.length) $("origins").value = s.origins.join("\n");
}

function handler(id, fn) {
    $(id).onclick = async () => {
        try {
            await fn();
            $("message").textContent = "Done";
            await refresh();
        } catch (e) {
            $("message").textContent = e.message;
        }
    };
}

handler("stop", () => send({action: "stop"}));
handler("approve", () => send({action: "approve", command_id: pendingId}));
handler("reject", () => send({action: "reject"}));
handler("pair", async () => {
    const origins = $("origins").value.split(/\s+/).filter(Boolean).map(raw => {
        const u = new URL(raw);
        if (!["http:", "https:"].includes(u.protocol) || u.username || u.password || u.pathname !== "/" || u.search || u.hash) throw new Error("Use site origins such as https://github.com, without paths.");
        return u.origin;
    });
    if (!origins.length) throw new Error("Choose at least one site.");
    const granted = await chrome.permissions.request({origins: origins.map(o => o + "/*")});
    if (!granted) throw new Error("Site access was not granted.");
    await send({action: "pair", code: $("code").value.trim(), origins});
    $("code").value = "";
});
refresh().catch(error => {
    $("message").textContent = error.message;
});
setInterval(() => refresh().catch(() => {
}), 1000);
