#!/bin/bash
# pcsousa を Mac 1 台で動かすための準備（何度実行しても大丈夫）。
#   - リポジトリは ~/pcsousa に置く前提（PCSOUSA_REPO で変更可）
#   - /usr/bin/python3 は使わない（Xcode のインストール画面が出るため）。uv で Python 3.12 の仮想環境を作る
#   - 記録の開始・自動起動の登録はこのスクリプトではしない（最後に表示する手順で行う）
set -eu
REPO="${PCSOUSA_REPO:-$HOME/pcsousa}"
DATA="${PCSOUSA_DATA:-$HOME/pcsousa/data}"
cd "$REPO"

UV="$(command -v uv || true)"
[ -z "$UV" ] && [ -x "$HOME/.local/bin/uv" ] && UV="$HOME/.local/bin/uv"
if [ -z "$UV" ]; then
  echo "uv が見つかりません。https://docs.astral.sh/uv/ の手順で入れてから、もう一度実行してください。" >&2
  exit 1
fi

echo "== 仮想環境（$REPO/.venv）"
[ -x .venv/bin/python ] || "$UV" venv --python 3.12 .venv
"$UV" pip install --python .venv/bin/python -r recorder/requirements-mac.txt pytest

echo "== データ置き場（$DATA）"
umask 077
mkdir -p "$DATA/incoming" "$HOME/.config/pcsousa" "$HOME/Library/Logs/pcsousa"
chmod 700 "$DATA" "$HOME/.config/pcsousa"

echo "== 解析の設定（analyzer/config.toml）"
if [ -f analyzer/config.toml ]; then
  echo "既にあるので触りません: analyzer/config.toml"
else
  cp contrib/mac/config.mac.toml analyzer/config.toml
  echo "作りました: analyzer/config.toml（Strata 127.0.0.1:47831 / qwen4-35b-a3b-ultra）"
fi

echo "== テスト"
(cd recorder && ../.venv/bin/python -m pytest -q) || echo "（記録側のテストに失敗があります）" >&2
(cd analyzer && ../.venv/bin/python -m unittest -q tests.test_all) || echo "（解析側のテストに失敗があります）" >&2

cat <<MSG

準備ができました。続きは docs/MAC.md の「3. 権限を許可する」からです。
  権限に使う Python: $(.venv/bin/python -c 'import os,sys;print(os.path.realpath(sys.executable))')
MSG
