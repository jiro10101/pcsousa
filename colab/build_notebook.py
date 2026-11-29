"""colab/pcsousa_colab.ipynb を生成する。ノートブックを直す時はこのファイルを直して

  python colab/build_notebook.py colab/pcsousa_colab.ipynb

を実行する（ipynb を直接編集しない）。
"""
import json
import sys

cells = []


def md(src):
    cells.append({"cell_type": "markdown", "metadata": {}, "source": src.strip("\n").splitlines(True)})


def code(src, title=None):
    meta = {"cellView": "form"} if "@param" in src or "@title" in src else {}
    cells.append({"cell_type": "code", "metadata": meta, "execution_count": None, "outputs": [],
                  "source": src.strip("\n").splitlines(True)})


md("""
# pcsousa 週次解析（Colab 版）

Windows の記録アプリ（pcsousa recorder）が Google ドライブに書き出した操作記録を、
この Colab の中で動かすローカル LLM で解析し、**「繰り返している作業」と「自動化・改善の提案」**のレポートを作ります。

- 記録とレポートは**あなたの Google ドライブ**にだけ置かれます。LLM もこの Colab セッションの中で動くので、外部の AI サービスには送りません。
- **GPU が必要です。** メニューの「ランタイム」→「ランタイムのタイプを変更」で **T4 GPU** を選んでから、上のセルから順に実行してください。
- 記録がまだない場合は、①で `USE_SAMPLE` にチェックを入れると、架空の 1 週間分のデータで試せます。

| 所要時間の目安（T4） | |
|---|---|
| ③ llama.cpp の準備 | 初回 10〜15 分（2 回目以降はドライブから復元して数秒） |
| ④ モデルのダウンロードと起動 | 3〜10 分 |
| ⑥ 解析 | データ量しだいで 30 分〜4 時間 |

途中で切断されても、もう一度上から実行すれば、済んだ問い合わせは保存済みの結果を使って続きから進みます。
""")

code(r'''
#@title ① 設定
#@markdown 記録アプリの `export.out_dir` に指定したドライブのフォルダ（マイドライブからの相対パス）。この下の `incoming/` に記録が届きます。
DRIVE_FOLDER = "pcsousa"  #@param {type:"string"}
#@markdown 使うモデル（Hugging Face の GGUF。画像対応モデルなら画面の説明もします）
MODEL = "Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M"  #@param ["Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M", "ggml-org/Qwen2.5-VL-7B-Instruct-GGUF:Q4_K_M", "ggml-org/gemma-3-12b-it-GGUF:Q4_K_M", "ggml-org/gemma-3-4b-it-GGUF:Q4_K_M"] {allow-input: true}
#@markdown 解析する週の最終日（YYYY-MM-DD）。空なら昨日までの 7 日間
END_DATE = ""  #@param {type:"string"}
#@markdown 1 週間あたりに画面（スクリーンショット）を説明させる枚数の上限。0 で画像解析なし
MAX_IMAGES = 200  #@param {type:"integer"}
#@markdown 解析全体の時間の上限（分）。超えたら打ち切って、それまでの結果でレポートを作ります
TIME_LIMIT_MIN = 240  #@param {type:"integer"}
#@markdown LLM のコンテキスト長（T4 で 8B 前後のモデルなら 32768 まで）
CTX = 32768  #@param {type:"integer"}
#@markdown 架空のサンプルデータで試す
USE_SAMPLE = False  #@param {type:"boolean"}
#@markdown モデルをドライブにも保存して、次回のダウンロードを省く（ドライブの空きを 5〜8GB 使います）
CACHE_MODEL_IN_DRIVE = False  #@param {type:"boolean"}
#@markdown llama.cpp を作り直す（モデルが読み込めない時など）
REBUILD_LLAMA = False  #@param {type:"boolean"}

REPO_URL = "https://github.com/jiro10101/pcsousa"
LLAMA_CPP_REF = "master"
PORT = 8080
''')

