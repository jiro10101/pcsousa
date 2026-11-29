# 自宅サーバーで回す例（Colab を使わない構成）

GPU の無い常時稼働の小型 PC（受信・取り込み・配信）と、必要な時だけ起こす GPU 機（llama-server）で回す例です。

1. `analyzer/config.example.toml` を `analyzer/config.toml` にコピーし、`llm.base_url` を GPU 機の llama-server に向ける
2. `~/.config/pcsousa/weekly.env` に `PCSOUSA_ANALYZER_DIR`、`PCSOUSA_GPU_HOST`（ssh 先）などを書く（`weekly.sh` 冒頭を参照）
3. `cp systemd/pcsousa-* ~/.config/systemd/user/ && systemctl --user daemon-reload`
4. `systemctl --user enable --now pcsousa-ingest.timer pcsousa-weekly.timer`

ユニットは `%h/pcsousa` にリポジトリを置いた前提です。見える化ページ（`pcsousa-web.service`）は LAN / VPN 内だけで使ってください。
