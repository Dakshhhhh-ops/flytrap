"""FlyTrap detector: was something dumped, and at which second, from what people do rather than where they are.

1. Act: a linear head on V-JEPA 2 action scores rates every 4 s clip.
2. When: a second linear head scores "the dump starts here"; we answer the second whose contest window
   [g-3, g+10] holds the most onset probability.
3. Alarm: a third linear head weighs six facts about those two curves (_evidence): not only how strong the best clip
   is, but whether it stands out from the rest of the video and agrees with the chosen second. This step is ours.
4. Pile: only when an alarm fires, the static-blob features of ft_features give the box of what was left behind.

Steps 1 and 2 follow the action branch and the window-mass decoding of watch-the-act-iwdd (MIT licence, Kale and
Bajwa, https://github.com/angadbajwa23/watch-the-act-iwdd). We do not use their appearance detector.
"""
import os
from pathlib import Path

import numpy as np
from scipy.special import expit, logsumexp, ndtr
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from ml import action_features, ft_features
from ml.data import probe

DEFAULT_WEIGHTS = str(Path(__file__).with_name("weights") / "flytrap.npz")
BOX_DELAY = 10  # report the pile's box this many seconds after onset
# Something-Something-v2 classes for dropping, putting down, throwing and tipping out
DUMP_CLASSES = [8, 9, 10, 11, 12, 102, 104, 105, 106, 107, 108, 109, 112, 114, 151, 155, 159]


def _linear(X, y, C):
    """Logistic regression on standardised inputs, returned as plain (weights, bias)."""
    sc = StandardScaler().fit(X)
    clf = LogisticRegression(C=C, max_iter=2000, class_weight="balanced").fit(sc.transform(X), y)
    w = clf.coef_[0] / sc.scale_
    return w, float(clf.intercept_[0] - sc.mean_ @ w)


def _fit_act(A, videos):
    """Multiple-instance learning: in each onset clip the positive is the view that shows the act best."""
    pick = [logsumexp(a[..., DUMP_CLASSES], -1) - logsumexp(a, -1) for a in A]
    for _ in range(2):
        X, y = [], []
        for a, p, v in zip(A, pick, videos):
            s = np.arange(len(a))
            if v.label:
                pos = (s >= v.onset_sec - 3) & (s <= v.onset_sec)
                neg = (s + 4 <= v.onset_sec - 1) | (s >= v.onset_sec + 6)
            else:
                pos, neg = np.zeros(len(a), bool), np.ones(len(a), bool)
            X += [a[i, p[i].argmax()][None] for i in np.flatnonzero(pos)] + [a[neg].reshape(-1, a.shape[-1])]
            y += [1] * int(pos.sum()) + [0] * int(neg.sum() * a.shape[1])
        w, b = _linear(np.concatenate(X), np.array(y), 0.1)
        pick = [a @ w + b for a in A]
    return w, b


def _context(a):
    """Per clip: whole-frame, tile-max and tile-mean scores, and their change from the previous to the next clip."""
    f = np.concatenate([a[:, 0], a[:, 1:].max(1), a[:, 1:].mean(1)], 1)
    p = np.concatenate([f[:1], f, f[-1:]])
    return np.concatenate([p[1:-1], p[2:] - p[:-2]], 1)


def _fit_when(A, videos):
    pos = [(a, v) for a, v in zip(A, videos) if v.label]
    y = np.concatenate([np.abs(np.arange(len(a)) + 1 - v.onset_sec) <= 1.5 for a, v in pos]).astype(int)
    return _linear(np.concatenate([_context(a) for a, _ in pos]), y, 0.001)


def _when(a, head, duration):
    """Whole second with the highest chance that the onset g satisfies g-3 <= answer <= g+10."""
    s = _context(a) @ head[0] + head[1]
    p = np.exp(s - logsumexp(s))
    u = np.arange(len(s)) + 1.0  # a 4 s clip stands for an onset 1 s after its start
    t = np.arange(int(duration) + 1)[:, None]
    return float((p * (ndtr(t + 3.5 - u) - ndtr(t - 10.5 - u))).sum(1).argmax())


def _evidence(a, act, when, duration):
    """The chosen second, and what the alarm is decided on: peak act score, its height over the video's median, the
    act score near the chosen second, the mean of the five best clips, and how peaked and how high the onset score is."""
    s = (a @ act[0] + act[1]).max(1)
    p = np.concatenate([s[:1], s, s[-1:]])
    s = (p[:-2] + p[1:-1] + p[2:]) / 3
    t = _when(a, when, duration)
    i = min(int(t), len(s) - 1)
    q = _context(a) @ when[0] + when[1]
    return t, [s.max(), s.max() - np.median(s), s[max(0, i - 4):i + 3].max(), np.sort(s)[-5:].mean(),
               np.exp(q - logsumexp(q)).max(), q.max()]


def _hit(pred_t, g):
    return g - 3 <= pred_t <= g + 10


def _best_threshold(scores, onsets_pred, videos):
    """Pick the alarm threshold that maximises contest F1 on out-of-fold predictions."""
    best = (-1.0, 0.0)
    for thr in np.unique(scores):
        tp = fp = fn = 0
        for s, t, v in zip(scores, onsets_pred, videos):
            fire = s >= thr
            if v.label:
                if fire and _hit(t, v.onset_sec):
                    tp += 1
                else:
                    fn += 1
                    fp += int(fire)  # a mistimed alarm is also a false positive
            else:
                fp += int(fire)
        f1 = 2 * tp / max(2 * tp + fp + fn, 1)
        if f1 > best[0]:
            best = (f1, float(thr))
    return best[1]


