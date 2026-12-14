#!/usr/bin/env python3
"""One winter's ERA5, kept up to date month by month, outside the lab's ERA5 cache (ADR-370).

A season folder holds one sub-folder per box, each laid out like the lab's ERA5 cache (``era5_box_YYYYMM.npz`` and
``era5_box_z.npz``), so ``weather.era5_dir`` can point straight at it:

    <season dir>/banff/        the study plots' box          (config/lab.yaml)
    <season dir>/north_west/   Parker Ridge and Fidelity     (config/lab_jasper.yaml)

Months come from the Copernicus CDS first (about five days behind; the newest are the preliminary ERA5T stream) and
are replaced by final ERA5 from the NSF NCAR mirror when it has them (about three months behind).

    cds    YYYY-MM ... --out DIR   download months from the CDS, both boxes per request (needs a CDS key)
    import DIR SEASON_DIR          copy downloaded months in; a month is only replaced by a better one
    final  SEASON_DIR              swap in the mirror's final months and report how far the early copy was off
    check  SEASON_DIR              list missing months, missing hours, blanks and impossible values

Weather only: reads no pit, trains nothing, and never writes to data/interim or a bundle branch.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

from snowagent.ingest import era5
from snowagent.newsites import era5_box

BOXES = {"banff": era5.BOX, "north_west": era5_box.NORTH_WEST}
VARS = [*era5.AN, *era5.MF]
FIRST_MONTH, LAST_MONTH = 8, 6  # August (the lab's lead-in to a September start) to June
CDS_LAG_DAYS = 6  # a month is expected complete on the CDS this many days after it ends
# Generous physical limits for hourly values in these mountains (K, m/s, Pa, fraction, kg m-2 s-1, W m-2)
LIMITS = {"2t": (213, 318), "2d": (193, 303), "10u": (-50, 50), "10v": (-50, 50), "sp": (60000, 95000),
          "tcc": (-0.001, 1.001), "mtpr": (-1e-5, 0.02), "msdwswrf": (-1, 1300), "msdwlwrf": (50, 500)}


def name(m: pd.Timestamp) -> str:
    return f"era5_box_{m:%Y%m}.npz"


def season_months(season_year: int, now: pd.Timestamp) -> list[pd.Timestamp]:
    """Season months that should be complete by ``now`` (the CDS lag allowed for)."""
    ms = pd.date_range(f"{season_year}-{FIRST_MONTH:02d}-01", f"{season_year + 1}-{LAST_MONTH:02d}-01", freq="MS")
    return [m for m in ms if m + pd.offsets.MonthBegin(1) + pd.Timedelta(CDS_LAG_DAYS, "D") <= now]


def quality(path: Path) -> dict:
    """Stream, coverage and faults of one month file. ``rank`` orders copies: complete before partial, then final."""
    m = pd.Timestamp(path.stem[-6:] + "01")
    meta = json.loads(path.with_suffix(".json").read_text()) if path.with_suffix(".json").exists() else {}
    z = np.load(path)
    t = pd.to_datetime(z["time_utc"], utc=True)
    want = pd.date_range(m, periods=24 * m.days_in_month, freq="h", tz="UTC")
    expver = set(meta.get("expver_hours", {}))
    final = meta.get("source") == era5.BASE or expver == {"0001"}
    blank, odd = {}, {}
    for v in VARS:
        if v not in z.files:
            blank[v] = len(t)
            continue
        a = z[v].reshape(len(t), -1)
        n_blank = int(np.isnan(a).any(axis=1).sum())
        lo, hi = LIMITS[v]
        n_odd = int(((a < lo) | (a > hi)).any(axis=1).sum())
        if n_blank:
            blank[v] = n_blank
        if n_odd:
            odd[v] = n_odd
    missing = len(want.difference(t))
    whole = not (missing or t.has_duplicates or not t.is_monotonic_increasing or blank)
    return {"month": f"{m:%Y-%m}", "stream": "final" if final else "preliminary", "hours": len(t),
            "missing_hours": missing, "duplicate_hours": int(t.duplicated().sum()), "blank_hours": blank,
            "out_of_range_hours": odd, "last_hour_utc": t.max().isoformat() if len(t) else None,
            "rank": [int(whole), int(final), len(t) - max(blank.values(), default=0)]}


def differences(old: Path, new: Path) -> dict:
    """New minus old over shared hours: mean difference and largest absolute difference per variable."""
    a, b = np.load(old), np.load(new)
    if not (np.allclose(a["lat"], b["lat"]) and np.allclose(a["lon"], b["lon"])):
        raise ValueError(f"{old.name}: grids differ between the two copies")
    _, i, j = np.intersect1d(a["time_utc"], b["time_utc"], return_indices=True)
    out = {"hours_compared": len(i)}
    for v in VARS:
        d = b[v][j].astype("float64") - a[v][i]
        if np.isfinite(d).any():
            out[v] = {"mean": float(np.nanmean(d)), "max_abs": float(np.nanmax(np.abs(d)))}
    return out


def put(src: Path, dest: Path) -> None:
    """Copy a month and its provenance next to ``dest``, then rename, so a reader never sees half a file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    for s, d in ((src.with_suffix(".json"), dest.with_suffix(".json")), (src, dest)):
        if s.exists():
            tmp = d.with_name(d.name + ".part")
            shutil.copyfile(s, tmp)
            tmp.replace(d)


