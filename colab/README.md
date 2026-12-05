# Colab で週次解析する

[![Open In Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/jiro10101/pcsousa/blob/main/colab/pcsousa_colab.ipynb)

自分の Google ドライブに届いた操作記録を、Colab の無料 GPU（T4）で動かすローカル LLM で解析して、
「繰り返している作業」と「自動化・改善の提案」のレポートを作ります。

## 準備

1. Windows の記録アプリの `config.yaml` で、書き出し先を Google ドライブ パソコン版の同期フォルダにする
   ```yaml
   export:
     out_dir: "G:\\マイドライブ\\pcsousa\\incoming"
   ```
2. `python -m recorder.bundle` で日ごとの記録を書き出す（フェーズ 3 で自動化予定）
3. 上のバッジからノートブックを開き、「ランタイム」→「ランタイムのタイプを変更」で **T4 GPU** を選ぶ
4. 上のセルから順に実行する

記録がまだなければ、①の `USE_SAMPLE` にチェックを入れると架空の 1 週間分で試せます。

## ドライブのフォルダ

```
マイドライブ/pcsousa/
  incoming/   記録アプリが置く束（<host>_<日付>.tar.gz と .sha256）
  raw/        取り込んだ記録（日ごと）
  db/         操作ステップ、LLM の途中結果（llm_cache/）
  reports/    週ごとのレポート（report.html / report.json）
  web/        週をまたいだ一覧ページ
  cache/      llama.cpp のビルド結果、選んだ場合はモデル
  config.toml あれば①の設定より優先（analyzer/config.example.toml を元に作る）
```

## LLM の動かし方とモデル

既定では [Ollama](https://ollama.com) を使います。インストールは 1〜2 分で、ビルドは要りません。
①で `BACKEND` を `llama.cpp` にすると、llama.cpp を T4 向けに自分でビルドして使います。
初回のビルドに 30〜60 分かかりますが、結果はドライブの `cache/` に保存され、2 回目からは数秒で復元されます。

モデルは①で選べます。各自のセッションにダウンロードされるので、使う前に各モデルの利用条件を確認してください。
T4（16GB）でコンテキスト長 32768 まで動く大きさのものを候補にしています。

| Ollama のモデル名 | 画像 | メモ |
|---|---|---|
| `qwen3-vl:8b-instruct-q4_K_M` | あり | 既定。日本語・JSON 出力が安定 |
| `qwen2.5vl:7b` | あり | 1 世代前。動かない時の代替 |
| `gemma3:12b` | あり | 大きめ。コンテキストを 16384 に下げると安全 |
| `gemma3:4b` | あり | 軽い。試運転向け |

llama.cpp の場合は `HF_MODEL` に Hugging Face の GGUF（例 `Qwen/Qwen3-VL-8B-Instruct-GGUF:Q4_K_M`）を指定します。

## 途中で切れたら

Colab の無料枠は、数時間で切断されたり GPU が割り当てられなかったりします。
LLM の応答は `db/llm_cache/<週>/` に保存しているので、もう一度上から実行すれば、済んだ分は問い合わせ直さずに続きから進みます。

## ノートブックを直すとき

`pcsousa_colab.ipynb` は `build_notebook.py` から生成しています。セルの中身は `build_notebook.py` を直してから
`python colab/build_notebook.py colab/pcsousa_colab.ipynb` を実行してください。
