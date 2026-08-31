# DMI Climate Values CLI

Rank observed climate values at a point in Denmark, using DMI's Climate Data API.

Give it a latitude and longitude, a parameter, and a time resolution. It finds the
nearest station (or the grid cell containing the point), pulls the full series, and
returns the highest or lowest N values with their timestamps.

Built to answer questions like *what were the ten wettest hours near Rinkenæs* or
*when were the coldest nights on record at this location*.

## Requirements

```
python >= 3.9
pandas
requests
```

```bash
pip install pandas requests
```

---

## Quick start

```bash
# what do the nearest stations actually measure?
python dmi_top_values.py --lat 54.9007 --lon 9.5333 --list-parameters

# ten wettest hours
python dmi_top_values.py --lat 54.9007 --lon 9.5333 \
    --parameter acc_precip --resolution hour

# ten hottest days
python dmi_top_values.py --parameter max_temp_w_date --resolution day

# ten coldest days
python dmi_top_values.py --parameter min_temp --resolution day --order min
```

Start with `--list-parameters`. Parameter availability varies by station and by
resolution, and guessing at IDs is the main source of empty results.

---

## Options

| Flag | Default | Notes |
|---|---|---|
| `--lat`, `--lon` | Rinkenæs | WGS84 decimal degrees |
| `--parameter` | `acc_precip` | DMI `parameterId` |
| `--resolution` | `hour` | `hour`, `day`, `month`, `year` |
| `--order` | `max` | `min` for cold records and other low-end extremes |
| `--mode` | `station` | `station` or `grid` |
| `--grid-size` | `10km` | `10km` or `20km`; only with `--mode grid` |
| `--station-id` | — | Skip the nearest-station search |
| `--start`, `--end` | 1990 → today | ISO dates |
| `--top` | `10` | How many to return |
| `--box` | `0.6` | Station search half-width in degrees (~65 km) |
| `--decluster` | `0` | Hours between events; `0` disables |
| `--qc-only` | off | Keep only manually quality-controlled values |
| `--list-parameters` | off | Print nearby stations and their parameters, then exit |
| `--out` | `dmi_top_values.csv` | Output path |

---

## Station mode vs grid mode

**Station mode** queries `/collections/station/items` with a bounding box around your
point, keeps stations whose `parameterId` list includes your parameter, and picks the
nearest by great-circle distance. It prints the five nearest first, with distance,
station type, and operating period, so you can see what you're getting before trusting
the numbers.

This is what you want for extremes. A gauge measures a point, so the intensity isn't
diluted by area averaging.

**Grid mode** resolves the `cellId` covering your point from `10kmGridValue` (or
`20kmGridValue`) and pulls that cell's series. Spatially complete — no gaps where
there happens to be no station — but 10 km is still an area mean, so extremes land
between ERA5 and a gauge. The grid collections also carry fewer parameters than the
station catalogue.

---

## Declustering

Without `--decluster`, a single storm can occupy five of your ten slots as consecutive
hours. `--decluster 24` keeps only the peak value within each 24-hour window, giving
ten distinct events rather than ten hours.

For precipitation extremes this is usually what you want. For temperature it often
isn't — a heatwave genuinely *is* several consecutive hot days, and suppressing them
hides the duration that made it notable. Default is off; decide per parameter.

---

## Interpreting the output

The summary line reports count, date span, and a completeness percentage against what
a gap-free record would contain. Anything well under 100% means the station has gaps,
was relocated, or changed instrumentation — check the operating period printed above it.

Values not marked `manual` in `qcStatus` haven't been through DMI's climatologist
review. The script flags these with `[not QC'd]`. For extreme-value analysis, use
`--qc-only`: an unreviewed spike is as likely to be a sensor fault as a real event, and
faults cluster at exactly the high end you're ranking.

Precipitation observations are **not** corrected for wind and temperature undercatch.
Danish gauges typically lose 5–15% for rain, more for snow. If you're comparing gauge
totals against model output or using them to bias-correct, apply a catch correction
first.

Timestamps are UTC. Danish summer time is UTC+2, so a summer afternoon peak will read
two hours earlier than local clock time. The API accepts offset-aware datetimes if you
prefer to query in local time, but the `+` must be URL-encoded as `%2B`.

---

## Known limitations

**No server-side ranking.** The API's `sortorder` only sorts by time, not by value.
The script therefore pulls the whole series and ranks locally. For a multi-decade
hourly request this means a few hundred thousand records — fine, but not instant.

**Pagination caps.** Maximum 300,000 objects per request and 500,000 offset. The
script chunks by five-year windows to stay well inside both. For very long periods
consider DMI's bulk download service instead.

**Manual gauges have no hourly data.** Many Danish precipitation stations are read once
daily at 08:00 and carry `day` resolution only. Hourly precipitation comes from
automatic and Pluvio stations. If the nearest station returns nothing at `hour`,
check its `type` in the station listing before assuming the query is wrong.

**Parameter coverage is uneven.** Not every parameter exists at every resolution, or on
the grid. An empty result is more often a parameter/resolution mismatch than a genuine
absence of data.

---

## Related sources

- **DMI Klimaatlas** — projected indicators (skybrud frequency, extreme return levels)
  on a 1×1 km grid, per RCP scenario and time slice. Available as ArcGIS REST/WFS via
  `klimaatlas-dmidata.opendata.arcgis.com`. Projections, not observations — no time
  series to extract.
- **SVK / Spildevandskomiteen regnrækker** (Skrift 30/31) — the actual standard for
  Danish stormwater dimensioning, with sub-hourly gauge intensities. This is the
  quantity DMI's 15 mm/30 min skybrud definition is defined against.
- **CERRA** — 5.5 km regional reanalysis for Europe, 1984–2021. Better on convective
  extremes than ERA5, still not convection-permitting.
- **ERA5** — right tool for long homogeneous records and trend or circulation analysis.
  Wrong tool for design storms.

## Licence and attribution

DMI's free data is published under CC BY. Attribution is required: credit DMI, link the
licence, and state whether you modified the data.

## References

- API docs — <https://www.dmi.dk/friedata/dokumentation/apis/climate-data-api-1>
- Parameter list — <https://www.dmi.dk/friedata/dokumentation/climate-data>
- Station list — <https://www.dmi.dk/friedata/dokumentation/data/climate-data-stations>
- Swagger — <https://opendataapi.dmi.dk/v2/climateData/swagger-ui/index.html>
- Authentication change — <https://www.dmi.dk/friedata/dokumentation/authentication>