code(r'''
#@title ② GPU の確認とドライブの接続
import os, pathlib, subprocess, sys

def run(cmd, **kw):
    """コマンドを実行して出力をそのまま表示する。失敗したら止める。"""
    print("$", cmd)
    p = subprocess.run(cmd, shell=True, text=True, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"失敗しました（終了コード {p.returncode}）: {cmd}")

gpu = subprocess.run("nvidia-smi --query-gpu=name,memory.total --format=csv,noheader", shell=True,
                     capture_output=True, text=True)
if gpu.returncode != 0:
    raise SystemExit("GPU が見つかりません。「ランタイム」→「ランタイムのタイプを変更」で T4 GPU を選んで、もう一度実行してください。")
print("GPU:", gpu.stdout.strip())

from google.colab import drive
drive.mount("/content/drive")
DRIVE = pathlib.Path("/content/drive/MyDrive") / DRIVE_FOLDER
for sub in ("incoming", "cache"):
    (DRIVE / sub).mkdir(parents=True, exist_ok=True)
n_in = len(list((DRIVE / "incoming").glob("*.tar.gz")))
print(f"データの場所: {DRIVE}（incoming/ に未取り込みの記録 {n_in} 件）")
''')

code(r'''
#@title ③ プログラムと llama.cpp の準備
import shutil

CODE = pathlib.Path("/content/pcsousa")
if (CODE / ".git").exists():
    run(f"git -C {CODE} pull -q")
else:
    url = REPO_URL
    try:  # リポジトリが非公開の間は、Colab のシークレットに GITHUB_TOKEN を入れておけば取得できる
        from google.colab import userdata
        token = userdata.get("GITHUB_TOKEN")
        url = REPO_URL.replace("https://", f"https://x-access-token:{token}@")
    except Exception:
        pass
    run(f"git clone -q --depth 1 {url} {CODE}")
ANALYZER = CODE / "analyzer"

BIN_CACHE = DRIVE / "cache" / "llama.cpp-sm75" / "llama-server"
SERVER = pathlib.Path("/content/llama-server")
if REBUILD_LLAMA or not BIN_CACHE.exists():
    print("llama.cpp を GPU（T4 = sm75）向けにビルドします。10〜15 分かかります。")
    run("apt-get -qq update >/dev/null && apt-get -qq install -y libcurl4-openssl-dev libssl-dev >/dev/null")
    run(f"rm -rf /content/llama.cpp && git clone -q --depth 1 --branch {LLAMA_CPP_REF} https://github.com/ggml-org/llama.cpp /content/llama.cpp")
    run("cmake -S /content/llama.cpp -B /content/llama.cpp/build -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=75 "
        "-DBUILD_SHARED_LIBS=OFF -DLLAMA_BUILD_TESTS=OFF -DCMAKE_BUILD_TYPE=Release > /content/cmake.log")
    run("cmake --build /content/llama.cpp/build --config Release -j $(nproc) --target llama-server > /content/build.log 2>&1 "
        "|| (tail -40 /content/build.log; exit 1)")
    BIN_CACHE.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2("/content/llama.cpp/build/bin/llama-server", BIN_CACHE)
    print("ビルドしたものをドライブに保存しました（次回からは数秒で復元）:", BIN_CACHE)
shutil.copy2(BIN_CACHE, SERVER)
SERVER.chmod(0o755)
run(f"{SERVER} --version")
''')

code(r'''
#@title ④ LLM サーバーを起動（初回はモデルをダウンロード）
import time, urllib.request

MODEL_DIR = DRIVE / "cache" / "models" if CACHE_MODEL_IN_DRIVE else pathlib.Path("/content/models")
MODEL_DIR.mkdir(parents=True, exist_ok=True)
LOG = pathlib.Path("/content/llama-server.log")

try:
    server_proc.terminate(); server_proc.wait(10)  # 再実行した時は前のサーバーを止める
except NameError:
    pass

server_proc = subprocess.Popen(
    [str(SERVER), "-hf", MODEL, "--host", "127.0.0.1", "--port", str(PORT), "-c", str(CTX),
     "-ngl", "999", "--alias", "local"],
    stdout=open(LOG, "w"), stderr=subprocess.STDOUT, env={**os.environ, "LLAMA_CACHE": str(MODEL_DIR)})

def tail(n=25):
    print("".join(LOG.read_text(errors="replace").splitlines(True)[-n:]))

t0 = time.time()
while True:
    if server_proc.poll() is not None:
        tail(); raise RuntimeError("LLM サーバーが止まりました。上のログを確認してください。")
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=5) as r:
            if r.status == 200:
                break
    except Exception:
        pass
    if time.time() - t0 > 40 * 60:
        tail(); raise RuntimeError("40 分待っても起動しませんでした。")
    print(f"\r準備中…（{int(time.time() - t0)} 秒）", end="")
    time.sleep(10)
print(f"\n起動しました（{int(time.time() - t0)} 秒）。画像対応:",
      "あり" if "mmproj" in LOG.read_text(errors="replace").lower() else "なし（画像解析は失敗扱いになります）")
''')

