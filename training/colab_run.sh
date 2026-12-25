#!/bin/bash
# Trains both models one after the other. Runs on its own, so a refreshed Colab page doesn't stop it.
# Results are kept in /content/runs and copied to Google Drive every five minutes when Drive is connected.
which 7z > /dev/null || apt-get install -qq p7zip-full > /dev/null 2>&1
cd /content; R=/content/runs; D=/content/drive/MyDrive/camguard_runs; mkdir -p $R; H=${WEAPON_HOURS:-3.2}
[ -d $D/weapon_v4 ] && [ ! -d $R/weapon_v4 ] && cp -r $D/weapon_v4 $D/fight_v2 $R/ 2>/dev/null
# fight videos that were cut on an earlier day (saved on Drive as one file) are used again
[ -f $D/fight_windows.tar ] && [ ! -f data_fight/windows.json ] && mkdir -p data_fight && tar -xf $D/fight_windows.tar -C data_fight
# --inplace: a replaced file would otherwise go to the Drive bin and use up the free space
(while true; do sleep 300; [ -d /content/drive/MyDrive ] && mkdir -p $D && rsync -a --inplace --exclude 'epoch*.pt' $R/ $D/; done) & S=$!
(nice -n 19 python -u repo/training/train_fight_v2.py --data /content/data_fight --out $R/fight_v2 --prepare-only > prepare.log 2>&1) & P=$!   # fight videos are fetched while the weapon model trains
[ -f $R/weapon_v4/weapon_metrics.json ] || python -u repo/training/train_weapon.py --data /content/data_weapon --out $R/weapon_v4 --batch 32 --hours $H --resume --model ${WEAPON_START:-yolo26s.pt}
wait $P; grep -E "SKIPPED|get_|removed|ready" prepare.log
[ -f $R/fight_v2/fight_metrics.json ] || python -u repo/training/train_fight_v2.py --data /content/data_fight --out $R/fight_v2
mkdir -p result; cp $R/weapon_v4/weapon.pt $R/weapon_v4/weapon_metrics.json $R/fight_v2/fight.pt $R/fight_v2/fight_metrics.json $R/fight_v2/fight_split.json result/
(cd result && zip -q ../camguard_models.zip *); [ -d /content/drive/MyDrive ] && rsync -a --inplace --exclude 'epoch*.pt' $R/ $D/; kill $S; echo ALL DONE
