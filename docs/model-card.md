# Model card: flytrap-v1

All numbers are placeholders until filled from `ml/results/*.json`, produced by `ml/bench.py`. Do not fill them from anywhere else.

## Model details

- Task: given a video, decide whether waste was illegally dumped and at which second the dump starts. At most one alarm per video, with a confidence, a box around the pile and a dump type (static, dynamic or unknown).
- Code: `ml/flytrap_model.py` (classifier), `ml/ft_features.py` (features), `ml/train_flytrap.py` (training).
- Features: about 4 samples per second. Per second, counts and areas of people, vehicles and carried bags from YOLO11n (COCO weights) with ByteTrack, track exits, motion, and a "static blob" from a long-term and a short-term MOG2 background model: pixels that changed and then stayed still, outside any actor box. Each second is described by windows before, at and after it. No raw pixels or scene embeddings reach the classifier.
- Classifier: scikit-learn `HistGradientBoostingClassifier` scoring "the dump starts near this second" (positive window: 1 s before to 6 s after the labelled onset). A second classifier predicts static or dynamic.
- Alarm threshold: chosen to maximise contest F1 on out-of-fold scores from camera-grouped folds of the training data. Value: [TBD].
- Weights: a pickle file saved outside the repo. Load only weights files you produced yourself.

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

Protocol: camera-disjoint 5-fold cross-validation on the training split (seed [TBD]), plus the held-out 100-video test split. Contest scoring: true positive if the alarm is within 3 s before to 10 s after the labelled onset.

| Predictor | Split | n | Precision | Recall | F1 | Median onset error (s) |
|---|---|---|---|---|---|---|
| flytrap-v1 | camera-disjoint CV | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |
| flytrap-v1 | test | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |
| First-frame classifier (ResNet-18) | camera-disjoint CV | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |
| First-frame classifier (ResNet-18) | test | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |
| Frame-difference baseline (MOG2) | camera-disjoint CV | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |
| Frame-difference baseline (MOG2) | test | [TBD] | [TBD] | [TBD] | [TBD] | [TBD] |

Per-fold F1 for flytrap-v1: [TBD].

Results file(s): [TBD: ml/results/...json].

## Speed and resources

| Predictor | fps (video frames per second of processing) | Peak RAM (MB) | Peak GPU memory (MB) |
|---|---|---|---|
| flytrap-v1 | [TBD] | [TBD] | [TBD] |
| First-frame classifier | [TBD] | [TBD] | [TBD] |
| Frame-difference baseline | [TBD] | [TBD] | n/a |

Hardware: [TBD]. Speed is measured on up to 5 evaluation videos with feature caches cleared.

## Comparisons we do not make

- IWDD 2026 winner, 0.57: private test set, not available to us.
- Watch-the-act-iwdd's own system and its first-frame floor of 0.687: same protocol and camera groups, but our first-frame baseline uses ResNet-18 instead of SigLIP2. [TBD: whether we ran their exact protocol and what we scored.]

## Known failure modes

[TBD: fill from the per-video predictions in the results file, e.g. missed small bags at night, dumps hidden behind parked cars, false alarms on people setting down and picking up items.]

## Ethical considerations

- The model's errors land on a reviewer, not on the public: a false alarm costs a reviewer a few seconds; a missed dump leaves waste for the existing 311 process.
- Hotspot maps can steer attention, and enforcement, toward particular neighbourhoods. Camera placement decides where FlyTrap can see, so hotspot counts reflect where cameras are as much as where dumping is.
- Rejected events feed retraining. They only correct false alarms; missed dumps need a separate review sample.
- People and vehicles in clips are blurred by a separate detector. See [privacy.md](privacy.md) for its gaps.
