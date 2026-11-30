"""
track_data.py: turn raw agency records for Typhoon Champi (2026) into the
analysis-ready files used by the Champi notebooks.

Used two ways:
  * imported by build_champi_track_file.ipynb, which walks through every step;
  * run from the command line to rebuild the files in one go (for example when
    the final best track is released):   python track_data.py
    That run downloads any raw file missing from data/raw/ first.

Raw inputs (data/raw/)
  bwp292026.dat                    JTWC working best track for 29W, ATCF b-deck format
  ibtracs.ACTIVE.list.v04r01.csv   IBTrACS file of recent storms (for the cross-check)
  ne_50m_land.geojson              Natural Earth 1:50m land polygons

Outputs (data/processed/)
  champi_2026_track.csv            one row per 6-hourly position
  land_wpac.geojson                land shapes touching the western Pacific map box
"""
import csv
import hashlib
import json
import urllib.request
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "raw"
PROCESSED = HERE / "data" / "processed"

BDECK_URL = "https://hurricanes.ral.ucar.edu/repository/data/bdecks_open/2026/bwp292026.dat"
IBTRACS_URL = ("https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-"
               "stewardship-ibtracs/v04r01/access/csv/ibtracs.ACTIVE.list.v04r01.csv")
LAND_URL = ("https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
            "geojson/ne_50m_land.geojson")

STORM_NAME, SEASON = "CHAMPI", 2026
MAP_BOX = (95.0, 185.0, -5.0, 45.0)  # lon_min, lon_max (0 to 360), lat_min, lat_max
QUADRANTS = ["ne", "se", "sw", "nw"]
OUTPUT_COLUMNS = ["iso_time", "name", "season", "lat", "lon", "wind_kt", "pres_hpa", "poci_hpa",
                  "roci_nm", "rmw_nm", "r34_ne_nm", "r34_se_nm", "r34_sw_nm", "r34_nw_nm", "source"]
SOURCE_LABEL = "jtwc_bdeck_working_best_track"

# The 35 fixed fields of an ATCF best-track line, in order (NRL ATCF format document).
BDECK_FIELDS = ["basin", "cy", "yyyymmddhh", "technum", "tech", "tau", "lat", "lon", "vmax", "mslp",
                "ty", "rad", "windcode", "rad1", "rad2", "rad3", "rad4", "radp", "rrp", "mrd",
                "gusts", "eye", "subregion", "maxseas", "initials", "dir", "speed", "stormname",
                "depth", "seas", "seascode", "seas1", "seas2", "seas3", "seas4"]

# ---------------------------------------------------------------- style (same as the Champi notebooks)
INK, MUTED, GRID, SURFACE, LAND, COAST = "#0b0b0b", "#52514e", "#e6e4de", "#fcfcfb", "#ebe8e1", "#b9b5ac"
BLUE, ORANGE, GREEN = "#2a78d6", "#e8692f", "#1baa7a"
plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": GRID, "grid.linewidth": 0.6, "font.size": 10, "axes.titlesize": 12,
    "axes.titleweight": "bold", "axes.titlecolor": INK, "legend.frameon": False,
})


# ---------------------------------------------------------------- step 1: read the b-deck as text
def read_bdeck_raw(path=RAW / "bwp292026.dat") -> pd.DataFrame:
    """Every line of the b-deck as a table of text, one column per ATCF field.
    Nothing is converted yet; `line` is the line number in the file."""
    rows = []
    for k, line in enumerate(open(path, encoding="utf-8"), start=1):
        parts = [p.strip() for p in line.rstrip("\n").split(",")]
        parts = (parts + [""] * len(BDECK_FIELDS))[:len(BDECK_FIELDS)]
        rows.append([k, *parts])
    return pd.DataFrame(rows, columns=["line", *BDECK_FIELDS])


# ---------------------------------------------------------------- step 2: convert units and types
def _coord(s: str) -> float:
    """'096N' -> 9.6, '1612E' -> 161.2; south and west become negative."""
    v = int(s[:-1]) / 10
    return -v if s[-1] in "SW" else v


