#!/bin/bash
# 週次解析の Mac 版（記録・解析・LLM をすべて同じ Mac で動かす）。launchd（土曜 13:00）から呼ばれる。
#   1. incoming/ を取り込む
#   2. Strata に解析用モデルが読み込まれているか確かめ、無ければ読み込む（読み込んだ場合は解析後もそのまま）
#   3. 解析して reports/YYYY-Www/ に出力、見える化ページを作り直す
# 手で試す: contrib/mac/weekly.sh --no-llm   （LLM なしのルールベースだけ）
set -u
REPO="${PCSOUSA_REPO:-$HOME/pcsousa}"
PY="${PCSOUSA_PYTHON:-$REPO/.venv/bin/python}"
STRATA="${PCSOUSA_STRATA_HOST:-http://127.0.0.1:47831}"
MODEL="${PCSOUSA_LLM_MODEL:-qwen4-35b-a3b-ultra}"
KEY_FILE="${PCSOUSA_LLM_KEY_FILE:-$HOME/.config/pcsousa/llm_key}"
cd "$REPO/analyzer" || exit 1

AUTH=()
if [ -z "${PCSOUSA_LLM_KEY:-}" ] && [ -s "$KEY_FILE" ]; then
  AUTH=(-H "Authorization: Bearer $(head -n1 "$KEY_FILE")")
elif [ -n "${PCSOUSA_LLM_KEY:-}" ]; then
  AUTH=(-H "Authorization: Bearer $PCSOUSA_LLM_KEY")
fi

echo "[$(date '+%F %T')] 取り込み"
"$PY" -m pcsousa.ingest || echo "取り込みでエラー（解析は続行）" >&2

model_ready() {
  curl -s --max-time 10 "${AUTH[@]}" "$STRATA/v1/models" | grep -q "\"$MODEL\""
}

case " $* " in
  *" --no-llm "*) ;;
  *)
    if ! model_ready; then
      echo "[$(date '+%F %T')] Strata に $MODEL を読み込みます"
      curl -s --max-time 30 -X POST "$STRATA/api/native/operations" -H 'Content-Type: application/json' \
        -d "{\"kind\":\"load\",\"args\":{\"model\":\"$MODEL\",\"vision\":\"yes\"}}" >/dev/null \
        || echo "Strata に読み込みを頼めませんでした（Strata.app が起動しているか確認）" >&2
      for _ in $(seq 1 60); do model_ready && break; sleep 10; done
      model_ready || echo "モデルが用意できませんでした（ルールベースだけでレポートを作ります）" >&2
    fi
    ;;
esac

echo "[$(date '+%F %T')] 週次解析"
"$PY" -m pcsousa.weekly "$@"
rc=$?
"$PY" -m pcsousa.dashboard || echo "見える化ページの更新に失敗" >&2
echo "[$(date '+%F %T')] 終了 rc=$rc"
exit $rc
