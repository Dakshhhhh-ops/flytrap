"""Train the FlyTrap model on a split and save weights (outside the repo).

    python -m ml.train_flytrap --split train --out C:/data/flytrap-weights/flytrap.pkl

Camera-disjoint evaluation is done by ml.bench, which calls fit/predict per fold.
"""
import argparse

from ml.data import load_split
from ml.flytrap_model import DEFAULT_WEIGHTS, FlyTrapPredictor


def train(videos, out=DEFAULT_WEIGHTS):
    m = FlyTrapPredictor()
    m.fit(videos)
    m.save(out)
    return m


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="train")
    ap.add_argument("--out", default=DEFAULT_WEIGHTS)
    a = ap.parse_args()
    vids = load_split(split=a.split)
    m = train(vids, a.out)
    print(f"trained on {len(vids)} videos, threshold {m.threshold:.3f}, saved {a.out}")
