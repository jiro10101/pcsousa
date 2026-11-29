// PC Recorder Bridge: content.js からの通知とタブの遷移を 127.0.0.1 の Recorder に送る。
// Recorder が止まっている間の送信は捨てる（記録側の常駐が前提）。
const DEFAULT_PORT = 47811;

async function settings() {
  return chrome.storage.local.get({ token: "", port: DEFAULT_PORT });
}

async function send(ev) {
  const { token, port } = await settings();
  if (!token) return;
  try {
    await fetch(`http://127.0.0.1:${port}/event`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Recorder-Token": token },
      body: JSON.stringify({ ts: Date.now() / 1000, ...ev }),
    });
  } catch (_) {
    // Recorder 未起動
  }
}

function isWeb(url) {
  return typeof url === "string" && /^https?:/.test(url);
}

// ページ遷移（SPA の URL 変更も含む）
const lastUrl = new Map();
chrome.tabs.onUpdated.addListener((tabId, info, tab) => {
  const url = info.url || (info.status === "complete" ? tab.url : null);
  if (!isWeb(url) || lastUrl.get(tabId) === url) return;
  lastUrl.set(tabId, url);
  send({ kind: "nav", tabId, url, title: tab.title });
});
chrome.tabs.onRemoved.addListener((tabId) => lastUrl.delete(tabId));

// タブ切替
chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  try {
    const tab = await chrome.tabs.get(tabId);
    send({ kind: "tab_activated", tabId, url: tab.url, title: tab.title });
  } catch (_) {}
});

// ウィンドウ切替（別の Chrome ウィンドウにフォーカスが移った時の URL 追跡）
chrome.windows.onFocusChanged.addListener(async (windowId) => {
  if (windowId === chrome.windows.WINDOW_ID_NONE) return;
  try {
    const [tab] = await chrome.tabs.query({ active: true, windowId });
    if (tab) send({ kind: "focus", tabId: tab.id, url: tab.url, title: tab.title });
  } catch (_) {}
});

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (!msg || !msg.__rec || !sender.tab) return;
  send({ ...msg.ev, tabId: sender.tab.id, url: sender.tab.url, title: sender.tab.title });
});
