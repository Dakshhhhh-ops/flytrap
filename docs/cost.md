# What the hardware costs per camera

Prices were looked up on 21 December 2026. They change often, so check them again before you buy. Electricity, the camera itself, the console server and staff time are not counted.

| Option | Price | Timed with FlyTrap? | Cameras it can watch | Per camera |
|---|---|---|---|---|
| Laptop with an RTX 4050 (6 GB), the one we used | ₹86,990, lowest listing in India as of 28 Aug 2026 ([GPUPrix](https://gpuprix.com/india/gpus/geforce-rtx-4050-laptop); 12-month median ₹83,990) | Yes | 1 busy camera, or 1 busy + 2 quiet (tried once, 12 min) | ₹87,000 alone, about ₹29,000 when shared by 3 |
| Used RTX 3060 (12 GB) card in a desktop | ₹15,000 for one sale in June 2026 ([TechEnclave price guide](https://techenclave.com/market/price-guide/computer-components/gpus-graphics-cards)); sellers ask up to about ₹30,000 ([TechEnclave](https://techenclave.com/t/how-much-to-pay-for-rtx-3060/446722)). The PC around it is not priced. | No | Not measured | Not measured |
| Cloud GPU, RTX 3090 rented by the hour | $0.22 an hour on RunPod's community cloud ([RunPod](https://www.runpod.io/gpu-models/rtx-3090)), so about $160 for a month of 24-hour use, about ₹14,000 at ₹90 to the dollar | No | Not measured | About ₹14,000 a month if one GPU watches one camera |

**Why quiet cameras can share a GPU.** The worker skips any 40 s window in which nothing moved (fewer than 3 pixels changed on a 160 px copy) and does not send it to the model; see [architecture.md](architecture.md). All 249 labelled dumps in the dataset passed that check. The GPU's time goes to cameras where something moves. On the RTX 4050, a busy camera's later windows took 18 s on average (25 s at most). With one busy and two still cameras on the same laptop, they took 36 s on average (42 s at most), which was just enough to keep up.

**What is not known yet.** How many real street cameras one GPU can watch depends on how often each street moves. We have not timed the 3060 or the cloud GPU, and we have not measured a full day on a real street.
