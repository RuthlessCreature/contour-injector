from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple
import heapq

from OCC.Core.Bnd import Bnd_Box
from OCC.Core.BRep import BRep_Tool
from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
from OCC.Core.BRepBndLib import brepbndlib
from OCC.Core.BRepClass import BRepClass_FaceClassifier
from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
from OCC.Core.GCPnts import GCPnts_AbscissaPoint, GCPnts_UniformAbscissa
from OCC.Core.GeomAdaptor import GeomAdaptor_Curve
from OCC.Core.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCC.Core.GeomLProp import GeomLProp_SLProps
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_IN, TopAbs_ON, TopAbs_REVERSED
from OCC.Core.TopExp import TopExp_Explorer
from OCC.Core.TopoDS import TopoDS_Face, topods
from OCC.Core.TopLoc import TopLoc_Location
from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt


@dataclass(frozen=True)
class GeneratedPoint:
    """Generated point data."""
    position: Tuple[float, float, float]
    normal: Tuple[float, float, float]
    face_id: int


@dataclass(frozen=True)
class FacePointSpec:
    """Point generation request per face."""
    face_id: int
    face: TopoDS_Face
    axis: str
    spacing: float


_AXIS_DIR = {
    "X": gp_Dir(1.0, 0.0, 0.0),
    "Y": gp_Dir(0.0, 1.0, 0.0),
    "Z": gp_Dir(0.0, 0.0, 1.0),
}


