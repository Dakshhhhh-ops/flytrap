# What Oakland's public data says

Oakland, California publishes every dumping report it receives. We used those reports to check two ideas before building on them. The script is [scripts/oakland_311.py](../scripts/oakland_311.py) and the output is [oakland-311.json](oakland-311.json). It covers 71,071 reports from December 2023 to November 2026.

## How much could cameras see?

Camera spots are picked from one year of reports (December 2024 to November 2025) and scored on the next (December 2025 to November 2026, 22,126 reports), so they get no benefit of hindsight.

| Cameras | Share of next year's reports within 30 m | Within 50 m |
|---|---|---|
| 10 | 1.4% | 2.2% |
| 50 | 6.4% | 8.1% |
| 200 | 15.7% | 20.7% |

Dumping in Oakland is spread out, so cameras cover hotspots, not the city. Fifty would have had about 1,400 to 1,800 reported piles in range, before counting blocked views and dumps the detector misses.

## Does it matter how fast a mattress is collected?

One report in five (19.5%) names a mattress or box spring. California's mattress recycling programme does not take severely wet ones ([collection rules](https://mattressrecyclingcouncil.org/wp-content/uploads/2025/02/CA-Collection-Events.pdf)). For the 4,389 mattress reports of the last year, this is the share that would have seen a rainy day (1 mm or more) before pickup:

| Collected within | Rained on |
|---|---|
| 1 day | 21% |
| 3 days | 29% |
| 7 days | 45% |
| 14 days | 61% |

So the ticket list puts mattresses and cardboard first. A rainy day does not mean a mattress was ruined. Some lie under cover, and light rain may not matter.

## What this data cannot say

- 311 counts reports, not dumps. One pile can be reported twice, and many are never reported.
- It does not say how long a pile lay there before the report.
- We do not use its closing dates. Many reports are closed in bulk (1,174 on 14 October 2025 alone), so the date is often paperwork and not the cleanup.
- Rain is one daily reading for the whole city, from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0).
