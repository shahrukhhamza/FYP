# CamGuard AI app guide

## Start
```
python3 -m pip install -r requirements.txt
python3 app.py          # then open http://localhost:8000
```
First run: the page shows "Create the administrator". There is no default password. All accounts live in `data/users.db` (passwords stored as PBKDF2-SHA256 hashes (600k rounds), never in plain text). The session key is `data/secret.key`. Delete both files to reset all accounts.

## Roles

Three roles only.

| Role | Watch cameras | Cameras, zones, check files | Confirm or reject alerts, send guards, cases | Evidence log | Playbooks | Staff Watch (all desks) | Site settings | Manage users |
|---|---|---|---|---|---|---|---|---|
| Administrator | yes | yes | yes | yes | yes | yes | yes | yes |
| Control-room operator | yes | yes | yes | yes (read) | no | own desk only | no | no |
| Security guard (phone app) | only alerts sent to them | no | real or normal for their own alert | no | no | no | no | no |

Accounts made earlier as "supervisor" or "auditor" now sign in as control-room operators.

The server checks the role on every request, not only in the menu, so hiding a button is not the only protection.

## Password and sign-in rules
- At least 12 characters, with a lowercase letter, an uppercase letter, a number and a symbol.
- No common words (password, qwerty, admin, camguard ...), not containing the username, no character repeated 4 times in a row.
- The page shows a live strength bar and checklist while typing; the server enforces the same rules.
- 5 wrong passwords from one device make that device wait 5 minutes, so a stranger cannot lock the real person out. 50 in a row on one account lock it. Changing a password signs out every other device. Sessions last 12 hours and renew while the page is in use, use an HttpOnly SameSite cookie, and are signed (HMAC).
- The last active administrator cannot be removed or demoted.
- Every sign-in, failed sign-in, logout, password change and user change is written to the hash-chained evidence vault (`data/vault.jsonl`). The vault now survives restarts.

## Who it is for (panel scope, December 2026)
CamGuard AI is sold to control rooms, Safe City monitoring centres and hostels. RFID and the shop setting were removed. Pick the site type in Setup, Site: it sets sensible limits for Staff Watch and the suspicious-activity rules (you can still change each number).

| Site type | Staff Watch limits (asleep / away / phone / not facing / time to answer) | Loitering / unattended bag |
|---|---|---|
| Control room | 20 s / 60 s / 20 s / 30 s / 20 s | 90 s / 90 s |
| Safe City | 15 s / 45 s / 15 s / 30 s / 15 s | 120 s / 60 s |
| Hostel | 20 s / 60 s / 20 s / 30 s / 20 s | 60 s / 120 s |

## How CamGuard responds (the core loop)
CamGuard is a response system, not only detection. Every alert runs this loop, and every step is timed and written to the evidence log:

1. **Detected.** A camera rule fires (weapon, climbing, loitering, tamper, sleeping operator, duress...). The control room gets a red alarm bar with a repeating sound on every page.
2. **Guard alerted, automatically, within a second.** The nearest guard on shift who covers that camera gets it on the guard phone app (photo with faces blurred, place, what to do), which has the alarm (SMS simulated). The control room does not have to click anything first.
3. **No answer? Next guard.** If the guard does not press "On my way" within the limit (threat 30 s, suspicious 60 s, camera 120 s; set per playbook), the next guard is sent. If nobody answers, the supervisor and control room are told.
4. **On the way, on scene.** The guard presses "On my way" then "I'm there". Late arrival is flagged. The control room can also mark these if the guard reported by radio.
5. **Verdict: real or normal.** The guard on scene (or an operator from the video) says what it was. *Normal* needs a reason (resident, visitor, animal or shadow, drill, camera glitch, other) and the guard stands down. *Real* starts the backup plan at once (supervisor and the playbook list), opens a case, and offers "Alert the police".
6. **Under control: closed.** The guard or an operator closes it with what was done (person sent away, handed over, police called, area secured...). The case gets the note and the full timeline.

