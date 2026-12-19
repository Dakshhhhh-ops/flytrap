"""Per-second action scores from a frozen V-JEPA 2 ViT-L with its Something-Something-v2 head, cached to disk.

The head scores 174 hand-object actions (dropping, putting, throwing ...). Every 4 s clip (16 frames at 4 fps, one
clip per second) is seen in five views: the whole frame and four overlapping tiles, so distant acts fill more of the
input. Reading only the 174 action scores, not the embedding below them, keeps the scene out of the features.
This design follows watch-the-act-iwdd (https://github.com/angadbajwa23/watch-the-act-iwdd, MIT licence,
Kale and Bajwa, WACV 2027 Workshops).

    python -m ml.action_features            # extract every train and test video; resumable
"""
import hashlib
import os
import time

import cv2
import numpy as np

MODEL_ID, REVISION = "facebook/vjepa2-vitl-fpc16-256-ssv2", "4aa02df83918538fc21cfaf576382fa20e489a80"
FPS, CLIP, SIZE, TILE, MAX_SIDE, VERSION = 4, 16, 256, 0.6, 640, 1
CACHE_DIR = os.environ.get("FLYTRAP_ACTION_CACHE", "C:/data/flytrap-action-cache")
_model = None


def _load():
    global _model
    if _model is None:
        import torch
        from transformers import VJEPA2ForVideoClassification
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        m = VJEPA2ForVideoClassification.from_pretrained(
            MODEL_ID, revision=REVISION, torch_dtype=torch.float16 if dev == "cuda" else torch.float32)
        _model = m.eval().to(dev), dev
    return _model


def read_frames(path):
    """RGB uint8 frames nearest to every 1/FPS s, by decoded timestamps (some videos misreport their rate)."""
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    out, n = [], 0
    while cap.grab():
        t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0
        if t <= 0 and n > 0:
            t = n / fps
        n += 1
        if t + 1e-6 < len(out) / FPS:
            continue
        ok, f = cap.retrieve()
        if not ok:
            continue
        s = MAX_SIDE / max(f.shape[:2])
        if s < 1:
            f = cv2.resize(f, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
        f = cv2.cvtColor(f, cv2.COLOR_BGR2RGB)
        while len(out) / FPS <= t + 1e-6:
            out.append(f)
    cap.release()
    if not out:
        raise IOError(f"no frames decoded from {path}")
    return np.stack(out)


def _views(x):
    """x (T, 3, H, W) in [0, 1] -> (5, T, 3, SIZE, SIZE): whole frame and 2x2 overlapping tiles."""
    import torch
    import torch.nn.functional as TF
    H, W = x.shape[2:]
    th, tw = round(H * TILE), round(W * TILE)
    crops = [x] + [x[:, :, y:y + th, c:c + tw] for y in (0, H - th) for c in (0, W - tw)]
    return torch.stack([TF.interpolate(c, (SIZE, SIZE), mode="bilinear", antialias=True, align_corners=False)
                        for c in crops])


def _extract(path, known=(), shift=0):
    """known: rows of an earlier window that started `shift` whole seconds before this one; reused, not recomputed."""
    import torch
    model, dev = _load()
    dtype = next(model.parameters()).dtype
    fr = read_frames(path)
    n = len(fr)
    mean = torch.tensor([0.485, 0.456, 0.406], device=dev).view(1, 1, 3, 1, 1)
    std = torch.tensor([0.229, 0.224, 0.225], device=dev).view(1, 1, 3, 1, 1)
    out = []
    with torch.inference_mode():
        for s in range(0, max(1, n - FPS + 1), FPS):  # one clip per second while >= 1 s of real frames remains
            r = s // FPS + shift
            if r < len(known) - CLIP // FPS + 1:  # the last rows were padded with a repeated frame
                out.append(known[r])
                continue
            idx = [min(s + j, n - 1) for j in range(CLIP)]
            x = torch.from_numpy(fr[idx]).to(dev).permute(0, 3, 1, 2).float() / 255
            x = ((_views(x) - mean) / std).to(dtype)
            h = model.vjepa2(pixel_values_videos=x, skip_predictor=True).last_hidden_state
            out.append(model.classifier(model.pooler(h)).float().cpu().numpy())
    return np.stack(out).astype(np.float16)


def extract(path, cache=True):
    """(N, 5, 174) action scores; row i covers seconds i..i+4."""
    key = f"{os.path.abspath(path)}|{os.stat(path).st_size}|{VERSION}"
    f = os.path.join(CACHE_DIR, hashlib.sha1(key.encode()).hexdigest() + ".npy")
    if cache and os.path.exists(f):
        return np.load(f).astype(np.float32)
    out = _extract(path)
    if cache:
        os.makedirs(CACHE_DIR, exist_ok=True)
        np.save(f + ".tmp.npy", out)
        os.replace(f + ".tmp.npy", f)  # a crash or full disk never leaves a truncated file behind
    return out.astype(np.float32)


if __name__ == "__main__":
    from ml.data import load_split
    vids = load_split(split="train") + load_split(split="test")
    t0 = time.time()
    for i, v in enumerate(vids, 1):
        n = len(extract(v.path))
        if i % 10 == 0 or i < 4:
            el = time.time() - t0
            print(f"{i}/{len(vids)} {v.id} {n} clips, {el / 60:.1f} min, left {el / i * (len(vids) - i) / 60:.0f} min",
                  flush=True)
