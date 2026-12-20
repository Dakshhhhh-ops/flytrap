"""Summarise a live worker log: did it keep up, and how many alarms an hour.

    python -u -m worker.run --camera cam-01 --source env:FLYTRAP_RTSP_URL > live.log 2>&1
    python scripts/live_log.py live.log --minutes 45
"""
import argparse
import re
import statistics
from pathlib import Path


def read(path: Path) -> str:
    raw = path.read_bytes()
    return raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8", "replace")


def summary(text: str, minutes: float) -> dict:
    took = [float(x) for x in re.findall(r"window checked in ([\d.]+) s", text)]
    events = len(re.findall(r"^alarm at .*-> event", text, re.M))
    return {"minutes": minutes, "windows_checked": len(took), "windows_skipped_still": text.count("window skipped, nothing moved"),
            "check_s_median": round(statistics.median(took), 1) if took else None, "check_s_max": max(took, default=None),
            "events": events, "events_per_hour": round(events * 60 / minutes, 1),
            "too_slow_warnings": text.count("too slow for this stream"), "detector_failures": text.count("detector failed"),
            "stream_drops": text.count("no stream; trying again")}


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("log", type=Path)
    p.add_argument("--minutes", type=float, required=True, help="how long the worker ran")
    a = p.parse_args(argv)
    for k, v in summary(read(a.log), a.minutes).items():
        print(f"{k}: {v}")


def check() -> None:
    s = summary("cam-01: window checked in 20.5 s\ncam-01: window skipped, nothing moved\n"
                "alarm at 12.0s conf 0.70 -> event e1\nalarm at 3s dropped: confidence 0.10 is below the minimum\n"
                "cam-01: window checked in 9.5 s\n", 30)
    assert (s["windows_checked"], s["events"], s["events_per_hour"], s["check_s_max"]) == (2, 1, 2.0, 20.5), s


check()
if __name__ == "__main__":
    main()