The **Response** page shows how fast guards were sent, answered and arrived, the share within the limit, real vs normal, the reasons for false alarms, and each guard's record. The **Simulator** has a "Response drill" that raises a test alert on a real camera so you can time the whole loop with a real guard.

Guard accounts: create an account with the role **Security guard (phone app)**, then put that username in the guard's profile (Setup, Guards). Guards sign in at `/staff` and see only the alerts sent to them.

## Human in the loop
The AI finds, a person decides, and those decisions improve the AI. A person is involved in three places:

1. **During an incident.** An alert goes to a guard, but a person says if it is real. Nothing goes to the police without a person.
2. **After it.** Every fight or weapon alert that was decided becomes a labelled example by itself. On **Review**, staff can also report an event the AI missed (it saves the last 10 to 30 seconds of that camera), correct an answer, and check the moments the AI was unsure about. Those come first because they teach it the most.
   Answers about fight alerts also count at once, for that camera only. After two alerts marked not real, the camera needs a clearer fight before it raises the next one. It never goes above 0.8 (most real fights score above 0.9) or above a real fight seen on that camera, and a fight reported as missed sets it back. Moments below the new level can still go to Review. Every change is in the evidence log.
3. **Before a new model runs.** An administrator downloads the answered clips, trains with them, and uploads the new `fight.pt`. CamGuard compares it with the running model on clips that were kept back from training. It can only go live if it finds at least as many fights, has no more false alarms, is better in one of the two, and an administrator approves it. "Go back" returns to the model before.

Good to know:
- About one in three fight and normal clips is kept for testing and is never in the download. Clips from one camera within ten minutes stay on the same side, so the test is not a copy of the training. The comparison needs at least 5 fights and 5 normal clips; that is a small test, so collect more before trusting it.
- "Can't tell" and "Something else real" are not used for training.
- Saving unsure moments is off until an administrator turns it on, because it stores video of people when there was no alert. The time limit for old videos also deletes these clips.
- People see the clips with faces blurred. The download has visible faces, because a model has to learn from what the camera sees. Only an administrator can download it and it is written to the evidence log.
- Weapon answers are in the download too, but a real weapon needs a box drawn around it first, and a new weapon model is installed by hand in `weights/`. Training itself does not run inside the app: it needs a graphics card (the Colab notebook in `training/`).
- Drills are never counted.

## Ring a guard's phone

Guards use the CamGuard Android app, which has the alarm. The guard page in a phone's browser shows the same alerts, but it only rings while it is open. The phone must be able to reach the computer that runs CamGuard, for example on the same Wi-Fi.

## Know when CamGuard stops, and delete old videos

Both are in Settings, Site and alerts, under Running and privacy.

- **Warn me if CamGuard stops:** a computer that is off cannot send anything, so CamGuard calls a free outside service (healthchecks.io) every minute. When the calls stop, that service warns you. Nothing about the site is sent, only the call itself.
- **Delete old videos:** pick how many days to keep the photo and clip of each alert. It is off until you set it. Alerts in a case keep theirs, and the written record always stays. Each deletion is written to the evidence log, so it does not show up as tampering.

## Screens
Full-width layout: a slim left rail on desktop, a bottom bar on phones, light and dark themes. Colours always mean the same thing: red is confirmed, amber is likely, blue is possible.

