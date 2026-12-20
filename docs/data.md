# Data statement

## Dataset

FlyTrap is trained and evaluated on Mivia-IWDD-500, the dataset of the IWDD 2026 illegal waste dumping detection contest, released by the MIVIA lab at https://github.com/MiviaLab/IllegalWasteDumping.

- `train/`: 400 videos with one JSON annotation each (200 dumping, 200 not dumping).
- `test/`: 100 videos with annotations.

Each annotation gives a label, the onset time of the dump in seconds (`-1` for negatives), the frame rate, duration and an event type: static dumping, dynamic dumping or normal.

The videos are not in this repository and are not redistributed. Download them from the links in the MIVIA repository, accept the organisers' usage terms, and point `MIVIA_ROOT` at the folder that contains `train/` and `test/`. `ml/data.py` also accepts the original folder names (`TRAINING_SET`, `VALIDATION_SET`, `TEST_SET`).

The demo scenes in the console are drawn by `api/seed.py` and are not from the dataset.

### Citation

If you use the dataset, cite:

- A. Greco, A. Ricciardi, C. Sansone, B. Vento. Image and Vision Computing 174 (2026) 106125.
- T. Bouwmans et al. Illegal waste dumping detection. WACV 2026 Workshops, pp. 539-548.

## Evaluation protocol

FlyTrap uses the camera-disjoint protocol from watch-the-act-iwdd (https://github.com/angadbajwa23/watch-the-act-iwdd, MIT licence; Kale and Bajwa, "Watch the Act, Not the Scene", WACV 2027 Workshops).

- Splits are by camera. `ml/camera_groups_train399.json`, taken from watch-the-act-iwdd, assigns each training video to a camera group. `ml/splits.py` puts every group in exactly one fold and asserts that no camera appears in both the training and evaluation side.
- `vid0481` is excluded because its onset is annotated after the last frame, leaving 399 training videos.
- Scoring follows the contest rule (`ml/score.py`). A positive video is a true positive if the alarm falls between 3 s before and 10 s after the labelled onset. An alarm outside that window counts as a false positive and a false negative. Any alarm on a negative video is a false positive. A positive with no alarm is a false negative. One alarm per video.
- `ml/bench.py` reports precision, recall, F1, median onset error, fps and peak memory, and saves everything, including per-video predictions, to `ml/results/`.

## Why random splits mislead

Mivia-IWDD-500 has many videos per camera. In a random split, the same street corners appear in both training and evaluation, and a model can score well by learning which scenes tend to contain dumping instead of recognising the act.

Kale and Bajwa measured this directly. A classifier that sees only the first frame of each video, before anything happens, scores F1 0.687 on unseen cameras under the contest rule. It cannot see the dump at all; it guesses from the scene and answers with a learned offset. Any number that does not clearly beat that floor on the same camera-disjoint split says little about dump detection.

FlyTrap therefore:

- leads with camera-disjoint numbers, and labels the official test split as the easier one it is,
- runs a first-frame baseline on the same folds (`ml/baselines.py`, `FirstFrameClassifier`). Ours uses a frozen ResNet-18 instead of their SigLIP2 so it runs offline on a 6 GB GPU, so its score will not match 0.687 exactly,
- decides from action scores (dropping, putting down, throwing), how many people are around and whether something new stays behind, and never from a picture of the scene. The people count can still act as a shortcut; [model-card.md](model-card.md) measures how much.

The IWDD 2026 winner's 0.57 was measured on a private test set that we do not have, so we do not compare with it.

## Known limitations of the data

- 400 training videos from a limited set of cameras. Lighting, weather, camera height and regions outside the dataset are not covered.
- Onsets are single human-annotated times. Some are ambiguous, which is part of why the contest window is 13 s wide.
- Retraining data from a real deployment comes from reviewer rejections (`hard_negatives.jsonl`). Those are biased toward the model's own false alarms and say nothing about dumps it missed.
