"""Support functions for inspecting and batch-converting TRK fixtures."""

from __future__ import annotations

import os
from pathlib import Path
from struct import unpack
from typing import Iterable, Tuple

from .alp2gpx import alp2gpx


def find_tracks(base_dir: Path) -> list[Path]:
    return sorted(base_dir.rglob("*.trk"))


def read_header(path: Path) -> Tuple[int | None, int | None]:
    with path.open("rb") as f:
        raw = f.read(8)
        if len(raw) < 8:
            return None, None
        version, header = unpack(">ll", raw)
        if version and version > 3:
            version = 4
        return version, header


def quick_stats_v3(path: Path) -> dict:
    with path.open("rb") as f:
        f.seek(0)
        version, header = unpack(">ll", f.read(8))
        f.seek(8)
        nloc = unpack(">l", f.read(4))[0]
        nseg = unpack(">l", f.read(4))[0]
        nwpt = unpack(">l", f.read(4))[0]
        lon = unpack(">l", f.read(4))[0] * 1e-7
        lat = unpack(">l", f.read(4))[0] * 1e-7
        ts_ms = unpack(">q", f.read(8))[0]
        f.seek(36)
        total_len = unpack(">d", f.read(8))[0]
        total_len_3d = unpack(">d", f.read(8))[0]
        gain = unpack(">d", f.read(8))[0]
        duration = unpack(">q", f.read(8))[0]
    return {
        "version": version,
        "header": header,
        "loc": nloc,
        "seg": nseg,
        "wpt": nwpt,
        "lon0": lon,
        "lat0": lat,
        "ts0": ts_ms / 1000.0,
        "length": total_len,
        "length3d": total_len_3d,
        "gain": gain,
        "duration": duration,
    }


def quick_stats_v4(path: Path) -> dict:
    with path.open("rb") as f:
        f.seek(0)
        version, header = unpack(">ll", f.read(8))
        # summary metadata starts at offset 8; we can read the first metadata block to derive counts
        # skip offset int
        offset_after_meta = unpack(">l", f.read(4))[0]
        # summary metadata block
        summary_meta = {}
        try:
            n_entries = unpack(">l", f.read(4))[0]
            for _ in range(n_entries):
                name_len = unpack(">l", f.read(4))[0]
                name = f.read(name_len).decode("utf-8", errors="ignore")
                data_len = unpack(">l", f.read(4))[0]
                if data_len == -1:
                    f.read(1)
                elif data_len == -2:
                    f.read(8)
                elif data_len == -3:
                    f.read(8)
                elif data_len == -4:
                    sz = unpack(">l", f.read(4))[0]
                    f.read(sz)
                elif data_len >= 0:
                    val = f.read(data_len).decode("utf-8", errors="ignore")
                    summary_meta[name] = val
        except Exception:
            pass
        # counts are after metadata: read num waypoints/segments/locations from that offset
        f.seek(offset_after_meta)
        nloc = unpack(">l", f.read(4))[0]
        nseg = unpack(">l", f.read(4))[0]
        nwpt = unpack(">l", f.read(4))[0]
    return {
        "version": version,
        "header": header,
        "loc": nloc,
        "seg": nseg,
        "wpt": nwpt,
        "summary_meta": summary_meta,
    }


def format_summary_line(path: Path, stats: dict, verbose: int) -> str:
    parts = [f"{path}", f"version={stats['version']}", f"header={stats['header']}"]
    if verbose >= 1:
        if "loc" in stats:
            parts.append(f"loc={stats['loc']}")
            parts.append(f"seg={stats['seg']}")
            parts.append(f"wpt={stats['wpt']}")
    if verbose >= 2 and "length" in stats:
        parts.append(f"len={stats['length']:.1f}m")
        parts.append(f"gain={stats['gain']:.1f}m")
        parts.append(f"dur={stats['duration']}s")
    if verbose >= 3 and "length3d" in stats:
        parts.append(f"len3d={stats['length3d']:.1f}m")
        parts.append(f"lon0={stats['lon0']:.6f}")
        parts.append(f"lat0={stats['lat0']:.6f}")
    return " ".join(parts)


def batch_convert(
    tracks: Iterable[Path],
    out_dir: Path,
    summary_only: bool = False,
    limit: int | None = None,
    include_extensions: bool = False,
    pretty: bool = False,
    verbose: int = 0,
    accuracy_contours: bool = False,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for idx, path in enumerate(tracks, start=1):
        version, header = read_header(path)
        if summary_only and verbose > 0 and version:
            stats = quick_stats_v3(path) if version <= 3 else quick_stats_v4(path)
            print(format_summary_line(path, stats, verbose))
            if limit and idx >= limit:
                break
            continue
        else:
            print(f"[{idx:02}] {path}\tversion={version}\theader={header}")
            if summary_only:
                if limit and idx >= limit:
                    break
                continue

        out_path = out_dir / f"{path.stem}.gpx"
        result = alp2gpx(str(path), str(out_path), include_extensions=include_extensions, pretty=pretty, verbose=verbose, accuracy_contours=accuracy_contours)
        segments = len(result.segments or [])
        points = sum(len(seg.points) for seg in result.segments or [])
        print(f"     -> {out_path} (segments={segments}, points={points}, version={result.fileVersion})")
        if limit and idx >= limit:
            break