| Screen | What it shows |
|---|---|
| Command Center (`#live`) | Red alarm bar for new threats and late responses, counters (active incidents, time to reach the scene, cameras online, control-room staff), an Active response board showing each incident's guard and stage with a live timer, a video wall with 1x1 / 2x2 / 3x3 / 4x4 layouts and filters (All, Needs a look, Desks), and an "Is it real?" queue with Real / Normal. Keys: J and K move, C real, R normal. |
| Incident (`#incident/N`) | The response tracker (Detected, Guard alerted, On the way, On scene, Verdict, Closed with times), the guard on it with Call and Send another, the What to do checklist, Real / Normal and Close, a 10-second clip (5 s before, 5 s after) with faces blurred, how sure the system is, what it saw, the camera and its guard, the timeline, the decision, the response-plan steps, acknowledge, and "Send to police" (after confirm). |
| Staff Watch (`#staff`) | Every monitoring-desk camera with the operator, their state (attentive, eyes closed or head down, away from desk, on phone, not facing screens), attention today, and a shift report per day. The operator is nudged on their own screen first ("Are you there?"); only if nobody answers is the supervisor alerted. |
| Camera Health (`#health`) | Uptime in the last 24 hours, 7-day bars, and lens / frozen / loop / clock checks for every camera. |
| Cases (`#cases`, `#case/N`) | Confirmed incidents become cases with notes, status, clip, integrity check (log chain, snapshot hash, clip hashes) and a printable report. Unmasking faces needs a written reason, lasts 15 minutes and is logged. |
| Playbooks (`#playbooks`) | Who is told, in what order and how (CamGuard app, SMS, call) for threats, camera problems and staff problems. A safety check refuses plans that would wake nobody, and Dry run shows what would happen. |
| Setup (`#setup/...`) | Site (type, name, duty phone, limits), cameras, guards, accounts, roles. Each camera has a role: scene or desk (Staff Watch). |
| Zones (`#zones/ID`) | Draw on the camera picture: restricted, after hours (with a time window), loitering, entry (tailgating), no littering (mark only the floor), key areas, and a wall-top line for climbing. |
| Simulator (`#sim`) | Benchmark: injects known faults (blackout, cover, blur, move, glare, frozen, loop, noise) into test clips and compares CamGuard with a simple baseline (recall, false alarms, time to detect, cameras per core). Also "Cut video" on a live camera to test offline alerts. |
| Evidence (`#log`) | The hash-chained log with an integrity banner, including clip problems. |
| Guard app (`/staff`) | Works on a phone (bottom tabs) and on a laptop (sidebar, two columns). **Now**: the alert sent to them with sound and vibration, snapshot, live view, On my way, I'm there, Real or Normal, checklist, Under control, call the control room, Need backup; when calm, an all-clear card, shift stats, today's rounds and a hold-for-2-seconds silent SOS. **Cameras**: their own cameras live (they cannot open others). **Report**: report something with a type, place, photo and note; it reaches the control room as an alert. **History**: alerts answered, average time to scene, a weekly chart and past alerts. **Me**: On duty / Break / Off (guards on break are sent last, off shift never), area, radio, shift, backup guard, light or dark. |
| Review (`#review`) | Where people teach the AI: moments it was unsure about, everything already checked, how often each detection was right on this site, the test results of every detection (for the panel), and the steps to approve a new model. See Human in the loop. |
| Response (`#response`) | Response times, real vs normal, false-alarm reasons and each guard's record for today, 7 or 30 days. |
| Owner page (`/owner`) | Phone page for the owner or warden: site status, recent alerts, and a call-the-duty-phone button. |

**Recorded clips.** An upright phone video is turned the right way up before anything looks at it (`camguard/clip.py`). People and weapons are looked for from the first second, only tampering waits for the 5 seconds in which the normal view is learned, and a clip that starts over keeps that view. Check a file watches a video the way a camera does: it lists the seconds at which a weapon was seen, shows the clearest picture, and says so when something was seen too briefly for an alert. Weapons are checked in the first 3 minutes of a file.

## What the system detects
- Camera tampering and fake video (from before): blackout, covered or sprayed lens, blur, moved camera, glare, frozen picture, looped video, clock drift over 10 s, and camera offline.
- Threats (from before): weapon (YOLOv8 `weights/weapon.pt`) plus hands raised (pose). Two signals together raise the level. Hands raised means both forearms point up, the hands are apart and at about shoulder height or higher (`camguard/posture.py`), so drinking or holding a phone with both hands does not count. It found 5 of 6 of our own clips with 1 false signal in 31 others (the rule was chosen on these clips), and on 39 ordinary CCTV recordings (3.2 hours) false signals fell from 26 to 14.
- Suspicious activity (new): person in a restricted zone, person in an after-hours zone, loitering, tailgating at an entry, climbing over a wall-top line, fight (a trained video model, see Fight model below), unattended bag, littering and a person who falls and stays down (see below).
- Staff Watch (new): from a desk camera, the operator is away from the desk, on the phone (YOLO "cell phone"), asleep or head down, eyes closed (only trusted after open eyes were seen in the last 5 minutes), or not facing the screens. A state must hold for 2 seconds before it counts.

