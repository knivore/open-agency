const $ = id => document.getElementById(id);
let request;

async function send(message) {
    const result = await chrome.runtime.sendMessage(message);
    if (!result || typeof result !== "object") throw new Error("The extension did not respond. Reload the Agency extension, close this tab and start Connect Chrome in Agency again.");
    if (result.error) throw new Error(result.error);
    return result;
}

// Permission requests stay directly inside a human click, before any await.
$("connect").onclick = async () => {
    let approvalSent = false;
    try {
        const origins = [...new Set($("origins").value.split(/\s+/).filter(Boolean).map(raw => {
            const u = new URL(raw);
            if (!["http:", "https:"].includes(u.protocol) || u.username || u.password || u.pathname !== "/" || u.search || u.hash) throw new Error("Enter exact site origins without paths.");
            return u.origin;
        }))];
        if (!request || !origins.length || origins.length > 20) throw new Error("Choose between one and twenty sites.");
        const permission = chrome.permissions.request({origins: origins.map(o => o + "/*")});
        $("connect").disabled = true;
        if (!await permission) throw new Error("Site permission was declined. No connection was created.");
        approvalSent = true;
        const result = await send({action: "connect-approve", request_id: request.request_id, origins});
        if (result.status !== "paired") throw new Error("Chrome did not confirm pairing. Check connection status in Agency and start again if needed.");
        $("message").textContent = "Connected. Return to Agency; its connection status will update automatically.";
        $("cancel").textContent = "Close";
    } catch (e) {
        $("message").textContent = e.message;
        $("connect").disabled = approvalSent || !request;
    }
};
$("cancel").onclick = async () => {
    try {
        await send({action: "connect-cancel"});
        window.close();
    } catch (error) {
        $("message").textContent = error.message + " Use Stop connection in Agency to cancel this request.";
    }
};
send({action: "connect-state"}).then(result => {
    if (result.status !== "awaiting_site_approval" || typeof result.site !== "string" || typeof result.request_id !== "string") {
        $("message").textContent = "The connection request is unavailable. Start Connect Chrome in Agency again.";
        return;
    }
    request = result;
    $("request").textContent = "Connection requested by " + result.site + ". Choose the sites you want to allow.";
    $("origins").value = result.site;
    $("connect").disabled = false;
}, error => {
    $("message").textContent = error.message;
});
