# Architecture

FlyTrap has four parts: a detector in `ml/`, a worker that runs it on video, an API that stores events and tickets, and a web review console. The interfaces between them are fixed in [CONTRACT.md](CONTRACT.md).

## Components

```mermaid
flowchart LR
    cam["Camera<br/>(file or RTSP)"]

    subgraph worker["worker/run.py"]
        direction TB
        buf["Frame reader<br/>file, or 40 s ring buffer for RTSP"]
        det["Detector (ml/flytrap_model.py)<br/>YOLO11n + ByteTrack actors,<br/>MOG2 motion and static-blob channels,<br/>gradient-boosted onset scorer"]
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

- Frame reader. For a file, the detector reads the file directly and the worker then reads only the 20 s window around the alarm. For RTSP, the worker keeps the last 40 s of frames in memory and runs the detector every 10 s. Alarms within 60 s of the previous one are dropped as duplicates.
- Detector. There is no separate motion gate in front of the model. Motion is one of the per-second feature channels: `ml/ft_features.py` samples about 4 frames per second, counts people, vehicles and carried bags with YOLO11n and ByteTrack, and runs a long-term and a short-term MOG2 background model to find a new object that appears where people were and then stays still. A gradient-boosted classifier scores each second, and the best second becomes the alarm if it clears a threshold chosen on camera-held-out folds. At most one alarm per video.
- Blur. A second YOLO11n pass finds people, bicycles, cars, motorcycles, buses and trucks in every frame of the window. Each box is padded by 10%, pixelated and Gaussian-blurred.
- Clip and still. Blurred frames are piped to ffmpeg as raw video. The still is the blurred frame 10 s after onset, which shows the pile.
- API. Validates the metadata against a schema, checks the MIME type and magic bytes of both files, caps sizes (50 MB clip, 5 MB still), and stores media under random names. Events start as `pending`.
- Review. Approve and reject write the status change and an `audit_log` row in one transaction. Approve creates a ticket. Reject appends a line to `hard_negatives.jsonl` for retraining.
- Tickets and map. Ticket priority is age in hours since the dump times a size weight (small 1, medium 2, large 3). `/api/hotspots` aggregates approved events and open tickets per camera.

## Data flow: where pixels live

The rule is that no unblurred frame is written by FlyTrap to any lasting storage. Raw frames exist only in worker memory, and in one short-lived temp file in RTSP mode.

```mermaid
flowchart TB
    src["Raw frames<br/>(camera stream or operator's own video file)"]
    mem["Worker memory<br/>raw frames"]
    tmp["Temp file, RTSP only<br/>raw 40 s window,<br/>deleted in a finally block<br/>after each predict call"]
    feat[("Feature cache<br/>counts, area fractions, one box per second<br/>no pixels")]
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

One process per camera runs the worker. One API process serves the database, media and built web console on a single port. For a pilot this fits on one machine with a small GPU; CPU works at lower frame rates. Running the worker on a box next to the camera would keep raw footage on site, since only blurred media and metadata cross the network.