Every alert goes through the same verification (possible, likely, confirmed) and the same response loop. Guards are sent automatically, but nothing goes to the police or outside the site without a person saying it is real. Repeated camera, offline and staff alerts are merged into the waiting one ("Seen again") instead of piling up.

## Files
- `app.py`: the FastAPI server, camera threads, incidents, cases, playbooks and all routes.
- `camguard/`: `upkeep.py` (running check, old-video deletion), `detector.py` (tamper), `authenticity.py` (frozen, loop, clock), `weapon.py` and `posture.py` (threat signals), `verify.py` (verification), `vault.py` (hash chain), `auth.py` (accounts), `escalation.py` (Telegram, SMS, calls), `playbook.py`, `cases.py`, `health.py`, `vision.py` (YOLO loading, face blur, eyes), `staffwatch.py` (Staff Watch), `eyes.py` (eyes open or closed), `response.py` (guard dispatch, timing, verdict, close), `activity.py` (suspicious-activity rules), `review.py` (human in the loop: answers, training download, comparing and approving models), `simulator.py` (benchmark).
- `static/`: `index.html`, `app.css`, `app.js` (core, Command Center, incident), `pages.js` (all other screens), `staff.html`, `owner.html`. No build step.
- `samples/cam1.mp4`, `samples/cam2.mp4`: test clips used by the simulator.
- `tools/get_demo_clips.py`: downloads real sample footage (street, corridor, yard, hall, store, desk, parking) into `samples/real/`. Run `python tools/get_demo_clips.py`, then add each clip in Cameras, Add a camera (upload it, or paste its full path as the source). Footage: Intel IoT DevKit sample videos (CC BY 4.0) and OpenCV `vtest.avi` (Apache 2.0). Credit them in the report.
- Data (created on first run, not shared): `data/users.db`, `data/secret.key`, `data/settings.json`, `data/cameras.json`, `data/guards.json`, `data/incidents.json`, `data/cases.json`, `data/playbooks.json`, `data/staffwatch.json`, `data/health.json`, `data/vault.jsonl`, `data/snaps/`, `data/clips/`, `data/reviews.json`, `data/review/`, `data/models/`.

## Fast engine

On Intel and AMD processors the AI models run through OpenVINO, Intel's own engine, which `requirements.txt` installs. It was 2 to 3 times faster in our speed check. The full tests gave the same result as before: 35 of 38 fights with 4 false alarms, and 7 of 12 weapon clips with 0 of 25. The first start converts the models into `data/fast/`, which takes a few seconds more. If it does not work on a computer, the app uses PyTorch as before. `CAMGUARD_ENGINE=torch` turns it off.

## Fight model

`weights/fight.pt` is an S3D video network, pretrained on Kinetics-400 and trained by us on Kaggle (`training/CamGuard_kaggle.ipynb`, `training/train_fight_v2.py`). It looks at two seconds of movement, about once a second, while two or more people are in view. Two of the last three looks must agree before an alert. A person always checks. If the file is missing, an older arm-movement rule runs instead.

Tested on clips it never saw. Clips from the same source video are never in both groups.

| Test | Clips | Right | Fights found | False alarms |
|---|---|---|---|---|
| **Both models together**, CCTV, as the app watches (5 pictures a second) | 76 | 93.4% | 35 of 38 | 2 of 38 |
| First model alone, same test | 76 | 90.8% | 35 of 38 | 4 of 38 |
| CCTV, full video | 76 | 82.9% | 31 of 38 | 6 of 38 |
| Phone and web videos | 302 | 94.4% | 139 of 151 | 5 of 151 |
| Street and CCTV fights (RWF-2000) | 400 | 86.0% | 164 of 200 | 20 of 200 |
| Real crime cameras (UCF-Crime) | 57 | 86.0% | 14 of 21 | 1 of 36 |
| Hugs, high fives and rough play (AIRTLab) | 44 | 84.1% | 20 of 20 | 7 of 24 |

