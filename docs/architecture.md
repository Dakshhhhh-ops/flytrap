# Architecture

FlyTrap has four parts: a detector in `ml/`, a worker that runs it on video, an API that stores events and tickets, and a web review console. The interfaces between them are fixed in [CONTRACT.md](CONTRACT.md).

## Components

```mermaid
flowchart LR
    cam["Camera<br/>(file or RTSP)"]

    subgraph worker["worker/run.py"]
        direction TB
        buf["Frame reader<br/>file, or 40 s ring buffer for RTSP"]
        det["Detector (ml/flytrap_model.py)<br/>V-JEPA 2 action scores, linear heads:<br/>was it a dump, and when;<br/>then YOLO11n + MOG2: people, new pile"]
        blur["Blur<br/>YOLO11n person + vehicle boxes,<br/>pixelate + Gaussian, in memory"]
        clip["Clip + still<br/>onset -10 s to +10 s, H.264 via ffmpeg"]
        outbox[("worker/outbox/<br/>blurred media, only if API is down")]
        buf --> det -->|"one alarm: onset_sec, confidence, bbox"| blur --> clip
        clip -.-> outbox
    end

    subgraph api["api/main.py (FastAPI)"]
        direction TB
        ev["POST /api/events<br/>validate meta, MIME, magic bytes, size"]
        db[("SQLite flytrap.db<br/>events, tickets, audit_log")]
        media[("clips/<br/>blurred mp4 + jpg")]
        hn[("hard_negatives.jsonl")]
        ev --> db
        ev --> media
    end

    subgraph web["web/ (React + MapLibre)"]
        direction TB
        queue["Review queue<br/>A approve, R reject, J/K move"]
        tickets["Tickets<br/>sorted by priority"]
        map["Hotspot map<br/>circles by approved count,<br/>pins by ticket priority"]
    end

    cam --> buf
    clip -->|"multipart: meta, clip, still"| ev
    db --> queue
    queue -->|"approve: reviewer, note"| db
    queue -->|"reject: reviewer, reason"| hn
    db --> tickets
    db --> map
```

What each step does:

- Frame reader. For a file, the detector reads the file directly and the worker then reads only the 20 s window around the alarm. For RTSP, a thread per camera keeps the last 40 s in memory as JPEG and reconnects when the stream drops; the detector runs every 10 s on the newest window, or later if it is busy. It measures the frame rate that arrives, because cameras often report a wrong one. A window in which nothing moved is skipped: fewer than 3 pixels changed on a copy 160 px wide. All 249 labelled dumps pass that check. The worker tells the API after every window that the camera is being watched. Alarms within 60 s of the previous one are dropped as duplicates.
- Detector. Every second, a frozen V-JEPA 2 model scores a 4 s clip for 174 actions (dropping, putting down, throwing and so on). One linear head turns those scores into "this is a dump", and a second one finds the second it started. If the best score is too weak, the detector stops there. Otherwise `ml/ft_features.py` (YOLO11n, ByteTrack and two MOG2 background models) counts the people around and finds what was left behind, and a third head makes the final decision. Its threshold was chosen on camera-held-out folds. At most one alarm per video.
- Blur. A second YOLO11n pass finds people, bicycles, cars, motorcycles, buses and trucks ten times a second, and each box also covers the half second before and after. Moving regions, and parked vehicles the detector loses, are added. Each box is padded by 10%, pixelated and Gaussian-blurred.
- Clip and still. Blurred frames are piped to ffmpeg as raw video. The still is the blurred frame 10 s after onset, which shows the pile.
- API. Validates the metadata against a schema, checks the MIME type and magic bytes of both files, caps sizes (50 MB clip, 5 MB still), and stores media under random names. Events start as `pending`. The worker gives each event an id, so a retry after a lost reply is stored once.
- Review. Approve and reject write the status change and an `audit_log` row in one transaction. Approve creates a ticket. Reject appends a line to `hard_negatives.jsonl` for retraining.
- Tickets and map. Ticket priority is age in hours since the dump times a size weight (small 1, medium 2, large 3), doubled for mattresses and cardboard, which recyclers can refuse wet. A ticket also shows how many dumps its spot had in the 90 days before, and after cleanup, how long the spot has stayed clean. `/api/hotspots` aggregates approved events and open tickets per camera.

## Data flow: where pixels live

The rule is that no unblurred frame is written by FlyTrap to any lasting storage. Raw frames exist only in worker memory, and in one short-lived temp file in RTSP mode.

```mermaid
flowchart TB
    src["Raw frames<br/>(camera stream or operator's own video file)"]
    mem["Worker memory<br/>raw frames"]
    tmp["Temp file, RTSP only<br/>raw 40 s window,<br/>deleted in a finally block<br/>after each predict call"]
    feat[("Features, memory only in live use<br/>action scores, counts, area fractions, one box per second<br/>no pixels")]
    blurred["Worker memory<br/>blurred frames"]
    out[("Stored: clips/*.mp4, clips/*.jpg,<br/>worker/outbox/ (blurred only)")]
    meta[("Stored: SQLite rows, audit_log,<br/>hard_negatives.jsonl (no pixels)")]

    src --> mem
    mem -.->|RTSP| tmp
    tmp --> feat
    src -->|file mode| feat
    mem -->|blur_frame| blurred
    blurred -->|ffmpeg / JPEG encode| out
    out --> meta
```

In file mode the source video is the operator's own file; FlyTrap reads it and does not copy it. Details and caveats are in [privacy.md](privacy.md).

## Deployment shape

One worker process watches one busy camera, or several quiet ones that take turns on the GPU. One API process serves the database, media and built web console on a single port. For a pilot this fits on one machine with a small GPU per busy camera; the trained detector is too slow on a CPU (about 50 s per second of video on our laptop). Running the worker on a box next to the camera would keep raw footage on site, since only blurred media and metadata cross the network.
