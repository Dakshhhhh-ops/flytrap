# Is this only Oakland? New York and San Francisco

Both cities publish their dumping reports and how each one ended. We used a year of them (December 2025 to November 2026) to check whether the problem FlyTrap works on exists elsewhere. The script is [scripts/cities_311.py](../scripts/cities_311.py) and the output is [cities-311.json](cities-311.json).

| | New York | San Francisco |
|---|---|---|
| Reports | 38,686 | 118,497 |
| Closed because nothing was found | 12,129 (31%) | 8,358 (7%) |
| Cleanups at a known address | 9,767 | 61,283 |
| Same address reported again within 90 days | 22% | 42% |
| The same, counting only the first cleanup at each address | 15% | 26% |

New York is every "Illegal Dumping" complaint; "nothing found" is the sanitation department's note that it "found no condition at the location". San Francisco is every report sent to its abandoned-items collector; "nothing found" is "unable to locate".

## What we take from it

- **Cleaned spots fill up again in both cities.** This is why a FlyTrap ticket keeps watching the spot for 90 days after the cleanup instead of ending at "closed".
- **Many visits find nothing, above all in New York.** A FlyTrap ticket carries a clip, a time and a map pin, so the reviewer knows there was a pile before anyone is sent. We have not tested whether that reduces wasted visits.

## What went against us

We expected reports with a photo to be found far more often. In San Francisco the difference is small: 6.7% of online reports with a photo ended in "unable to locate", against 7.8% without one. So a photo alone is not much of an answer, and we do not claim that it is. The two groups may also differ in other ways.

## What this data cannot say

- Reports are not dumps. One pile can be reported twice, and many are never reported. We skip the first two days after closing to leave out most second calls about the same pile.
- It does not say why nothing was found. The pile may have been taken, the address may be wrong, or the report may be mistaken.
- A closing date can be paperwork. If a report was closed and the pile was still there, a later report looks like a repeat. We [do not trust Oakland's closing dates](oakland-311.md) for this reason, and these shares should be read as rough.
- A large building or a long block can share one address. Reports with only a street name are left out of the repeat rows.
- The cities record and close reports differently, so the two columns should not be ranked against each other.

Data: "311 Service Requests from 2020 to Present", NYC Open Data; "311 Cases", DataSF (ODC Public Domain Dedication and License). We store only totals, no addresses and no residents' photos.
