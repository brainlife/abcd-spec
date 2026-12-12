#!/bin/bash
#
# Runs bl2bids on every case in inputs/ and compares the BIDS tree it builds with the case's
# expected file (tree --noreport, so the tree version's summary line doesn't matter).
#
# BL2BIDS is the command to run, from inside a case folder. The default is the singularity
# wrapper used on brainlife; CI runs the script with python directly:
#   BL2BIDS="python3 ../../../../hooks/bl2bids.py" ./run.sh
#
# Cases listed in known-failures (one per line, "case  reason") fail today for a reported
# reason; they are reported but don't fail the run. A listed case that passes fails the run,
# so the list is kept up to date.

cd "$(dirname "$0")"
BL2BIDS="${BL2BIDS:-../../../../hooks/bl2bids}"

known() { grep -qE "^$1([[:space:]]|$)" known-failures 2>/dev/null; }

failed=""
for dir in $(ls inputs); do
  echo
  echo --------------------------
  echo $dir
  echo --------------------------

  (
    set -e
    cd inputs/$dir
    rm -rf bids output log
    $BL2BIDS > log 2>&1 || { echo "bl2bids exited with an error (see inputs/$dir/log)"; tail -5 log; exit 1; }
    [ -f check.sh ] && ./check.sh
    broken=$(find bids -type l ! -exec test -e {} \; -print)
    [ -z "$broken" ] || { echo "links that point nowhere:"; echo "$broken"; exit 1; }
    [ -f expected ] || { echo "no expected file"; exit 1; }
    tree --noreport bids > output
    diff expected output
  )
  ok=$?

  if [ $ok -eq 0 ] && known $dir; then
    echo "---> $dir passes but is listed in known-failures: remove it from the list"
    failed="$failed $dir"
  elif [ $ok -eq 0 ]; then
    echo "---> passed"
  elif known $dir; then
    echo "---> known failure: $(grep -E "^$dir([[:space:]]|$)" known-failures)"
  else
    echo "---> FAILED"
    failed="$failed $dir"
  fi
done

echo
if [ -n "$failed" ]; then
  echo "failed:$failed"
  exit 1
fi
echo "all cases passed (or are known failures)"
