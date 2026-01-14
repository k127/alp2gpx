"""
GPX network coverage visualization using H3 hexagons + pydeck.

Features:
- Parses AlpineQuest <aq:network> GPX extensions
- Aggregates per-trackpoint attributes into H3 hexagons
- Discrete zoom levels with fixed-pixel-size hexagons (Sensor.Community-style)
- Stretchable red→green color scale based on data min/max
- Attribute selector (signal_dbm, signal_percent, samples, etc.)

Run:
    python gpx_network_hexmap.py track.gpx
or import functions into a notebook.
"""

from __future__ import annotations

import sys
from typing import Callable, Dict, Iterable, List, Optional

import gpxpy
import h3
import pandas as pd
import pydeck as pdk


# -------------------------
# GPX parsing
# -------------------------

def parse_gpx(path: str) -> pd.DataFrame:
    rows: List[Dict[str, object]] = []

    with open(path, "r", encoding="utf-8") as f:
        gpx = gpxpy.parse(f)

    for track in gpx.tracks:
        for segment in track.segments:
            for p in segment.points:
                net = None
                if p.extensions:
                    for ext in p.extensions:
                        if ext.tag.endswith("network"):
                            net = ext
                            break

                signal_dbm: Optional[float] = None
                signal_percent: Optional[float] = None
                rat: Optional[str] = None

                if net is not None:
                    for child in net:
                        if child.tag.endswith("signalDbm"):
                            signal_dbm = float(child.text)
                        elif child.tag.endswith("signalPercent"):
                            signal_percent = float(child.text)
                        elif child.tag.endswith("type"):
                            rat = child.text

                rows.append(
                    {
                        "lat": p.latitude,
                        "lon": p.longitude,
                        "time": p.time,
                        "signal_dbm": signal_dbm,
                        "signal_percent": signal_percent,
                        "rat": rat,
                    }
                )

    df = pd.DataFrame(rows)
    return df


# -------------------------
# Normalization helpers
# -------------------------

def normalize_rat(value: Optional[str]) -> str:
    if not value:
        return "unknown"
    v = value.upper()
    if "5G" in v:
        return "NR"
    if "LTE" in v or "4G" in v:
        return "LTE"
    if "GSM" in v or "2G" in v:
        return "GSM"
    return v


# -------------------------
# H3 aggregation
# -------------------------

# Discrete zoom → H3 resolution mapping (Sensor.Community-like)
ZOOM_TO_H3: Dict[int, int] = {
    6: 4,
    8: 5,
    10: 6,
    12: 7,
    14: 8,
}


def h3_resolution_for_zoom(zoom: int) -> int:
    """Pick nearest lower zoom bucket."""
    candidates = sorted(ZOOM_TO_H3.items())
    res = candidates[0][1]
    for z, r in candidates:
        if zoom >= z:
            res = r
    return res


def h3_cell_polygon(cell: str) -> List[List[float]]:
    # h3.cell_to_boundary returns (lat, lon)
    return [[lon, lat] for lat, lon in h3.cell_to_boundary(cell)]


def aggregate_hexes(
    df: pd.DataFrame,
    value_col: str,
    h3_res: int,
) -> List[Dict[str, object]]:
    df = df.dropna(subset=[value_col]).copy()

    df["h3"] = df.apply(
        lambda r: h3.latlng_to_cell(r.lat, r.lon, h3_res), axis=1
    )

    agg = (
        df.groupby(["h3", "rat_norm"])
        .agg(
            value_mean=(value_col, "mean"),
            value_min=(value_col, "min"),
            samples=(value_col, "count"),
        )
        .reset_index()
    )

    vmin = float(agg["value_mean"].min())
    vmax = float(agg["value_mean"].max())

    agg["color"] = agg["value_mean"].apply(
        lambda v: stretch_red_green(v, vmin, vmax)
    )

    agg["polygon"] = agg["h3"].apply(h3_cell_polygon)

    return agg.drop(columns=[]).to_dict(orient="records")


# -------------------------
# Color scaling
# -------------------------

def stretch_red_green(value: float, vmin: float, vmax: float) -> List[int]:
    if vmax <= vmin:
        return [128, 128, 128]
    t = (value - vmin) / (vmax - vmin)
    t = max(0.0, min(1.0, t))
    r = int(255 * (1.0 - t))
    g = int(255 * t)
    return [r, g, 0]


# -------------------------
# Visualization
# -------------------------

def make_deck(
    records: List[Dict[str, object]],
    center_lat: float,
    center_lon: float,
    zoom: int,
    value_label: str,
) -> pdk.Deck:
    layer = pdk.Layer(
        "PolygonLayer",
        data=records,
        get_polygon="polygon",
        get_fill_color="color",
        opacity=0.65,
        pickable=True,
    )

    view = pdk.ViewState(
        latitude=center_lat,
        longitude=center_lon,
        zoom=zoom,
    )

    return pdk.Deck(
        layers=[layer],
        initial_view_state=view,
        tooltip={
            "text": f"{value_label}: {{value_mean}}\nSamples: {{samples}}\nRAT: {{rat_norm}}"
        },
    )


# -------------------------
# Main entry point
# -------------------------

def main(gpx_path: str) -> None:
    df = parse_gpx(gpx_path)
    df["rat_norm"] = df["rat"].apply(normalize_rat)

    zoom = 12
    h3_res = h3_resolution_for_zoom(zoom)

    records = aggregate_hexes(
        df,
        value_col="signal_dbm",
        h3_res=h3_res,
    )

    deck = make_deck(
        records,
        center_lat=float(df.lat.mean()),
        center_lon=float(df.lon.mean()),
        zoom=zoom,
        value_label="Signal (dBm)",
    )

    deck.to_html(f"{gpx_path}.html", True)
    deck.show()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python gpx_network_hexmap.py track.gpx")
    main(sys.argv[1])