code(r'''
#@title ⑤ 解析の設定ファイルを用意（サンプルを使う場合はここで作成）
import datetime as dt, re

end = dt.date.fromisoformat(END_DATE) if END_DATE else dt.date.today() - dt.timedelta(days=1)
user_cfg = DRIVE / "config.toml"   # ドライブに自分の設定を置いた場合はそれを優先する
if user_cfg.exists():
    CFG = user_cfg
    print("ドライブの設定を使います:", CFG)
else:
    text = (ANALYZER / "config.example.toml").read_text()
    for key, val in {"root": f'"{DRIVE}"', "ctx_tokens": CTX, "max_images_per_week": MAX_IMAGES,
                     "time_limit_min": TIME_LIMIT_MIN, "time_budget_min": max(10, TIME_LIMIT_MIN * 5 // 8)}.items():
        text = re.sub(rf"(?m)^{key} = .*$", f"{key} = {val}", text)
    if MAX_IMAGES <= 0:
        text = re.sub(r"(?m)^enabled = true$", "enabled = false", text, count=1)
    CFG = pathlib.Path("/content/pcsousa.toml")
    CFG.write_text(text)

ENV = {**os.environ, "PCSOUSA_CONFIG": str(CFG), "PCSOUSA_ROOT": str(DRIVE),
       "PCSOUSA_LLM_URL": f"http://127.0.0.1:{PORT}/v1", "PCSOUSA_LLM_MODEL": "local"}

def py(args):
    run(f"cd {ANALYZER} && {sys.executable} -m {args}", env=ENV)

if USE_SAMPLE:
    py(f"pcsousa.sample --end-date {end}")
print("解析する期間:", end - dt.timedelta(days=6), "〜", end)
''')

code(r'''
#@title ⑥ 取り込みと週次解析（時間がかかります）
py("pcsousa.ingest")
py(f"pcsousa.weekly --end-date {end}")
py("pcsousa.dashboard")
''')

code(r'''
#@title ⑦ レポートを表示
import json
from IPython.display import HTML, display

reports = sorted((DRIVE / "reports").glob("*/report.json"), key=lambda p: p.stat().st_mtime)
if not reports:
    print("レポートがありません。⑥のログを確認してください。")
else:
    rep = reports[-1]
    r = json.loads(rep.read_text())
    llm = r.get("llm", {})
    print(f"{r['week']}（{r['start']}〜{r['end']}） データのある日 {len(r['days_with_data'])} 日 / ステップ {r['total_steps']}")
    print("LLM:", "使用" if llm.get("used") else "未使用", "/ 再利用した途中結果", llm.get("cache_hits", 0), "件",
          "/ エラー", len(llm.get("errors", [])), "件")
    print("ドライブ上のレポート:", rep.with_name("report.html"))
    display(HTML(rep.with_name("report.html").read_text()))
''')

code(r'''
#@title ⑧ 終わったら LLM サーバーを止める（GPU の利用時間を節約）
try:
    server_proc.terminate(); server_proc.wait(10)
    print("停止しました。「ランタイム」→「ランタイムを接続解除して削除」で GPU を返却できます。")
except NameError:
    print("サーバーは起動していません。")
''')

nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"provenance": [], "gpuType": "T4", "name": "pcsousa_colab.ipynb"},
                                   "kernelspec": {"display_name": "Python 3", "name": "python3"},
                                   "language_info": {"name": "python"}},
      "nbformat": 4, "nbformat_minor": 0}
with open(sys.argv[1], "w", encoding="utf-8") as f:
    json.dump(nb, f, ensure_ascii=False, indent=1)
    f.write("\n")
