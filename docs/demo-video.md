# FlyTrap demo video plan

Arbiter Hacks V1, track "Rethinking Waste". Two to three minutes; this plan runs about 2:45.

The film watches one street corner from a fixed, high view, like a street camera. A real pile gets a ticket, is cleared and weighed, and the corner is empty at the end.

## Rules

- No frame from the MIVIA-IWDD dataset, anywhere. We have no licence to redistribute it.
- Staged clips are labelled "Staged by our team" on screen. Real piles were reported from photos, not found by a camera, and the film says so.
- Every number comes from a file in this repo, the app's own records or the scrap dealer's slip. `[ ]` marks numbers that don't exist until the cleanup is done. Lines about things that did not happen are cut.
- Everyone who appears has agreed. No strangers' faces, number plates or phone numbers.

## Script

| Time | Picture | Voice | Source |
|---|---|---|---|
| 0:00-0:14 | Pile 1, high and still. The light changes: morning, noon, evening. People pass. Street sound, no music | "This has been here for about [X] days. Everyone who walks past knows. Nobody knows whose job it is." | people's answers |
| 0:14-0:30 | Pile held in place, the place behind it becomes the other piles. One line of text: fines $16,000, enforcement over $2 million | "It isn't only here. Cities point cameras at corners like this to fine people. In Oakland, a year of paid fines came to about sixteen thousand dollars. The team behind them cost over two million." | Oakland City Auditor, April 2026, pp. 41-42 |
| 0:30-0:40 | Back to pile 1. The ticket card opens over the pile | "FlyTrap turns dumped waste into a job for someone, and keeps that job open until the street is clean." | |
| 0:40-1:12 | Staged clip, labelled "staged by our team". Blur appears, queue card, waste type, Approve, ticket | "Here's a dump we staged. FlyTrap finds the second it was left, and blurs the people before the clip is saved. A person decides: this is dumping, it's cardboard, it can be recycled. One click, and it's a ticket." | app |
| 1:12-1:20 | Second staged clip: person walks past carrying a box. Queue stays empty | "Walking past with a box isn't dumping. No alert." (only if that is what happens) | app |
| 1:20-1:58 | Real cleanup. Hands lifting, sorting, the scale. Music starts at the first lift. Phone: after photo, weight, recycled | "Then we took it outside. Five real piles, reported from photos, each with a ticket. We cleared them, sorted them and weighed them. A ticket won't close without a photo, a weight, and how much was recycled." | app |
| 1:58-2:10 | Dealer's scale and slip, phone number covered. Worker's words as text or voice | "[W] kilos went to a scrap dealer. This is his slip." then the exact quote | slip |
| 2:10-2:30 | Plain table, rows as spoken | "The detector follows published work by Kale and Bajwa. On cameras it never saw, it scores 0.76. Guessing the same second every time scores 0.55. It still flags about one in five busy clips by mistake, so a person approves every ticket." | ml/results |
| 2:30-2:45 | Five places, before to after, one by one. Scale total. Last: corner 1, empty, people walking past. Name card | "Five piles. [Z] kilos. This corner is just a corner again." | results.py |

## If no pile is cleared

Open on our own staged corner, leave out 1:20-2:10 and the last row, use that time for the proof-of-cleanup screen and the Oakland figures, and end on what comes next: one real hotspot with one real crew.

## Footage

Never commit raw footage. `*.mp4` is ignored except blurred demo events in `demo/events/`.
