#!/bin/bash
# 週次解析の自宅サーバー版（Colab を使わず、別の GPU 機の llama-server に投げる例）。
# systemd user timer から呼ばれる。全体で 8 時間まで。環境に合わせて下の変数を設定する。
#   1. incoming/ を取り込む
#   2. GPU 機を起こし（WOL）、LLM サーバーが止まっていれば起動する
#   3. 解析して reports/YYYY-Www/ に出力
#   4. GPU 機・LLM サーバーを解析前の状態に戻す（起こしたならスリープ、起動したなら停止）
set -u
cd "${PCSOUSA_ANALYZER_DIR:?analyzer フォルダを指定してください}"
GPU_HOST="${PCSOUSA_GPU_HOST:?ssh 先（user@host）を指定してください}"
SSH=(ssh -o BatchMode=yes -o ConnectTimeout=10)
POWER_SH="${PCSOUSA_GPU_POWER_SH:-}"        # 「on」「sleep」を受け取る WOL/スリープ用スクリプト（任意）
LLM_UNIT="${PCSOUSA_LLM_UNIT:-llama-server}" # GPU 機の systemd user ユニット名
LLM_START="${PCSOUSA_LLM_START:-systemctl --user start $LLM_UNIT}"

python3 -m pcsousa.ingest || echo "取り込みでエラー（解析は続行）" >&2

was_up=0
"${SSH[@]}" "$GPU_HOST" true 2>/dev/null && was_up=1
[ -n "$POWER_SH" ] && { "$POWER_SH" on || echo "GPU 機を起こせませんでした（ルールベースのみで続行）" >&2; }

strata_was_active=0
"${SSH[@]}" "$GPU_HOST" "systemctl --user is-active -q $LLM_UNIT" 2>/dev/null && strata_was_active=1
if [ "$strata_was_active" = 0 ]; then
  "${SSH[@]}" "$GPU_HOST" "$LLM_START" || echo "LLM サーバーを起動できませんでした" >&2
fi

python3 -m pcsousa.weekly "$@"
rc=$?
python3 -m pcsousa.dashboard || echo "ダッシュボードの更新に失敗" >&2

if [ "$strata_was_active" = 0 ]; then
  "${SSH[@]}" "$GPU_HOST" "systemctl --user stop $LLM_UNIT" 2>/dev/null || true
fi
if [ "$was_up" = 0 ]; then
  [ -n "$POWER_SH" ] && "$POWER_SH" sleep || true
fi
exit $rc