def log(season_dir: Path, **entry) -> None:
    season_dir.mkdir(parents=True, exist_ok=True)
    entry = {"at_utc": datetime.now(UTC).isoformat(timespec="seconds"), **entry}
    with (season_dir / "history.jsonl").open("a") as f:
        f.write(json.dumps(entry) + "\n")


def adopt(src: Path, box: str, season_dir: Path) -> dict:
    """Take ``src`` into the season folder if it is better than the copy there; the replaced copy goes to
    ``replaced/`` (raw data are never overwritten)."""
    dest = season_dir / box / src.name
    q = quality(src)
    out = {"box": box, "month": q["month"], "stream": q["stream"], "action": "added"}
    z = np.load(src)
    b = BOXES[box]
    if z["lat"].min() < b[0] or z["lat"].max() > b[1] or z["lon"].min() < b[2] or z["lon"].max() > b[3]:
        raise ValueError(f"{src}: outside the {box} box")
    if dest.exists():
        old = quality(dest)
        if q["rank"] <= old["rank"]:
            return out | {"action": "kept the copy already there"}
        out |= {"action": "replaced", "was": old["stream"], "new_minus_old": differences(dest, src)}
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        put(dest, season_dir / "replaced" / box / f"{dest.stem}.{old['stream']}-{stamp}.npz")
    put(src, dest)
    log(season_dir, **out)
    return out


def cmd_import(src_dir: Path, season_dir: Path) -> list[dict]:
    out = []
    for box in BOXES:
        out += [adopt(f, box, season_dir) for f in sorted((src_dir / box).glob("era5_box_[0-9]*.npz"))]
    return out


def _mirror_month(year: int, month: int, out_dir: str, box: str) -> str | None:  # own process: the box is swapped
    try:
        return str(era5_box.extract_month(year, month, Path(out_dir), box=BOXES[box]))
    except Exception as exc:  # noqa: BLE001 - only "not published yet" is swallowed
        if era5.is_unpublished(exc):
            return None
        raise


def _height(out_dir: str, box: str) -> str:
    return str(era5_box.fetch_box_height(Path(out_dir), box=BOXES[box]))


def cmd_final(season_dir: Path, season_year: int, now: pd.Timestamp, workers: int = 4) -> dict:
    done, waiting, failed = [], [], []
    with tempfile.TemporaryDirectory() as tmp, ProcessPoolExecutor(workers, max_tasks_per_child=1) as ex:
        futs = {}
        for box in BOXES:
            if not (season_dir / box / "era5_box_z.npz").exists():
                futs[ex.submit(_height, f"{tmp}/{box}", box)] = (box, "height")
            for m in season_months(season_year, now):
                f = season_dir / box / name(m)
                if not (f.exists() and quality(f)["rank"][:2] == [1, 1]):
                    futs[ex.submit(_mirror_month, m.year, m.month, f"{tmp}/{box}", box)] = (box, f"{m:%Y-%m}")
        for fut in as_completed(futs):
            box, what = futs[fut]
            try:
                r = fut.result()
                if r is None:
                    waiting.append(f"{box} {what}")
                elif what == "height":
                    put(Path(r), season_dir / box / "era5_box_z.npz")
                else:
                    done.append(adopt(Path(r), box, season_dir))
            except Exception as exc:  # noqa: BLE001 - reported; the next run tries again
                failed.append(f"{box} {what}: {type(exc).__name__}: {str(exc)[:200]}")
    return {"done": done, "not_on_mirror_yet": sorted(waiting), "failed": failed}


