# Privacy

FlyTrap is built to get waste picked up, not to identify the person who left it. It does not read licence plates, does not recognise faces, and has no code path that tries to. The design choices below follow from that.

## What is stored

| Where | What | Contains pixels? |
|---|---|---|
| `clips/*.mp4` | About 20 s clip around the dump, people and vehicles blurred | Yes, blurred |
| `clips/*.jpg` | Still of the pile 10 s after onset, blurred | Yes, blurred |
| `flytrap.db`, table `events` | Camera id, onset time, dump type, confidence, pile box, size estimate, model name, file names, status, timestamps | No |
| `flytrap.db`, table `tickets` | Event id, status, created and closed times | No |
| `flytrap.db`, table `cameras` | Camera id, when its worker last reported | No |
| `flytrap.db`, table `audit_log` | Reviewer name, decision, event id, reason, note, time | No |
| `hard_negatives.jsonl` | Rejected event id, camera, onset second, clip file name, reason, time | No |
| `clips/*.jpg` (after photo) | Photo of the cleaned spot, uploaded by the crew. The console drops its GPS and other metadata | No; the form asks to keep people and plates out |
| `worker/outbox/` | Blurred clip, still and metadata, only while the API is unreachable; in `refused/` if the API rejected it as invalid | Yes, blurred |
| Feature caches (training and benchmark only; the worker does not write them) | Action scores, per-second counts and area fractions, one box per second | No |

Media files get random names on upload. The client's file name is never used. Camera positions come from `api/cameras.json` and are the only location data.

## Blurring

The worker blurs before it encodes. Ten times a second through the clip window it runs a COCO YOLO11n detector for people, bicycles, cars, motorcycles, buses and trucks, at a deliberately low confidence, also blurs each box for half a second before and after, pads it by 10%, pixelates it into blocks of at least 16 px (1/40 of the frame width) and applies a 51x51 Gaussian blur. Two more checks cover what the detector misses: any region that changes within 0.4 s and fills at least 0.2% of the frame is blurred too, and a vehicle seen once stays blurred for as long as that part of the picture does not change. Only the blurred frames are passed to ffmpeg and the JPEG encoder (`worker/run.py`, `make_media`).

Known gaps:

- A person or vehicle that stands still and is never recognised is not blurred. This is most likely for small, distant, partly hidden or badly lit ones. In one night test video the detector took a parked scooter's delivery box for a suitcase, and the scooter stayed visible. The reviewer sees every clip before it goes anywhere and should reject one that shows an identifiable person.
- Blur covers people and vehicles, not other identifying content such as house numbers or signs on a property.
- In RTSP mode the detector takes a file path, so the raw 40 s buffer is written to a temp file for one predict call and deleted in a `finally` block. A crash at the wrong moment could leave that file in `FLYTRAP_TMP`; a running worker deletes any such file older than 5 minutes. Running the worker on the camera's own network keeps that risk on site.
- In file mode the source video is the operator's own file. FlyTrap reads it and does not copy it, but it does not delete it either.

## Human approval

Nothing leaves the review queue without a person. An event is created as `pending`. Only an explicit approve creates a cleanup ticket; reject keeps it out of tickets and the map. An event can be reviewed once (a second attempt returns HTTP 409). Undoing a decision puts it back in the queue, until its ticket is closed or its clip is deleted. The detector's output is a suggestion to a reviewer, never a dispatch, a fine or a report to police.

## Audit log

Every approve, reject and undo writes one `audit_log` row in the same transaction as the status change: who, what, which event, reason, note and when. The log is append-only in the application; there is no endpoint to edit or delete it.

Set `FLYTRAP_REVIEWER_TOKEN` and the console needs that access code to show clips and tickets or to accept a decision. It is one shared code, off by default, and the reviewer name is typed in. Before real use, put the console behind the city's single sign-on and take the reviewer name from the authenticated session.

## Retention

The API deletes old media when it starts and once a day after that. `FLYTRAP_KEEP_DAYS` sets the period (default 30, 0 keeps everything):

- Rejected events: the clip and still are deleted 30 days after the decision. The `hard_negatives.jsonl` line and audit row stay.
- Approved events: the clip is deleted 30 days after the ticket is closed. The still and the after photo stay as the record of the cleanup.
- Pending events and open tickets are never deleted.

Not automatic, so decide it per city:

- Audit log and ticket rows: keep for as long as the city's records rules require.
- Outbox: a live worker empties it by itself. Check `worker/outbox/refused/` now and then, and delete what is there.

The city's own records-retention and surveillance-technology rules take precedence over these defaults.

## What FlyTrap does not do

- No licence plate reading.
- No face recognition or face matching.
- No tracking of a person across cameras. ByteTrack identities exist only inside one video's feature extraction and are reduced to counts.
- Open311 is off unless `OPEN311_URL` and `OPEN311_API_KEY` are set. Then each approved ticket sends its place, time, waste type, size and ticket number to that server, never the reviewer's name or note. With `FLYTRAP_PUBLIC_URL` also set, it sends a link to the blurred still, and the stills of approved dumps can be opened by anyone who has the link. Clips and after photos never are. Undoing an approval does not withdraw a request that was already sent.
- No personal data to the weather service. To show the rain clock, the reviewer's browser sends each open ticket's camera coordinates, rounded to the camera's position and nothing else, to Open-Meteo.
- No sharing with enforcement. Exporting clips for citations would need a separate policy decision and is out of scope.
