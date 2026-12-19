"""Baselines for the camera-disjoint benchmark.

FirstFrameClassifier: the scene-shortcut floor of watch-the-act-iwdd (https://github.com/angadbajwa23/watch-the-act-iwdd,
MIT): a linear classifier on a frozen first-frame embedding that answers "midpoint + learned offset". They use SigLIP2
and report F1 0.687; we use a torchvision ResNet-18 so it runs offline on a 6 GB GPU.
FrameDiffBaseline: MOG2 background subtraction; alarms when a new foreground blob stays put for `persist_sec`.
"""
import math
from functools import lru_cache

import cv2
import numpy as np

from ml.data import probe
from ml.score import score


@lru_cache(None)
def _resnet():
    import torch
    import torchvision
    w = torchvision.models.ResNet18_Weights.IMAGENET1K_V1
    m = torchvision.models.resnet18(weights=w)
    m.fc = torch.nn.Identity()
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    return m.eval().to(dev), w.transforms(), dev


def first_frame(path) -> np.ndarray:
    cap = cv2.VideoCapture(str(path))
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise OSError(f"cannot read first frame of {path}")
    return frame


@lru_cache(None)
def resnet_embedding(path) -> np.ndarray:
    import torch
    m, tf, dev = _resnet()
    x = torch.from_numpy(cv2.cvtColor(first_frame(path), cv2.COLOR_BGR2RGB)).permute(2, 0, 1)
    with torch.no_grad():
        return m(tf(x)[None].to(dev))[0].float().cpu().numpy()


class FirstFrameClassifier:
    name = "firstframe"

    def __init__(self, embed=resnet_embedding):
        self.embed = embed

    def fit(self, videos):
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        X = np.stack([self.embed(v.path) for v in videos])
        self.clf = make_pipeline(StandardScaler(), LogisticRegression(C=0.01, max_iter=5000))
        self.clf.fit(X, [v.label for v in videos])
        offs = [v.onset_sec - v.n_frames / v.fps / 2 for v in videos if v.label and v.onset_sec is not None]
        self.offset = float(np.median(offs)) if offs else 2.0  # watch-the-act answers midpoint + 2 s

    def predict(self, video_path):
        p = float(self.clf.predict_proba(self.embed(video_path)[None])[0, 1])
        if p < 0.5:
            return []
        fps, n = probe(video_path)
        dur = n / fps if fps else 0.0
        return [{"onset_sec": float(min(max(dur / 2 + self.offset, 0.0), dur)), "confidence": p,
                 "bbox": None, "dump_type": "unknown"}]


class FixedTimeBaseline:
    """Never looks at the video: alarms on every one at the second that scores best on the training videos."""
    name = "fixedtime"

    def fit(self, videos):
        gt = {v.id: (v.onset_sec if v.label else None) for v in videos}
        self.sec = max(range(61), key=lambda t: score(gt, dict.fromkeys(gt, t))["f1"])

    def predict(self, video_path):
        return [{"onset_sec": float(self.sec), "confidence": 0.5, "bbox": None, "dump_type": "unknown"}]


class FrameDiffBaseline:
    name = "framediff"

    def __init__(self, persist_sec=3.0, sample_fps=4.0, min_area=0.002, width=320):
        self.persist_sec, self.sample_fps, self.min_area, self.width = persist_sec, sample_fps, min_area, width

    def fit(self, videos):
        pass

    def predict(self, video_path):
        cap = cv2.VideoCapture(str(video_path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        step = max(1, round(fps / self.sample_fps))
        need = math.ceil(self.persist_sec * fps / step)  # samples a pixel must stay foreground
        mog = cv2.createBackgroundSubtractorMOG2(history=500, varThreshold=25, detectShadows=True)
        kernel = np.ones((3, 3), np.uint8)
        count, i = None, -1
        try:
            while cap.grab():
                i += 1
                if i % step:
                    continue
                ok, frame = cap.retrieve()
                if not ok:
                    break
                scale = min(1.0, self.width / frame.shape[1])
                small = cv2.resize(frame, None, fx=scale, fy=scale) if scale < 1 else frame
                # learn the first second quickly, then slowly so a dropped pile stays foreground for ~25 s
                fg = mog.apply(small, learningRate=-1 if i < fps else 0.001)
                fg = cv2.morphologyEx((fg == 255).astype(np.uint8), cv2.MORPH_OPEN, kernel)
                count = fg.astype(np.int32) if count is None else (count + 1) * fg
                if i < fps:
                    continue
                n, lab, stats, _ = cv2.connectedComponentsWithStats((count >= need).astype(np.uint8))
                if n < 2:
                    continue
                k = int(stats[1:, cv2.CC_STAT_AREA].argmax()) + 1
                area = stats[k, cv2.CC_STAT_AREA] / fg.size
                if area < self.min_area:
                    continue
                cmax = int(count[lab == k].max())
                x, y, w, h = (int(round(v / scale)) for v in stats[k, :4])
                return [{"onset_sec": max(0.0, (i - (cmax - 1) * step) / fps),
                         "confidence": float(min(1.0, area / 0.02)), "bbox": [x, y, w, h], "dump_type": "unknown"}]
        finally:
            cap.release()
        return []
