#!/bin/bash
# pair.sh TAG ARGS... : run main's and the branch's s3_weather.py with the same args (S3W_ICON_NATIVE unset)
TAG=$1; shift; S=/tmp/claude-0/s/375805837647/scratchpad; N=$S/noop; P=$S/lab_sp/omvenv/bin/python
unset S3W_ICON_NATIVE; export LAB_SP=$S/lab_sp
cd /home/user/epex-forecast-lab
timeout 1100 $P -I $N/main/s3_weather.py "$@" --out $N/out/${TAG}_main.parquet > $N/out/${TAG}_main.log 2>&1
timeout 1100 $P -I lab/inputs/s3_weather.py "$@" --out $N/out/${TAG}_branch.parquet > $N/out/${TAG}_branch.log 2>&1
echo "$TAG done"
