# FlyTrap demo video plan

Arbiter Hacks V1, Theme track "Rethinking Waste". Hard limit 3:00, target 2:40. Upload to YouTube (unlisted is fine) or Vimeo. The video must show the project working, so every product shot is a real screen capture of the real app, not a mockup.

Rule for the whole video: no frame from MIVIA-IWDD appears anywhere, not in the cold open, the benchmark section or a thumbnail. We have no licence to redistribute it. All footage of dumps is our own staged footage, listed below.

## 1. Shot list: staged footage

### Camera setup (same for every clip)

- Mount the phone or camera high, 2.5 to 3.5 m up (first-floor window, balcony, top of a ladder clamped to a railing), angled down about 30 to 45 degrees. That is how a street CCTV camera sees a kerb.
- Fixed: tripod or clamp, no hand-holding, no zoom, no pan. Turn off stabilisation if it causes drift.
- Landscape, 1920x1080, 25 or 30 fps, H.264 mp4. Lock exposure and focus (tap and hold on most phones) so the picture doesn't pulse when someone walks in.
- Frame a kerb, wall or corner with clear ground where a pile can be left. Keep house numbers, shop signs and car plates out of frame where you can.
- Record at least 15 s of empty scene before anything happens and 15 s after, so the worker has the 10 s before and after onset that the clip needs.
- Use props that are clearly ours and get taken away straight after: taped cardboard boxes, a bin bag stuffed with paper, an old chair. Do not actually leave waste on a public street. Film on private ground (a driveway, a courtyard, a car park with the owner's permission) if you can.

### Clips

| File | Lighting | What happens | Length |
|---|---|---|---|
| `demo/cam01_day_static.mp4` | Daylight, overcast or shade (avoid hard shadows) | Empty scene 20 s. One person walks in carrying two boxes and a bin bag, puts them down against the wall, walks out without them. Hold on the pile 20 s. This is the main clip used in the live run. | 60 s |
| `demo/cam02_dusk_vehicle.mp4` | Dusk or overcast evening | Empty 20 s. A car pulls into frame, a person gets out, takes a bag or chair from the boot, drops it on the kerb, drives off. Hold 20 s. Shows that vehicles get blurred too. | 75 s |
| `demo/cam03_night_smallbag.mp4` | Night, one street light or porch light | Empty 20 s. A person walks in, drops one small bag at the edge of the light, leaves. Hold 20 s. Run the worker on it beforehand and keep it whatever happens: if it is missed, it becomes the "what doesn't work yet" example. | 60 s |
| `demo/cam01_day_negative.mp4` | Daylight, same spot as clip 1 | Empty 15 s. A person walks through carrying a box and keeps carrying it out of frame. A second person walks past with nothing. Nothing is left behind. Hold 15 s. Expected result: no event in the queue. | 50 s |
| `demo/cam02_day_pickup.mp4` (optional) | Daylight | A pile is already there. A person walks in and takes it away. Tests that removal is not flagged as a dump. | 45 s |

Record each clip two or three times and keep the cleanest take. Name takes `..._t2.mp4` while working, and copy only the chosen one into `demo/` under the exact name above. `demo/` is gitignored; never commit footage.

### Consent

- Everyone who appears (team members or friends) agrees on the record before filming, in a short written note or a voice note: "I agree to be filmed for the FlyTrap hackathon demo and for the video to be published on YouTube." Keep the notes with the raw files, outside the repo.
- Film no passers-by. If a stranger walks into a take, discard that take.
- No children, no faces of anyone who has not agreed, no readable number plates. The worker blurs people and vehicles, but the raw files are not blurred, so treat them as private: keep them on the team drive, delete them after judging.
- Do not show any raw (unblurred) staged frame in the video unless the person in it has agreed to that specifically. The safest plan, used below, is to show raw footage only of the empty scene and the pile after the person has left.

### Loading clips into the app

Use the worker, not `api/seed.py`, for the staged clips. The seed script posts `demo/*.mp4` as they are, without blurring, and it would also turn the negative clip into a fake event. Use seed only with an empty `demo/` (it then makes synthetic clips) if you need filler cards in the queue.

```
C:/dev/venvs/flytrap/Scripts/python.exe -m worker.run --camera cam-01 --source demo/cam01_day_static.mp4 --api http://localhost:8000
```

Map `cam01_*` to `--camera cam-01`, `cam02_*` to `cam-02`, `cam03_*` to `cam-03` (the names in `api/cameras.json`). Before recording, rename the cameras in `api/cameras.json` from "Demo cam 1/2/3" to something readable such as "Alley behind 5th St (staged)", and keep the word "staged" so nobody mistakes them for real city cameras.

## 2. Timed script (target 2:40)

Narration is written to be read at a normal pace, about 150 words a minute. Read it, record it, then cut picture to the voice. On-screen text is a plain lower-third or title card, white on a dark bar, one line, at most eight words.

### 0:00-0:10 Cold open: before and after

- Picture: left half, a 4x4 grid of our own empty staged scenes playing at 16x speed with a clock counter running "00:00 ... 08:00:00" (fake long footage: loop the empty sections of our clips). Right half, the FlyTrap queue with one card. Cursor presses A, the card goes, cut to the map with a new pin dropping.
- On-screen text: "8 hours of footage. 1 clip to check."
- Narration: "Nobody watches eight hours of camera footage to find one dumped mattress. FlyTrap finds the clip, a person approves it, and a cleanup crew gets a ticket."
- Capture: record the queue-approve-map sequence once at the end of the session (section 3 checklist), then reuse the first 4 s here.

### 0:10-0:35 The problem

- Picture: title card with each number as it is spoken, source line under it in small text. Then a still of our staged pile (clip 1, after the person has left).
- On-screen text, in order:
  - "Oakland: nearly $12M on dumping cleanup, FY 2024-25" / source: Oakland City Auditor, April 2026
  - "457 camera incidents, 13% led to a citation" / source: ABC7, August 2024
  - "Paid citations: just over $16,000. Enforcement: over $2M" / source: Oakland City Auditor
- Narration: "Oakland spent nearly twelve million dollars cleaning up illegal dumping last fiscal year. Its dumping cameras recorded four hundred and fifty-seven incidents in a year, and only thirteen percent led to a citation, often because the plate wasn't readable. Paid citations brought in about sixteen thousand dollars, against more than two million to run enforcement. Meanwhile the pile stays on the street until someone complains. FlyTrap uses the same cameras for the part that works: finding the dump fast and getting it picked up."
- Use only these numbers. They are all from `devpost-description-v2.md`; do not add others.

### 0:35-1:25 Live run

- Picture: screen capture, split or sequential:
  1. (0:35-0:45) Terminal on the left third, browser on the right two-thirds showing the empty review queue ("No pending events..."). Type and run the worker command on `demo/cam01_day_static.mp4`. Let the terminal print its progress lines.
  2. (0:45-0:55) Within about 5 s (the page polls every 5 s) the card appears in the queue with the count in the tab going to "Review queue (1)". Zoom in (in the edit) on the card: blurred clip playing, camera name, onset time, confidence, size, type.
  3. (0:55-1:05) Let the clip loop once so viewers see the person walk in blurred, the pile appear, and the person leave blurred.
  4. (1:05-1:12) Press A. Toast: "Approved, ticket created: ...". Stats bar: Approved goes up by one, Open tickets goes up by one.
  5. (1:12-1:20) Click "Tickets": the new ticket with the blurred still, size and priority. Click "Map": the pin at the camera location.
  6. (1:20-1:25) Quick cut: worker run on `demo/cam01_day_negative.mp4`, queue stays empty.
- On-screen text: "Staged footage filmed by our team" (whole segment, small, top-left), then "Worker finds the dump" / "Reviewer presses A" / "Ticket + map pin" / "Walk-past: no alert".
- Narration: "This is footage we staged ourselves, from a camera mounted high like a street camera. The worker reads the video, finds the second the waste was left, and cuts a twenty-second clip. People and the car are blurred before the clip is saved. It shows up in the review queue with the time, the confidence and a rough size. The reviewer watches it and presses A. That creates a cleanup ticket with a photo of the pile, ranked by size and age, and a pin on the hotspot map. Here's someone walking past carrying a box and not leaving it. No alert."
- If the worker misses on the take you record, do not fake it. Use another take or another clip and say which one in the narration.

### 1:25-1:55 The honest benchmark

- Picture: a plain table built in the edit (or a screenshot of `ml/results/*.json` rendered as a table), no dataset frames. Rows appear one at a time.

  | Method (same camera-disjoint split) | F1 | Precision | Recall | Median onset error |
  |---|---|---|---|---|
  | First-frame-only classifier | [TBD] | [TBD] | [TBD] | [TBD] |
  | Frame-difference heuristic | [TBD] | [TBD] | [TBD] | [TBD] |
  | FlyTrap | [TBD] | [TBD] | [TBD] | [TBD] s |

  Footer: "[TBD] fps, [TBD] GB peak memory, RTX 4050 laptop. Scored with the IWDD rule: hit if within 3 s before to 10 s after the dump."
- On-screen text: "Tested only on cameras the model never saw"
- Narration: "We trained on the MIVIA illegal dumping dataset, which we can't show here because we don't have the right to redistribute it. We split it by camera, so every test video comes from a scene the model never saw. That matters: on this data a classifier that only looks at the first frame of a video scores high, because it learns where the video was filmed, not what happened. So it's our first baseline. On unseen cameras it scores [TBD]. A simple frame-difference check scores [TBD]. FlyTrap scores [TBD], with a median timing error of [TBD] seconds. The contest winner's 0.57 was on a private test set we don't have, so we don't compare against it."
- Fill every [TBD] from `ml/bench.py` output in `ml/results/` and nothing else. If FlyTrap does not beat the first-frame baseline, say so plainly; do not drop the row.

### 1:55-2:15 Privacy and human approval

- Picture: side by side, raw frame of the empty scene with our pile (no person) vs the same moment in the stored blurred clip with the person blurred. Then the Reject dropdown open on a card ("Not dumping / Duplicate / Other"), then a short look at the `audit_log` rows (reviewer, action, time, reason) in a SQLite viewer or `sqlite3 flytrap.db "select * from audit_log"` in the terminal.
- On-screen text: "Blurred before storage" / "Nothing dispatched without a person" / "Every decision logged"
- Narration: "People and vehicles are blurred before anything is written to disk, so FlyTrap never stores an identifiable image. It doesn't try to catch the dumper; it gets the waste picked up. Nothing goes out without a reviewer approving it, every approve and reject is logged with who, when and why, and a rejected clip is kept as a 'not dumping' example for that camera for the next retrain."

### 2:15-2:30 What doesn't work yet

- Picture: the result of `demo/cam03_night_smallbag.mp4` (missed, or flagged late, whichever is true), with the timeline marker showing the real drop time vs the prediction.
- On-screen text: "Not solved yet: [TBD, e.g. small bags at night]"
- Narration: "What doesn't work yet: [TBD, one real failure from testing, e.g. a small bag dropped at night at the edge of the light is missed]. We also haven't run it on a real city camera. That's the next step: one or two hotspot cameras for a month next to a sanitation team, comparing time to cleanup with their 311 reports."
- Pick the failure from what actually happened in testing. If clip 3 was detected fine, show the failure you did find instead.

### 2:30-2:40 Close

- Picture: the map with the hotspot circle and open ticket pins, then an end card.
- On-screen text (end card): "FlyTrap" / repo URL / "Arbiter Hacks V1, Rethinking Waste"
- Narration: "FlyTrap: cameras find the dump, a person approves it, the crew picks it up. The code and the full benchmark are in the repo."

Word count of narration is about 400 words, roughly 2:40 at a steady pace. If it runs long, cut from the problem section first, never from the benchmark or the limits.

## 3. Recording checklist

### Before recording

- [ ] Fresh database: stop the API, move `flytrap.db` and `clips/` aside, restart, so the stats bar starts at zero and the queue is empty.
- [ ] Rename cameras in `api/cameras.json` (keep "staged" in the names) and restart the API.
- [ ] Build the web app (`npm run build` in `web/`) and open it from the API at `http://localhost:8000/`, not the Vite dev server.
- [ ] Enter the reviewer name once (for example "Demo reviewer") so the form doesn't appear mid-take.
- [ ] Pre-run the worker on each staged clip in a scratch database to confirm what it does. Write down which clips hit and which miss; the script must match.
- [ ] Fill every [TBD] in the script from `ml/results/*.json`.
- [ ] Map tiles: open the Map tab once beforehand so OSM tiles are cached and load instantly.

### Screen and browser

- [ ] Display resolution 1920x1080, Windows scaling 100% (Settings > Display). If the laptop panel can't do 100% comfortably, record on an external 1080p monitor.
- [ ] Chrome or Edge, new clean profile: no extensions, no signed-in avatar, no saved tabs.
- [ ] Browser zoom 125% so text reads on a phone-sized YouTube player (Ctrl + plus). Check the queue card and stats bar still fit without scrolling.
- [ ] Hide the bookmarks bar (Ctrl+Shift+B). Use full-screen (F11) for browser-only shots.
- [ ] Windows Focus / Do not disturb on; close Discord, Slack, mail and anything that pops notifications.
- [ ] Hide the taskbar (auto-hide) and clear the desktop if it appears.
- [ ] Terminal: large font (18 pt or more), dark theme, clear the screen and history before the take, nothing personal in the prompt or path (use a short prompt).
- [ ] Mouse: turn on cursor highlight or make the pointer larger; move slowly.

### OBS settings

- [ ] Settings > Video: base and output resolution 1920x1080, 30 fps.
- [ ] Settings > Output: recording format mkv (remux to mp4 afterwards via File > Remux Recordings, so a crash doesn't lose the take), encoder NVENC H.264 (the RTX 4050), rate control CQP, CQ level 18 to 20.
- [ ] Settings > Audio: 48 kHz. Record narration separately with a USB or headset mic in a quiet, soft-furnished room; mute desktop audio in OBS for screen takes.
- [ ] Source: Display Capture of the 1080p screen (or Window Capture of the browser plus a second scene for the terminal).
- [ ] Do a 10 s test recording and play it back full screen before the real takes.

### Edit and upload

- [ ] Cut picture to the narration; keep the real wait between running the worker and the card appearing, or shorten it with a visible "a few seconds later" text, never a hidden cut that implies it's instant.
- [ ] Narration loudness about -14 LUFS; any music very low under voice, or none.
- [ ] Burn in captions or upload an .srt (the narration text above is the transcript).
- [ ] Final check: total length under 3:00; no MIVIA-IWDD frame anywhere; no unblurred face of anyone who didn't consent; no number plates; no API keys, emails or personal paths on screen.
- [ ] Export 1920x1080 H.264 mp4, upload to YouTube as Unlisted (or Public) or Vimeo, confirm it plays logged out, paste the link into the submission.
