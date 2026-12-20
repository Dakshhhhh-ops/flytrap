# Dumped waste comes back to the same places, in 14 countries

We merged 1,390,040 public reports of dumped waste from 15 cities in 14 countries into one table, and asked the same question everywhere: once a spot has been reported, how often is it reported again? The download scripts and the merge are in [scripts/world/](../scripts/world/); the results are in [world-dumping.json](world-dumping.json). The table itself is not in this repository: it is 220 MB and each city has its own licence, so the scripts rebuild it from the sources.

Three research agents searched open data portals by region for record-level reports with a date, a place and a category that means dumped waste. Every row is a real report. Nothing was estimated or filled in.

## The same measure everywhere

Closing dates mean different things in different cities, and many have none, so we use only when and where a report was made. A spot is a 50 m square. A report is "reported again" if another report falls in the same square 8 to 90 days later; the first 7 days are skipped so repeat calls about one pile do not count. Only report days with 90 days of data before and after are scored.

| Country | City | Reports | What is counted | Reported again: first report | Reported again: 6+ report days in 90 | AUC: counting | AUC: model from other countries | Licence |
|---|---|---|---|---|---|---|---|---|
| Argentina | Buenos Aires | 162,159 | Rubble, furniture and waste left outside containers | 41% | 83% | 0.656 | 0.655 | [CC BY 2.5 AR](https://data.buenosaires.gob.ar/dataset/sistema-unico-atencion-ciudadana) |
| Belgium | Brussels | 100,227 | Fly-tipping (Fix My Street) | 36% | 95% | 0.773 | 0.773 | [CC0](https://data.mobility.brussels/en/info/a609a408-4ff1-47df-a0de-d4906bb89469/) |
| Canada | Montreal | 52,888 | Illegal dumping (311) | 37% | 92% | 0.738 | 0.738 | [CC BY 4.0](https://donnees.montreal.ca/dataset/requete-311) |
| France | Paris | 347,608 | Abandoned bulky items | 60% | 98% | 0.839 | 0.839 | [ODbL 1.0](https://opendata.paris.fr/explore/dataset/dans-ma-rue/information/) |
| Germany | Cologne | 20,510 | "Wilder Müll" (Open311) | 17% | 90% | 0.699 | 0.7 | [Datenlizenz Deutschland Zero 2.0](https://www.offenedaten-koeln.de/dataset/sags-uns-anliegenmanagement-koeln) |
| India | Bengaluru | 192,517 | Garbage dumps and debris (ward only, no exact place) | not tested |  |  |  | [ODbL 1.0 (compiled copy of the BBMP portal)](https://github.com/Vonter/bbmp-citizen-grievances#license) |
| Netherlands | Eindhoven | 76,107 | Dumping and waste beside containers | 31% | 95% | 0.816 | 0.819 | [Public domain](https://data.eindhoven.nl/explore/dataset/meldingen-openbare-ruimte-binnenbeter/information/) |
| New Zealand | Lower Hutt | 286 | Rubbish found by river rangers | not tested |  |  |  | [unclear](https://www.arcgis.com/home/item.html?id=99dd69b68c5e45b5937e30ed7095fbcd) |
| South Africa | Cape Town | 41,739 | Illegal dumping | 13% | 90% | 0.704 | 0.703 | [City of Cape Town open data terms](https://www.capetown.gov.za/General/Terms-of-use-open-data) |
| Spain | Madrid | 56,620 | Abandoned furniture | 26% | 94% | 0.753 | 0.753 | [CC BY 4.0](https://datos.madrid.es/dataset/212411-0-madrid-avisa) |
| Switzerland | Basel | 8,193 | Illegally left waste, incl. wrong bags | 31% | 93% | 0.725 | 0.726 | [CC BY 4.0](https://data.bs.ch/explore/dataset/100070/information/) |
| United Kingdom | York | 7,703 | Fly-tipping | 24% | 88% | 0.713 | 0.715 | [OGL v3.0](https://data-cyc.opendata.arcgis.com/datasets/f960e64feb66433999166dedef1b7a9b_29/about) |
| United States | New York | 78,049 | Illegal dumping (311) | 20% | 86% | 0.693 | 0.694 | [NYC Open Data terms](https://opendata.cityofnewyork.us/overview/) |
| United States | San Francisco | 231,306 | Abandoned items (311) | 44% | 98% | 0.823 | 0.824 | [ODC-PDDL 1.0](https://data.sf.gov/d/vw6y-z8j6) |
| Uruguay | Montevideo | 14,128 | Dumps, street waste, bulky items | 19% | too few | 0.615 | 0.617 | [Licencia de Datos Abiertos de Uruguay](https://ckan.montevideo.gub.uy/dataset/reclamos-registrados-en-el-sistema-unico-de-reclamos-de-la-intendencia-de-montevideo) |

Across the 12 cities with enough data, the median share reported again rises with every earlier report day: 1: 31%, 2: 50%, 3: 64%, 4: 72%, 5: 80%, 6 or more: 93%. The pattern holds in every one of them.

## Does a trained model beat counting?

No. For each country we trained two models on all the other countries, with every city weighted equally, and tested on the country they had never seen. They knew the count, the reports in the last 30 days and the days since the one before. Their AUC was within 0.003 of plain counting in every city (0.5 is a coin toss, 1 is perfect). So FlyTrap uses the count, which a crew can check by hand.

## What FlyTrap does with it

The ticket list shows, next to a repeat spot and a cleaned one, the median share of spots with the same history reported again across these cities, with the lowest and highest city. It does not change a ticket's priority.

## Limits

- Reports are not dumps. Busy streets and places where people report more look worse than they are. Dense cities such as Paris and San Francisco reach high shares partly because a 50 m square there holds many homes.
- Categories differ. Some cities count bulky items or waste beside containers, and in Buenos Aires, Montevideo and Basel some reports may be residents' own items or wrong bags, not dumping.
- Bengaluru is in the table but not tested, because its reports give only the ward. Lower Hutt has too few reports, and its licence is unclear.
- Paris covers one year of bulky items only. Some sources publish only handled cases (Eindhoven) or snap locations to a 50 m grid (Basel).
- One city per country, not a sample of the world. Asia and Africa are thin: India and South Africa only. Taiwan, Korea, Japan, Australia, Brazil, Mexico and Colombia had no usable open record-level data that we could reach.
- None of this is FlyTrap's own result. It describes public reports, not what a camera would see.
