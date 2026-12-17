#!/bin/bash

#make sure subject name is cleaned on both json and bids filepath; the T1w's meta.subject
#is "sub-11061", which must land with the T2w's "11061", not in sub-sub11061
subject=$(jq -r .subject bids/sub-11061/anat/sub-11061_T1w.json)
if [ $subject != "11061" ]; then
    echo "bad subject $subject"
    exit 1
fi

echo "check.sh all good"
