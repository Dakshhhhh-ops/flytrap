# FlyTrap

Cameras already see illegal dumps the moment they happen. FlyTrap finds the dump in CCTV footage, blurs everyone in it, and puts a short clip in front of a sanitation reviewer. One click turns it into a cleanup ticket on a hotspot map.

Work in progress for Arbiter Hacks V1 (Theme track: Rethinking Waste). See `docs/CONTRACT.md` for the design.

## Data

FlyTrap is trained and evaluated on Mivia-IWDD-500 (https://github.com/MiviaLab/IllegalWasteDumping). The videos are not included in this repo. If you use the dataset, cite:

- A. Greco, A. Ricciardi, C. Sansone, B. Vento. Image and Vision Computing 174 (2026) 106125.
- T. Bouwmans et al. Illegal waste dumping detection. WACV 2026 Workshops, pp. 539-548.
