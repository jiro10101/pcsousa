# Mac 1 台で完結させる（記録・保存・解析・ローカル LLM）

記録から週次レポートまでを、同じ Mac の中だけで回す構成です。外部への送信はありません。
Windows 版との違いは「OS に触れる部分（記録）」と「自動起動の仕組み（launchd）」だけで、
取り込み・解析（`analyzer/`）とデータの形は共通です。

```
[Mac: recorder]  操作を暗号化して保存（~/Library/Application Support/PCRecorder、鍵はキーチェーン）
      │  1 時間ごとに日ごとの束を書き出す（メール・電話番号らしき文字列は伏せ字）
      ▼
~/pcsousa/data/incoming/pc_<日付>.tar.gz
      │  launchd: 30 分ごとに取り込み（pcsousa.ingest）→ raw/YYYY-MM-DD/
      ▼
launchd: 毎週土曜 13:00 に contrib/mac/weekly.sh
      │  Strata（同じ Mac、http://127.0.0.1:47831/v1、qwen4-35b-a3b-ultra）で週次解析
      ▼
~/pcsousa/data/reports/YYYY-Www/report.html   と   ~/pcsousa/data/web/（見える化ページ）
```

想定する Mac：Apple シリコン、メモリ 64GB。解析中は Strata のモデル（約 40GB）が常駐します。
画像の生成 API（ComfyUI）を同時に動かすとメモリを取り合うので、土曜 13:00 前後は画像の処理を避けてください。

## 1. 置き場所

| 物 | 場所 |
|---|---|
| リポジトリ | `~/pcsousa` |
| Python 仮想環境 | `~/pcsousa/.venv`（uv の Python 3.12。`/usr/bin/python3` は使わない） |
| 記録（暗号化） | `~/Library/Application Support/PCRecorder/` |
| 暗号鍵 | ログインキーチェーンの「pcsousa-recorder」（`key.bin` には目印だけ） |
| 解析データ | `~/pcsousa/data/{incoming,raw,db,reports,web,archive}` |
| 解析の設定 | `~/pcsousa/analyzer/config.toml`（`contrib/mac/config.mac.toml` から作る） |
| Strata の API キー（要る場合） | `~/.config/pcsousa/llm_key`（1 行、`chmod 600`） |
| ログ | `~/Library/Logs/pcsousa/` と `~/Library/Application Support/PCRecorder/logs/` |

## 2. 準備

```bash
git clone https://github.com/jiro10101/pcsousa ~/pcsousa
cd ~/pcsousa && git checkout mac-standalone     # main に入るまではこのブランチ
contrib/mac/setup.sh
```

`setup.sh` は仮想環境・依存パッケージ・データ置き場・`analyzer/config.toml` を用意し、テストを流します。
記録の開始や自動起動の登録はしません。

Strata の `127.0.0.1:47831` がキーを求める場合は、キーをファイルに置きます（キーは設定ファイルやコマンドに書かない）：

```bash
pbpaste > ~/.config/pcsousa/llm_key && chmod 600 ~/.config/pcsousa/llm_key   # キーをコピーしてから
```

## 3. 権限を許可する

macOS では、キー入力・クリック・画面の記録に 3 つの許可が要ります。許可は **実際に動く Python の実行ファイル** に付きます
（`setup.sh` の最後に表示されるパス。`.venv/bin/python` の実体）。

```bash
.venv/bin/python -m recorder.macperm --request   # 未許可のものだけ確認ダイアログを出す
.venv/bin/python -m recorder.macperm             # 状態を表示（すべて true なら OK）
```

| 権限（システム設定 → プライバシーとセキュリティ） | 無いと |
|---|---|
| アクセシビリティ | クリックした要素名・入力欄・ウィンドウ名・キー入力が取れない |
| 入力監視 | キーボード・マウスのフックが動かない |
| 画面収録 | スクリーンショットが真っ黒・ほかのアプリのウィンドウ名が取れない |

一覧に Python が出てこない時は、`+` から上のパスを追加します（Finder で ⌘⇧G を押してパスを貼り付け）。
許可を変えたら Recorder を再起動してください（`launchctl kickstart -k gui/$(id -u)/jp.nestworks.pcsousa.recorder`）。

## 4. 同意して試運転

```bash
cd ~/pcsousa/recorder
../.venv/bin/python -m recorder.consent           # 記録内容を確認して同意（書き出し先は ~/pcsousa/data/incoming）
../.venv/bin/python -m recorder --no-tray         # 試運転。Ctrl+C で終了
../.venv/bin/python -m recorder.bundle            # 今日と昨日の束を incoming/ に書き出す
cd ../analyzer && ../.venv/bin/python -m pcsousa.ingest && ../.venv/bin/python -m pcsousa.weekly --no-llm
open ~/pcsousa/data/reports
```

`--no-llm` で流れを確かめた後、Strata を起動した状態で `contrib/mac/weekly.sh` を実行すると LLM 込みのレポートになります。

## 5. 自動で動かす（launchd）

```bash
cd ~/pcsousa
.venv/bin/python contrib/mac/install_agents.py --dry-run   # 書き出す内容を確認
.venv/bin/python contrib/mac/install_agents.py             # 登録（--web で見える化ページ 127.0.0.1:8095 も）
```

| エージェント | 動き |
|---|---|
| `jp.nestworks.pcsousa.recorder` | ログイン時に記録開始。落ちたら launchd が再起動（Windows 版の見張りプロセスの代わり）。メニューバーに赤い丸 |
| `jp.nestworks.pcsousa.ingest` | 30 分ごとに incoming/ を取り込む |
| `jp.nestworks.pcsousa.weekly` | 毎週土曜 13:00 に週次解析。スリープ中だった時は起きた後に実行。電源が切れていた回は実行されない |

解除は `install_agents.py --uninstall`（記録と解析データは残ります）。

## 6. 使い方（Windows 版との違い）

- 一時停止：control + option + shift + P、タスクの目印：control + option + shift + T（`config.yaml` の `hotkeys` で変更可。⌘ は `<cmd>`）
- メニューバーのアイコンから、一時停止・タスク・タイムライン・今すぐ書き出す・書き出し先を選ぶ が使えます
- Chrome 拡張はそのまま使えます（`recorder/chrome-extension` を読み込み、メニューの「拡張機能用トークンをコピー」）
- ショートカットは `cmd+c` のように ⌘ を `cmd` として記録します（Windows 版の `win` と区別）
- アプリ名は「Google Chrome」「Finder」のような表示名で記録します。除外アプリの既定には 1Password・Bitwarden・KeePassXC・キーチェーンアクセス・パスワード・ログイン画面などを入れてあります

## 7. まだ Mac 実機で確かめていないこと

この Mac 対応はクラウド上で、OS の部分を偽物に差し替えたテストまで確認しています。実機で次を確認してください。

- [ ] `macperm` で 3 つとも true になる。launchd から起動した Recorder でも記録できる（ログの「macOS の権限」）
- [ ] control + option + shift + P / T が効く（JIS 配列でも）
- [ ] クリックした要素名・入力欄の値（`record_text: true` の時）・パスワード欄の除外
- [ ] Retina・外部ディスプレイでのスクリーンショットの位置
- [ ] メニューバーのアイコンと通知、osascript のダイアログ
- [ ] Strata 127.0.0.1:47831 の `/v1` がキー無しで通るか（通らなければ手順 2 のキーファイル）
- [ ] 土曜 13:00 の自動解析（蓋を閉じてスリープしない設定のままなら、その時刻に動く）
