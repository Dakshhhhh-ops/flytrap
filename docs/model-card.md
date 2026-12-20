# Model card: flytrap-v3

All numbers come from `ml/results/*.json`, produced by `ml/bench.py`.

## Model details

- Task: given a video, decide whether waste was illegally dumped and at which second the dump starts. At most one alarm per video, with a confidence, a box around the pile and a dump type (static, dynamic or unknown).
- Code: `ml/flytrap_model.py` (classifier), `ml/ft_features.py` (features), `ml/train_flytrap.py` (training).
- Act: every second, a 4 s clip (16 frames, seen whole and as four overlapping tiles) goes through a frozen V-JEPA 2 ViT-L. We read only its 174 Something-Something-v2 action scores, such as dropping, putting down or throwing, and not the embedding underneath, which carries the scene. A linear head trained by multiple-instance learning turns them into a dump score.
- When: a second linear head scores each clip as the start of the dump. The answer is the whole second whose contest window holds the most onset probability.
- Gate: if even the best clip has a weak dump score (below 90% of the real dumps in training), the video gets no alarm and the rest is skipped.
- Check: a third linear head decides on the alarm from 15 facts: eleven about the score curves (how high the peak is, how it compares with the rest of the video, how clear the onset is), two about whether something new stays behind after the chosen second, and two about how many people are around. YOLO11n counts the people and MOG2 background models find what stays. This head is trained on scores from cameras the first two heads did not see. The gate and the check are ours.
- Pile and type: the same background models give a box around what was left behind, and a fourth linear head says static or dynamic.
- The act and timing steps follow the action branch of watch-the-act-iwdd (Kale and Bajwa, MIT licence). We do not use their appearance detector.
- Alarm threshold: the top of the contest F1 curve on out-of-fold scores from camera-grouped folds of the training data, after averaging the curve over 3% of the videos on either side, because rounding noise could move the raw maximum. Value: 0.072. The confidence shown to reviewers is a logistic fit on the same scores. Training runs on one CPU thread, because the thread count alone moved F1 by up to 0.02.
- Default `--min-confidence`: 0. The threshold above already gives the best F1, and a false alarm costs a reviewer seconds while a missed dump stays on the street.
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

Protocol: camera-disjoint 5-fold cross-validation on the training split repeated with five camera splits (seeds 0 to 4, averages shown), plus the held-out 100-video test split. Contest scoring: true positive if the alarm is within 3 s before to 10 s after the labelled onset.

| Predictor | Split | n | Precision | Recall | F1 | Median onset error (s) |
|---|---|---|---|---|---|---|
| **flytrap-v3** | camera-disjoint CV | 399 | 0.748 | 0.765 | **0.756** | 3.0 |
| flytrap-v2 (score curves only) | camera-disjoint CV | 399 | 0.681 | 0.730 | 0.704 | 3.0 |
| flytrap-v1 (without the alarm head) | camera-disjoint CV | 399 | 0.658 | 0.728 | 0.691 | 3.0 |
| **flytrap-v3** | test | 100 | 0.854 | 0.820 | 0.837 | 4.0 |
| flytrap-v2 | test | 100 | 0.774 | 0.820 | 0.796 | 4.0 |
| Always alarm at the same second | camera-disjoint CV | 399 | 0.409 | 0.819 | 0.545 | 5.0 |
| Always alarm at the same second | test | 100 | 0.390 | 0.780 | 0.520 | 6.0 |
| First-frame classifier (ResNet-18) | camera-disjoint CV | 399 | 0.502 | 0.536 | 0.518 | 1.9 |
| First-frame classifier (ResNet-18) | test | 100 | 0.604 | 0.580 | 0.592 | 1.9 |
| Frame-difference baseline (MOG2) | camera-disjoint CV | 399 | 0.204 | 0.296 | 0.242 | 1.8 |
| Frame-difference baseline (MOG2) | test | 100 | 0.222 | 0.320 | 0.262 | 1.6 |

F1 of flytrap-v3 per camera split: 0.745 to 0.775. Per single fold: 0.500 to 0.878.

| `--min-confidence` | False alarms per hour | Precision | Recall | F1 |
|---|---|---|---|---|
| 0 (default) | 25 | 0.748 | 0.765 | 0.756 |
| 0.5 | 22 | 0.757 | 0.737 | 0.746 |
| 0.6 | 17 | 0.785 | 0.694 | 0.737 |
| 0.7 | 9 | 0.831 | 0.631 | 0.717 |
| 0.8 | 4 | 0.881 | 0.551 | 0.678 |