def parse_bdeck(raw: pd.DataFrame) -> pd.DataFrame:
    """Typed version of the raw table: time, position in degrees, numbers as integers."""
    d = pd.DataFrame({"line": raw.line})
    d["iso_time"] = pd.to_datetime(raw.yyyymmddhh, format="%Y%m%d%H")
    d["tech"] = raw.tech
    d["lat"] = raw.lat.map(_coord)
    d["lon"] = raw.lon.map(_coord) % 360
    for out, col in [("wind_kt", "vmax"), ("pres_hpa", "mslp"), ("rad_kt", "rad"), ("poci_hpa", "radp"),
                     ("roci_nm", "rrp"), ("rmw_nm", "mrd")]:
        d[out] = pd.to_numeric(raw[col], errors="coerce").astype("Int64")
    for q, col in zip(QUADRANTS, ["rad1", "rad2", "rad3", "rad4"]):
        d[f"r34_{q}_nm"] = pd.to_numeric(raw[col], errors="coerce").astype("Int64")
    d["stormname"] = raw.stormname
    d["depth"] = raw.depth
    return d


# ---------------------------------------------------------------- step 3: one line per time
def duplicate_times(d: pd.DataFrame) -> pd.DataFrame:
    """All lines that share a time with another line."""
    return d[d.duplicated("iso_time", keep=False)]


def resolve_duplicates(d: pd.DataFrame):
    """Keep one line per time. Rule: the line whose wind is closest to the previous
    position's wind (continuity). Returns the kept table and the dropped lines."""
    keep, prev = [], None
    for _, g in d.groupby("iso_time", sort=True):
        if prev is None or len(g) == 1:
            i = g.index[0]
        else:
            i = (g.wind_kt - prev).abs().astype(float).idxmin()
        keep.append(i)
        prev = d.loc[i, "wind_kt"]
    kept = d.loc[keep].reset_index(drop=True)
    dropped = d.drop(index=keep)
    return kept, dropped


# ---------------------------------------------------------------- step 4: shape the output table
def to_track(kept: pd.DataFrame) -> pd.DataFrame:
    """Final columns. A gale-force radius of 0 means gale-force winds did not reach
    that quadrant, so it becomes blank (missing), not zero."""
    t = kept.copy()
    for q in QUADRANTS:
        t[f"r34_{q}_nm"] = t[f"r34_{q}_nm"].mask(t[f"r34_{q}_nm"] == 0)
    t["name"], t["season"], t["source"] = STORM_NAME, SEASON, SOURCE_LABEL
    return t[OUTPUT_COLUMNS].reset_index(drop=True)


