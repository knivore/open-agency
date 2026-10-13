// This bridge exposes setup only, never commands, tokens, or selected-tab data.
// Load on the Agency origin so Next.js navigation can reach setup without a reload.
// Check the current path on every message; other pages cannot use the bridge.
if (window === window.top) {
    window.addEventListener("message", async (event) => {
        const m = event.data;
        if (location.pathname !== "/integrations/local-access" ||
            event.source !== window || event.origin !== location.origin || !m ||
            m.source !== "agency-connect-page" || !["detect", "connect"].includes(m.action) ||
            typeof m.request_id !== "string" || m.request_id.length > 100) return;
        try {
            const result = m.action === "detect" ? {
                    status: "available",
                    version: chrome.runtime.getManifest().version
                } :
                await chrome.runtime.sendMessage({action: "connect-offer", code: m.code, request_id: m.request_id});
            window.postMessage({
                source: "agency-connect-extension",
                request_id: m.request_id, ...result
            }, location.origin);
        } catch {
            window.postMessage({
                source: "agency-connect-extension",
                request_id: m.request_id,
                error: "Open or update the Agency extension, then try again."
            }, location.origin);
        }
    });
}
