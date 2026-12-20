# Which cleaned spots fill up again?

After a cleanup, a team wants to know which spots to check first. We trained models to answer that and compared them with the simplest rule: count the days with a report at that address in the last 90 days. The script is [scripts/refill_risk.py](../scripts/refill_risk.py) and the output is [refill-risk.json](refill-risk.json).

## The trained models did not win

They learned from cleanups in March to August 2025 and were tested on December 2025 to August 2026 (9,802 cleanups in New York, 61,402 in San Francisco). Each was also tested in the city it had never seen. The score is AUC: 0.5 is a coin toss, 1 is perfect.

| Tested in | Counting past reports | Logistic regression | Gradient boosting |
|---|---|---|---|
| New York | 0.704 | 0.704 to 0.705 | 0.703 to 0.704 |
| San Francisco | 0.738 | 0.739 | 0.737 to 0.739 |

Ranges cover training in either city. The models also knew how recent the reports were, and it did not help. So FlyTrap uses the count, which anyone can check by hand.

## What the count says

Share of cleaned addresses reported again within 90 days, in the test period:

| Days with a report in the last 90, this one included | New York | San Francisco |
|---|---|---|
| 1 | 14% | 25% |
| 2 | 38% | 48% |
| 3 | 58% | 65% |
| 4 | 65% | 76% |
| 5 | 75% | 86% |
| 6 or more | 88% | 95% |

The console shows these two numbers next to a repeat spot, and next to a cleaned one until it is dumped on again. They do not change a ticket's priority.

## Limits

- These are other cities' public reports, not FlyTrap's own results. FlyTrap counts approved dumps on one camera, which is not the same as resident reports at one address. Replace the table once a city has its own history.
- Busy addresses and places where people report more look worse than they are.
- The limits of the data itself are in [cities-311.md](cities-311.md).
