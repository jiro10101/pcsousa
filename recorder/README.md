# PC Recorder（記録側）

Windows 11 で常駐し、PC 操作を暗号化して保存します。解析は [`analyzer/`](../analyzer/) で行います。

> **既定では打った文字を記録しません**（打鍵数だけ）。記録したい場合は `config.yaml` で `keyboard.record_text: true` にしてください。

## できること

| 要件 | 内容 |
|---|---|
| F-REC-00 | ログオン時に自動起動（タスクスケジューラ）。異常終了したら見張りプロセスが再起動 |
| F-REC-01 | キー入力を「1つの入力欄への入力」単位にまとめて保存（既定は打鍵数のみ）。Ctrl/Alt/Win の組み合わせは個別に記録 |
| F-REC-02 | アクティブウィンドウ（アプリ名・タイトル）の切替 |
| F-REC-03 | クリックした UI 要素（UI Automation の名前・種類・親の経路） |
| F-REC-04 | Chrome 拡張：URL・クリック要素（再現用セレクタ付き）・送信（フォーム入力値は `record_text: true` の時だけ） |
| F-REC-05 | スクショ：クリック/画面遷移/タスク目印の直後＋30秒ごと。変化がなければ保存しない。WebP圧縮 |
| F-REC-06 | クリップボード：コピーの発生と形式・長さ（内容は設定で有効化） |
| F-REC-07 | `Ctrl+Alt+Shift+P` で一時停止／再開 |
| F-REC-08 | `Ctrl+Alt+Shift+T` でタスク開始（名前を入力）／終了。区間中のイベントにタスクIDが付く |
| F-REC-09 / S-01 | 除外アプリ・除外URL・パスワード欄は記録しない |
| F-STO-01/03 | 暗号化した JSON Lines で保存。30日経ったら自動削除 |
| S-02 | データは Fernet で暗号化、鍵は Windows の DPAPI で保護（本人のWindowsアカウントでのみ復号可） |
| S-06 | トレイアイコンで状態を常時表示（赤＝記録中、橙＝タスク中、灰＝一時停止） |
| UC-4（簡易） | タイムラインHTMLにアプリ別の使用時間 |

ほかに：無操作（5分）の開始・終了、記録自体の CPU/メモリ/保存量を 60 秒ごとに記録（記録アプリ自身の負荷の確認用）。

## インストール（配布版）

