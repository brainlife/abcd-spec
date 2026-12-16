#!/bin/bash
#Two DWI inputs map to the same BIDS name: the second links nothing and must not replace
#the first input's sidecar (brainlife/abcd-spec#58), so PhaseEncodingDirection stays the first's.
set -e
f=bids/sub-test004/ses-1/dwi/sub-test004_ses-1_dwi.json
[ -f $f ] || { echo "$f missing"; exit 1; }
[ "$(jq -r .PhaseEncodingDirection $f)" == "j-" ] || { echo "sidecar replaced: PhaseEncodingDirection $(jq -r .PhaseEncodingDirection $f)"; exit 1; }
echo "check.sh all good"
