# Model card: flytrap-v1

All numbers come from `ml/results/*.json`, produced by `ml/bench.py`.

## Model details

- Task: given a video, decide whether waste was illegally dumped and at which second the dump starts. At most one alarm per video, with a confidence, a box around the pile and a dump type (static, dynamic or unknown).
- Code: `ml/flytrap_model.py` (classifier), `ml/ft_features.py` (features), `ml/train_flytrap.py` (training).
- Act: every second, a 4 s clip (16 frames, seen whole and as four overlapping tiles) goes through a frozen V-JEPA 2 ViT-L. We read only its 174 Something-Something-v2 action scores, such as dropping, putting down or throwing, and not the embedding underneath, which carries the scene. A linear head trained by multiple-instance learning turns them into a dump score; the video score is the best smoothed clip.
- When: a second linear head scores each clip as the start of the dump. The answer is the whole second whose contest window holds the most onset probability.
- Pile and type: only after an alarm, MOG2 background models and YOLO11n give a box around what was left behind, and a third linear head says static or dynamic.
- The act and timing steps follow the action branch of watch-the-act-iwdd (Kale and Bajwa, MIT licence). We do not use their appearance detector.
- Alarm threshold: chosen to maximise contest F1 on out-of-fold scores from camera-grouped folds of the training data. Value: 1.773. The confidence shown to reviewers is a logistic fit on the same out-of-fold scores.
- Weights: `ml/weights/flytrap.npz`, 20 KB of plain arrays, trained on all 399 training videos.

## Intended use

- Flag likely dumping in footage from fixed cameras at known dumping hotspots, so a sanitation reviewer can approve a cleanup ticket.
- Always with a person reviewing each alarm before any action.

## Out of scope

- Identifying, tracking or prosecuting people. The model does not read plates or faces.
- Automatic dispatch, fines or citations without human review.
- Moving cameras, body cameras, or drone footage.

## Training data

Mivia-IWDD-500 training split: 399 usable videos after excluding `vid0481`. See [data.md](data.md).

## Evaluation

Protocol: camera-disjoint 5-fold cross-validation on the training split (seed 0), plus the held-out 100-video test split. Contest scoring: true positive if the alarm is within 3 s before to 10 s after the labelled onset.

| Predictor | Split | n | Precision | Recall | F1 | Median onset error (s) |
|---|---|---|---|---|---|---|
| flytrap-v1 | camera-disjoint CV | 399 | 0.688 | 0.744 | 0.715 | 3.0 |
| flytrap-v1 | test | 100 | 0.741 | 0.860 | 0.796 | 4.0 |
| First-frame classifier (ResNet-18) | camera-disjoint CV | 399 | 0.502 | 0.528 | 0.515 | 2.0 |
| First-frame classifier (ResNet-18) | test | 100 | 0.604 | 0.580 | 0.592 | 1.9 |
| Frame-difference baseline (MOG2) | camera-disjoint CV | 399 | 0.204 | 0.296 | 0.242 | 1.8 |
| Frame-difference baseline (MOG2) | test | 100 | 0.222 | 0.320 | 0.262 | 1.6 |

Per-fold F1 for flytrap-v1: 0.864, 0.649, 0.533, 0.820, 0.516.

The detector was chosen from three candidates on these same folds (action scores 0.715, object and motion features 0.519, both 0.681), so the camera-disjoint number may be slightly optimistic. Nothing was tuned on the test split. 61 of the 100 test videos come from camera sites also seen in training (counted by Kale and Bajwa), which makes it the easier split.

Results files: `ml/results/flytrap-20261219-210218.json`, `firstframe-20261219-165601.json`, `framediff-20261219-165921.json`.

## Speed and resources

| Predictor | fps (video frames per second of processing) | Peak RAM (MB) | Peak GPU memory (MB) |
|---|---|---|---|
| flytrap-v1 | 27 | 2584 | 1026 |
| First-frame classifier | 5670 | 876 | 53 |
| Frame-difference baseline | 1670 | 112 | n/a |

Hardware: RTX 4050 laptop GPU (6 GB), Intel i5-13420H. Speed is measured on 5 evaluation videos, resized to at most 960 px wide, with feature caches cleared.

## Comparisons we do not make

- IWDD 2026 winner, 0.57: private test set, not available to us.
- Watch-the-act-iwdd's own system and its first-frame floor of 0.687: same protocol and camera groups, but our first-frame baseline uses ResNet-18 instead of SigLIP2. Their full system reports 0.808 on unseen cameras and 0.86 on the test split; we did not run it. Our 0.715 is only a little above their stronger first-frame floor.

## Known failure modes

Counted from the camera-disjoint predictions on 399 videos:

- False alarms are the main problem: 50 of 200 normal videos raised one. The negatives are deliberately hard (people carrying bags, workers collecting waste).
- 17 of 199 dumps got an alarm at the wrong time, and 34 got no alarm.
- Dim footage is weaker: 15 of 22 dumps found, against 133 of 177 in bright footage. The sample is small.
- Results depend on the scene: F1 ranges from 0.516 to 0.864 across folds.

## Ethical considerations

- The model's errors land on a reviewer, not on the public: a false alarm costs a reviewer a few seconds; a missed dump leaves waste for the existing 311 process.
- Hotspot maps can steer attention, and enforcement, toward particular neighbourhoods. Camera placement decides where FlyTrap can see, so hotspot counts reflect where cameras are as much as where dumping is.
- Rejected events feed retraining. They only correct false alarms; missed dumps need a separate review sample.
- On the 200 normal training videos (1.52 h, activity-heavy) it raises 33 false alarms per hour on unseen cameras; at `--min-confidence 0.8` that is 3 per hour, with recall down from 0.74 to 0.39.
- People and vehicles in clips are blurred by a separate detector. See [privacy.md](privacy.md) for its gaps.