### How many things we tried

About 35 variants of the features, the alarm rule and its settings were compared on these same 399 videos, so the camera-disjoint number may be slightly optimistic. The rule for replacing v2 was set before the five-split run: higher mean F1, fewer false alarms, and a win on at least four of the five splits. v3 won on all five. Nothing was tuned on the test split. 61 of the 100 test videos come from camera sites also seen in training (counted by Kale and Bajwa), which makes it the easier split.

### Is the people count a shortcut?

Partly. Dump clips in this dataset show fewer people than normal clips (median 0.2 against 0.9 at a time), and the dataset's normal clips were chosen for activity. So "few people around" raises the score, and some of that may come from how the clips were picked.

| | F1 | False alarms /200 | F1, matched | False alarms /200, matched |
|---|---|---|---|---|
| flytrap-v2 | 0.704 | 55 | 0.719 | 46 |
| flytrap-v3 without the two people facts | 0.711 | 43 | 0.735 | 30 |
| **flytrap-v3** | **0.756** | **38** | **0.749** | 42 |

"Matched" weights the normal clips so that they are as quiet as the dump clips. v3 still beats v2 on all five splits there, but the gain shrinks from 0.052 to 0.030. Split by how many people are in view, false alarms went from 17% to 26% in the quietest quarter of normal clips, and from 38% to 15% in the busiest. On quiet streets, expect more false alarms than the average says.

An empty scene raises no alarm: 0 of 9, built from the still background of normal videos from nine unseen cameras, with noise and slow light changes added.

Results files: `ml/results/*-20261220-*.json` (baselines on the test split: `*-20261219-*.json`), flytrap-v1 and v2 in `ml/results/v1/` and `ml/results/v2/`. `python -m ml.summary` prints the averages.

## Speed and resources

| Predictor | fps (video frames per second of processing) | Peak RAM (MB) | Peak GPU memory (MB) |
|---|---|---|---|
| flytrap-v3 | 24 | 2733 | 1027 |
| First-frame classifier | 5670 | 876 | 53 |
| Frame-difference baseline | 1670 | 112 | n/a |

Hardware: RTX 4050 laptop GPU (6 GB), Intel i5-13420H. Speed is measured on 5 evaluation videos, resized to at most 960 px wide, with feature caches cleared.

Live mode checks a 40 s window at a time. Timed on 8 looped dataset clips, 4 with a dump: 36 s on average for the first window (46 s at most) and 18 s for later ones (25 s at most), which reuse the action scores of the seconds already seen. With three simulated cameras on the same laptop, later windows of the busy one took 36 s on average (42 s at most), see the README. A window whose action score is too weak takes about 9 s, because the object step is skipped.

## Comparisons we do not make

- IWDD 2026 winner, 0.57: private test set, not available to us.
- Watch-the-act-iwdd's own system and its first-frame floor of 0.687: same protocol and camera groups, but our first-frame baseline uses ResNet-18 instead of SigLIP2. Their full system reports 0.808 on unseen cameras and 0.86 on the test split; we did not run it. Our 0.756 is above that floor and below their full system.

## Known failure modes

Counted from the camera-disjoint predictions on 399 videos, averaged over the five splits unless noted:

- False alarms are the main problem: 38 of 200 normal videos raised one. The negatives are deliberately hard (people carrying bags, workers collecting waste).
- 13 of 199 dumps got an alarm at the wrong time, and 33 got no alarm.
- Dim footage is weaker: 15 of 22 dumps found, against 133 of 177 in bright footage. The sample is small, counted for flytrap-v1 on one split.
- Results depend on the scene: F1 ranges from 0.500 to 0.878 across single folds.

## Ethical considerations

- The model's errors land on a reviewer, not on the public: a false alarm costs a reviewer a few seconds; a missed dump leaves waste for the existing 311 process.
- Hotspot maps can steer attention, and enforcement, toward particular neighbourhoods. Camera placement decides where FlyTrap can see, so hotspot counts reflect where cameras are as much as where dumping is.
- Rejected events feed retraining. They only correct false alarms; missed dumps need a separate review sample.
- On the 200 normal training videos (1.52 h, activity-heavy) it raises 25 false alarms per hour on unseen cameras; at `--min-confidence 0.6` that is 17 per hour, with recall down from 0.77 to 0.69.
- People and vehicles in clips are blurred by a separate detector. See [privacy.md](privacy.md) for its gaps.
