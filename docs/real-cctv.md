# FlyTrap on real council CCTV

Every other score in this repository comes from one research dataset. Here FlyTrap runs on real fly-tipping CCTV that UK councils published to find the people involved. The footage belongs to the councils: it is linked, not copied, and no frame of it is in this repository or our video.

## How we tested

A research agent collected 11 clips from council news pages and their official channels, and wrote down the second each dump happens before the detector ran. Only 4 suit a test of a fixed camera; the other 7 are zoomed, split-screen, filmed at a distance too great to see what is left, or show no dump. FlyTrap ran with the same settings and frozen weights as everywhere else, and so did the frame-difference baseline. As in the contest, a dump counts as caught if the alarm falls between 3 seconds before and 10 seconds after it. The script is [scripts/real_cctv.py](../scripts/real_cctv.py), the results are in [real-cctv.json](real-cctv.json).

| Clip | What happens | FlyTrap | Frame difference |
|---|---|---|---|
| [Hull, Wellsted Street, clip 1](https://www.youtube.com/watch?v=MZwqGL2FEQg) | A large bundle left at 42 s, day | caught at 50 s | caught at 42 s |
| [Hull, Wellsted Street, clip 2](https://www.youtube.com/watch?v=b9n7FcoBTOQ) | Two people add bundles to a pile at 23 s | caught at 28 s | caught at 21 s |
| [Telford & Wrekin](https://www.youtube.com/watch?v=80jsnO0T3Sg) | A mattress left by bins at 14 s, night; the council's edit cuts between wide and zoomed views | caught at 11 s | wrong time (1 s) |
| [Croydon, Monks Orchard](https://www.youtube.com/watch?v=XAtoTI_puMw), last of three incidents | Boards left by recycling bins 3 s into the segment | caught at 13 s, the edge of the window | caught at 1 s |
| Hull clip 1, first 20 s | No dump. At 18 s a short row of specks crosses the road for a second, most likely a video glitch | **false alarm at 18 s** | no alarm |
| **Total** | 4 dumps, 1 stretch without | **4 of 4 caught, 1 false alarm** | 3 of 4 caught, no false alarm |

## What this shows, and what it does not

- FlyTrap found every dump in real footage from cameras, places and councils it never saw, including one at night through a council's edit.
- Its timing is loose: two alarms came 5 to 10 seconds late. The review clip covers 20 seconds around the alarm, so the dump is still in it.
- It also raised the false alarm, on what looks like a glitch. A reviewer would reject it in a few seconds; it is why a person approves every ticket.
- Four dumps are far too few to say that FlyTrap beats the simple baseline here, and these are clips councils chose to publish because the dump is easy to see. The 200-clip false-alarm test in the [model card](model-card.md) is still the better guide to how noisy it is.
- Sources: Hull City Council ([news page](https://news.hull.gov.uk/?p=16438)), Telford & Wrekin Council ([page](https://telford.gov.uk/info/20779/investigations)), Croydon Council ([news page](https://news.croydon.gov.uk/appeal-to-find-fly-tippers-who-turn-recycling-facility-into-rubbish-heap/)).
