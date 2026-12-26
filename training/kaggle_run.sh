#!/bin/bash
# Trains on Kaggle (Settings: Accelerator "GPU T4 x2", Internet on; then Save Version, Save & Run All). It runs with the browser closed.
# ONLY=weapon bash kaggle_run.sh trains only the weapon model.
# The fight model uses the first GPU, the weapon model the second one.
# Stops by itself before Kaggle's 12 hours, because a run that is cut off keeps no output files.
which 7z > /dev/null || (apt-get update -qq; apt-get install -qq p7zip-full) > /dev/null 2>&1
pip install -q ultralytics kagglehub
R=${OUT:-/kaggle/working/runs}; T=${TMP_DATA:-/kaggle/temp}; H=$(cd "$(dirname "$0")" && pwd); LIMIT=${LIMIT_S:-39600}; mkdir -p $R/fight_v2 $R/weapon_v5 $T
# work of an earlier run, added to the notebook as an input
for f in $(find /kaggle/input -path '*fight_v2/*' -type f 2>/dev/null); do cp -n $f $R/fight_v2/; done
W=${WEAPON_START:-$(find /kaggle/input -name 'weapon_*.pt' 2>/dev/null | sort | tail -1)}; [ -n "$W" ] || W=$(ls $H/../weights/weapon.pt $H/start/weapon_*.pt 2>/dev/null | head -1)
[ -n "$W" ] || { W=$H/../weights/yolo26s.pt; WEAPON_LR=${WEAPON_LR:-2e-4}; }          # no earlier weapon model: start from the general one
G=$(nvidia-smi -L | wc -l); echo "GPUs: $G, weapon start: ${W:-none}"; cd $T
printf 'speed-limit = 1000\nspeed-time = 60\n' >> ~/.curlrc      # a download that stands still for a minute is tried again
say() { date; for l in $R/*.log; do echo "$l: $(tr '\r' '\n' < $l | tail -n 1 | cut -c1-200)"; done; du -sh $T | cut -f1; }
if [ "$ONLY" = weapon ]; then      # two weapon models on the same pictures: the normal one, and one for larger pictures (small weapons, but slower in the app)
  W=${WEAPON_START:-$H/../weights/weapon.pt}; mkdir -p $R/weapon_big
  CUDA_VISIBLE_DEVICES=0 timeout $LIMIT python -u $H/train_weapon.py --data $T/weapon --out $R/weapon_v5 --batch 32 --hours ${WEAPON_HOURS:-7} --lr ${WEAPON_LR:-1e-4} --model $W > $R/weapon.log 2>&1 &
  FIRST=$!
  if [ "$G" -gt 1 ]; then
    while [ ! -f $T/weapon/ready.json ] && kill -0 $FIRST 2>/dev/null; do sleep 60; say; done
    [ -f $T/weapon/ready.json ] && CUDA_VISIBLE_DEVICES=1 timeout $LIMIT python -u $H/train_weapon.py --built --data $T/weapon --out $R/weapon_big --imgsz 960 --batch 12 --hours ${WEAPON_HOURS:-7} --lr ${WEAPON_LR:-1e-4} --model $W > $R/weapon_big.log 2>&1 &
  fi
else
if [ "$G" -gt 1 ] && [ -n "$W" ]; then
  CUDA_VISIBLE_DEVICES=1 timeout $LIMIT python -u $H/train_weapon.py --data $T/weapon --out $R/weapon_v5 --batch 32 --hours ${WEAPON_HOURS:-8} --lr ${WEAPON_LR:-1e-4} --model $W > $R/weapon.log 2>&1 &
fi
CUDA_VISIBLE_DEVICES=0 timeout $LIMIT python -u $H/train_fight_v2.py --data $T/fight --out $R/fight_v2 > $R/fight.log 2>&1 &
fi
while [ -n "$(jobs -r)" ]; do sleep 120; say; done
find $R -name 'epoch*.pt' -delete; rm -f $R/fight_v2/teacher.pt; grep -h RESULT $R/*.log; du -sh $R; echo ALL DONE