def generate_points_on_face(
    face: TopoDS_Face,
    face_id: int,
    axis: str,
    spacing: float,
) -> List[GeneratedPoint]:
    """Generate points on a face using the mid-axis reference plane."""
    if spacing <= 0:
        raise ValueError("spacing must be positive")

    axis = axis.upper()
    if axis not in _AXIS_DIR:
        raise ValueError(f"Unsupported axis: {axis}")

    bbox = Bnd_Box()
    brepbndlib.Add(face, bbox)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()

    if axis == "X":
        mid = (xmin + xmax) * 0.5
        u_range = (ymin, ymax)
        v_range = (zmin, zmax)
        make_point = lambda u, v: gp_Pnt(mid, u, v)
        plane = gp_Pln(gp_Pnt(mid, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    elif axis == "Y":
        mid = (ymin + ymax) * 0.5
        u_range = (xmin, xmax)
        v_range = (zmin, zmax)
        make_point = lambda u, v: gp_Pnt(u, mid, v)
        plane = gp_Pln(gp_Pnt(0.0, mid, 0.0), gp_Dir(0.0, 1.0, 0.0))
    else:
        mid = (zmin + zmax) * 0.5
        u_range = (xmin, xmax)
        v_range = (ymin, ymax)
        make_point = lambda u, v: gp_Pnt(u, v, mid)
        plane = gp_Pln(gp_Pnt(0.0, 0.0, mid), gp_Dir(0.0, 0.0, 1.0))

    surface = BRep_Tool.Surface(face)
    tol = 1.0e-6
    points: List[GeneratedPoint] = []

    section_points = _sample_points_on_section(face, plane, spacing)
    if section_points:
        for pnt in section_points:
            normal = _normal_at_point(face, surface, pnt)
            points.append(
                GeneratedPoint(
                    position=(pnt.X(), pnt.Y(), pnt.Z()),
                    normal=normal,
                    face_id=face_id,
                )
            )
        return points

    for u in _frange(u_range[0], u_range[1], spacing):
        for v in _frange(v_range[0], v_range[1], spacing):
            ref_pnt = make_point(u, v)
            proj = GeomAPI_ProjectPointOnSurf(ref_pnt, surface)
            if proj.NbPoints() < 1:
                continue
            hit = proj.Point(1)

            classifier = BRepClass_FaceClassifier(face, hit, tol)
            state = classifier.State()
            if state not in (TopAbs_IN, TopAbs_ON):
                continue

            normal = _normal_at_point(face, surface, hit)
            points.append(
                GeneratedPoint(
                    position=(hit.X(), hit.Y(), hit.Z()),
                    normal=normal,
                    face_id=face_id,
                )
            )

    if not points:
        return _fallback_points_from_mesh(face, face_id, spacing)

    points = _sort_points_by_axis(points, axis)
    geodesic_points = _filter_points_geodesic(face, points, spacing)
    return geodesic_points


def generate_points_for_faces(
    faces: Sequence[FacePointSpec],
) -> List[GeneratedPoint]:
    """Generate points for multiple faces (order preserved by input list)."""
    all_points: List[GeneratedPoint] = []
    for spec in faces:
        all_points.extend(
            generate_points_on_face(
                spec.face, spec.face_id, spec.axis, spec.spacing
            )
        )
    return all_points


def _filter_points_geodesic(
    face: TopoDS_Face, points: List[GeneratedPoint], spacing: float
) -> List[GeneratedPoint]:
    """Resample points so adjacent points are spaced by geodesic distance."""
    mesh = _build_face_mesh_graph(face, spacing)
    if mesh is None:
        return points

    nodes, adjacency = mesh
    if not nodes:
        return points

    vertex_ids = _map_points_to_vertices(points, nodes)
    if not any(v is not None for v in vertex_ids):
        return points

    selected: List[GeneratedPoint] = []
    i = 0
    while i < len(points):
        if vertex_ids[i] is None:
            i += 1
            continue
        selected.append(points[i])
        last_vertex = vertex_ids[i]
        break

    if not selected or last_vertex is None:
        return points

    i += 1
    while i < len(points):
        dist = _dijkstra(adjacency, last_vertex)
        best_i = None
        best_diff = None
        best_dist = None

        while i < len(points):
            v_idx = vertex_ids[i]
            if v_idx is None:
                i += 1
                continue
            d = dist[v_idx]
            if d == float("inf"):
                i += 1
                continue
            diff = abs(d - spacing)
            if best_diff is None or diff < best_diff:
                best_diff = diff
                best_i = i
                best_dist = d
            if d >= spacing:
                break
            i += 1

        if best_i is None:
            break

        selected.append(points[best_i])
        last_vertex = vertex_ids[best_i]
        i = best_i + 1

    return selected


def _sample_points_on_section(
    face: TopoDS_Face, plane: gp_Pln, spacing: float
) -> List[gp_Pnt]:
    """Sample points along all intersection curves of face and plane."""
    plane_face = BRepBuilderAPI_MakeFace(plane).Face()
    section = BRepAlgoAPI_Section(face, plane_face, False)
    section.Approximation(True)
    section.Build()
    if not section.IsDone():
        return []

    edges: List[tuple[float, object, float, float]] = []
    exp = TopExp_Explorer(section.Shape(), TopAbs_EDGE)
    while exp.More():
        edge = topods.Edge(exp.Current())
        curve, u1, u2 = BRep_Tool.Curve(edge)
        if curve is None:
            exp.Next()
            continue
        adaptor = GeomAdaptor_Curve(curve, u1, u2)
        try:
            length = GCPnts_AbscissaPoint.Length(adaptor)
        except Exception:
            length = 0.0
        if length > 0:
            edges.append((length, curve, u1, u2))
        exp.Next()

    if not edges:
        return []

    pts: List[gp_Pnt] = []
    seen = set()
    for length, curve, u1, u2 in edges:
        for p in _sample_curve_uniform(curve, u1, u2, length, spacing):
            key = (round(p.X(), 6), round(p.Y(), 6), round(p.Z(), 6))
            if key in seen:
                continue
            seen.add(key)
            pts.append(p)
    return pts


def _sample_curve_uniform(
    curve, u1: float, u2: float, length: float, spacing: float
) -> List[gp_Pnt]:
    """Uniform abscissa sampling on a single curve."""
    adaptor = GeomAdaptor_Curve(curve, u1, u2)

    ua = None
    try:
        ua = GCPnts_UniformAbscissa(adaptor, spacing, u1, u2)
    except Exception:
        try:
            ua = GCPnts_UniformAbscissa(adaptor, spacing)
        except Exception:
            ua = None

    if ua is None or not ua.IsDone():
        n_pts = max(2, int(length / spacing) + 1)
        try:
            ua = GCPnts_UniformAbscissa(adaptor, n_pts, u1, u2)
        except Exception:
            ua = None

    if ua is None or not ua.IsDone():
        return []

    pts: List[gp_Pnt] = []
    for i in range(1, ua.NbPoints() + 1):
        param = ua.Parameter(i)
        pts.append(curve.Value(param))
    return pts


def _build_face_mesh_graph(
    face: TopoDS_Face, spacing: float
) -> Tuple[List[gp_Pnt], List[List[Tuple[int, float]]]] | None:
    """Build a mesh graph (nodes + adjacency) for geodesic distances."""
    deflection = max(spacing * 0.2, 0.05)
    BRepMesh_IncrementalMesh(face, deflection, False, 0.35, True)

    loc = TopLoc_Location()
    triangulation = BRep_Tool.Triangulation(face, loc)
    if isinstance(triangulation, tuple):
        triangulation, loc = triangulation
    if triangulation is None:
        return None

    n_nodes = triangulation.NbNodes()
    if n_nodes <= 0:
        return None

    trsf = loc.Transformation()
    nodes: List[gp_Pnt] = []
    for i in range(1, n_nodes + 1):
        p = triangulation.Node(i)
        try:
            p = p.Transformed(trsf)
        except Exception:
            pass
        nodes.append(p)

    edges: dict[tuple[int, int], float] = {}
    n_tris = triangulation.NbTriangles()
    for i in range(1, n_tris + 1):
        tri = triangulation.Triangle(i)
        n1, n2, n3 = tri.Get()
        for a, b in ((n1, n2), (n2, n3), (n3, n1)):
            a0, b0 = a - 1, b - 1
            if a0 < 0 or b0 < 0 or a0 >= n_nodes or b0 >= n_nodes:
                continue
            key = (a0, b0) if a0 < b0 else (b0, a0)
            dist = nodes[a0].Distance(nodes[b0])
            if key not in edges or dist < edges[key]:
                edges[key] = dist

    adjacency: List[List[Tuple[int, float]]] = [[] for _ in range(n_nodes)]
    for (a0, b0), dist in edges.items():
        adjacency[a0].append((b0, dist))
        adjacency[b0].append((a0, dist))

    return nodes, adjacency


def _sort_points_by_axis(points: List[GeneratedPoint], axis: str) -> List[GeneratedPoint]:
    """Sort points by axis coordinate, then secondary axes for stability."""
    axis = axis.upper()
    if axis == "X":
        return sorted(points, key=lambda p: (p.position[0], p.position[1], p.position[2]))
    if axis == "Y":
        return sorted(points, key=lambda p: (p.position[1], p.position[0], p.position[2]))
    return sorted(points, key=lambda p: (p.position[2], p.position[0], p.position[1]))


def _fallback_points_from_mesh(
    face: TopoDS_Face, face_id: int, spacing: float
) -> List[GeneratedPoint]:
    """Fallback: sample mesh vertices and filter by geodesic spacing."""
    mesh = _build_face_mesh_graph(face, spacing)
    if mesh is None:
        return []
    nodes, _adj = mesh
    surface = BRep_Tool.Surface(face)
    points: List[GeneratedPoint] = []
    for p in nodes:
        normal = _normal_at_point(face, surface, p)
        points.append(
            GeneratedPoint(
                position=(p.X(), p.Y(), p.Z()),
                normal=normal,
                face_id=face_id,
            )
        )
    return _filter_points_geodesic(face, points, spacing)


def _map_points_to_vertices(
    points: List[GeneratedPoint], nodes: List[gp_Pnt]
) -> List[int | None]:
    """Map each point to the nearest mesh vertex index."""
    result: List[int | None] = []
    for pt in points:
        p = gp_Pnt(pt.position[0], pt.position[1], pt.position[2])
        best_idx = None
        best_dist = None
        for i, node in enumerate(nodes):
            d = p.Distance(node)
            if best_dist is None or d < best_dist:
                best_dist = d
                best_idx = i
        result.append(best_idx)
    return result


def _dijkstra(adjacency: List[List[Tuple[int, float]]], start: int) -> List[float]:
    """Dijkstra shortest paths on a mesh adjacency graph."""
    n = len(adjacency)
    dist = [float("inf")] * n
    dist[start] = 0.0
    heap: List[tuple[float, int]] = [(0.0, start)]

    while heap:
        d, u = heapq.heappop(heap)
        if d != dist[u]:
            continue
        for v, w in adjacency[u]:
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                heapq.heappush(heap, (nd, v))
    return dist


def _normal_at_point(face: TopoDS_Face, surface, pnt: gp_Pnt) -> Tuple[float, float, float]:
    """Compute face normal at a given point."""
    proj = GeomAPI_ProjectPointOnSurf(pnt, surface)
    u, v = proj.LowerDistanceParameters()
    props = GeomLProp_SLProps(surface, u, v, 1, 1.0e-6)

    if not props.IsNormalDefined():
        return (0.0, 0.0, 0.0)

    n = props.Normal()
    if face.Orientation() == TopAbs_REVERSED:
        n.Reverse()

    return (n.X(), n.Y(), n.Z())


def _frange(start: float, stop: float, step: float) -> Iterable[float]:
    """Inclusive float range."""
    if step <= 0:
        raise ValueError("step must be positive")

    if start > stop:
        start, stop = stop, start

    count = int(math.floor((stop - start) / step))
    for i in range(count + 1):
        yield start + i * step
