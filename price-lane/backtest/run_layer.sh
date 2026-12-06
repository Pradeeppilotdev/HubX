#!/bin/bash
# BACKTEST, derivatives layer: REST hole fill -> layer precompute -> step 1 (BUY_ZONE + B1-B3 only) -> full layer -> sync.
# Runs in tmux "price-backtest". Log: logs/layer.log (overwritten per run).
cd ~/hubx/price-lane/backtest || exit 1
LOG=logs/layer.log
: > $LOG
{ python3 fill_rest.py && python3 layer_precompute.py &&
  BT_MODE=b13 python3 replay.py && python3 report_md.py b13 && python3 compare_layer.py step1 && echo STEP1_DONE &&
  BT_MODE=full python3 replay.py && python3 report_md.py full && python3 compare_layer.py full; } >> $LOG 2>&1 || { echo LAYERRUN_FAILED >> $LOG; exit 1; }
S=~/hubx/sync-to-pilot.sh
for f in BACKTEST_LAYER_step1.md BACKTEST_LAYER_full.md BACKTEST_REPORT_b13.md BACKTEST_REPORT_full.md; do
  grep -q "backtest/out/$f" $S || sed -i "/^exit \$FAILED/i push ~/hubx/price-lane/backtest/out/$f /data/home/hubx/price-lane/backtest/$f" $S
done
bash $S >> $LOG 2>&1; echo "sync rc=$?" >> $LOG
echo LAYERRUN_DONE >> $LOG
