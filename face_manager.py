from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from OCC.Core.TopoDS import TopoDS_Face


@dataclass(frozen=True)
class SelectedFace:
    """Selected face entry."""
    face_id: int
    face: TopoDS_Face


@dataclass(frozen=True)
class FaceSettings:
    """Per-face point generation settings."""
    axis: str
    spacing: float


class FaceManager:
    """Central manager for selected faces and highlight synchronization."""

    def __init__(
        self,
        on_highlight: Optional[Callable[[TopoDS_Face], None]] = None,
        on_unhighlight: Optional[Callable[[TopoDS_Face], None]] = None,
    ) -> None:
        self._faces: Dict[int, TopoDS_Face] = {}
        self._order: List[int] = []
        self._settings: Dict[int, FaceSettings] = {}
        self._default_axis = "Y"
        self._default_spacing = 0.5
        self._on_highlight = on_highlight
        self._on_unhighlight = on_unhighlight

    def set_callbacks(
        self,
        on_highlight: Optional[Callable[[TopoDS_Face], None]],
        on_unhighlight: Optional[Callable[[TopoDS_Face], None]],
    ) -> None:
        """Set highlight and unhighlight callbacks."""
        self._on_highlight = on_highlight
        self._on_unhighlight = on_unhighlight

    def add(self, face_id: int, face: TopoDS_Face) -> bool:
        """Add a face to selection. Returns True if added."""
        if face_id in self._faces:
            return False
        self._faces[face_id] = face
        if face_id not in self._settings:
            self._settings[face_id] = FaceSettings(
                axis=self._default_axis, spacing=self._default_spacing
            )
        self._order.append(face_id)
        if self._on_highlight:
            self._on_highlight(face)
        return True

    def remove(self, face_id: int) -> bool:
        """Remove a face from selection. Returns True if removed."""
        if face_id not in self._faces:
            return False
        face = self._faces.pop(face_id)
        self._settings.pop(face_id, None)
        self._order = [fid for fid in self._order if fid != face_id]
        if self._on_unhighlight:
            self._on_unhighlight(face)
        return True

    def clear(self) -> None:
        """Clear all selections."""
        if self._on_unhighlight:
            for fid in self._order:
                face = self._faces.get(fid)
                if face is not None:
                    self._on_unhighlight(face)
        self._faces.clear()
        self._settings.clear()
        self._order.clear()

    def sync_selection(self, ordered_faces: List[Tuple[int, TopoDS_Face]]) -> None:
        """Sync selection to match the given ordered list."""
        new_ids = [fid for fid, _ in ordered_faces]
        new_map = {fid: face for fid, face in ordered_faces}

        for fid in list(self._order):
            if fid not in new_map:
                if self._on_unhighlight:
                    face = self._faces.get(fid)
                    if face is not None:
                        self._on_unhighlight(face)
                self._faces.pop(fid, None)
                self._settings.pop(fid, None)

        for fid in new_ids:
            if fid not in self._faces:
                self._faces[fid] = new_map[fid]
                if fid not in self._settings:
                    self._settings[fid] = FaceSettings(
                        axis=self._default_axis, spacing=self._default_spacing
                    )
                if self._on_highlight:
                    self._on_highlight(new_map[fid])

        self._order = new_ids

    def is_selected(self, face_id: int) -> bool:
        """Return True if face_id is selected."""
        return face_id in self._faces

    def selected_faces(self) -> List[SelectedFace]:
        """Return selected faces in selection order."""
        return [SelectedFace(fid, self._faces[fid]) for fid in self._order]

    def selected_face_ids(self) -> List[int]:
        """Return selected face ids in order."""
        return list(self._order)

    def get_face(self, face_id: int) -> Optional[TopoDS_Face]:
        """Return face by id."""
        return self._faces.get(face_id)

    def set_defaults(self, axis: str, spacing: float) -> None:
        """Set defaults for new faces."""
        self._default_axis = axis.upper()
        self._default_spacing = float(spacing)

    def get_settings(self, face_id: int) -> Optional[FaceSettings]:
        """Get settings for a face."""
        return self._settings.get(face_id)

    def set_settings(
        self, face_id: int, axis: Optional[str] = None, spacing: Optional[float] = None
    ) -> None:
        """Update settings for a face."""
        current = self._settings.get(face_id)
        if current is None:
            current = FaceSettings(axis=self._default_axis, spacing=self._default_spacing)
        if axis is None:
            axis = current.axis
        if spacing is None:
            spacing = current.spacing
        self._settings[face_id] = FaceSettings(axis=axis.upper(), spacing=float(spacing))

    def ordered_face_settings(self) -> List[Tuple[int, TopoDS_Face, FaceSettings]]:
        """Return ordered list of (face_id, face, settings)."""
        result: List[Tuple[int, TopoDS_Face, FaceSettings]] = []
        for fid in self._order:
            face = self._faces.get(fid)
            settings = self._settings.get(fid)
            if face is not None and settings is not None:
                result.append((fid, face, settings))
        return result

    def set_order(self, new_order: List[int]) -> None:
        """Set new selection order."""
        self._order = [fid for fid in new_order if fid in self._faces]

    def __len__(self) -> int:
        """Return count of selected faces."""
        return len(self._order)
