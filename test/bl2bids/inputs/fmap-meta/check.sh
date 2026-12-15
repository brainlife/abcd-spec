#!/bin/bash
#The dataset has no phasediff.json: its sidecar is written from the fieldmap's metadata
#(brainlife/abcd-spec#54), with IntendedFor pointing at the BOLD run.
set -e
f=bids/sub-test002/fmap/sub-test002_phasediff.json
[ -f $f ] || { echo "$f missing"; exit 1; }
[ "$(jq -r .EchoTime1 $f)" == "0.00492" ] || { echo "bad EchoTime1"; exit 1; }
[ "$(jq -r .EchoTime2 $f)" == "0.00738" ] || { echo "bad EchoTime2"; exit 1; }
[ "$(jq -c .IntendedFor $f)" == '["func/sub-test002_task-rest_bold.nii.gz"]' ] || { echo "bad IntendedFor $(jq -c .IntendedFor $f)"; exit 1; }
#entities and brainlife-only fields are not sidecar fields
[ "$(jq -c 'has("subject") or has("nifti_headers")' $f)" == "false" ] || { echo "non-sidecar fields kept"; exit 1; }
echo "check.sh all good"