Each number is for one short clip, not for a full day of video, and the CCTV test is small. The first model (`training/results/first_model/`) found 28 of 38 with 4 false alarms on the first test and was slightly better on phone and web videos (144 of 151, 3 false). On the same CCTV clips the older rule found 0 of 38 fights.

**Two models as a team (27 December 2026).** `weights/fight_second.pt` is the same kind of network from a later training that also saw ordinary CCTV. Alone it is about as good as the first (33 of 38, 1 false alarm). They make different mistakes, so the app takes the average of both, with the alarm level at 0.55. The second one is asked only when the first sees anything at all, so a quiet camera costs nothing extra. Compared in the way the app watches, two of three windows in a row:

| Test | First model alone | Both together |
|---|---|---|
| CCTV fights found | 35 of 38 | 35 of 38 |
| CCTV false alarms | 5 of 38 | 2 of 38 |
| Hugs, high fives and rough play called a fight (AIRTLab, partly seen in training) | 4 of 30 | 1 of 30 |
| Alerts in 14 busy MEVA recordings, some from cameras the second model learned from | 6 | 0 |
| Alerts in 24 other MEVA recordings (2 hours), from cameras it never learned from | 3 | 0 |

The level was chosen on these same tests, and anything from 0.45 to 0.6 gives nearly the same result, but expect a little less on a new camera. The other rows in the first table are for the first model alone.

We also trained a larger model (MViT). In the app's way of watching it found 37 of 38 but gave 6 false alarms and took about twice as long, so the total was the same and we did not use it. If a `weights/fight_large.pt` is ever added, the app uses it on fast computers.

## False alarms per hour

Short clips cannot show how often a guard is disturbed, so `training/false_alarms.py` runs the whole camera check of the app over ordinary CCTV (MEVA, Kitware and IARPA, CC BY 4.0) and counts every alert. All of them are false, because nothing bad happens in it. On 56 recordings from 28 cameras (4.7 hours) it gave 7 alerts, 1.5 per hour: 6 "possible fight" (5 of them in five minutes of one busy sports hall, which the app shows as one alert that repeats) and 1 "possible robbery" (a paper cup taken for a gun while people drank coffee). It also had 8 false weapon sightings, which raise no alert alone. Most of these cameras are quiet: only 7 of the 56 recordings had people in view most of the time, and 6 of the 7 alerts came from two of those 7. So expect many more alerts on a busy camera than the average says.

## Littering and falls

Both are rules without a trained model of their own, so they need no training when a camera is added.

**Littering** (`camguard/litter.py`) works inside a "No littering" zone drawn on the floor. The camera remembers how the floor looks. A small new thing with a clear outline, lying where someone just was, that stays for 8 seconds after they walked away, is reported once as "possible". It does not know what the thing is. There is no public CCTV set of littering, so we placed pictures of bottles and cups on real CCTV where people had walked: it found 38 of 68 (most of the missed ones are under 10 pixels, hard to see, or among furniture). On the same 48 recordings (4 hours) it gave 9 false alarms with the whole picture as the zone, mostly moved chairs, tables and people who sit still, which a zone on the floor leaves out. The rule was adjusted on these recordings. Real littering clips must confirm it.

**Falls** (`camguard/fall.py`) use the body points: upright, then flat within about three seconds with a deep drop of the shoulders, and still down three seconds later. It needs no zone. Tested on the GMDCSA-24 videos (Alam et al., MIT licence). It was built with two of the four people there: 35 of 41 falls, no false alarm in 39 everyday clips. On the other two people it found 13 of 18 falls from standing or walking to the floor, and 20 of 38 when falls onto a bed or from sitting are counted too, with 5 false alarms in 42 clips (push-ups, floor exercises and lying down on a bed). Most missed falls are ones where the pose model loses the person on the floor.