1. [Releases](https://github.com/jiro10101/pcsousa/releases) から `pcsousa-recorder-setup-<版>.exe` を入れる（管理者権限は不要）
2. 初回の画面で、記録する内容を確認して同意する。解析用の書き出し先（Google ドライブの同期フォルダなど）もここで選べる
3. タスクトレイに赤い丸が出たら記録中。以後はログオン時に自動で起動し、1 時間ごとに書き出し先へ書き出す

コード署名をしていないテスト版のため、SmartScreen の警告（「詳細情報」→「実行」）や、ウイルス対策ソフトの誤検知が出ることがあります。
アンインストールしても、記録（`%LOCALAPPDATA%\PCRecorder`）は残ります。

## セットアップ（開発用・Python から動かす）

前提：Python 3.11 以上（`py -3 --version` で確認）、Chrome。

```powershell
cd <このフォルダ>
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1      # 仮想環境＋依存パッケージ
.venv\Scripts\python.exe -m recorder --no-tray                  # 試運転（Ctrl+C で終了）
```

試運転で問題なければ自動起動を登録：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_autostart.ps1
Start-ScheduledTask -TaskName PCRecorder
```

解除は `scripts\uninstall_autostart.ps1`（データは残ります）。

### Chrome 拡張

1. `chrome://extensions` → 右上「デベロッパー モード」ON → 「パッケージ化されていない拡張機能を読み込む」→ `chrome-extension` フォルダ
2. トレイアイコンを右クリック →「拡張機能用トークンをコピー」
3. 拡張の「詳細」→「拡張機能のオプション」に貼り付けて「保存して接続確認」→「接続OK」

シークレットウィンドウは記録しません。

### Windows Defender に止められたら

キー入力を全記録するため、キーロガーと判定される可能性があります。
自分で作ったものだと確認したうえで、「Windows セキュリティ」→「ウイルスと脅威の防止」→「除外の追加」で
このフォルダと `.venv` を除外してください。

## 使い方

- **タイムライン**：トレイ →「今日のタイムラインを開く」、または
  `.venv\Scripts\python.exe -m recorder.timeline 2026-10-15`。
  既定では入力文字を載せません（`--show-text` で表示。HTMLは平文で保存される点に注意）。
- **解析に渡す束を書き出す**：`config.yaml` の `export.out_dir` に Google ドライブ パソコン版の同期フォルダ
  （例 `G:\\マイドライブ\\pcsousa\\incoming`）を設定して、
  `.venv\Scripts\python.exe -m recorder.bundle`（今日と昨日の分）。メールアドレス・電話番号・カード番号らしき文字列は伏せ字になります。
- **平文で書き出し**（中身の確認用）：
  `.venv\Scripts\python.exe -m recorder.export 2026-10-15 --out D:\export --shots`
- **設定**：`config.example.yaml` を `%LOCALAPPDATA%\PCRecorder\config.yaml` にコピーして編集（setup.ps1 が自動でコピー）。
  変更後は Recorder を再起動。

## データの置き場所

```
%LOCALAPPDATA%\PCRecorder\
  key.bin                         DPAPIで保護された暗号鍵（消すと過去データは読めなくなる）
  bridge_token.txt                拡張機能用トークン
  config.yaml
  events\2026-10-15\events-09.jsonl.enc   1行1イベント（行ごとに暗号化）
  shots\2026-10-15\093012_481.webp.enc    スクリーンショット
  reports\timeline-2026-10-15.html
  logs\recorder.log, supervisor.log
```

### 記録されるイベント（type）

`window` `click` `drag` `scroll` `text_input` `key_combo` `key_special` `clipboard` `screenshot`
`browser_nav` `browser_tab_activated` `browser_click` `browser_input` `browser_submit`
`task_mark` `pause` `resume` `idle_start` `idle_end` `stats` `recorder_start` `recorder_stop` `purge`

`text_input` の例：

```json
{"ts":1760500000.123,"t":"2026-10-15T10:06:40.123","type":"text_input","app":"notepad.exe",
 "element":{"name":"テキスト エディター","type":"EditControl","is_password":false,"path":["WindowControl:メモ帳"]},
 "value":"こんにちは","typed":"konnnitiha","keys":10,"backspaces":0,"reason":"enter"}
```

日本語入力はキーフックだとローマ字しか取れないため、確定後の文字は UI Automation で入力欄の値（`value`）を読み取っています。

## プライバシーの扱い（設計上の判断）

- **パスワード欄**：UI Automation で `IsPassword` を見て、該当すれば文字を一切溜めない（`no_text: "password"`）。
- **入力欄の種類が分からない時**（UIAが応答しない等）も、既定では文字を残さない（`record_text_when_unknown: false`）。
- **ブラウザ内のキー入力**：キーフック側では打鍵数のみ。入力値は拡張機能から取り、`type=password`・`autocomplete=cc-*` / `one-time-code` などは値を送らない。
- **ブラウザでの UI Automation は既定でオフ**：Chrome は UIA クライアントを検知するとアクセシビリティを有効化して重くなるため。要素情報は拡張のほうが正確です。
- **除外URL**（Googleログイン、`/login` `/signin` など、bank を含むドメイン）を表示している間は、キー・クリック・スクショ・クリップボードをすべて止めます。
- **除外アプリ**はアプリ名と使用時間だけ残し、タイトルや操作は残しません。
- **クリップボード**：パスワードマネージャが付ける「記録しないで」の印があれば内容を読みません。

## 開発

```bash
pip install pytest cryptography pillow pyyaml psutil
python -m pytest -q
```

Windows 依存部分は `recorder/platform_win.py` に閉じ込め、`recorder/platform_base.py` のインターフェース越しに使っています。
テストは偽の実装（`tests/fakes.py`）で記録の流れ全体を検証します。

```
recorder/
  app.py            Recorder本体（キューを1本のスレッドで処理）
  keyagg.py         キー入力のまとめ方（OS非依存）
  platform_win.py   Windows実装（pywin32 / uiautomation / mss）
  inputs.py         pynput のフック・ホットキー
  bridge.py         Chrome拡張の受け口（127.0.0.1 + トークン）
  storage.py crypto.py screenshot.py exclusions.py config.py
  tray.py timeline.py export.py supervisor.py
chrome-extension/   Manifest V3
scripts/            setup / 自動起動の登録・解除
```

## 制限・既知の注意

- 管理者権限で動いているアプリへの入力は、通常権限の Recorder からは見えません（Windows の仕様）。Recorder を管理者で動かすことは推奨しません。
- ロック画面・UAC 画面（セキュアデスクトップ）は記録されません。
- スクショは前面ウィンドウがあるモニター1枚分です。
- 解析側への受け渡しは `recorder.bundle` で同期フォルダ（Google ドライブなど）に書き出す方式です。直接送信はしません。
