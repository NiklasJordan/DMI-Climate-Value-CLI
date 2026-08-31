#!/usr/bin/env python3
"""
dmi-climate-values.py - observed climate data for Denmark, from DMI's Climate Data API.

No API key required (DMI dropped authentication on 2025-12-02).
Docs:       https://www.dmi.dk/friedata/dokumentation/apis/climate-data-api-1
Parameters: https://www.dmi.dk/friedata/dokumentation/climate-data

Commands
--------
  rank      one place, many times   - highest or lowest N values in a series
  scan      many places, one rule   - everywhere in an area crossing a threshold
  stations  what do nearby stations measure?
  inspect   what does the grid cell here carry?

Examples
--------
  # ten wettest hours near Rinkenaes
  dmi-climate-values.py rank --parameter acc_precip --resolution hour

  # hottest days
  dmi-climate-values.py rank --parameter max_temp_w_date --resolution day

  # coldest days
  dmi-climate-values.py rank --parameter min_temp --resolution day --order min

  # every station within 50 km that has recorded a skybrud
  dmi-climate-values.py scan --parameter max_precip_30m --resolution day \
      --threshold 15 --start 1990-01-01

  # same across all of Denmark, saved to CSV
  dmi-climate-values.py scan --bbox 7,54,16,58 --parameter max_precip_30m \
      --resolution day --threshold 15 --out skybrud.csv

  # diagnostics
  dmi-climate-values.py stations --lat 54.9007 --lon 9.5333
  dmi-climate-values.py inspect  --lat 54.9007 --lon 9.5333
"""

import argparse
import math
from datetime import datetime, timezone

import pandas as pd
import requests

BASE = "https://opendataapi.dmi.dk/v2/climateData"
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "dmi-top-values/1.0"})

# Hours per period, used only to report a rough record completeness figure.
PERIOD_HOURS = {"hour": 1, "day": 24, "month": 730.5, "year": 8766}

# Common parameters, with the resolutions available on the 10/20 km grid.
# Not exhaustive - the full table is at
# https://www.dmi.dk/friedata/dokumentation/climate-data/parameters-for-10x10km-20x20km-municipality-and-country
PARAMETERS = {
    "acc_precip": ("mm", "Accumulated precipitation", ["hour", "day", "month", "year"]),
    "max_precip_30m": ("mm", "Max 30-min intensity in 24h (skybrud metric)", ["day", "month", "year"]),
    "no_days_acc_precip_01": ("days", "Days with >= 0.1 mm", ["day", "month", "year"]),
    "no_days_acc_precip_1": ("days", "Days with >= 1 mm", ["day", "month", "year"]),
    "no_days_acc_precip_10": ("days", "Days with >= 10 mm", ["day", "month", "year"]),
    "mean_temp": ("degC", "Mean temperature", ["hour", "day", "month", "year"]),
    "max_temp_w_date": ("degC", "Maximum temperature", ["hour", "day", "month", "year"]),
    "min_temp": ("degC", "Minimum temperature", ["hour", "day", "month", "year"]),
    "no_summer_days": ("days", "Days with max temp > 25 degC", ["day", "month", "year"]),
    "no_ice_days": ("days", "Days with max temp < 0 degC", ["day", "month", "year"]),
    "no_tropical_nights": ("days", "Nights with min temp > 20 degC", ["day", "month", "year"]),
    "mean_wind_speed": ("m/s", "Mean wind speed", ["hour", "day", "month", "year"]),
    "max_wind_speed_10min": ("m/s", "Max wind speed, 10-min mean", ["hour", "day", "month", "year"]),
    "max_wind_speed_3sec": ("m/s", "Max gust, 3-second mean", ["hour", "day", "month", "year"]),
    "mean_wind_dir": ("deg", "Mean wind direction", ["hour", "day", "month", "year"]),
    "mean_pressure": ("hPa", "Mean pressure", ["hour", "day", "month", "year"]),
    "mean_relative_hum": ("%", "Mean relative humidity", ["hour", "day", "month", "year"]),
    "mean_cloud_cover": ("%", "Mean cloud cover", ["hour", "day", "month", "year"]),
    "mean_radiation": ("W/m2 or MJ/m2", "Mean radiation", ["hour", "day", "month", "year"]),
    "bright_sunshine": ("min or h", "Bright sunshine", ["hour", "day", "month", "year"]),
    "snow_depth": ("cm", "Snow depth", ["day", "month", "year"]),
    "drought_index": ("", "Drought index", ["day", "month", "year"]),
    "pot_evaporation_makkink": ("", "Potential evaporation (Makkink)", ["day", "month", "year"]),
    "acc_heating_degree_days_17": ("days", "Accumulated heating degree days", ["day", "month", "year"]),
    "temp_soil_10": ("degC", "Soil temperature at 10 cm", ["hour", "day", "month", "year"]),
    "temp_soil_30": ("degC", "Soil temperature at 30 cm", ["hour", "day", "month", "year"]),
    "temp_grass": ("degC", "Air temperature at grass height", ["hour", "day", "month", "year"]),
}


