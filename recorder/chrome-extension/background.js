// PC Recorder Bridge: content.js からの通知とタブの遷移を 127.0.0.1 の Recorder に送る。
// Recorder が止まっている間の送信は捨てる（記録側の常駐が前提）。
const DEFAULT_PORT = 47811;

async function settings() {
  return chrome.storage.local.get({ token: "", port: DEFAULT_PORT });
}

// 入力値（フォームの値・編集欄の本文）を Recorder に送ってよいか。
// Recorder の設定 keyboard.record_text に従う。分からない間（起動直後・接続失敗）は送らない。
let valuesAllowed = false;
let policyCheckedAt = 0;

async function refreshPolicy(token, port) {
  if (Date.now() - policyCheckedAt < 5 * 60 * 1000) return;
  policyCheckedAt = Date.now();
  try {
    const r = await fetch(`http://127.0.0.1:${port}/ping`, { headers: { "X-Recorder-Token": token } });
    if (r.ok) valuesAllowed = (await r.json()).record_text === true;
  } catch (_) {
    valuesAllowed = false;
  }
}

function scrub(ev) {
  if (valuesAllowed || ev.kind !== "input") return ev;
  const out = { ...ev, no_text: "disabled" };
  delete out.value;
  if (out.el && typeof out.el === "object") {
    const { text, ...rest } = out.el;
    out.el = rest;
  }
  return out;
}

async function send(ev) {
  const { token, port } = await settings();
  if (!token) return;
  await refreshPolicy(token, port);
  try {
    await fetch(`http://127.0.0.1:${port}/event`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Recorder-Token": token },
      body: JSON.stringify({ ts: Date.now() / 1000, ...scrub(ev) }),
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
