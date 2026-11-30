# Building Champi's Track File
### From Raw Agency Records to an Analysis-Ready Table

*Companion to [Does a Typhoon Grow Like a Population? Growth-Curve Models of Typhoon Champi (2026)](https://github.com/jprmaulion/champi-2026-typhoon-runway)*

![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg) ![Data: JTWC / IBTrACS](https://img.shields.io/badge/data-JTWC%20%2F%20IBTrACS-lightgrey.svg)

![Graphical abstract](figures/graphical_abstract.png)

## TL;DR

Every chart in the Champi growth-curve notebook rests on one small table: 41 rows, one every six hours. This repository shows how that table was made from the raw record the Joint Typhoon Warning Center publishes. The raw file has 43 lines; two repeat a time with a wind that does not fit the storm, and dropping them leaves one line per time. Gale-force radii of 0 mean "did not reach" and become blanks. The result passes every consistency check, matches IBTrACS on every position and pressure (winds within 2 knots), and rebuilt from scratch is byte-for-byte identical to the file the Champi notebook uses.

## About

**North Star question:** How did the raw JTWC record become the 41-row table behind the Champi notebook, and can that table be trusted?

### Key results

| Step | Result |
|---|---|
| Raw file | JTWC working best track for 29W, ATCF b-deck, 43 lines, 14 Oct 12:00 to 24 Oct 12:00 UTC |
| One line per time | 2 stray lines dropped (23 Oct 18:00 UTC, 35 kt; 24 Oct 00:00 UTC, 45 kt), both "medium depth", both out of line with the storm's wind |
| Blanks, not zeros | 21 gale-force radii recorded as 0 stored as blanks |
| Consistency | 8 rules, 0 positions breaking any |
| Cross-check (IBTrACS ACTIVE) | 31 shared times: positions and pressures identical at all 31; winds identical at 5, never more than 2 kt apart |
| Coastlines | 1,421 Natural Earth land polygons cut to 278 (about 1.6 MB to 425 KB) |
| Output | Identical (MD5) to the files shipped with the Champi notebook |

## Repository Structure

```
champi-2026-track-data/
├── build_champi_track_file.ipynb   the notebook: every processing step, shown and checked
├── track_data.py                   the processing code; also rebuilds everything from the command line
├── data/
│   ├── raw/                        the three raw files, exactly as downloaded
│   ├── processed/                  champi_2026_track.csv and land_wpac.geojson (written on run)
│   └── README.md                   data dictionaries for the raw and processed files, and sources
├── figures/                        charts and the graphical abstract (refreshed on run)
├── results/                        dropped lines, checks, cross-check table, summary.json (refreshed on run)
├── requirements.txt
└── LICENSE
```

## How to Reproduce

```bash
git clone https://github.com/jprmaulion/champi-2026-track-data.git
cd champi-2026-track-data
pip install -r requirements.txt
```

Open `build_champi_track_file.ipynb` and run all cells (a few seconds; no internet needed, the raw files ship in `data/raw/`).

To rebuild the processed files in one go, for example on the final best track: `python track_data.py` (it downloads any raw file missing from `data/raw/`).

## Data

- **Track:** JTWC working best track (ATCF b-deck) for 29W Champi, via the UCAR RAL repository.
- **Cross-check:** IBTrACS v04r01, ACTIVE file, downloaded 25 Oct 2026.
- **Coastlines:** Natural Earth 1:50m land, public domain.

Data dictionaries and links in [`data/README.md`](data/README.md).

## Known Limitations

- The working best track is provisional; the final best track will replace it.
- IBTrACS covered Champi only to 22 Oct 00:00 UTC when downloaded, so the approach to Taiwan was not cross-checked.
- Check on 19 Nov 2026: Champi has moved from the IBTrACS ACTIVE file to `ibtracs.last3years.list.v04r01.csv`, which now covers all 41 of our times plus 6 more after our last row (to 26 Oct 00:00 UTC). At all 41 times, positions and pressures are identical and winds are within 2 kt. IBTrACS still marks the track PROVISIONAL (source: tcvitals), so the final JTWC best track is not out yet. The UCAR b-deck URL now returns 404. A v1.1 rebuild waits for the final best track.
- The rule for repeated lines is a documented judgment; JTWC does not explain why the extra lines exist.

## Future Work

- Rebuild the table on Champi's final best track when JTWC releases it, and report what changed (version 1.1).
- A deeper exploratory look at the same record: Champi's motion, wind against pressure, the storm's shape by quadrant, and Champi beside the other storms of the 2026 season.

## Related

- Part 1 of the Champi series, *Does a Typhoon Grow Like a Population? Growth-Curve Models of Typhoon Champi (2026)*: https://github.com/jprmaulion/champi-2026-typhoon-runway
- *Deconstructing Haiyan: Super Typhoon Yolanda (2013), Phase by Phase*: https://github.com/jprmaulion/haiyan-2013-deconstructed

## How This Was Made

This is my project. I decided to document, step by step, how the track table behind my Champi notebook was built from the raw agency record, chose the questions (what is in the raw file, which cleaning decisions it needs, and whether the clean table holds up), sourced the raw data, and made the design and editorial decisions throughout, including the rule for repeated lines, what each figure shows and what was cut. I ran the notebook and, before release, re-ran it and had its headline numbers and key references checked against the outputs and source documents.

I used Claude (Anthropic; Claude Opus 5.5) as a coding and writing assistant: it drafted the processing code and first versions of the text under my direction. I am responsible for the content.

## Citation

If you use this work, please cite:

J. P. Maulion, "Building Champi's Track File: From Raw Agency Records to an Analysis-Ready Table," GitHub repository, 2026. [Online]. Available: https://github.com/jprmaulion/champi-2026-track-data

## License

Code: MIT. Data remain under their original terms (JTWC and IBTrACS: U.S. government, public; Natural Earth: public domain).

## Tags

`typhoon` `tropical-cyclone` `best-track` `atcf` `jtwc` `ibtracs` `data-cleaning` `data-quality` `reproducibility` `western-north-pacific` `python` `jupyter-notebook`