def get(path, **params):
    r = SESSION.get(f"{BASE}/{path}", params=params, timeout=60)
    r.raise_for_status()
    return r.json()


def haversine(lat1, lon1, lat2, lon2):
    R = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))


def nearby_stations(lat, lon, box=0.6, parameter=None):
    """All stations in a bbox around the point, nearest first.
    If `parameter` is given, keep only stations reporting it."""
    feats = get(
        "collections/station/items",
        bbox=f"{lon - box},{lat - box},{lon + box},{lat + box}",
        limit=1000,
    )["features"]

    out = []
    for f in feats:
        p = f["properties"]
        params = p.get("parameterId") or []
        if parameter and parameter not in params:
            continue
        slon, slat = f["geometry"]["coordinates"][:2]
        out.append(
            {
                "stationId": p["stationId"],
                "name": p.get("name"),
                "type": p.get("type"),
                "owner": p.get("owner"),
                "from": p.get("operationFrom"),
                "to": p.get("operationTo"),
                "parameters": sorted(params),
                "lat": slat,
                "lon": slon,
                "km": haversine(lat, lon, slat, slon),
            }
        )
    return sorted(out, key=lambda s: s["km"])


def compute_cell_id(lat, lon, size="10km"):
    """Compute the kvadratnet cellId containing the point.

    The Danish kvadratnet is defined on ETRS89 / UTM32N (EPSG:25832) and cell
    IDs encode the southwest corner in units of 10 km: 10km_<northing/1e4>_<easting/1e4>.
    The 20 km cells are not part of the official kvadratnet but follow the same
    naming, snapped to 20 km multiples.

    Deterministic, so it beats probing with a bbox - a bbox covering several
    cells returns an arbitrary one, not the one containing the point.
    """
    try:
        from pyproj import Transformer
    except ImportError:
        return None
    x, y = Transformer.from_crs(4326, 25832, always_xy=True).transform(lon, lat)
    step = 10000 if size == "10km" else 20000
    n = int(y // step) * (step // 10000)
    e = int(x // step) * (step // 10000)
    return f"{size}_{n}_{e}"


def find_cell(lat, lon, size="10km"):
    """Locate the grid cell covering the point.

    Computes the cell ID directly where pyproj is available, verifying it holds
    data. Falls back to a widening bbox probe, choosing the nearest cell by
    centroid rather than whichever the API happens to return first.
    """
    coll = f"{size}GridValue"

    cell = compute_cell_id(lat, lon, size)
    if cell:
        if get(f"collections/{coll}/items", cellId=cell, limit=1)["features"]:
            return cell, coll
        print(f"  note: computed cell {cell} holds no data "
              "(likely all sea, or outside the grid). Searching nearby.")

    best = None
    for d in (0.05, 0.1, 0.2, 0.4):
        feats = get(
            f"collections/{coll}/items",
            bbox=f"{lon - d},{lat - d},{lon + d},{lat + d}",
            limit=200,
        )["features"]
        seen = {}
        for f in feats:
            cid = f["properties"]["cellId"]
            if cid in seen:
                continue
            geom = f.get("geometry") or {}
            coords = geom.get("coordinates")
            if not coords:
                continue
            ring = coords[0] if geom.get("type") == "Polygon" else coords[0][0]
            clon = sum(p[0] for p in ring) / len(ring)
            clat = sum(p[1] for p in ring) / len(ring)
            seen[cid] = haversine(lat, lon, clat, clon)
        if seen:
            best = min(seen.items(), key=lambda kv: kv[1])
            break

    if best is None:
        raise SystemExit(
            f"No {size} cell within ~45 km of {lat},{lon}.\n"
            "The grid covers Danish land only - check your coordinates."
        )
    cid, km = best
    print(f"  using nearest cell {cid}, centroid {km:.1f} km from the point")
    return cid, coll


def cell_coverage(coll, cell, sample=5000):
    """What parameters and resolutions does this cell actually carry?"""
    feats = get(f"collections/{coll}/items", cellId=cell, limit=sample)["features"]
    cover = {}
    for f in feats:
        p = f["properties"]
        cover.setdefault(p["parameterId"], set()).add(p["timeResolution"])
    return cover


def grid_cell(lat, lon, parameter, resolution, size="10km"):
    """Resolve the cellId and verify it carries parameter at resolution.
    Staged so a failure says which stage failed."""
    cell, coll = find_cell(lat, lon, size)

    test = get(
        f"collections/{coll}/items",
        cellId=cell,
        parameterId=parameter,
        timeResolution=resolution,
        limit=1,
    )["features"]
    if test:
        return cell, coll

    cover = cell_coverage(coll, cell)
    if parameter not in cover:
        raise SystemExit(
            f"Cell {cell} exists but carries no '{parameter}' in the sample.\n"
            f"Parameters seen: {', '.join(sorted(cover)) or '(none)'}\n"
            "Run --inspect for the full picture."
        )
    raise SystemExit(
        f"Cell {cell} carries '{parameter}', but not at '{resolution}'.\n"
        f"Resolutions seen: {', '.join(sorted(cover[parameter]))}\n"
        f"Try --resolution {sorted(cover[parameter])[0]}, or --mode station."
    )


def fetch_values(collection, parameter, resolution, start, end, chunk_years=5, **selector):
    """Pull values in datetime chunks. Server caps are 300k objects per request
    and 500k offset, so time-chunking is the robust route for long series."""
    rows = []
    y0, y1 = int(start[:4]), int(end[:4])

    for a in range(y0, y1 + 1, chunk_years):
        b = min(a + chunk_years, y1 + 1)
        offset = 0
        while True:
            page = get(
                f"collections/{collection}/items",
                parameterId=parameter,
                timeResolution=resolution,
                datetime=f"{a}-01-01T00:00:00Z/{b}-01-01T00:00:00Z",
                limit=100_000,
                offset=offset,
                **selector,
            )
            feats = page["features"]
            if not feats:
                break
            for f in feats:
                p = f["properties"]
                rows.append(
                    {
                        "from": p["from"],
                        "to": p["to"],
                        "value": p["value"],
                        "qcStatus": p.get("qcStatus"),
                    }
                )
            if len(feats) < 100_000:
                break
            offset += len(feats)
        print(f"  {a}-{b - 1}: {len(rows):,} cumulative")

    if not rows:
        return pd.DataFrame(columns=["from", "to", "value", "qcStatus"])

    df = pd.DataFrame(rows)
    df["from"] = pd.to_datetime(df["from"], format="ISO8601", utc=True)
    df["to"] = pd.to_datetime(df["to"], format="ISO8601", utc=True)
    return df.drop_duplicates(subset=["from", "to"]).sort_values("from")


def bbox_from_radius(lat, lon, radius_km):
    dlat = radius_km / 111.0
    dlon = radius_km / (111.0 * math.cos(math.radians(lat)))
    return f"{lon - dlon},{lat - dlat},{lon + dlon},{lat + dlat}"


def station_index(bbox):
    """stationId -> (name, type, lat, lon) for every station in the bbox."""
    feats = get("collections/station/items", bbox=bbox, limit=1000)["features"]
    idx = {}
    for f in feats:
        p = f["properties"]
        slon, slat = f["geometry"]["coordinates"][:2]
        idx[p["stationId"]] = (p.get("name"), p.get("type"), slat, slon)
    return idx


def _centroid(geom):
    if not geom or not geom.get("coordinates"):
        return None, None
    ring = geom["coordinates"][0]
    if geom.get("type") == "MultiPolygon":
        ring = ring[0]
    return (sum(p[1] for p in ring) / len(ring),
            sum(p[0] for p in ring) / len(ring))


def time_chunks(start, end, resolution):
    """Yield (from, to) ISO pairs. Hourly scans over an area return a lot of
    rows, so those are chunked monthly; everything else yearly."""
    y0, y1 = int(start[:4]), int(end[:4])
    if resolution == "hour":
        for y in range(y0, y1 + 1):
            for m in range(1, 13):
                nm, ny = (m + 1, y) if m < 12 else (1, y + 1)
                yield f"{y}-{m:02d}-01T00:00:00Z", f"{ny}-{nm:02d}-01T00:00:00Z"
    else:
        for y in range(y0, y1 + 1):
            yield f"{y}-01-01T00:00:00Z", f"{y + 1}-01-01T00:00:00Z"


def scan_area(collection, parameter, resolution, bbox, start, end,
              threshold, order="max", qc_only=False):
    """Find every station or cell in the bbox whose value crosses the threshold.

    Accumulates per place as it goes rather than holding the whole series, so a
    multi-decade national scan stays within memory.
    """
    key = "stationId" if collection == "stationValue" else "cellId"
    exceeds = (lambda v: v < threshold) if order == "min" else (lambda v: v > threshold)
    hits, geom_of, scanned = {}, {}, 0
    extra = {"qcStatus": "manual"} if qc_only else {}

    for lo, hi in time_chunks(start, end, resolution):
        offset = 0
        while True:
            page = get(
                f"collections/{collection}/items",
                bbox=bbox,
                parameterId=parameter,
                timeResolution=resolution,
                datetime=f"{lo}/{hi}",
                limit=100_000,
                offset=offset,
                **extra,
            )
            feats = page["features"]
            if not feats:
                break
            scanned += len(feats)
            for f in feats:
                p = f["properties"]
                v = p.get("value")
                if v is None or not exceeds(v):
                    continue
                pid = p[key]
                geom_of.setdefault(pid, f.get("geometry"))
                rec = hits.get(pid)
                better = (rec is None
                          or (v < rec["value"] if order == "min" else v > rec["value"]))
                if better:
                    hits[pid] = {"value": v, "when": p["from"],
                                 "qcStatus": p.get("qcStatus"), "count": 0}
                hits[pid]["count"] += 1
            if len(feats) < 100_000:
                break
            offset += len(feats)
            if offset > 400_000:
                print(f"    warning: {lo[:7]} hit the offset ceiling, "
                      "results for this chunk are incomplete")
                break
        print(f"  {lo[:7]}: {scanned:,} scanned, {len(hits)} places over threshold")

    return hits, geom_of, scanned


def build_scan_table(hits, geom_of, collection, bbox, order="max"):
    """Turn raw scan hits into a sorted DataFrame. Shared by the CLI and the GUI."""
    if not hits:
        return pd.DataFrame(columns=["id", "name", "type", "lat", "lon",
                                     "value", "when", "exceedances", "qcStatus"])
    names = station_index(bbox) if collection == "stationValue" else {}
    rows = []
    for pid, h in hits.items():
        if collection == "stationValue":
            name, stype, lat_, lon_ = names.get(pid, (None, None, None, None))
        else:
            name, stype = pid, "grid"
            lat_, lon_ = _centroid(geom_of.get(pid))
        rows.append({
            "id": pid,
            "name": name or pid,
            "type": stype,
            "lat": round(lat_, 4) if lat_ else None,
            "lon": round(lon_, 4) if lon_ else None,
            "value": h["value"],
            "when": h["when"][:16].replace("T", " "),
            "exceedances": h["count"],
            "qcStatus": h["qcStatus"],
        })
    return pd.DataFrame(rows).sort_values("value", ascending=(order == "min"))


def report_scan(hits, geom_of, collection, bbox, parameter, threshold, order, top, out):
    if not hits:
        print(f"\nNothing {'below' if order == 'min' else 'above'} {threshold}.")
        return

    df = build_scan_table(hits, geom_of, collection, bbox, order)
    word = "below" if order == "min" else "above"
    print(f"\n{len(df)} places with {parameter} {word} {threshold} "
          f"({df['exceedances'].sum():,} occurrences total)\n")

    w = min(30, max(len(str(r)) for r in df["name"]))
    print(f"  {'place':<{w}}  {'peak':>8}  {'when':<16}  n")
    for _, r in df.head(top).iterrows():
        flag = "" if r["qcStatus"] == "manual" else " *"
        print(f"  {str(r['name'])[:w]:<{w}}  {r['value']:8.1f}  "
              f"{r['when']:<16}  {r['exceedances']}{flag}")
    if len(df) > top:
        where = out if out else "the full list (use --out FILE.csv to save it)"
        print(f"  ... {len(df) - top} more in {where}")
    print("\n  * not manually quality controlled")

    if out:
        df.to_csv(out, index=False)
        print(f"\nWritten to {out}")


def decluster(df, hours, order):
    """Keep only the peak within each `hours` window, so one event does not
    occupy several slots in the ranking."""
    kept = []
    ranked = df.sort_values("value", ascending=(order == "min"))
    for _, row in ranked.iterrows():
        if all(abs((row["from"] - k["from"]).total_seconds()) >= hours * 3600 for k in kept):
            kept.append(row)
    return pd.DataFrame(kept)


# ----------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------

def add_common(p, with_top=True):
    p.add_argument("--lat", type=float, default=54.9007)
    p.add_argument("--lon", type=float, default=9.5333)
    p.add_argument("--parameter", default="acc_precip", help="DMI parameterId")
    p.add_argument("--resolution", choices=["hour", "day", "month", "year"],
                   default="hour")
    p.add_argument("--order", choices=["max", "min"], default="max",
                   help="max for high extremes (heat, rain), min for low (cold)")
    p.add_argument("--mode", choices=["station", "grid"], default="station")
    p.add_argument("--grid-size", choices=["10km", "20km"], default="10km")
    p.add_argument("--start", default="1990-01-01")
    p.add_argument("--end", default=f"{datetime.now(timezone.utc):%Y-%m-%d}")
    p.add_argument("--qc-only", action="store_true",
                   help="keep only manually quality-controlled values")
    if with_top:
        p.add_argument("--top", type=int, default=10, help="rows to print")
    p.add_argument("--out", default=None, metavar="FILE.csv",
                   help="write results to CSV; omit to print only")


def cmd_stations(args):
    found = nearby_stations(args.lat, args.lon, args.box, args.parameter)
    if not found:
        print(f"No stations within {args.box} deg"
              + (f" reporting {args.parameter}" if args.parameter else ""))
        return
    for s in found[:args.limit]:
        span = f"{str(s['from'])[:10]} -> {str(s['to'])[:10] if s['to'] else 'active'}"
        print(f"\n{s['stationId']}  {s['name']}  "
              f"({s['km']:.1f} km, {s['type']}, {span})")
        print("  " + ", ".join(s["parameters"]))


def cmd_inspect(args):
    cell, coll = find_cell(args.lat, args.lon, args.grid_size)
    print(f"{args.grid_size} cell covering {args.lat},{args.lon}: {cell}\n")
    cover = cell_coverage(coll, cell)
    if not cover:
        print("No values returned for this cell.")
        return
    width = max(len(p) for p in cover)
    for param in sorted(cover):
        print(f"  {param:<{width}}  {', '.join(sorted(cover[param]))}")
    print("\n(sampled, so rare resolutions may be missing)")


def cmd_scan(args):
    bbox = args.bbox or bbox_from_radius(args.lat, args.lon, args.radius)
    collection = ("stationValue" if args.mode == "station"
                  else f"{args.grid_size}GridValue")
    extent = (f"bbox {bbox}" if args.bbox
              else f"{args.radius:.0f} km around {args.lat},{args.lon}")
    word = "below" if args.order == "min" else "above"

    years = int(args.end[:4]) - int(args.start[:4]) + 1
    if args.resolution == "hour" and years > 5:
        print(f"  warning: {years} years of hourly data across {extent} is a large "
              "scan. Consider --resolution day, or a shorter period.\n")

    print(f"Scanning {collection} for {args.parameter} {word} {args.threshold}")
    print(f"  extent: {extent}")
    print(f"  period: {args.start} to {args.end}, {args.resolution} resolution\n")

    hits, geom_of, scanned = scan_area(
        collection, args.parameter, args.resolution, bbox,
        args.start, args.end, args.threshold, args.order, args.qc_only,
    )
    if not scanned:
        raise SystemExit(
            "No values returned at all. Check the parameter exists at this "
            "resolution and extent - try the 'stations' or 'inspect' commands."
        )
    report_scan(hits, geom_of, collection, bbox, args.parameter,
                args.threshold, args.order, args.top, args.out)


def cmd_rank(args):
    if args.mode == "grid":
        cell, collection = grid_cell(args.lat, args.lon, args.parameter,
                                     args.resolution, args.grid_size)
        print(f"Using {args.grid_size} cell {cell}\n")
        selector = {"cellId": cell}
        label = f"{args.grid_size} cell {cell}"
    elif args.station_id:
        collection, selector = "stationValue", {"stationId": args.station_id}
        label = f"station {args.station_id}"
        print(f"Using {label}\n")
    else:
        cands = nearby_stations(args.lat, args.lon, args.box, args.parameter)
        if not cands:
            raise SystemExit(
                f"No station within {args.box} deg reports '{args.parameter}'.\n"
                "Widen --box, run the 'stations' command, or use --mode grid."
            )
        print(f"Stations reporting {args.parameter}:")
        for c in cands[:5]:
            span = f"{str(c['from'])[:10]} -> {str(c['to'])[:10] if c['to'] else 'active'}"
            print(f"  {c['stationId']}  {str(c['name']):<28} {c['km']:6.1f} km  "
                  f"{str(c['type']):<12} {span}")
        st = cands[0]
        collection, selector = "stationValue", {"stationId": st["stationId"]}
        label = f"station {st['stationId']} ({st['name']}), {st['km']:.1f} km away"
        print(f"\nUsing {label}\n")

    if args.qc_only:
        selector["qcStatus"] = "manual"

    df = fetch_values(collection, args.parameter, args.resolution,
                      args.start, args.end, **selector)
    if df.empty:
        raise SystemExit(
            "No values returned. Likely causes: the parameter is not available at "
            f"'{args.resolution}' resolution here, or the station has no data in "
            "this period. Try the 'stations' / 'inspect' commands, or a coarser "
            "--resolution."
        )

    span_h = (df["from"].max() - df["from"].min()).total_seconds() / 3600
    expected = span_h / PERIOD_HOURS[args.resolution]
    print(f"\n{len(df):,} values at {args.resolution} resolution, "
          f"{df['from'].min():%Y-%m-%d} to {df['from'].max():%Y-%m-%d} "
          f"({len(df) / expected:.0%} complete)")
    print(f"min {df['value'].min():.1f} / median {df['value'].median():.1f} "
          f"/ mean {df['value'].mean():.1f} / max {df['value'].max():.1f}\n")

    ranked = decluster(df, args.decluster, args.order) if args.decluster else df
    top = (ranked.nsmallest(args.top, "value") if args.order == "min"
           else ranked.nlargest(args.top, "value"))

    fmt = "%Y-%m-%d" if args.resolution in ("day", "month", "year") else "%Y-%m-%d %H:%M"
    word = "Lowest" if args.order == "min" else "Highest"
    print(f"{word} {args.top} {args.parameter} ({args.resolution}) at {label}:")
    for _, r in top.iterrows():
        flag = "" if r["qcStatus"] == "manual" else "   [not QC'd]"
        print(f"  {r['from'].strftime(fmt)}  {r['value']:8.1f}{flag}")

    if args.out:
        top.to_csv(args.out, index=False)
        print(f"\nWritten to {args.out}")


def main():
    ap = argparse.ArgumentParser(
        prog="dmi-climate-values.py",
        description="Query observed climate data for Denmark from DMI's Climate "
                    "Data API. No API key required.",
        epilog="Run '%(prog)s <command> --help' for command-specific options.",
    )
    sub = ap.add_subparsers(dest="command", required=True, metavar="<command>")

    p_rank = sub.add_parser(
        "rank", help="one place, many times: highest or lowest N values",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        description="Rank the series at a single station or grid cell.")
    add_common(p_rank)
    p_rank.add_argument("--station-id", help="skip the nearest-station search")
    p_rank.add_argument("--box", type=float, default=0.6,
                        help="station search half-width, degrees")
    p_rank.add_argument("--decluster", type=int, default=0,
                        help="hours between events; 0 = off")
    p_rank.set_defaults(func=cmd_rank)

    p_scan = sub.add_parser(
        "scan", help="many places, one criterion: everywhere crossing a threshold",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        description="Find every station or grid cell in an area crossing a value.")
    add_common(p_scan)
    p_scan.add_argument("--threshold", type=float, required=True,
                        help="the value to cross (above it, or below with --order min)")
    p_scan.add_argument("--radius", type=float, default=50.0,
                        help="km around --lat/--lon")
    p_scan.add_argument("--bbox",
                        help="lon_min,lat_min,lon_max,lat_max. Overrides --radius. "
                             "Use 7,54,16,58 for all Denmark")
    p_scan.set_defaults(func=cmd_scan)

    p_st = sub.add_parser(
        "stations", help="list nearby stations and what they measure",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p_st.add_argument("--lat", type=float, default=54.9007)
    p_st.add_argument("--lon", type=float, default=9.5333)
    p_st.add_argument("--box", type=float, default=0.6,
                      help="search half-width, degrees")
    p_st.add_argument("--parameter", default=None,
                      help="only stations reporting this parameterId")
    p_st.add_argument("--limit", type=int, default=5, help="stations to print")
    p_st.set_defaults(func=cmd_stations)

    p_in = sub.add_parser(
        "inspect", help="show what the grid cell at this point carries",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p_in.add_argument("--lat", type=float, default=54.9007)
    p_in.add_argument("--lon", type=float, default=9.5333)
    p_in.add_argument("--grid-size", choices=["10km", "20km"], default="10km")
    p_in.set_defaults(func=cmd_inspect)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()