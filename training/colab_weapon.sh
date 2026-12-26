#!/bin/bash
# Trains only the weapon model on Google Colab (one GPU). A copy goes to Google Drive every five minutes, and a stopped run continues from there.
which 7z > /dev/null || apt-get install -qq p7zip-full > /dev/null 2>&1
cd /content; R=/content/runs; D=/content/drive/MyDrive/camguard_runs; mkdir -p $R
[ -d $D/weapon_v6 ] && [ ! -d $R/weapon_v6 ] && cp -r $D/weapon_v6 $R/
save() { [ -d /content/drive/MyDrive ] && mkdir -p $D && [ -d $R/weapon_v6 ] && rsync -a --inplace --exclude 'epoch*.pt' $R/weapon_v6 $D/; }
(while true; do sleep 300; save; done) & S=$!
python -u repo/training/train_weapon.py --data /content/data_weapon --out $R/weapon_v6 --batch 32 --hours ${WEAPON_HOURS:-3.5} --resume --model repo/weights/weapon.pt
save; kill $S; grep -h RESULT /content/train.log; echo ALL DONE
