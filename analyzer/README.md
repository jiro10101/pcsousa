# pcsousa analyzer（取り込み・週次解析）

recorder が書き出した日ごとの束（`<host>_<日付>.tar.gz` と `.sha256`）を取り込み、
1 週間分の操作から「繰り返し作業トップ N」と「改善提案」を作って HTML / JSON のレポートにします。
LLM は OpenAI 互換 API（llama.cpp の `llama-server` など）で呼び出します。LLM が無くてもルールベースの集計だけでレポートを作れます。

依存：Python 3.11 以上、Pillow（画像解析を使う場合）。

## 設定

`config.example.toml` を `config.toml` にコピーして編集します（`config.toml` が無ければ example が使われます）。

| 項目 | 内容 |
|---|---|
| `paths.root` | データ置き場。相対パスなら設定ファイルからの相対（既定 `../data`） |
| `llm.base_url` / `llm.model` | LLM サーバー（既定 `http://127.0.0.1:8080/v1`） |
| `vision.max_images_per_week` | 週あたりに VLM で説明させるスクショの上限 |
| `run.time_limit_min` | 解析全体の上限（分）。超えたら打ち切って、最終まとめとレポートは必ず書く |

環境変数で上書きできます：`PCSOUSA_CONFIG`、`PCSOUSA_ROOT`、`PCSOUSA_LLM_URL`、`PCSOUSA_LLM_MODEL`。

## データ（`paths.root` の下）

- `incoming/` 受け取った束 → 照合して `raw/YYYY-MM-DD/`（events.jsonl, shots/, manifest.json）に展開
- `archive/` 取り込み済みの束（`ingest.archive_keep_days` 日で削除）
- `db/steps/YYYY-MM-DD.jsonl` 操作ステップ、`db/ingest_log.jsonl`、`db/state.json`
- `reports/YYYY-Www/report.{html,json}`、`web/`（見える化ページ）

## コマンド

```
python3 -m pcsousa.ingest                    # 取り込み（--rebuild-steps で全日のステップを作り直す）
python3 -m pcsousa.weekly --no-llm           # ルールベースだけでレポート
python3 -m pcsousa.weekly --end-date 2026-10-18 --max-images 5   # LLM 込み
python3 -m pcsousa.dashboard                 # web/ を作り直す
python3 -m unittest -v tests.test_all        # テスト
```

自宅サーバーで定期実行する例は [`contrib/nucbox/`](../contrib/nucbox/) にあります。
