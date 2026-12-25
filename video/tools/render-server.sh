#!/usr/bin/env bash
# Renders one of the Blender films on a Linux GPU server: one Blender process per GPU, all sharing one frame folder
# (the film scripts claim each frame with a .lock file and skip finished ones, so this can be stopped and restarted).
#
#   bash video/tools/render-server.sh <blender script> <frames folder>
#   e.g. bash video/tools/render-server.sh blender/razorbill/skyfall_field.py video/out/work/skyfall/blender/frames
#
# Environment for the film script passes straight through (FIELD_FRAMES=0-299, LAUNCH_FRAMES=..., ...).
# BLENDER=/path/to/blender skips the download. Logs: <frames folder>/../logs/gpuN.log
set -euo pipefail
cd "$(dirname "$0")/../.."
SCRIPT=$1 FRAMES=$2
BLENDER_VERSION=5.2.3
if [ -z "${BLENDER:-}" ]; then
  if [ ! -x "blender-$BLENDER_VERSION-linux-x64/blender" ]; then
    # into a temporary folder first, so a second copy of this script never runs a half-unpacked Blender
    rm -rf .blender-dl && mkdir .blender-dl
    curl -fsSL "https://download.blender.org/release/Blender5.2/blender-$BLENDER_VERSION-linux-x64.tar.xz" | tar xJ -C .blender-dl
    mv .blender-dl/blender-$BLENDER_VERSION-linux-x64 . && rmdir .blender-dl
  fi
  BLENDER="$PWD/blender-$BLENDER_VERSION-linux-x64/blender"
fi
GPUS=$(nvidia-smi --query-gpu=index --format=csv,noheader | wc -l)
LOGS="$(dirname "$FRAMES")/logs"
mkdir -p "$FRAMES" "$LOGS"
echo "rendering $SCRIPT on $GPUS GPU(s) into $FRAMES"
rm -f "$FRAMES"/*.lock 2>/dev/null || true   # claims left by a stopped run
for ((g = 0; g < GPUS; g++)); do
  CUDA_VISIBLE_DEVICES=$g "$BLENDER" -b --factory-startup --python-exit-code 1 -P "$SCRIPT" > "$LOGS/gpu$g.log" 2>&1 &
  sleep 20   # stagger the scene builds
done
wait
echo "$(ls "$FRAMES"/*.png 2>/dev/null | grep -vc tmp) frames in $FRAMES"
