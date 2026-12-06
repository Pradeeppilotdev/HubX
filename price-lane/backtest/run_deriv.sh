#!/bin/bash
# BACKTEST: wait for the Binance history download (binance/manifest.json), then ingest, replay with derivatives inputs,
# render reports, compare with the price-only run, sync the reports. Runs in tmux "price-backtest".
cd ~/hubx/price-lane/backtest || exit 1
LOG=logs/deriv.log
echo "$(date -u +%FT%TZ) waiting for binance/manifest.json" >> $LOG
until [ -f binance/manifest.json ]; do sleep 60; done
# settle: nothing under binance/ modified for 3 minutes
while [ -n "$(find binance -newermt '-3 minutes' -type f 2>/dev/null | head -1)" ]; do sleep 60; done
echo "$(date -u +%FT%TZ) manifest found, ingesting" >> $LOG
{ python3 binance_ingest.py && BT_MODE=deriv python3 replay.py && python3 report_md.py deriv && python3 compare_md.py; } >> $LOG 2>&1
RC=$?
if [ $RC -ne 0 ]; then echo "DERIV_FAILED rc=$RC" >> $LOG; exit $RC; fi
S=~/hubx/sync-to-pilot.sh
for f in BACKTEST_COMPARE.md BACKTEST_REPORT.md BACKTEST_REPORT_deriv.md backtest_report.json backtest_report_deriv.json; do
  grep -q "backtest/out/$f" $S || sed -i "/^exit \$FAILED/i push ~/hubx/price-lane/backtest/out/$f /data/home/hubx/price-lane/backtest/$f" $S
done
bash $S >> $LOG 2>&1; echo "sync rc=$?" >> $LOG
echo "DERIV_DONE" >> $LOG