def cmd_check(season_dir: Path, season_year: int, now: pd.Timestamp) -> dict:
    """Every month that should be there by now, per box, with what is wrong with it. Writes status.json/status.md."""
    rows, problems = [], []
    for box in BOXES:
        if not (season_dir / box / "era5_box_z.npz").exists():
            problems.append(f"{box}: no cell-height file")
        due = {name(m): f"{m:%Y-%m}" for m in season_months(season_year, now)}
        have = {f.name: f for f in (season_dir / box).glob("era5_box_[0-9]*.npz")}
        for n in sorted(due | have):
            if n not in have:
                rows.append({"box": box, "month": due[n], "stream": "missing"})
                problems.append(f"{box} {due[n]}: missing")
                continue
            q = quality(have[n])
            rows.append({"box": box, **q})
            if n in due and q["missing_hours"]:
                problems.append(f"{box} {q['month']}: {q['missing_hours']} hours missing")
            if q["duplicate_hours"]:
                problems.append(f"{box} {q['month']}: {q['duplicate_hours']} repeated hours")
            # the current month's last flux hours may trail the analysis: only a due month's blanks are a fault
            if n in due and q["blank_hours"]:
                problems.append(f"{box} {q['month']}: blank values {q['blank_hours']}")
            if q["out_of_range_hours"]:
                problems.append(f"{box} {q['month']}: impossible values {q['out_of_range_hours']}")
    todo = sorted({r["month"] for r in rows if r["stream"] == "missing" or
                   (r["missing_hours"] or r["blank_hours"]) and f"era5_box_{r['month'].replace('-', '')}.npz" in due})
    res = {"season": f"{season_year}-{season_year + 1}", "checked_utc": now.isoformat(timespec="seconds"),
           "ok": not problems, "problems": problems, "months_to_download": todo, "months": rows}
    season_dir.mkdir(parents=True, exist_ok=True)
    (season_dir / "status.json").write_text(json.dumps(res, indent=1))
    lines = [f"# ERA5 weather for winter {res['season']}", "", f"Checked {now:%Y-%m-%d %H:%M} UTC.", "",
             "| Box | Month | Version | Hours | Missing hours | Last hour (UTC) |", "|---|---|---|---|---|---|"]
    lines += [f"| {r['box']} | {r['month']} | {r['stream']} | {r.get('hours', 0)} | {r.get('missing_hours', 'all')} | "
              f"{(r.get('last_hour_utc') or '')[:16]} |" for r in rows]
    lines += ["", "**Problems:** " + ("none" if not problems else ""), *[f"- {p}" for p in problems]]
    (season_dir / "status.md").write_text("\n".join(lines) + "\n")
    return res


def cmd_cds(months: list[str], out: Path, client=None) -> dict:
    from snowagent.ingest.era5_cds import extract_boxes

    done, failed = [], []
    for s in months:
        m = pd.Timestamp(f"{s}-01")
        if all((out / b / name(m)).exists() and quality(out / b / name(m))["rank"][0] for b in BOXES):
            continue  # already downloaded whole: a restarted run carries on where it stopped
        try:
            done += [str(p) for p in extract_boxes(m.year, m.month, {out / b: box for b, box in BOXES.items()}, client)]
        except Exception as exc:  # noqa: BLE001 - reported; rerun retries
            failed.append(f"{s}: {type(exc).__name__}: {str(exc)[:200]}")
    return {"written": done, "failed": failed}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("cds")
    c.add_argument("months", nargs="+")
    c.add_argument("--out", type=Path, required=True)
    c = sub.add_parser("import")
    c.add_argument("src", type=Path)
    c.add_argument("season_dir", type=Path)
    for n in ("final", "check"):
        c = sub.add_parser(n)
        c.add_argument("season_dir", type=Path)
        c.add_argument("--season", type=int, default=2026, help="year the winter starts (default 2026)")
    a = p.parse_args(argv)
    now = pd.Timestamp.now(tz="UTC").tz_localize(None)
    if a.cmd == "cds":
        res = cmd_cds(a.months, a.out)
        bad = bool(res["failed"])
    elif a.cmd == "import":
        res, bad = cmd_import(a.src, a.season_dir), False
    elif a.cmd == "final":
        res = cmd_final(a.season_dir, a.season, now)
        bad = bool(res["failed"])
    else:
        res = cmd_check(a.season_dir, a.season, now)
        bad = not res["ok"]
        res = {k: v for k, v in res.items() if k != "months"}
    print(json.dumps(res, indent=1))
    return int(bad)


if __name__ == "__main__":
    sys.exit(main())
