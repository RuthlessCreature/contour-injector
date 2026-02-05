from __future__ import annotations

from enum import Enum
from typing import Callable, List, Optional

from OCC.Core.AIS import AIS_Shape, AIS_Trihedron
from OCC.Core.BRep import BRep_Builder
from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
from OCC.Core.Geom import Geom_Axis2Placement
from OCC.Core.Quantity import (
    Quantity_Color,
    Quantity_NOC_BLUE1,
    Quantity_NOC_RED,
    Quantity_NOC_YELLOW,
)
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_VERTEX
from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Face, TopoDS_Shape, topods
from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
from OCC.Display.backend import get_qt_modules, load_backend
import importlib

def _can_import_qt_modules(module_base: str) -> bool:
    """Check Qt module availability without triggering backend errors."""
    try:
        importlib.import_module(f"{module_base}.QtCore")
        importlib.import_module(f"{module_base}.QtGui")
        importlib.import_module(f"{module_base}.QtWidgets")
        importlib.import_module(f"{module_base}.QtOpenGL")
        return True
    except Exception:
        return False


_QT_BACKEND = None
_BACKEND_MODULES = (("pyside6", "PySide6"), ("pyqt5", "PyQt5"))
for _backend, _module in _BACKEND_MODULES:
    if not _can_import_qt_modules(_module):
        continue
    try:  # pragma: no cover - backend selection
        load_backend(_backend)
        _QT_BACKEND = _backend
        break
    except Exception:
        continue

if _QT_BACKEND is None:
    raise ImportError("Neither PySide6 nor PyQt5 backend could be loaded.")

QtCore, QtGui, QtWidgets, QtOpenGL = get_qt_modules()
QPoint = QtCore.QPoint
QRect = QtCore.QRect
Qt = QtCore.Qt
QRubberBand = QtWidgets.QRubberBand

from OCC.Display.qtDisplay import qtViewer3d


class SelectionMode(Enum):
    """Selection mode enumeration."""
    FACE = "face"
    EDGE = "edge"
    VERTEX = "vertex"


