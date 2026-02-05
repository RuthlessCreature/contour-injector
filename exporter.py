from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Dict, List, Sequence, Tuple

from point_generator import GeneratedPoint


@dataclass(frozen=True)
class OrderedPoint:
    """Point with export order."""
    point_id: int
    order: int
    face_id: int
    position: List[float]
    normal: List[float]


def sort_points(
    points: Sequence[GeneratedPoint],
    face_order: Sequence[int],
    axis_map: Dict[int, str],
) -> List[GeneratedPoint]:
    """Sort points by face selection order and per-face axis coordinate."""
    axis_index_map = {"X": 0, "Y": 1, "Z": 2}

    grouped: Dict[int, List[GeneratedPoint]] = {}
    for p in points:
        grouped.setdefault(p.face_id, []).append(p)

    ordered: List[GeneratedPoint] = []
    for face_id in face_order:
        face_points = grouped.get(face_id, [])
        axis = axis_map.get(face_id, "Z").upper()
        axis_index = axis_index_map.get(axis, 2)
        face_points_sorted = sorted(
            face_points, key=lambda p: p.position[axis_index]
        )
        ordered.extend(face_points_sorted)

    return ordered


def build_export_payload(
    points: Sequence[GeneratedPoint],
    face_order: Sequence[int],
    axis_map: Dict[int, str],
    spacing_map: Dict[int, float],
    source_file: str,
) -> Dict[str, object]:
    """Build export payload with ordered points and metadata."""
    ordered_points = sort_points(points, face_order, axis_map)

    export_points: List[Dict[str, object]] = []
    for idx, p in enumerate(ordered_points):
        export_points.append(
            {
                "id": idx,
                "face_id": p.face_id,
                "position": [float(p.position[0]), float(p.position[1]), float(p.position[2])],
                "normal": [float(p.normal[0]), float(p.normal[1]), float(p.normal[2])],
                "order": idx,
            }
        )

    axis_set = {axis_map.get(fid, "Z").upper() for fid in face_order if fid in axis_map}
    spacing_set = {float(spacing_map.get(fid, 0.0)) for fid in face_order if fid in spacing_map}

    meta_axis = axis_set.pop() if len(axis_set) == 1 else "MIXED"
    meta_spacing = spacing_set.pop() if len(spacing_set) == 1 else -1.0

    meta = {
        "source_file": source_file,
        "axis": meta_axis,
        "spacing": float(meta_spacing),
        "face_count": len(face_order),
        "point_count": len(export_points),
    }

    return {"meta": meta, "points": export_points}


def export_points_to_json(
    file_path: str,
    points: Sequence[GeneratedPoint],
    face_order: Sequence[int],
    axis_map: Dict[int, str],
    start_axis: str,
) -> None:
    """Write ordered points to JSON file with contour and centroid."""
    ordered_points = _order_points_for_export(points, face_order, axis_map, start_axis)
    contour: List[Dict[str, object]] = []
    for idx, p in enumerate(ordered_points):
        contour.append(
            {
                "id": idx,
                "x": float(p.position[0]),
                "y": float(p.position[1]),
                "z": float(p.position[2]),
            }
        )
    cx, cy, cz = _centroid_from_points(ordered_points)
    payload = {
        "contour": contour,
        "centroid": {"x": cx, "y": cy, "z": cz},
    }
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def export_points_to_pcd(
    file_path: str,
    points: Sequence[GeneratedPoint],
    face_order: Sequence[int],
    axis_map: Dict[int, str],
    start_axis: str,
) -> None:
    """Export points to ASCII PCD format."""
    ordered_points = _order_points_for_export(points, face_order, axis_map, start_axis)
    cx, cy, cz = _centroid_from_points(ordered_points)
    lines: List[str] = []
    lines.append("# .PCD v0.7 - Point Cloud Data file format")
    lines.append("VERSION 0.7")
    lines.append("FIELDS x y z nx ny nz face_id order")
    lines.append("SIZE 4 4 4 4 4 4 4 4")
    lines.append("TYPE F F F F F F I I")
    lines.append("COUNT 1 1 1 1 1 1 1 1")
    total_points = len(ordered_points) + 1
    lines.append(f"WIDTH {total_points}")
    lines.append("HEIGHT 1")
    lines.append("VIEWPOINT 0 0 0 1 0 0 0")
    lines.append(f"POINTS {total_points}")
    lines.append(f"# CENTROID {cx} {cy} {cz}")
    lines.append("DATA ascii")

    for idx, p in enumerate(ordered_points):
        lines.append(
            f"{p.position[0]} {p.position[1]} {p.position[2]} "
            f"{p.normal[0]} {p.normal[1]} {p.normal[2]} {p.face_id} {idx}"
        )
    # Append centroid as a special point
    lines.append(f"{cx} {cy} {cz} 0 0 0 -1 -1")

    with open(file_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def _nearest_neighbor_order(
    points: Sequence[GeneratedPoint], start_axis: str
) -> List[GeneratedPoint]:
    """Greedy nearest-neighbor path ordering in 3D space."""
    if len(points) <= 1:
        return list(points)

    remaining = list(range(len(points)))
    ordered: List[GeneratedPoint] = []

    current_idx = _pick_start_index(points, start_axis)
    if current_idx in remaining:
        remaining.remove(current_idx)
    ordered.append(points[current_idx])

    while remaining:
        cx, cy, cz = points[current_idx].position
        best_i = None
        best_d2 = None
        for idx in remaining:
            px, py, pz = points[idx].position
            dx = px - cx
            dy = py - cy
            dz = pz - cz
            d2 = dx * dx + dy * dy + dz * dz
            if best_d2 is None or d2 < best_d2:
                best_d2 = d2
                best_i = idx
        if best_i is None:
            break
        remaining.remove(best_i)
        current_idx = best_i
        ordered.append(points[current_idx])

    return ordered


def _order_points_for_export(
    points: Sequence[GeneratedPoint],
    face_order: Sequence[int],
    axis_map: Dict[int, str],
    start_axis: str,
) -> List[GeneratedPoint]:
    """Apply face/axis ordering then nearest-neighbor path ordering."""
    ordered = sort_points(points, face_order, axis_map)
    return _nearest_neighbor_order(ordered, start_axis)


def order_points_for_export(
    points: Sequence[GeneratedPoint],
    face_order: Sequence[int],
    axis_map: Dict[int, str],
    start_axis: str,
) -> List[GeneratedPoint]:
    """Public helper to get final ordered points for export or animation."""
    return _order_points_for_export(points, face_order, axis_map, start_axis)


def _pick_start_index(points: Sequence[GeneratedPoint], start_axis: str) -> int:
    """Pick starting index by max coordinate along axis."""
    axis = start_axis.upper()
    if axis not in ("X", "Y", "Z"):
        return 0
    idx = 0
    best_val = None
    for i, p in enumerate(points):
        val = p.position[0] if axis == "X" else p.position[1] if axis == "Y" else p.position[2]
        if best_val is None or val > best_val:
            best_val = val
            idx = i
    return idx


def _centroid_from_points(points: Sequence[GeneratedPoint]) -> Tuple[float, float, float]:
    """Compute centroid from ordered points."""
    if not points:
        return (0.0, 0.0, 0.0)
    sx = sy = sz = 0.0
    for p in points:
        sx += p.position[0]
        sy += p.position[1]
        sz += p.position[2]
    n = float(len(points))
    return (sx / n, sy / n, sz / n)