The false alarm count above was repeated with both new checks and the new hands-raised rule switched on 56 recordings, 4.7 hours: 6 possible fights and, with the whole picture as the zone, 8 possible litterings; the soft-shadow check in `litter.py` was added after this run. No false fall, unattended bag or robbery alarm came up. The 6 possible fights are from before the second fight model; with it the same recordings give none. Most of these cameras are quiet, so a busy camera will give more.

## Loitering and left objects

**Loitering** (`camguard/stay.py`). The tracker loses people or gives them a new number all the time, so a timer for each number started again and again. Now a stay goes on when the clothes have the same colours and either the number is the same or the person is where the last one was lost, for up to 20 seconds. Tested on the 16 MEVA recordings with the most people (80 minutes), with the whole picture as a 60 second zone and every alert checked by eye. In the recordings without a dense crowd it gave 10 alerts and 9 were right; the old timer gave 3. In two packed halls and a gym about 6 in 10 were right, because it mixes up people who stand close together in similar clothes. So draw the zone at a gate, a wall or a corridor, not across a busy hall. How many people it still misses was not counted.

**Left bags and other objects** (`left_objects()` in `camguard/litter.py`). The general model rarely recognises a bag on CCTV: when we placed pictures of 62 bags and suitcases on real CCTV where people had walked, the old rule found 2. Now the camera also reports a new thing that stays on the floor with nobody near it for the site type's time, like littering but bigger and in the whole picture. It found 34 of 68. Most missed ones are small, or stand against something of the same colour. In 4 hours of ordinary CCTV it gave 3 alerts: one was a bicycle someone had really left, two were false. Run inside the app it also found a real backpack on the ground.

## Weapon model

`weights/weapon.pt` is a YOLO model trained on Kaggle (`training/train_weapon.py`) with three classes: gun, knife and object (phone, wallet and other things held like a weapon, which never raise an alert). It looks at 640-pixel pictures, every second one, and every one for a second after a sighting. An alert needs a weapon in about the same place in three of the last five looks, because false sightings jump around. A box over more than a third of the picture is ignored. On 37 of our own shop clips that were not used to train it, watched exactly as the app does, it found 7 of 12 weapon clips (close 4.5 of 6, small or far 2.5 of 6) with no false alarm in 25 normal clips. About 1 of 38 normal public CCTV clips and 3 to 4 of 38 fight clips gave a false alarm. The rule was chosen on these same clips, so expect a little less on a new camera.

**Sharp clips.** A recorded clip with a long side of at least 1,280 pixels, such as a phone video, is looked at 1,280 pixels large, in Check a file and when it plays as a camera. On 12 CCTV recordings of ordinary people (12 minutes, 10 of them sharp) this gave 1 false alarm, the same as 640 pixels. On three of our own phone clips with a gun the larger picture found 2 and the smaller one 1, with a false alarm on a ceiling fan at the smaller size. This is a small test: one run per clip on three gun clips, made before this was built into the app, and the exact picture size used there is still to be confirmed. Smaller pictures are never enlarged: on our 640 by 480 clips enlarging to 960 found hardly more and gave false alarms in 4 to 5 normal clips, where 640 gave none. A larger look takes about four times as long, so live cameras stay at 640, and a slow computer goes back to 640 for clips that play as a camera.

We also tried zooming in on each person before looking for a weapon. It found a little more but gave several times more false alarms (sleeves, shoes, bags and hands), so it is not used. The next training (`training/train_weapon.py`) adds normal CCTV pictures and zoomed-in pictures to fix this. The training of 27 December did use them, and it was worse: 1.5 of 12 weapon clips at the same setting, and more false alarms than weapons gained at lower settings. So the model from 26 December stays. To repeat the test: `python training/test_weapon.py --clips <folder>`

Data to cite in the report:
- Real Life Violence Situations: Soliman et al., "Violence Recognition from Videos using Deep Learning Techniques", 2019.
- Surveillance camera fights: Aktı, Tataroğlu and Ekenel, "Vision-based Fight Detection from Surveillance Cameras", 2019.

The video clips belong to their owners, so check each dataset's terms before any commercial use. YOLOv8 is AGPL-3.0; a closed commercial product needs an Ultralytics licence.

