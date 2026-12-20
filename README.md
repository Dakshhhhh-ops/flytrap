# FlyTrap

**Cities point cameras at dumping spots to fine people. FlyTrap uses them to get the mattress picked up while it can still be recycled, then checks that the corner stays clean.**

Indian cities already have the cameras and are scored on keeping cleaned spots clean; current systems stop at a warning or a fine. FlyTrap turns the alarm into a verified cleanup.

[**Try the live demo**](https://dakshhhhh-ops.github.io/flytrap/) (drawn clips and example photos, nothing to install) · [**Watch the video**](https://youtu.be/jjt44OXDxso) (2:53) · [Model card](docs/model-card.md) · [Privacy](docs/privacy.md)

![Cleanup tickets: mattresses come first with a note to collect them before rain, and repeat dumping spots are marked](docs/img/tickets.png)

FlyTrap finds the second waste is dumped in CCTV footage, blurs the people, and asks a person to decide. One click makes a cleanup ticket. It closes only with a photo of the clean spot, the weight removed and how much was recycled.

| On cameras it never saw in training | F1 | Dumps found at the right time | False alarms in 200 busy clips |
|---|---|---|---|
| **FlyTrap** | **0.756** | 77% | 38 |
| Always alarm at the same second | 0.545 | 82% | 200 |
| First-frame classifier | 0.518 | 54% | 73 |

Still too many false alarms to run without a person, so a person approves every ticket.

**On real council CCTV** it has never seen (UK fly-tipping appeals from Hull, Telford and Croydon), it caught all 4 dumps and raised 1 false alarm, on what looks like a video glitch. Four dumps are too few to prove much, and a simple frame-difference baseline caught 3 of them ([clips and details](docs/real-cctv.md)).

Built for Arbiter Hacks V1, Theme track: Rethinking Waste.

## The waste problem, and how we measure success

Dumped waste gets worse by waiting. A dry mattress can be recycled; recyclers can refuse a soaked one. 80–95% of a mattress can be recovered ([Connecticut DEEP](https://portal.ct.gov/deep/reduce-reuse-recycle/recycling/mattress-recycling)). And cleared corners fill up again, which Oakland's auditor calls a regular issue. Catching the dumper rarely helps: in Oakland, California, paid dumping fines brought in just over $16,000 in 2024-25, while the enforcement unit cost more than $2 million and cleanup nearly $12 million (Oakland City Auditor, 23 April 2026). So FlyTrap spends the camera on the cleanup.

Success is not the number of alarms. The console measures:

1. **Hours from dump to clean**, from the camera's timestamp to the after photo.
2. **Kilos removed, and kilos recycled or reused**, entered by the crew when a ticket closes.
3. **Cleaned spots still clean**: whether another dump follows at the same spot, and after how many days.

A city would compare these with its own numbers for the same corners before FlyTrap. We have not run that comparison. Why speed matters, checked on 71,071 public dumping reports: one in five names a mattress, and one left for two weeks had a 61% chance of a rainy day, against 21% if collected within a day ([method and limits](docs/oakland-311.md)).

**It is not only Oakland.** We merged 1,390,040 public dumping reports from 15 cities in 14 countries, from Buenos Aires to Bengaluru, Cape Town and Paris. In every one of the 12 cities with enough data, a spot that had been reported before was more likely to be reported again within 90 days: a median of 31% after a first report, 93% after six or more report days ([table, method and limits](docs/world-dumping.md)). New York also closed 31% of its dumping complaints because nothing was found at the location ([details](docs/cities-311.md)).

## How it works

1. **Detect.** The worker reads a video file or an RTSP stream and answers two questions: was something dumped, and at what second.
2. **Blur.** It cuts 20 seconds around the dump and blurs people, vehicles and anything else that moves, in memory, before anything is saved.
3. **Decide.** A reviewer watches the clip and approves or rejects it, corrects the size and picks the waste type. Rejected clips are kept as examples for retraining.
4. **Collect.** Approving makes a ticket with a photo, a map pin and a destination: recycle, reuse or landfill. Older and bigger piles come first, and mattresses, cardboard, paper and wood count double, because they are worth collecting dry. Tickets check the real forecast, so recyclables get picked up before the rain: each ticket reads the next 24 hours at its spot from [Open-Meteo](https://open-meteo.com/). If an hour has a 60% chance and 1 mm or more, it shows "Rain likely from HH:MM" and a dry recyclable moves ahead of ordinary tickets. At 30% to 60% it shows "Rain possible" and moves up one level. Cardboard and paper also get a note when the wind reaches 30 km/h. If the forecast cannot be loaded, the ticket shows nothing about the weather. Tyres, containers, plastic or thermocol cups and broken furniture get a "Holds water: mosquito risk" badge and go above dry recyclables when rain is likely or possible. Dengue mosquitoes "breed mainly in manmade water containers including… discarded containers, used tyres", and "during the rainy season, when survival is longer, the risk of virus transmission is greater" ([NCVBDC, India, 24 March 2022](https://ncvbdc.mohfw.gov.in/Doc/Guidelines/Operational-Guidelines-Hospitals-to-Conrol-Aedes-Breeding-2022.pdf)). WHO advice is to "dispose of solid waste properly and remove artificial habitats that can hold water" ([21 August 2025](https://www.who.int/news-room/fact-sheets/detail/dengue-and-severe-dengue)).
5. **Prove.** A ticket closes only with an after photo, the weight and the recycled share.
6. **Stay clean.** A spot dumped on again within 90 days is marked as a repeat, and each cleanup shows how long it has lasted. Next to it stands how often spots with the same history were reported again in those 12 cities. Models trained on the other countries only tied with counting past reports in every country we tested, so the console uses the count.

Waste that no camera saw can be reported from a photo and goes through the same steps.

![Review queue: a blurred clip with size, waste type, approve and reject](docs/img/queue.png)

The detection method is not ours. It follows the action branch of [watch-the-act-iwdd](https://github.com/angadbajwa23/watch-the-act-iwdd) by Kale and Bajwa, whose full system scores higher than our version. Our work is the final alarm check and everything after it: the blurred clip, the human decision, the ticket and the proof.

## What's new

| | Council enforcement CCTV | Report-a-pile apps (311, FixMyStreet) | [DumpSpot](https://github.com/gauripod/dumpspot.info) | [Mumbai BMC AI camera (Mahim pilot)](https://www.theweek.in/wire-updates/national/2026/10/29/bmc-deploys-ai-powered-camera-to-deter-garbage-dumping-in-public-places.amp.html) | FlyTrap |
|---|---|---|---|---|---|
| Goal | Identify and fine the dumper | Log a complaint with the council | A public map of hazards, to put pressure on civic bodies | Warn the dumper with a loudspeaker | Get the pile collected while it can be recycled, then keep the spot clean |
| Finds a dump nobody reported | Only if someone reviews the footage | No | No | Yes: detects it and plays a warning | Yes: the camera flags it within a minute |
| Where it works | Camera spots | Anywhere a person goes | Anywhere a person goes | Camera spots | Camera spots, plus photo reports from people |
| People in the picture | Kept, to identify them | In residents' photos | Photos warned or removed when a face is found | Not described | Blurred before anything is saved; nobody is identified |
| Who decides | An enforcement officer | Council staff | Nobody: reports go straight on the map | Civic staff must be sent to the spot to act | A person approves every ticket |
| Proof of cleanup | No | Usually a status change | Not described | No ticket, no proof | An after photo, the weight and the recycled share, or the ticket stays open |
| Weather | No | No | A 7-day rain layer on the map | Not described | Each ticket checks the forecast, and recyclables move up before rain |
| Spots that fill up again | No | Not used | A heat map of reports | Not described | Repeat flag, with the odds from 1,390,040 reports in 14 countries |

FlyTrap does not replace reporting: cameras only see their own corners. It works next to it, on the same ticket list.

## India

Indian cities already have the cameras and are scored on keeping cleaned spots clean; current systems stop at a warning or a fine. FlyTrap turns the alarm into a verified cleanup.

- **Cities are scored on it.** In the [Swachh Survekshan 2025-26 Toolkit](https://sbmurban.org/storage/app/media/pdf/Swachh-Survekshan-2025-26-Toolkit.pdf), indicator 1.4, "CTU transformation", is worth 100 marks: cleaned spots must "remain free from garbage hotspots and unattended waste", all wards are assessed for garbage vulnerable points (GVPs), and it is verified by "capturing photographs/videos". FlyTrap's before and after photos and its record of repeat spots are that evidence.
- **Mumbai has the cameras.** The BMC counted 231 GVPs and had CCTV at 73 spots ([Free Press Journal, August 2026](https://www.freepressjournal.in/amp/mumbai/mumbai-bmc-eliminates-49-garbage-vulnerable-points-installs-cctv-cameras-at-73-dumping-prone-locations)); later 286 GVPs and CCTV at 130, plus an AI camera pilot in Mahim that plays a loudspeaker warning, where "civic employees must be deployed at the spot to take action" ([PTI via The Week, 29 October 2026](https://www.theweek.in/wire-updates/national/2026/10/29/bmc-deploys-ai-powered-camera-to-deter-garbage-dumping-in-public-places.amp.html)).
- **Chennai** planned AI-powered CCTV at GVPs to fine people who dump ([DT Next, 24 October 2024](https://www.dtnext.in/amp/story/news/chennai/chennai-corporation-to-install-ai-powered-cameras-at-garbage-hotspots-808615)).
- **Bengaluru residents** say cleared spots do not stay clear: "the garbage comes back again. Sometimes it remains here for weeks." ([South First, 12 August 2026](https://thesouthfirst.com/karnataka/bengaluru-garbage-drive-clears-hotspots-but-residents-say-gaps-remain-in-door-to-door-collection/)). Our ward-level check agrees: the 10% of Bengaluru wards with the most past dumping complaints got 52% of the next 90 days' complaints.
- **What is missing:** these systems stop at a warning or a fine. FlyTrap adds the cleanup ticket, the after photo and the repeat-spot record.

## Impact

Full details, sources and caveats: [docs/impact.md](docs/impact.md).

- **A few cameras go a long way, measured in 13 cities:** cameras on the top 1% of spots, ranked by past reports, would have seen 1.5% to 10.5% of the next 90 days' reports, 4 to 17 times more than the same number of random spots. That is a small slice, so FlyTrap adds to public reporting rather than replacing it.
- **India, at ward level:** in Bengaluru, the 10% of wards with the most dumping complaints received 52% of the next 90 days' complaints (192,517 BBMP complaints, 2020 to 2026). Wards are coarse, so this is labelled ward level.
- **What is lost:** Oakland spent nearly $12 million on cleanup in 2024-25 (Oakland City Auditor, 23 April 2026). Paris collects 110,000 to 120,000 tonnes of bulky items a year, about 320 tonnes a day from its pavements (Ville de Paris). Cardboard scrap is listed at an India average of ₹7.65/kg (scraprates.in, 20 Dec 2026), and wet paper and cardboard "go straight to the landfill" (Recycling Product News, March 2026).
- **Who gains:** crews get exact jobs instead of vague complaints, waste pickers and scrap dealers get cardboard and paper before the rain ruins them, and residents get their corner back sooner.
- **CO2e:** Closing a cardboard or paper ticket shows the CO2e avoided by recycling instead of landfilling (3.66 and 3.99 kg per kg, from [US EPA WARM v16](https://www.epa.gov/system/files/documents/2024-01/warm_management_practices_v16_dec.pdf), Exhibit 1-1, indicative). Other waste shows no figure.
- **Not measured yet:** kilos recovered by FlyTrap, and the value rain takes. The pilot weighs both.

## How a city would use it

- **Who:** the sanitation team that already handles dumping reports. One person reviews clips, and crews work from the ticket list on a phone.
- **Where:** a few known dumping corners that already have a camera. In Oakland, 50 well-placed cameras would have had only 6% to 8% of the next year's reports in view, so this adds to public reporting and does not replace it.
- **What it needs:** one computer with a small GPU per camera (we used a laptop with an RTX 4050) and one small server for the console. There are no paid APIs and no cloud service. The laptop we tested was listed at about ₹87,000 as of 28 Aug 2026, so about ₹29,000 per camera when one busy camera shares it with two quiet ones, because windows where nothing moves never reach the GPU. Prices, sources and what we have not timed are in [docs/cost.md](docs/cost.md).
- **In India:** every one of the 100 Smart Cities Mission cities has a working Integrated Command and Control Centre (ICCC), the 100 cities have installed more than 83,000 CCTV cameras, and 48 of them already use their ICCC to track door-to-door waste collection ([PIB, Ministry of Housing and Urban Affairs, December 2024](https://static.pib.gov.in/WriteReadData/specificdocs/documents/2024/dec/doc20241210468201.pdf)). That is where FlyTrap fits: the cameras and the staff watching them are already in one room, so ICCC staff would review the alarms and send the tickets to the city's sanitation crews.
- **Open311-compatible (FixMyStreet, US city 311 systems):** set `OPEN311_URL` and `OPEN311_API_KEY`, and each approved ticket is also sent to that server. If sending fails, the ticket stays and shows "not sent". `GET /open311/v2/requests.json` lists FlyTrap tickets in the same format. Tested against a mock server only.
- **What to expect:** about 25 false alarms per hour of busy footage. Where that is too many, `--min-confidence 0.8` cuts it to about 4 an hour and finds 55% of dumps.

**Trust and safety**

- Nobody is identified: no faces, no number plates, nothing sent to enforcement. Blurring has gaps, listed in [docs/privacy.md](docs/privacy.md).
- Nothing becomes a ticket until a person approves it. A wrong click can be undone, and every decision and undo goes into an audit log.
- Clips are deleted after 30 days (`FLYTRAP_KEEP_DAYS`): rejected ones counted from the decision, approved ones from the cleanup.
- If the network drops, the blurred event is kept and sent later. Sending it twice still makes one event.

## The pilot we want to run

- **Where:** one ward or campus, at 3 dumping spots that already have a camera. Pick them from the place's own complaint records: in every city we checked, the most-reported spots are the most likely to be dumped on again.
- **Who:** one reviewer from the sanitation team, and the crew that already does pickups.
- **How long:** two weeks with FlyTrap, compared with the same three spots' complaint records for the two weeks before.
- **What we measure** (the console records all of it): hours from dump to clean; kilos removed, and kilos recycled or reused; days each cleaned spot stays clean; false alarms per camera per day; reviewer minutes per day; and dumps the cameras missed, meaning complaints at those spots with no matching FlyTrap event.
- **When we stop:** if reviewing costs the team more time than it saves, or a clip shows someone who can be identified.
- We publish every number, misses included.

## Repository layout

```
ml/      data loader, detector, baselines, camera-disjoint benchmark (bench.py)
worker/  video -> alarm -> blurred clip and still -> POST /api/events
api/     FastAPI + SQLite: events, review, tickets, hotspots, audit log; serves the web build and clips
web/     React + Vite + TypeScript + MapLibre review console
demo/    drawn demo events for the live page and `api.seed`, and example photos for the live page ([credits](demo/PHOTOS.md))
docs/    contract, architecture, privacy, data statement, model card, dumping reports from 14 countries
```

## Quickstart

Requirements: Python 3.11, Node.js 20 or newer, and `ffmpeg` on your PATH (the worker and seed script use it to write H.264). The trained detector needs an NVIDIA GPU (6 GB is enough). On our laptop's CPU it took about 50 seconds for each second of video, which is too slow to use. Everything else runs without a GPU: the API, the console, photo reports, the tests and the `framediff` detector.

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
# with an NVIDIA GPU, run this first (on Windows, plain pip installs the CPU build):
pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cu124
pip install -r requirements.txt
```

The YOLO weights (`yolo11n.pt`) and V-JEPA 2 (about 1.5 GB) are downloaded on first use.

Run everything from the repository root.

### API and review console

```bash
cd web && npm install && npm run build && cd ..   # builds into api/static
python -m api.seed                                # optional: demo events from demo/events/, or drawn ones
uvicorn api.main:app --port 8000
```

Open http://localhost:8000. The database (`flytrap.db`) and media (`clips/`) are created in the repo root; override with `FLYTRAP_DB` and `FLYTRAP_CLIPS`. Cameras and their map positions are in `api/cameras.json`.

For frontend development, run `npm run dev` in `web/` instead of building. Vite serves on port 5173 and proxies `/api` and `/clips` to port 8000.

### Worker

```bash
# file input; uses the trained weights in ml/weights/flytrap.npz
python -m worker.run --camera cam-01 --source path/to/video.mp4

# RTSP input
python -m worker.run --camera cam-01 --source rtsp://host/stream

# address with a password: keep it in an environment variable
python -m worker.run --camera cam-01 --source env:CAM1_URL

# several quiet streams on one GPU: repeat the pair
python -m worker.run --camera cam-01 --source env:CAM1_URL --camera cam-02 --source env:CAM2_URL

# no trained model needed: background-subtraction baseline
python -m worker.run --camera cam-01 --source path/to/video.mp4 --predictor framediff
```

Try it on real footage. The drawn clips in `demo/` are there to show the console; the one we ran (`synthetic1`) did not set off the trained detector.

A file does not say when it was filmed, so the worker treats it as a recording that ended when the worker started. The "dump → ticket" time is therefore real for RTSP and an assumption for files.

Waste that no camera saw can be reported from a photo, which is blurred the same way:

```bash
python -m worker.report --photo pile.jpg --camera cam-01 --since 2026-12-15T09:00 --size medium
```

If the API is unreachable after three tries, the event is saved under `worker/outbox/` (already blurred). A live worker resends it by itself once the API answers again; after a file run, use `python -m worker.run --flush-outbox`. Anything the API refuses as invalid is moved to `worker/outbox/refused/`.

A live worker reconnects when the stream drops. It also reports to the API after every window, and the console names any camera that has been quiet for 5 minutes.

### Training and benchmark

Get Mivia-IWDD-500 as described in [docs/data.md](docs/data.md) and point `MIVIA_ROOT` at it.

```bash
python -m ml.action_features              # V-JEPA 2 action scores, about 2.5 h on an RTX 4050; resumable
python -m ml.train_flytrap --split train   # writes ml/weights/flytrap.npz
python -m ml.bench --predictor flytrap --folds 5 --seed 0 --eval-test   # README averages use seeds 0 to 4
python -m ml.bench --predictor fixedtime --folds 5 --eval-test
python -m ml.bench --predictor firstframe --folds 5 --eval-test
python -m ml.bench --predictor framediff --folds 5 --eval-test
```

`ml.bench` fits each predictor on camera-disjoint folds of the training set, scores it with the contest rule, measures fps and peak memory, and writes `ml/results/<predictor>-<timestamp>.json`. Use `--limit N` for a quick smoke run. Feature caches go to the folder in `FLYTRAP_CACHE`.

### Tests

```bash
pytest api/tests worker/tests ml/tests
cd web && npm test
```

GitHub runs all of them on every push, then publishes the live demo (`npm run build:demo`), which needs no server: `web/src/demo.ts` answers in place of the API.

## Results

Every number comes from `ml/bench.py` output saved in [ml/results/](ml/results/). Videos from one camera are never in both training and scoring. Scores are averages over five different splits of the cameras, on 399 videos. A detection counts if it lands between 3 s before and 10 s after the labelled moment.

| Predictor | Precision | Recall | F1 (range over the five splits) | F1 on the test split |
|---|---|---|---|---|
| **FlyTrap** | 0.748 | 0.765 | **0.756** (0.745 to 0.775) | **0.837** |
| FlyTrap, previous version | 0.681 | 0.730 | 0.704 (0.695 to 0.712) | 0.796 |
| Always alarm at the same second | 0.409 | 0.819 | 0.545 | 0.520 |
| First-frame classifier | 0.502 | 0.536 | 0.518 (0.511 to 0.529) | 0.592 |
| Frame difference | 0.204 | 0.296 | 0.242 | 0.262 |

- **The gain is smaller than it looks.** This version also counts the people in view, and dump clips in this dataset are quieter than normal ones. With normal clips weighted to be as quiet as the dump clips, it still wins on all five splits, but by less: 0.749 against 0.719. In the quietest quarter of normal clips its false alarms rose from 17% to 26%.
- **We tried about 35 variants** on these same videos, so 0.756 may be slightly optimistic. The rule for shipping this one was set before the run: higher F1, fewer false alarms and a win on at least four of five splits. It won on five.
- **The test split is easier**: 61 of its 100 videos come from camera sites also seen in training (counted by Kale and Bajwa). Nothing was tuned on it.
- **Others do better.** Kale and Bajwa's full system reports 0.808 on unseen cameras. The IWDD 2026 winner scored 0.57 on a private test set we do not have, so we make no comparison with it.

### False alarms

On the 200 normal videos (1.52 hours, chosen because people and vehicles are active in them), FlyTrap raises 38 alarms on average.

| `--min-confidence` | False alarms per hour | Dumps found | Precision | F1 |
|---|---|---|---|---|
| **0 (default)** | 25 | 77% | 0.75 | 0.756 |
| 0.6 | 17 | 69% | 0.79 | 0.737 |
| 0.7 | 9 | 63% | 0.83 | 0.717 |
| 0.8 | 4 | 55% | 0.88 | 0.678 |

The default is 0: the trained alarm threshold already gives the best F1, and a false alarm costs a reviewer a few seconds while a missed dump stays on the street. Raise it when reviewers cannot keep up. On 9 empty scenes from unseen cameras it raised no alarm.

More detail, speed and failure cases are in the [model card](docs/model-card.md).

## Limitations

- **False alarms** are the main weakness, which is why a person reviews every clip.
- **One dataset.** The detector learned from 399 videos. Night, rain, new regions and dumps hidden behind parked cars are not established.
- **Quiet streets.** Few people in view raises the score, so a quiet street may get more false alarms than the table suggests.
- **Blurring is not complete.** A person or vehicle that stands still and is never recognised stays visible. Reviewers should reject any clip that shows someone identifiable. The after photo is not blurred.
- **Size is a rough guess** that the reviewer corrects. Weights are typed in by the crew.
- **One shared access code, no personal logins.** With `FLYTRAP_REVIEWER_TOKEN` set, nobody can see clips or tickets, or decide anything, without the code. But the reviewer name is typed in, so the audit log records who claimed to act. Put it behind your own sign-in before real use.
- **Live streams** were tested with a simulated RTSP stream, not a real camera. On an RTX 4050 laptop the first 40 s window took 36 s on average, and later ones, which reuse earlier scores, 18 s (25 s at most), so plan one machine per busy camera. If it falls behind, it skips parts of the stream and prints a warning. Windows in which nothing moves are skipped, which lets quiet cameras share a GPU. That check let through all 249 labelled dumps in the dataset, but we have not measured how much time it saves on a real street, and the 18 s is from before the stream reader was rewritten.
- **Three cameras on one GPU** were tried once, for 12 minutes: one dataset clip with a dump, looped every 60 s, and two still drawn scenes, all streamed from the same laptop. The busy camera's later windows took 36 s on average (42 s at most), just enough to keep up. One dump was missed at the start, while the three first windows queued for the GPU. The 8 after that were all detected: 5 became events and 3 were dropped as repeats, because they came less than 60 s after the previous alarm. Its recorded times were up to 8 s late. A camera that was switched off was named in the console after about 5 minutes, and watched again about 2 minutes after it returned.
- **One site.** SQLite and local files suit a pilot. A whole city needs a shared database and object storage.
- A second dump within 60 s on the same camera counts as the same event.

## Data and citation

FlyTrap is trained and evaluated on Mivia-IWDD-500 (https://github.com/MiviaLab/IllegalWasteDumping). The videos are not included in or redistributed by this repository. If you use the dataset, cite:

- A. Greco, A. Ricciardi, C. Sansone, B. Vento. Image and Vision Computing 174 (2026) 106125.
- T. Bouwmans et al. Illegal waste dumping detection. WACV 2026 Workshops, pp. 539-548.

The camera-disjoint protocol, camera groups, label fixes, scoring logic, and the detector's action scores and onset decoding follow watch-the-act-iwdd by Kale and Bajwa (https://github.com/angadbajwa23/watch-the-act-iwdd, MIT licence, WACV 2027 Workshops). See [docs/data.md](docs/data.md).

## License

MIT. See [LICENSE](LICENSE).