class Viewer3D(qtViewer3d):
    """3D viewer widget with industrial interaction and face selection."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setMinimumSize(400, 300)

        self._display = self._display  # keep attribute name explicit
        self._model_ais: List[AIS_Shape] = []
        self._highlighted: List[tuple[TopoDS_Face, AIS_Shape]] = []
        self._points_ais: Optional[AIS_Shape] = None
        self._anim_ais: Optional[AIS_Shape] = None
        self._point_size = 1.0
        self._last_points: List[tuple[float, float, float]] = []
        self._last_anim_points: List[tuple[float, float, float]] = []

        self._selection_mode = SelectionMode.FACE
        self._on_selection_changed: Optional[Callable[[List[TopoDS_Face]], None]] = None

        self._rubber_band = QRubberBand(QRubberBand.Rectangle, self)
        self._rb_origin = QPoint()
        self._rb_active = False
        self._click_origin = QPoint()
        self._mouse_moved = False
        self._click_tolerance = 3

        self._axes_displayed = False

    def resizeEvent(self, event) -> None:
        """Ensure OCC view matches widget size."""
        try:
            if self._display is not None:
                self._display.View.MustBeResized()
        except Exception:
            pass
        super().resizeEvent(event)

    def showEvent(self, event) -> None:
        """Resize OCC view when widget is shown."""
        try:
            self._ensure_init()
            if self._display is not None:
                self._display.View.MustBeResized()
        except Exception:
            pass
        self._schedule_resize()
        super().showEvent(event)

    def _ensure_init(self) -> None:
        """Initialize OCC driver when widget has a valid window handle."""
        if not getattr(self, "_inited", False):
            self.InitDriver()
            if not self._axes_displayed:
                self._display_world_axes()
                self._axes_displayed = True
            self.enable_face_selection()

    def set_selection_changed_callback(
        self, callback: Optional[Callable[[List[TopoDS_Face]], None]]
    ) -> None:
        """Set callback for selection changes."""
        self._on_selection_changed = callback

    def display_shape(self, shape: TopoDS_Shape, update: bool = True) -> None:
        """Display a single shape."""
        self._ensure_init()
        self._display.EraseAll()
        self._model_ais = []
        self._points_ais = None
        self._axes_displayed = False
        ais = self._display.DisplayShape(shape, update=False)
        if isinstance(ais, list):
            self._model_ais = ais
        else:
            self._model_ais = [ais]
        if not self._axes_displayed:
            self._display_world_axes()
            self._axes_displayed = True
        self.set_selection_mode(self._selection_mode)
        self._schedule_resize()
        if update:
            self._display.FitAll()

    def display_shapes(self, shapes: List[TopoDS_Shape], update: bool = True) -> None:
        """Display multiple shapes (reserved for future expansion)."""
        self._ensure_init()
        self._display.EraseAll()
        self._model_ais = []
        self._points_ais = None
        self._axes_displayed = False
        for shape in shapes:
            ais = self._display.DisplayShape(shape, update=False)
            if isinstance(ais, list):
                self._model_ais.extend(ais)
            else:
                self._model_ais.append(ais)
        if not self._axes_displayed:
            self._display_world_axes()
            self._axes_displayed = True
        self.set_selection_mode(self._selection_mode)
        self._schedule_resize()
        if update:
            self._display.FitAll()

    def clear(self) -> None:
        """Clear the viewer."""
        self._display.EraseAll()
        self._model_ais = []
        self._highlighted.clear()
        self._points_ais = None
        self._axes_displayed = False

    def fit_all(self) -> None:
        """Fit all displayed objects."""
        self._display.FitAll()

    def force_resize(self) -> None:
        """Force OCC view resize and repaint."""
        try:
            if self._display is not None:
                self._display.View.MustBeResized()
                self._display.Repaint()
        except Exception:
            pass

    def _schedule_resize(self) -> None:
        """Schedule a resize after layout is settled."""
        QtCore.QTimer.singleShot(0, self.force_resize)
        QtCore.QTimer.singleShot(100, self.force_resize)

    def view_front(self) -> None:
        """Set front view."""
        self._display.View_Front()

    def view_top(self) -> None:
        """Set top view."""
        self._display.View_Top()

    def view_side(self) -> None:
        """Set side view."""
        self._display.View_Right()

    def set_projection_perspective(self) -> None:
        """Set perspective projection (reserved)."""
        # reserved for future expansion
        pass

    def set_projection_orthographic(self) -> None:
        """Set orthographic projection (reserved)."""
        # reserved for future expansion
        pass

    def set_selection_mode(self, mode: SelectionMode) -> None:
        """Set selection mode and activate context."""
        self._selection_mode = mode
        ctx = self._display.Context
        ctx.Deactivate()
        if not self._model_ais:
            return

        if mode == SelectionMode.FACE:
            for ais in self._model_ais:
                ctx.Activate(ais, TopAbs_FACE)
        elif mode == SelectionMode.EDGE:
            for ais in self._model_ais:
                ctx.Activate(ais, TopAbs_EDGE)
        elif mode == SelectionMode.VERTEX:
            for ais in self._model_ais:
                ctx.Activate(ais, TopAbs_VERTEX)

    def enable_face_selection(self) -> None:
        """Enable face selection mode."""
        self.set_selection_mode(SelectionMode.FACE)

    def highlight_face(self, face: TopoDS_Face) -> None:
        """Highlight a face using a temporary AIS object."""
        if self._find_highlight_index(face) is not None:
            self.set_face_highlight_color(face, "yellow")
            return
        ais_face = AIS_Shape(face)
        ctx = self._display.Context
        ctx.Display(ais_face, False)
        ctx.SetColor(ais_face, Quantity_Color(Quantity_NOC_YELLOW), False)
        ctx.SetTransparency(ais_face, 0.3, False)
        ctx.Deactivate(ais_face)
        self._highlighted.append((face, ais_face))
        ctx.UpdateCurrentViewer()

    def unhighlight_face(self, face: TopoDS_Face) -> None:
        """Remove highlight from a face."""
        idx = self._find_highlight_index(face)
        if idx is None:
            return
        _, ais_face = self._highlighted.pop(idx)
        ctx = self._display.Context
        ctx.Remove(ais_face, False)
        ctx.UpdateCurrentViewer()

    def set_face_highlight_color(self, face: TopoDS_Face, color: str) -> None:
        """Set highlight color for a face already in highlight list."""
        idx = self._find_highlight_index(face)
        if idx is None:
            return
        _, ais_face = self._highlighted[idx]
        ctx = self._display.Context
        ctx.SetColor(ais_face, Quantity_Color(self._resolve_color(color)), False)
        ctx.UpdateCurrentViewer()

    def clear_points(self) -> None:
        """Remove all preview points."""
        if self._points_ais is None:
            return
        ctx = self._display.Context
        ctx.Remove(self._points_ais, False)
        self._points_ais = None
        self._last_points = []
        ctx.UpdateCurrentViewer()

    def display_points(self, points: List[tuple[float, float, float]]) -> None:
        """Display generated points as spheres."""
        if not points:
            self.clear_points()
            return
        self._last_points = list(points)
        compound = self._build_point_compound(points)
        ctx = self._display.Context
        if self._points_ais is None:
            ais_points = AIS_Shape(compound)
            ctx.Display(ais_points, False)
            ctx.SetColor(ais_points, Quantity_Color(Quantity_NOC_RED), False)
            ctx.SetTransparency(ais_points, 0.0, False)
            ctx.Deactivate(ais_points)
            self._points_ais = ais_points
        else:
            self._points_ais.SetShape(compound)
            ctx.Redisplay(self._points_ais, False)
        ctx.UpdateCurrentViewer()

    def clear_animation_points(self) -> None:
        """Remove animation overlay points."""
        if self._anim_ais is None:
            return
        ctx = self._display.Context
        ctx.Remove(self._anim_ais, False)
        self._anim_ais = None
        self._last_anim_points = []
        ctx.UpdateCurrentViewer()

    def display_animation_points(self, points: List[tuple[float, float, float]]) -> None:
        """Display animation points as spheres (overlay)."""
        if not points:
            self.clear_animation_points()
            return
        self._last_anim_points = list(points)
        compound = self._build_point_compound(points)
        ctx = self._display.Context
        if self._anim_ais is None:
            ais_points = AIS_Shape(compound)
            ctx.Display(ais_points, False)
            ctx.SetColor(ais_points, Quantity_Color(Quantity_NOC_RED), False)
            ctx.SetTransparency(ais_points, 0.0, False)
            ctx.Deactivate(ais_points)
            self._anim_ais = ais_points
        else:
            self._anim_ais.SetShape(compound)
            ctx.Redisplay(self._anim_ais, False)
        ctx.UpdateCurrentViewer()

    def set_point_size(self, size: float) -> None:
        """Set preview point radius (mm) and refresh."""
        try:
            self._point_size = max(0.01, float(size))
        except Exception:
            return
        if self._last_points:
            self.display_points(self._last_points)
        if self._last_anim_points:
            self.display_animation_points(self._last_anim_points)

    def mousePressEvent(self, event) -> None:
        """Handle mouse press for rubber-band and selection."""
        self._click_origin = event.pos()
        self._mouse_moved = False

        if event.button() == Qt.LeftButton and event.modifiers() & Qt.ShiftModifier:
            self._rb_active = True
            self._rb_origin = event.pos()
            self._rubber_band.setGeometry(QRect(self._rb_origin, self._rb_origin))
            self._rubber_band.show()
            return

        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        """Handle mouse move."""
        if (event.pos() - self._click_origin).manhattanLength() > self._click_tolerance:
            self._mouse_moved = True

        if self._rb_active:
            rect = QRect(self._rb_origin, event.pos()).normalized()
            self._rubber_band.setGeometry(rect)
            return

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        """Handle mouse release for selection."""
        if self._rb_active:
            self._rubber_band.hide()
            self._rb_active = False
            rect = self._rubber_band.geometry()
            self._select_area(rect, ctrl=bool(event.modifiers() & Qt.ControlModifier))
            return

        if event.button() == Qt.LeftButton and not self._mouse_moved:
            self._select_single(event.pos(), ctrl=bool(event.modifiers() & Qt.ControlModifier))
            return

        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        """Fit all on double click."""
        if event.button() == Qt.LeftButton:
            self.fit_all()
            return
        super().mouseDoubleClickEvent(event)

    def _select_single(self, pos: QPoint, ctrl: bool) -> None:
        """Select a single entity at screen position."""
        if ctrl:
            self._display.ShiftSelect(pos.x(), pos.y())
        else:
            self._display.Select(pos.x(), pos.y())
        self._emit_selection()

    def _select_area(self, rect: QRect, ctrl: bool) -> None:
        """Select entities within a rectangle."""
        x1, y1, x2, y2 = rect.left(), rect.top(), rect.right(), rect.bottom()
        if ctrl:
            self._display.ShiftSelectArea(x1, y1, x2, y2)
        else:
            self._display.SelectArea(x1, y1, x2, y2)
        self._emit_selection()

    def _emit_selection(self) -> None:
        """Collect selected faces and emit callback."""
        faces = self._collect_selected_faces()
        if self._on_selection_changed:
            self._on_selection_changed(faces)

    def _collect_selected_faces(self) -> List[TopoDS_Face]:
        """Return currently selected faces from the context."""
        faces: List[TopoDS_Face] = []
        ctx = self._display.Context
        ctx.InitSelected()
        while ctx.MoreSelected():
            shp = ctx.SelectedShape()
            if shp.ShapeType() == TopAbs_FACE:
                faces.append(topods.Face(shp))
            ctx.NextSelected()
        return faces

    def _display_world_axes(self) -> None:
        """Display world coordinate trihedron."""
        axis = Geom_Axis2Placement(
            gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0), gp_Dir(1.0, 0.0, 0.0))
        )
        tri = AIS_Trihedron(axis)
        self._display.Context.Display(tri, False)
        self._display.Context.UpdateCurrentViewer()

    def _find_highlight_index(self, face: TopoDS_Face) -> int | None:
        """Find highlighted face index by TopoDS identity."""
        for idx, (f, _) in enumerate(self._highlighted):
            if f.IsSame(face):
                return idx
        return None

    def _build_point_compound(
        self, points: List[tuple[float, float, float]]
    ) -> TopoDS_Compound:
        """Build a compound of spheres for point display."""
        builder = BRep_Builder()
        compound = TopoDS_Compound()
        builder.MakeCompound(compound)
        radius = float(self._point_size)
        for x, y, z in points:
            sphere = BRepPrimAPI_MakeSphere(gp_Pnt(x, y, z), radius).Shape()
            builder.Add(compound, sphere)
        return compound

    @staticmethod
    def _resolve_color(color: str) -> int:
        """Resolve a color name to Quantity color."""
        name = color.lower()
        if name == "blue":
            return Quantity_NOC_BLUE1
        if name == "red":
            return Quantity_NOC_RED
        return Quantity_NOC_YELLOW
