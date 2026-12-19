"""FlyTrap detector: act-centric dump/no-dump + onset from scene-agnostic act features.

For every second t of a video we describe the act around t (actors present before/now,
actors gone later, a new static blob that appears near where actors were and persists)
and a gradient-boosted classifier scores "the dump starts near t". The video alarm is the
best-scoring second if it clears a threshold picked on camera-held-out training folds.
Contest-window idea (answer once, at the most likely onset) follows watch-the-act-iwdd (MIT).
"""
import os
import pickle

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import GroupKFold

from ml import ft_features

DEFAULT_WEIGHTS = "C:/data/flytrap-weights/flytrap.pkl"
POS_WIN = (-1, 6)       # seconds around onset g labelled positive
BOX_DELAY = 10          # report the pile's box this many seconds after onset


def window_features(x):
    """x: (S, C) per-second channels -> (S, F) features describing the act around each second."""
    S = len(x)
    pad = np.concatenate([np.repeat(x[:1], 4, 0), x, np.repeat(x[-1:], 15, 0)])
    c = np.cumsum(np.concatenate([np.zeros((1, x.shape[1]), x.dtype), pad]), 0)

    def mean(a, b):  # mean of x[t+a : t+b] for every t (with edge padding)
        return (c[np.arange(S) + 4 + b] - c[np.arange(S) + 4 + a]) / (b - a)

    # IWDD clips are short (often 15-60 s), so the windows are too
    pre, now, post, late = mean(-4, 0), mean(0, 2), mean(3, 8), mean(8, 15)
    return np.hstack([pre, now, post, late, post - pre, late - pre])


def _hit(pred_t, g):
    return g - 3 <= pred_t <= g + 10


def _best_threshold(scores, onsets_pred, videos):
    """Pick the alarm threshold that maximises contest F1 on (out-of-fold) per-video maxima."""
    best = (-1.0, 0.5)
    for thr in np.unique(np.round(scores, 3)):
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
    name = "flytrap"

    def __init__(self, use_yolo=True):
        self.use_yolo = use_yolo
        self.clf = None
        self.type_clf = None
        self.threshold = 0.5

    def _feats(self, path):
        f = ft_features.extract(path, use_yolo=self.use_yolo)
        return window_features(f["x"]), f

    def _dataset(self, videos, feats):
        X, y = [], []
        for v, (F, _) in zip(videos, feats):
            t = np.arange(len(F))
            yy = np.zeros(len(F), int)
            if v.label and v.onset_sec is not None:
                yy = ((t >= v.onset_sec + POS_WIN[0]) & (t <= v.onset_sec + POS_WIN[1])).astype(int)
            X.append(F)
            y.append(yy)
        return np.vstack(X), np.concatenate(y)

    @staticmethod
    def _new_clf():
        return HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_leaf_nodes=15,
                                              l2_regularization=1.0, class_weight="balanced", random_state=0)

    def fit(self, videos):
        videos = [v for v in videos if not (v.label and v.onset_sec is None)]
        feats = [self._feats(v.path) for v in videos]
        groups = np.array([v.camera_id for v in videos])
        # out-of-fold (camera-disjoint) video scores to choose the alarm threshold honestly
        k = min(3, len(set(groups)))
        oof_s, oof_t = np.zeros(len(videos)), np.zeros(len(videos))
        if k >= 2:
            for tr, te in GroupKFold(k).split(videos, groups=groups):
                X, y = self._dataset([videos[i] for i in tr], [feats[i] for i in tr])
                clf = self._new_clf().fit(X, y) if len(set(y)) > 1 else None
                for i in te:
                    p = clf.predict_proba(feats[i][0])[:, 1] if clf else np.zeros(len(feats[i][0]))
                    oof_s[i], oof_t[i] = p.max(), float(p.argmax())
        X, y = self._dataset(videos, feats)
        self.clf = self._new_clf().fit(X, y)
        if k < 2:
            for i, (F, _) in enumerate(feats):
                p = self.clf.predict_proba(F)[:, 1]
                oof_s[i], oof_t[i] = p.max(), float(p.argmax())
        self.threshold = _best_threshold(oof_s, oof_t, videos)
        # cheap static/dynamic head on the features at the true onset
        pos = [(F[min(int(v.onset_sec), len(F) - 1)], v.dump_type) for v, (F, _) in zip(videos, feats)
               if v.label and v.dump_type in ("static", "dynamic")]
        types = [t for _, t in pos]
        self.type_clf = None
        if min(types.count("static"), types.count("dynamic")) >= 3:
            self.type_clf = self._new_clf().fit(np.array([f for f, _ in pos]), types)

    def predict(self, video_path):
        F, f = self._feats(video_path)
        p = self.clf.predict_proba(F)[:, 1]
        t = int(p.argmax())
        if p[t] < self.threshold:
            return []
        b = f["bbox"][min(t + BOX_DELAY, len(F) - 1)]
        dump_type = self.type_clf.predict(F[t:t + 1])[0] if self.type_clf else "unknown"
        return [{"onset_sec": float(t), "confidence": float(p[t]),
                 "bbox": [int(round(v)) for v in b] if b[2] * b[3] > 0 else None,
                 "dump_type": str(dump_type)}]

    def save(self, weights_path=DEFAULT_WEIGHTS):
        os.makedirs(os.path.dirname(weights_path), exist_ok=True)
        with open(weights_path, "wb") as fh:
            pickle.dump({"clf": self.clf, "type_clf": self.type_clf, "threshold": self.threshold,
                         "use_yolo": self.use_yolo, "feat_version": ft_features.FEAT_VERSION}, fh)


def load_flytrap(weights_path=DEFAULT_WEIGHTS):
    """Returns a FlyTrap Predictor; trained if weights_path exists, otherwise untrained (call fit)."""
    m = FlyTrapPredictor()
    if weights_path and os.path.exists(weights_path):
        with open(weights_path, "rb") as fh:
            d = pickle.load(fh)  # only load weights files you produced yourself
        assert d["feat_version"] == ft_features.FEAT_VERSION, "weights built with other features"
        m.clf, m.type_clf, m.threshold, m.use_yolo = d["clf"], d["type_clf"], d["threshold"], d["use_yolo"]
    return m