def write_track(track: pd.DataFrame, path=PROCESSED / "champi_2026_track.csv") -> Path:
    """Write the track as plain CSV: whole numbers without decimals, blanks left empty."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(OUTPUT_COLUMNS)
        for _, r in track.iterrows():
            row = []
            for c in OUTPUT_COLUMNS:
                v = r[c]
                if c == "iso_time":
                    row.append(f"{v:%Y-%m-%d %H:%M:%S}")
                elif pd.isna(v):
                    row.append("")
                elif c in ("lat", "lon"):
                    row.append(round(float(v), 1))
                elif isinstance(v, (int, np.integer)):
                    row.append(int(v))
                else:
                    row.append(v)
            w.writerow(row)
    return path


def md5(path) -> str:
    return hashlib.md5(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- step 5: quality checks
def quality_table(track: pd.DataFrame) -> pd.DataFrame:
    cols = ["lat", "lon", "wind_kt", "pres_hpa", "poci_hpa", "roci_nm", "rmw_nm",
            "r34_ne_nm", "r34_se_nm", "r34_sw_nm", "r34_nw_nm"]
    num = track[cols].apply(pd.to_numeric, errors="coerce")
    return pd.DataFrame({"non_blank": num.notna().sum(), "blank": num.isna().sum(),
                         "min": num.min(), "max": num.max()})


def consistency_checks(track: pd.DataFrame) -> pd.DataFrame:
    """Rules any sensible track should pass. Each row: the rule and how many positions break it."""
    t = track.copy()
    r34 = t[[f"r34_{q}_nm" for q in QUADRANTS]].astype(float)
    step = t.iso_time.diff().dt.total_seconds().div(3600)
    rules = {
        "positions every 6 hours, no gaps": int((step.dropna() != 6).sum()),
        "no repeated times": int(t.iso_time.duplicated().sum()),
        "wind in 5-knot steps": int((t.wind_kt.astype(int) % 5 != 0).sum()),
        "central pressure below the edge pressure": int((t.pres_hpa >= t.poci_hpa).sum()),
        "eyewall radius smaller than the storm's edge (RMW < ROCI)": int((t.rmw_nm >= t.roci_nm).sum()),
        "gale-force radii within the storm's edge (R34 <= ROCI)": int((r34.max(axis=1) > t.roci_nm).sum()),
        "no gale-force radii while wind is below 34 kt": int((r34.notna().any(axis=1) & (t.wind_kt < 34)).sum()),
        "gale-force radii present once wind is 50 kt or more": int((r34.isna().any(axis=1) & (t.wind_kt >= 50)).sum()),
    }
    return pd.DataFrame({"rule": list(rules), "positions_breaking_it": list(rules.values())})


# ---------------------------------------------------------------- step 6: cross-check with IBTrACS
def read_ibtracs(path=RAW / "ibtracs.ACTIVE.list.v04r01.csv", name=STORM_NAME, season=SEASON):
    """Champi's rows in IBTrACS (second line of the file holds units and is skipped),
    with the JTWC (USA_) fields. Keeps every time step; see `six_hourly`."""
    ib = pd.read_csv(path, skiprows=[1], low_memory=False, keep_default_na=False)
    ib = ib[(ib.NAME.str.strip().str.upper() == name) & (ib.SEASON.astype(int) == season)].copy()
    out = pd.DataFrame({
        "iso_time": pd.to_datetime(ib.ISO_TIME),
        "track_type": ib.TRACK_TYPE.str.strip(),
        "lat": pd.to_numeric(ib.USA_LAT, errors="coerce"),
        "lon": pd.to_numeric(ib.USA_LON, errors="coerce") % 360,
        "wind_kt": pd.to_numeric(ib.USA_WIND, errors="coerce"),
        "pres_hpa": pd.to_numeric(ib.USA_PRES, errors="coerce"),
    })
    return out.reset_index(drop=True)


def six_hourly(ib: pd.DataFrame) -> pd.DataFrame:
    """IBTrACS adds 3-hourly rows by interpolation; keep only 00, 06, 12, 18 UTC."""
    return ib[ib.iso_time.dt.hour.isin([0, 6, 12, 18]) & (ib.iso_time.dt.minute == 0)].reset_index(drop=True)


def crosscheck(track: pd.DataFrame, ib6: pd.DataFrame) -> pd.DataFrame:
    """Side by side at the times both sources share, with the differences."""
    m = track[["iso_time", "lat", "lon", "wind_kt", "pres_hpa"]].merge(ib6, on="iso_time", suffixes=("_jtwc", "_ibtracs"))
    for c in ["lat", "lon", "wind_kt", "pres_hpa"]:
        m[f"{c}_diff"] = (m[f"{c}_ibtracs"].astype(float) - m[f"{c}_jtwc"].astype(float)).round(2)
    return m


def crosscheck_summary(m: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for c, unit in [("lat", "degrees"), ("lon", "degrees"), ("wind_kt", "knots"), ("pres_hpa", "hPa")]:
        d = m[f"{c}_diff"].abs()
        rows.append({"field": c, "unit": unit, "times_compared": int(d.notna().sum()),
                     "identical": int((d == 0).sum()), "largest_difference": float(d.max())})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- step 7: coastlines
def _ring_touches_box(ring, box=MAP_BOX):
    lo0, lo1, la0, la1 = box
    return any(lo0 <= p[0] % 360 <= lo1 and la0 <= p[1] <= la1 for p in ring)


def trim_land(src=RAW / "ne_50m_land.geojson", out=PROCESSED / "land_wpac.geojson", box=MAP_BOX):
    """Keep the outer ring of every land polygon with at least one vertex inside the
    map box. Holes (lakes) are dropped: the maps only need coastlines."""
    world = json.loads(Path(src).read_text(encoding="utf-8"))
    n_polys, keep = 0, []
    for feat in world["features"]:
        geom = feat["geometry"]
        polys = geom["coordinates"] if geom["type"] == "MultiPolygon" else [geom["coordinates"]]
        n_polys += len(polys)
        outer = [poly[0] for poly in polys if _ring_touches_box(poly[0], box)]
        if outer:
            keep.append({"type": "Feature", "properties": {},
                         "geometry": {"type": "MultiPolygon", "coordinates": [[r] for r in outer]}})
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"type": "FeatureCollection", "features": keep}))
    kept_polys = sum(len(f["geometry"]["coordinates"]) for f in keep)
    return {"features_in": len(world["features"]), "polygons_in": n_polys,
            "features_out": len(keep), "polygons_out": kept_polys,
            "size_in_kb": round(Path(src).stat().st_size / 1024), "size_out_kb": round(out.stat().st_size / 1024)}


def land_rings(path):
    rings = []
    for f in json.loads(Path(path).read_text())["features"]:
        g = f["geometry"]
        for poly in (g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]):
            rings.append(np.array(poly[0]))
    return rings


# ---------------------------------------------------------------- figures
def plot_duplicates(parsed: pd.DataFrame, dropped: pd.DataFrame, ax=None):
    ax = ax or plt.subplots(figsize=(10, 4.2))[1]
    kept = parsed.drop(index=dropped.index)
    ax.plot(kept.iso_time, kept.wind_kt.astype(float), color=INK, lw=1.8, marker="o", ms=3.5, zorder=3,
            label="Kept: one line per time")
    ax.scatter(dropped.iso_time, dropped.wind_kt.astype(float), s=90, marker="X", color=ORANGE, zorder=4,
               label="Dropped: second line at the same time")
    for k, (_, r) in enumerate(dropped.iterrows()):
        ax.annotate(f"{r.iso_time:%d %b %H:%M} UTC: {int(r.wind_kt)} kt, depth {r.depth}", (r.iso_time, float(r.wind_kt)),
                    xytext=(-14, -10 if k == 0 else 26), textcoords="offset points", ha="right", va="center",
                    fontsize=8.5, color=ORANGE, arrowprops=dict(arrowstyle="-", color=ORANGE, lw=0.7))
    ax.set_ylabel("1-minute sustained wind (knots)")
    ax.set_title("Two times carry a second, inconsistent line", loc="left")
    ax.legend(loc="upper left", fontsize=8.5)
    import matplotlib.dates as mdates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    return ax


def plot_crosscheck(m: pd.DataFrame, axes=None):
    if axes is None:
        _, axes = plt.subplots(1, 2, figsize=(11, 4))
    a, b = axes
    a.plot(m.iso_time, m.wind_kt_jtwc.astype(float), color=INK, lw=1.8, label="JTWC b-deck (this file)")
    a.plot(m.iso_time, m.wind_kt_ibtracs, color=BLUE, lw=1.2, ls="--", marker="o", ms=3, label="IBTrACS ACTIVE")
    a.set_ylabel("Wind (knots)")
    a.set_title("Same storm, two sources", loc="left")
    a.legend(loc="upper left", fontsize=8.5)
    b.bar(m.iso_time, m.wind_kt_diff, width=0.18, color=BLUE)
    b.axhline(0, color=INK, lw=0.8)
    b.set_ylim(-3, 3)
    b.set_ylabel("IBTrACS minus JTWC (knots)")
    b.set_title("Wind differences at shared times", loc="left")
    import matplotlib.dates as mdates
    for ax in axes:
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d %b"))
    return axes


def plot_land(src, out, track=None, ax=None, box=MAP_BOX):
    ax = ax or plt.subplots(figsize=(11, 5))[1]
    for ring in land_rings(src):
        x = np.where(ring[:, 0] < -100, ring[:, 0] + 360, ring[:, 0])
        if x.max() - x.min() > 200:  # rings cut at the date line would smear across the map
            continue
        ax.fill(x, ring[:, 1], fc="#f2f1ee", ec="#d8d5ce", lw=0.3, zorder=1)
    for ring in land_rings(out):
        x = np.where(ring[:, 0] < -100, ring[:, 0] + 360, ring[:, 0])
        ax.fill(x, ring[:, 1], fc=LAND, ec=COAST, lw=0.5, zorder=2)
    lo0, lo1, la0, la1 = box
    ax.plot([lo0, lo1, lo1, lo0, lo0], [la0, la0, la1, la1, la0], color=BLUE, lw=1.2, ls="--", zorder=3,
            label="Map box")
    if track is not None:
        ax.plot(track.lon, track.lat, color=INK, lw=1.6, zorder=4, label="Champi's track")
    ax.set_xlim(40, 240)
    ax.set_ylim(-45, 75)
    ax.set_aspect("equal")
    ax.set_xticks(range(60, 241, 30))
    ax.set_xticklabels([f"{x}°E" if x <= 180 else f"{360 - x}°W" for x in range(60, 241, 30)])
    ax.set_title("Coastlines kept (dark) and dropped (pale)", loc="left")
    ax.legend(loc="lower left", fontsize=8.5)
    return ax


def pipeline_figure(counts: dict, parsed, dropped, m, path=None):
    """Graphical abstract: the steps with their counts, the dropped lines, the cross-check."""
    fig = plt.figure(figsize=(14, 7.0))
    gs = fig.add_gridspec(2, 2, height_ratios=[0.7, 1.2], hspace=0.3, wspace=0.18)
    ax0 = fig.add_subplot(gs[0, :])
    ax0.set_axis_off()
    steps = counts["steps"]
    w = 1 / len(steps)
    for k, (title, value, note) in enumerate(steps):
        x = k * w + 0.01
        ax0.add_patch(plt.Rectangle((x, 0.18), w - 0.03, 0.62, transform=ax0.transAxes, fc="#eef4fb",
                                    ec=BLUE, lw=1.2))
        ax0.text(x + (w - 0.03) / 2, 0.66, title, transform=ax0.transAxes, ha="center", fontsize=10.5,
                 weight="bold", color=INK)
        ax0.text(x + (w - 0.03) / 2, 0.45, value, transform=ax0.transAxes, ha="center", fontsize=17,
                 weight="bold", color=BLUE)
        ax0.text(x + (w - 0.03) / 2, 0.27, note, transform=ax0.transAxes, ha="center", fontsize=8.5, color=MUTED)
        if k < len(steps) - 1:
            ax0.annotate("", xy=(x + w - 0.005, 0.49), xytext=(x + w - 0.03, 0.49), xycoords="axes fraction",
                         arrowprops=dict(arrowstyle="-|>", color=INK, lw=1.2))
    ax0.set_title("From raw agency records to an analysis-ready table", loc="left", fontsize=13)
    plot_duplicates(parsed, dropped, ax=fig.add_subplot(gs[1, 0]))
    ax2 = fig.add_subplot(gs[1, 1])
    s = crosscheck_summary(m)
    ax2.set_axis_off()
    ax2.set_title("Cross-check against IBTrACS", loc="left")
    lines = [f"{len(m)} shared 6-hourly times (14 Oct 12:00 to 22 Oct 00:00 UTC)", ""]
    for _, r in s.iterrows():
        label = {"lat": "Latitude", "lon": "Longitude", "wind_kt": "Wind", "pres_hpa": "Pressure"}[r.field]
        lines.append(f"{label}: identical at {r.identical} of {r.times_compared}; "
                     f"largest gap {r.largest_difference:g} {r.unit}")
    ax2.text(0.0, 0.9, "\n".join(lines), transform=ax2.transAxes, va="top", fontsize=10.5, color=INK, linespacing=1.7)
    fig.text(0.01, 0.01, "Sources: JTWC working best track (ATCF b-deck, via UCAR RAL); IBTrACS v04r01 ACTIVE; "
             "Natural Earth 1:50m land.", fontsize=8, color=MUTED)
    if path:
        fig.savefig(path, dpi=150, bbox_inches="tight")
    return fig


# ---------------------------------------------------------------- command-line rebuild
def fetch(url, dest):
    dest = Path(dest)
    if dest.exists():
        print(f"  using {dest.relative_to(HERE)}")
        return True
    print(f"  downloading {url}")
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(url, dest)
        return True
    except Exception as err:  # network errors vary by platform
        print(f"  could not download ({err}); save it by hand to {dest.relative_to(HERE)}")
        return False


def build_all():
    ok = all([fetch(BDECK_URL, RAW / "bwp292026.dat"), fetch(LAND_URL, RAW / "ne_50m_land.geojson")])
    fetch(IBTRACS_URL, RAW / "ibtracs.ACTIVE.list.v04r01.csv")
    if not ok:
        return
    parsed = parse_bdeck(read_bdeck_raw())
    best34 = parsed[(parsed.tech == "BEST") & (parsed.rad_kt.isin([34, 0]) | parsed.rad_kt.isna())]
    kept, dropped = resolve_duplicates(best34)
    out = write_track(to_track(kept))
    print(f"  wrote {len(kept)} positions to {out.relative_to(HERE)} ({len(dropped)} duplicate lines dropped)")
    info = trim_land()
    print(f"  wrote {info['polygons_out']} land shapes to data/processed/land_wpac.geojson")


if __name__ == "__main__":
    build_all()
