// PC Recorder Bridge: ページ内のクリック・入力・送信を記録する。
// パスワード欄・カード番号欄・ワンタイムコード欄の値は送らない（S-01）。
(() => {
  const MAX_TEXT = 200;
  const MAX_VALUE = 2000;

  function send(ev) {
    try {
      chrome.runtime.sendMessage({ __rec: true, ev: { ...ev, ts: Date.now() / 1000, frameUrl: location.href } });
    } catch (_) {
      // 拡張の再読み込み直後など
    }
  }

  function attr(el, name) {
    return (el && el.getAttribute && el.getAttribute(name)) || "";
  }

  function isSensitive(el) {
    if (!el) return false;
    const type = (el.type || attr(el, "type")).toLowerCase();
    const ac = attr(el, "autocomplete").toLowerCase();
    const name = (attr(el, "name") + " " + attr(el, "id")).toLowerCase();
    return (
      type === "password" ||
      ac.includes("password") ||
      ac.startsWith("cc-") ||
      ac === "one-time-code" ||
      /pass(word|wd)?|pwd|secret|otp|cvc|cvv|card.?num/.test(name)
    );
  }

  // 自動化で再現しやすいセレクタ: id → data-testid → name → aria-label → nth-of-type の経路
  function selector(el) {
    if (!(el instanceof Element)) return "";
    if (el.id && document.querySelectorAll(`#${CSS.escape(el.id)}`).length === 1) return `#${CSS.escape(el.id)}`;
    for (const a of ["data-testid", "data-test", "name", "aria-label"]) {
      const v = attr(el, a);
      if (v) {
        const s = `${el.tagName.toLowerCase()}[${a}="${CSS.escape(v)}"]`;
        if (document.querySelectorAll(s).length === 1) return s;
      }
    }
    const parts = [];
    let cur = el;
    for (let depth = 0; cur && cur.nodeType === 1 && depth < 6; depth++) {
      let part = cur.tagName.toLowerCase();
      if (cur.id) {
        parts.unshift(`#${CSS.escape(cur.id)}`);
        break;
      }
      const parent = cur.parentElement;
      if (parent) {
        const same = [...parent.children].filter((c) => c.tagName === cur.tagName);
        if (same.length > 1) part += `:nth-of-type(${same.indexOf(cur) + 1})`;
      }
      parts.unshift(part);
      cur = parent;
    }
    return parts.join(" > ");
  }

  function text(el) {
    const t = el.innerText || attr(el, "aria-label") || attr(el, "title") || attr(el, "placeholder") || "";
    return t.trim().replace(/\s+/g, " ").slice(0, MAX_TEXT);
  }

  function describe(el) {
    const sens = isSensitive(el);
    return {
      tag: el.tagName ? el.tagName.toLowerCase() : "",
      id: el.id || null,
      name: attr(el, "name") || null,
      role: attr(el, "role") || null,
      ariaLabel: attr(el, "aria-label") || null,
      inputType: sens ? "password" : (el.type || null),
      selector: selector(el),
      text: sens ? "" : text(el),
    };
  }

  const CLICKABLE = "a,button,input,select,textarea,label,summary,[role],[contenteditable='true'],[onclick]";

  document.addEventListener(
    "click",
    (e) => {
      const target = e.target instanceof Element ? e.target : null;
      if (!target) return;
      const el = target.closest(CLICKABLE) || target;
      send({ kind: "click", el: describe(el), href: el.href || null, x: e.clientX, y: e.clientY });
    },
    true
  );

  // input/select/textarea の確定値
  document.addEventListener(
    "change",
    (e) => {
      const el = e.target;
      if (!(el instanceof HTMLElement)) return;
      const sens = isSensitive(el);
      let value = null;
      if (!sens) {
        if (el.type === "checkbox" || el.type === "radio") value = el.checked;
        else if ("value" in el) value = String(el.value).slice(0, MAX_VALUE);
      }
      send({ kind: "input", el: describe(el), value, redacted: sens });
    },
    true
  );

  // contenteditable（note のエディタなど）は change が来ないので、フォーカスが外れた時に送る
  document.addEventListener(
    "focusout",
    (e) => {
      const el = e.target;
      if (!(el instanceof HTMLElement) || !el.isContentEditable) return;
      const root = el.closest("[contenteditable='true']") || el;
      send({ kind: "input", el: describe(root), value: root.innerText.slice(0, MAX_VALUE), redacted: false, editable: true });
    },
    true
  );

  document.addEventListener(
    "submit",
    (e) => {
      if (e.target instanceof HTMLElement) send({ kind: "submit", el: describe(e.target) });
    },
    true
  );
})();