To repeat the app test: `python training/test_fight.py --surv <folder of the CCTV clips> --split training/results/split.json`

## How to demo

Quickest: open Drills, then Start the demo. A recorded CCTV fight plays as a camera and the real model has to catch it. The clip was not used in training, but it is from the test group, so call it a demonstration and not extra proof.

1. Start the app, create the administrator, set Setup, Site to Hostel or Control room.
2. Add guards in Setup, Guards, and a guard account for one of them (role Security guard). Open `/staff` on a phone and sign in as that guard.
3. Add a scene camera (webcam or a clip) and a desk camera (your laptop webcam, role "Desk", with an operator name).
4. Draw a zone on the scene camera. Walk into it: the alarm bar sounds in the control room and the guard's phone rings at the same moment. On the phone press On my way, I'm there, then Real or Normal. Watch the tracker move on the incident page.
5. At the desk camera, look at your phone or close your eyes: the operator sees "Are you there?", and if nobody presses "I'm here", the supervisor gets a staff alert.
6. Say Real on an alert: backup is alerted, a case opens. Close it with what was done, then open the case and print the report.
7. Open Review: show the decided alerts, report a missed event, and the New model tab, to explain the human in the loop.
8. Open Response for the times, and run the Simulator benchmark and a Response drill.

## Limits to say honestly
- SMS, phone calls and the police step are simulated. Alerts in the CamGuard app are real. The phone must reach the CamGuard computer.
- Staff Watch and the activity rules were tested on synthetic clips. They need real footage from a monitoring room and a hostel gate to tune the limits.
- The fight model missed 3 of 38 CCTV fights in testing, and about 1 in 3 on UCF-Crime. It has not been tested on our own site's cameras.
- Eye closure uses Google's MediaPipe face model (`camguard/eyes.py`). On public pictures of clear faces it found 82% of closed eyes and called 2% of open eyes closed (the older check: 84% and 25%). It needs a clear face with about 14 pixels between the eyes; otherwise it gives no answer and the system goes by head-down and away checks.

## Security notes (for the report)
- Run it on a trusted network or behind HTTPS (a reverse proxy). Over plain http the cookie is not encrypted.
- Accounts are local to this machine. There is no email reset: an administrator resets passwords. If the administrator forgot theirs, stop the app and run `python tools/reset_password.py`.
- Weapon detections need a human to confirm; small and far weapons are often missed (about 2.5 of 6 found on our own clips).
- Faces in snapshots and clips are blurred by default. Desk cameras are used only for attention checks.

## When the real cameras arrive

1. **Setup, Cameras and zones, Add camera.** Pick the brand, type the camera IP, user name and password, press **Test connection**. You see one picture and any problem in plain words. Use the camera's lower-quality stream (substream, 720p) if the laptop is slow. Run `./run-local.sh check` once (Windows: `run-local.bat check`): it measures the computer, says how many busy cameras it can watch, and picks the accurate or the small models for it.
2. **Edit zones** for each camera: gate line, restricted areas, after-hours areas, key areas for tamper detection.
3. Add one desk camera for Staff Watch, and the guards with their phone accounts.
4. **Setup, Go-live check** lists what is still missing, with a link to fix each item.
5. **Download setup** saves cameras, zones, guards and limits in one file (no video; camera passwords are hidden, so type them again with Change address) to restore on another laptop.

### Scoring real clips

Put clips and a `labels.csv` in a folder (see `tools/labels.example.csv`) and run, with the app running:

    python tools/score_clips.py clips/labels.csv --user sara --password "..."

It replays each clip through the real pipeline and writes `score_report.md`: events caught, missed and false alarms, with recall and precision per type. This is the table for the report and the panel.

## If something looks wrong
- **Red "No connection to CamGuard" bar:** the page lost the CamGuard computer. The screen is not up to date. Check that `python app.py` is running. Guards use the radio until it goes away.
- **Everyone is asked to sign in after an update:** normal once, after the December 2026 security update.
- **Keyboard in the console:** R = real incident, N = normal activity. Both ask before anything happens.
- **A camera comes back by itself:** its offline alert closes on its own if no guard had been on the way.
