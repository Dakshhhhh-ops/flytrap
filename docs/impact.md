# Impact: what is lost, who gains, and whether a few cameras can matter

Every number here was either measured by us on public data, with the script named, or comes from a published source that is linked. We did not estimate any tonnage ourselves.

## 1. Would cameras on a few spots see much? (measured)

[scripts/world/coverage.py](../scripts/world/coverage.py) replays each city's public reports. Every 30 days it ranks the city's 50 m spots by their reports in the previous 180 days, then counts how many of the next 90 days' reports land on the top-ranked spots. The baseline is the same number of spots picked at random from those with a past report. Each row is the median over all cut-off dates (15 to 39 per city, only 3 for Paris, which has 15 months of data). Results are in [coverage.json](coverage.json).

| City | Country | Spots with a report in the past 180 days | Cameras on the top 1% | Next 90 days' reports they would have seen | Same number of random spots | Top 50 spots | Reports on any spot with a past report |
|---|---|---|---|---|---|---|---|
| Eindhoven | NL | 4,822 | 49 | 10.5% | 0.7% | 10.5% | 73% |
| Madrid | ES | 7,456 | 75 | 10.1% | 0.6% | 8.3% | 55% |
| San Francisco | US | 13,404 | 135 | 9.6% | 0.9% | 4.9% | 88% |
| Brussels | BE | 9,540 | 95 | 7.1% | 0.7% | 4.4% | 74% |
| Paris | FR | 22,309 | 224 | 6.0% | 1.0% | 1.7% | 97% |
| Montreal | CA | 5,717 | 58 | 5.8% | 0.7% | 4.9% | 73% |
| Basel | CH | 772 | 8 | 5.5% | 0.7% | 18.7% | 63% |
| Cape Town | ZA | 4,038 | 41 | 4.3% | 0.3% | 4.7% | 27% |
| York | GB | 1,071 | 11 | 3.7% | 0.5% | 10.4% | 49% |
| New York | US | 12,123 | 122 | 3.3% | 0.4% | 1.8% | 38% |
| Cologne | DE | 3,663 | 37 | 3.2% | 0.4% | 4.2% | 36% |
| Buenos Aires | AR | 21,356 | 214 | 2.7% | 0.7% | 0.9% | 69% |
| Montevideo | UY | 2,644 | 27 | 1.5% | 0.4% | 2.4% | 40% |

How to read it:

- Cameras on the top 1% of spots would have seen **1.5% to 10.5%** of the next 90 days' reports (median 5.5%). That is **4 to 17 times** more than the same number of cameras on random reported spots (median 8 times).
- That is still a small slice, and the weak cities show it: Montevideo 1.5%, Buenos Aires 2.7%. Most dumping is spread out, and many next reports fall on spots that had none before (the last column). So cameras do not replace public reporting. They add an alarm on the handful of corners that keep getting hit, where a camera pays off most. In Oakland, 50 well-placed cameras would have had 6% to 8% of the next year's reports in view ([oakland-311.md](oakland-311.md)), in the same range.
- Reports are not dumps: a pile can be reported twice or never. A camera sees roughly one 50 m spot, which is an assumption.

## 2. India, ward level: Bengaluru (measured, rougher)

The 192,517 Bengaluru (BBMP) dumping complaints have no coordinates, only a ward, so they were left out of the spot-level work. At ward level, with the same 180-day/90-day replay (74 cut-off dates, Aug 2020 to Aug 2026):

- The **10% of wards with the most complaints** in the past 180 days received **52%** of the next 90 days' complaints. With 10% of wards picked at random it would be 10%.
- Ward rankings barely change: the rank correlation between past and next complaint counts is 0.97.

Caveats: wards are large, so this shows where dumping persists, not which corner. The file has 486 ward names, more than BBMP has wards, probably because the ward map was redrawn during the period. We did not merge renamed wards. Busy wards may simply have more people who file complaints.

## 3. What is lost (published figures, not our estimates)

- **Money, Oakland:** cleanup of illegal dumping cost nearly $12 million in 2024-25, while paid dumping fines brought in just over $16,000 (Oakland City Auditor, April 2026; see the README).
- **Weight, Paris:** the city collects 110,000 to 120,000 tonnes of bulky items a year, more than a third of it from the foot of buildings: nearly 320 tonnes every day ([Ville de Paris](https://www.paris.fr/pages/les-encombrants-un-service-public-hors-norme-17519), updated March 2024). The city says more than half of collected bulky items, or their parts, get a second life. Leaving an item on the street instead of booking the free pickup is illegal dumping, with a fine of €135 to €750 (same page).
- **Value, India:** dealers paid an average of **₹7.65 a kilo** for cardboard scrap across India on 20 December 2026, so ₹7,650 a tonne ([scraprates.in](https://scraprates.in/navi-mumbai/cardboard-scrap-price)). Clean, flattened board is what the trade wants.
- **What rain does:** paper mills expect bales at about 8% to 12% moisture and may reject wetter ones; "if they get wet, they go straight to the landfill" ([Recycling Product News](https://www.recyclingproductnews.com/article/44416/why-moisture-matters-in-paper-bales), March 2026). This is why tickets check the forecast and move dry recyclables up before rain.

Not measured: how many kilos of recyclable material were in the dumps we detected, and how much value rain removes from a soaked pile. The pilot will weigh what crews collect ([README](../README.md#the-pilot-we-want-to-run)).

## 4. Who benefits, and how

- **City sanitation crews:** an exact job (a spot, a time, a clip, the waste type and where it goes) instead of a vague complaint. Repeat spots are flagged, and in the console the worklist puts dry recyclables before rain.
- **Waste pickers and scrap dealers:** in India much of the dry recyclable waste is collected and sold by informal waste pickers and kabadiwalas, and India recycles only about 30% to 35% of the paper it uses ([Down To Earth](https://www.downtoearth.org.in/waste/turning-paper-to-purpose-a-cycle-of-hope-for-indias-recycling-industry)). Cardboard and paper picked up before the rain can still be sold; soaked board is often refused.
- **Residents:** the pile is gone sooner, and the corner is watched so it is less likely to fill up again unseen.
- **Command-centre staff (ICCCs):** alarms arrive pre-sorted and blurred, so one person can clear them quickly. We have not yet timed a reviewer on real alarms.

## 5. Voices

We have not yet spoken to a sanitation worker, waste picker or scrap dealer. Nothing here is a quote. When we do, the quote goes here with the person's role and permission.
