const $ = (id) => document.getElementById(id);

chrome.storage.local.get({ token: "", port: 47811 }).then(({ token, port }) => {
  $("token").value = token;
  $("port").value = port;
});

$("save").addEventListener("click", async () => {
  const token = $("token").value.trim();
  const port = Number($("port").value) || 47811;
  await chrome.storage.local.set({ token, port });
  try {
    const r = await fetch(`http://127.0.0.1:${port}/ping`, { headers: { "X-Recorder-Token": token } });
    $("status").textContent = r.ok ? "接続OK" : r.status === 403 ? "トークンが違います" : `エラー ${r.status}`;
  } catch (_) {
    $("status").textContent = "Recorderに接続できません（起動していますか？）";
  }
});
