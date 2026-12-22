# pcsousa — PC 操作の記録と、繰り返し作業の発見

Windows での PC 操作（アプリの切り替え・クリックした UI 要素・ブラウザ操作・スクリーンショット）を
自分の PC に暗号化して記録し、週に 1 回ローカル LLM で解析して
「繰り返している作業トップ 10」と「自動化・改善の提案」をレポートにします。

- **データは外に出ません。** 記録は自分の PC に暗号化して保存し、解析は自分の Google ドライブと
  自分の Colab セッション（または自分の GPU 機）で動くローカル LLM で行います。開発者のサーバーはありません。
- **打った文字は既定で記録しません。** キー入力は打鍵数だけ、フォームの値も残しません（設定で変更可）。
  パスワード欄・パスワードマネージャ・ログイン画面・銀行サイトは常に記録しません。

**Mac 1 台で完結させる：** 記録・保存・解析・ローカル LLM をすべて同じ Mac で回す手順は [docs/MAC.md](docs/MAC.md) にあります。

**すぐ試す：** [Colab のノートブック](colab/)を開き、`USE_SAMPLE` にチェックを入れて実行すると、架空の 1 週間分のデータで解析の流れを試せます。

> 現在は開発中（v0.1）です。計画は [docs/ROADMAP.md](docs/ROADMAP.md)、記録内容は [docs/PRIVACY.md](docs/PRIVACY.md) を参照してください。

## 全体の流れ

```
[Windows: recorder]  操作を暗号化して保存（%LOCALAPPDATA%\PCRecorder）
        │  python -m recorder.bundle  … 日ごとに平文の tar.gz を作り、個人情報らしき文字列を伏せ字にする
        ▼
[Google ドライブの同期フォルダ]  pcsousa/incoming/<host>_<日付>.tar.gz
        │
        ▼
[Colab ノートブック]  llama.cpp でローカル LLM を起動 → analyzer で取り込み・週次解析
        │
        ▼
[Google ドライブ]  pcsousa/reports/YYYY-Www/report.html / report.json
```

## フォルダ構成

| フォルダ | 内容 |
|---|---|
| [`recorder/`](recorder/) | 常駐の記録アプリ（Python、Windows・macOS）と Chrome 拡張 |
| [`analyzer/`](analyzer/) | 取り込み・操作ステップ化・繰り返し検出・LLM による週次解析・HTML レポート |
| [`colab/`](colab/) | Colab ノートブック（GPU で LLM を動かして週次解析） |
| [`contrib/nucbox/`](contrib/nucbox/) | Colab を使わず、自宅サーバー＋GPU 機で回す場合の systemd ユニット例 |
| [`contrib/mac/`](contrib/mac/) | Mac 1 台で完結させる場合の準備・launchd 登録・週次解析（[手順](docs/MAC.md)） |
| [`docs/`](docs/) | ロードマップ・プライバシー |

## 開発

```bash
python3 -m venv .venv && .venv/bin/pip install pytest cryptography pillow pyyaml psutil
(cd recorder && ../.venv/bin/python -m pytest -q)          # 記録側（Windows 依存部分は偽実装でテスト）
(cd analyzer && ../.venv/bin/python -m unittest -q tests.test_all)
```

## ライセンス

[MIT](LICENSE)
