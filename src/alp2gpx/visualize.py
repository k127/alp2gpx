from __future__ import annotations

import shutil
import sys
from typing import Iterable, List, Tuple

from .trackpoint import Segment, TrackPoint


def _mean_accuracy(points: List[TrackPoint]) -> float:
    vals = [p.accuracy for p in points if p.accuracy is not None]
    return sum(vals) / len(vals) if vals else 0.0


def _segment_metric(seg: Segment, metric: str) -> float:
    if metric == "points":
        return float(len(seg.points))
    if metric == "accuracy":
        return _mean_accuracy(seg.points)
    return float(len(seg.points))


def _color_for_value(vnorm: float) -> str:
    """Return ANSI 256-color code for a red->green gradient."""
    # clamp 0..1
    v = max(0.0, min(1.0, vnorm))
    red = 196
    green = 46
    code = int(red + (green - red) * v)
    return f"\x1b[38;5;{code}m"


def render_segments(segments: Iterable[Segment], metric: str = "points", width: int | None = None, use_color: bool | None = None) -> str:
    segs = list(segments)
    if width is None:
        width = shutil.get_terminal_size((80, 20)).columns
    # leave room for labels
    bar_width = max(10, width - 20)
    values = [_segment_metric(seg, metric) for seg in segs]
    total = sum(values)
    # fallback if total is zero
    if total <= 0:
        total = len(values) if values else 1
        values = [1.0 for _ in values]

    if use_color is None:
        use_color = sys.stdout.isatty()

    lines: List[str] = []
    for idx, (seg, val) in enumerate(zip(segs, values), 1):
        portion = val / total if total else 0
        length = max(1, int(round(bar_width * portion)))
        vnorm = (val - min(values)) / (max(values) - min(values)) if max(values) != min(values) else 0.5
        color = _color_for_value(vnorm) if use_color else ""
        reset = "\x1b[0m" if use_color else ""
        bar = "-" * length
        label = f"seg{idx:02d} {metric}={val:.1f}"
        lines.append(f"{label:<18}{color}{bar}{reset}")
    return "\n".join(lines)
