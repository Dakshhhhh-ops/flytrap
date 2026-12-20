"""FlyTrap and the frame-difference baseline on real council CCTV (docs/real-cctv.md).

The clips are not in this repository: download them from the links in docs/real-cctv.md into one folder, then
    python scripts/real_cctv.py FOLDER
FOLDER holds hull_a.mp4 (Hull clip 1, whole), hull_a_neg.mp4 (its first 20 s), hull_b.mp4 (Hull clip 2),
telford.mp4 (whole) and croydon3.mp4 (Croydon from 59.9 s to the end), without sound.
Onsets were written down from the footage before the detector ran.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from worker.run import load_predictor  # noqa: E402

TRUTH = {"hull_a": 42, "hull_a_neg": None, "hull_b": 23, "telford": 14, "croydon3": 63 - 59.9}  # seconds, None = no dump


def verdict(truth, alarm):
    if truth is None:
        return "false alarm" if alarm else "correct: no alarm"
    if alarm is None:
        return "missed"
    return "caught" if -3 <= alarm - truth <= 10 else f"wrong time ({alarm - truth:+.1f} s)"  # contest window


def main(folder):
    out = {}
    for kind in ("flytrap", "framediff"):
        p = load_predictor(kind, None)
        for name, truth in TRUTH.items():
            a = (p.predict(str(Path(folder) / f"{name}.mp4")) or [None])[0]
            on = a and round(a["onset_sec"], 1)
            out[f"{kind}/{name}"] = {"truth_s": truth, "alarm_s": on, "confidence": a and round(a["confidence"], 2),
                                     "verdict": verdict(truth, on)}
            print(kind, name, out[f"{kind}/{name}"], flush=True)
    print(json.dumps(out, indent=1))


assert [verdict(None, None), verdict(10, 9), verdict(10, 21), verdict(10, None)] == \
    ["correct: no alarm", "caught", "wrong time (+11.0 s)", "missed"]

if __name__ == "__main__":
    main(sys.argv[1])