class FlyTrapPredictor:
    name = "flytrap-v2"

    def __init__(self, use_yolo=True, cache=True):
        self.use_yolo, self.cache = use_yolo, cache
        self.act = self.when = self.alarm = self.kind = None  # linear heads (weights, bias); kind > 0 means static
        self.threshold, self.platt = 0.0, (1.0, 0.0)
        self.window = ()  # action scores of the last live window

    @threadpool_limits.wrap(limits=1)  # the thread count changes the rounding, enough to move F1 by 0.02
    def fit(self, videos):
        videos = [v for v in videos if not (v.label and v.onset_sec is None)]
        A = [action_features.extract(v.path, cache=self.cache) for v in videos]
        dur = [v.n_frames / v.fps for v in videos]
        groups = np.array([v.camera_id for v in videos])
        # the alarm head, threshold and confidence come from videos of cameras the heads before them did not see
        folds = list(GroupKFold(min(4, len(set(groups)))).split(videos, groups=groups))
        E, when, score = np.zeros((len(videos), 6)), np.zeros(len(videos)), np.zeros(len(videos))
        label = np.array([int(v.label) for v in videos])
        for tr, te in folds:
            Atr, Vtr = [A[i] for i in tr], [videos[i] for i in tr]
            act, wh = _fit_act(Atr, Vtr), _fit_when(Atr, Vtr)
            for i in te:
                when[i], E[i] = _evidence(A[i], act, wh, dur[i])
        for tr, te in folds:
            w, b = _linear(E[tr], label[tr], 0.1)
            score[te] = E[te] @ w + b
        self.alarm = _linear(E, label, 0.1)
        self.threshold = _best_threshold(score, when, videos)
        cal = LogisticRegression().fit(score[:, None], label)
        self.platt = float(cal.coef_[0, 0]), float(cal.intercept_[0])
        self.act, self.when = _fit_act(A, videos), _fit_when(A, videos)
        typed = [(_context(a)[min(int(v.onset_sec), len(a) - 1)], v.dump_type == "static")
                 for a, v in zip(A, videos) if v.label and v.dump_type in ("static", "dynamic")]
        y = [s for _, s in typed]
        self.kind = _linear(np.array([f for f, _ in typed]), y, 0.001) if len(set(y)) == 2 else None

    def warm_up(self):
        """Load the networks now rather than during the first live window."""
        action_features._load()
        if self.use_yolo:
            ft_features._detector()

    def predict_window(self, video_path, shift):
        """Live use: predict() for a window that starts `shift` whole seconds after the last one (None: unrelated)."""
        known = self.window if shift is not None else ()
        self.window = action_features._extract(video_path, known, shift or 0)
        return self._decide(video_path, self.window.astype(np.float32))

    def predict(self, video_path):
        return self._decide(video_path, action_features.extract(video_path, cache=self.cache))

    def _decide(self, video_path, a):
        fps, n = probe(video_path)
        t, evidence = _evidence(a, self.act, self.when, n / (fps or 25.0))
        score = float(np.dot(evidence, self.alarm[0]) + self.alarm[1])
        if score < self.threshold:
            return []
        box = ft_features.extract(video_path, use_yolo=self.use_yolo, cache=self.cache)["bbox"]
        b = box[min(int(t) + BOX_DELAY, len(box) - 1)]
        kind = "unknown"
        if self.kind:
            kind = "static" if _context(a)[min(int(t), len(a) - 1)] @ self.kind[0] + self.kind[1] > 0 else "dynamic"
        return [{"onset_sec": t, "confidence": float(expit(self.platt[0] * score + self.platt[1])),
                 "bbox": [int(round(v)) for v in b] if b[2] * b[3] > 0 else None, "dump_type": kind}]

    def save(self, weights_path=DEFAULT_WEIGHTS):
        heads = {"act": self.act, "when": self.when, "alarm": self.alarm, "kind": self.kind}
        os.makedirs(os.path.dirname(os.path.abspath(weights_path)), exist_ok=True)
        np.savez(weights_path, threshold=self.threshold, platt=self.platt, version=action_features.VERSION,
                 **{k: np.append(*h) for k, h in heads.items() if h})


def load_flytrap(weights_path=DEFAULT_WEIGHTS):
    """Trained FlyTrap predictor. None gives an untrained one that caches features, for fitting (bench, training)."""
    if not weights_path:
        return FlyTrapPredictor()
    m = FlyTrapPredictor(cache=False)  # live use: nothing derived from the footage is left on disk
    with np.load(weights_path) as d:  # plain arrays: unlike a pickle, loading them cannot run code
        if int(d["version"]) != action_features.VERSION:
            raise ValueError(f"{weights_path} was trained on other features; retrain with ml.train_flytrap")
        m.threshold, m.platt = float(d["threshold"]), tuple(d["platt"].tolist())
        for k in ("act", "when", "alarm", "kind"):
            if k in d:
                setattr(m, k, (d[k][:-1], float(d[k][-1])))
    return m
