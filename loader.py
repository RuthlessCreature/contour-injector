from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import Dict, List, Optional

from OCC.Core.IFSelect import IFSelect_RetDone
from OCC.Core.STEPControl import STEPControl_Reader
from OCC.Core.TopAbs import TopAbs_FACE
from OCC.Core.TopExp import TopExp_Explorer
from OCC.Core.TopoDS import TopoDS_Face, TopoDS_Shape, topods


class BaseModelLoader(ABC):
    """Abstract loader interface for different CAD formats."""

    def __init__(self) -> None:
        self._shape: Optional[TopoDS_Shape] = None
        self._faces: List[TopoDS_Face] = []
        self._face_id_map: Dict[int, int] = {}
        self._metadata: Dict[str, object] = {}

    @abstractmethod
    def load(self, file_path: str) -> TopoDS_Shape:
        """Load model file and return TopoDS_Shape."""
        raise NotImplementedError

    @abstractmethod
    def get_faces(self) -> List[TopoDS_Face]:
        """Return all faces from the loaded model."""
        raise NotImplementedError

    @abstractmethod
    def get_metadata(self) -> Dict[str, object]:
        """Return metadata for the loaded model."""
        raise NotImplementedError

    def get_face_id(self, face: TopoDS_Face) -> Optional[int]:
        """Return stable face_id for a given face, or None if not found."""
        key = self._face_key(face)
        if key is not None and key in self._face_id_map:
            return self._face_id_map[key]
        for idx, f in enumerate(self._faces):
            if f.IsSame(face):
                key_f = self._face_key(f)
                if key_f is not None:
                    self._face_id_map[key_f] = idx
                if key is not None:
                    self._face_id_map[key] = idx
                return idx
        return None

    @property
    def shape(self) -> Optional[TopoDS_Shape]:
        """Return the loaded shape."""
        return self._shape

    def _build_face_cache(self) -> None:
        """Enumerate faces and build id mapping."""
        if self._shape is None:
            self._faces = []
            self._face_id_map = {}
            return

        self._faces = []
        self._face_id_map = {}
        explorer = TopExp_Explorer(self._shape, TopAbs_FACE)
        face_id = 0
        while explorer.More():
            face = topods.Face(explorer.Current())
            self._faces.append(face)
            key = self._face_key(face)
            if key is not None:
                self._face_id_map[key] = face_id
            face_id += 1
            explorer.Next()

    @staticmethod
    def _face_key(face: TopoDS_Face) -> Optional[int]:
        """Return a hash-like key for a face, if available."""
        if hasattr(face, "HashCode"):
            try:
                return face.HashCode(1_000_000)
            except Exception:
                return None
        try:
            return hash(face)
        except Exception:
            try:
                return hash(face.TShape())
            except Exception:
                return None


class StepLoader(BaseModelLoader):
    """STEP/STP loader implementation."""

    def load(self, file_path: str) -> TopoDS_Shape:
        """Load STEP/STP file."""
        reader = STEPControl_Reader()
        status = reader.ReadFile(file_path)
        if status != IFSelect_RetDone:
            raise RuntimeError(f"Failed to read STEP file: {file_path}")

        reader.TransferRoots()
        shape = reader.OneShape()

        self._shape = shape
        self._build_face_cache()
        self._metadata = {
            "source_file": os.path.basename(file_path),
            "format": "STEP",
            "face_count": len(self._faces),
        }
        return shape

    def get_faces(self) -> List[TopoDS_Face]:
        """Return faces loaded from STEP."""
        return list(self._faces)

    def get_metadata(self) -> Dict[str, object]:
        """Return STEP metadata."""
        return dict(self._metadata)


class IgesLoader(BaseModelLoader):
    """IGES loader placeholder."""

    def load(self, file_path: str) -> TopoDS_Shape:
        """IGES loading is reserved for future extension."""
        raise NotImplementedError("IGES loader is a placeholder for future use.")

    def get_faces(self) -> List[TopoDS_Face]:
        """Return faces for IGES (placeholder)."""
        return []

    def get_metadata(self) -> Dict[str, object]:
        """Return IGES metadata (placeholder)."""
        return {}


class StlLoader(BaseModelLoader):
    """STL loader placeholder."""

    def load(self, file_path: str) -> TopoDS_Shape:
        """STL loading is reserved for future extension."""
        raise NotImplementedError("STL loader is a placeholder for future use.")

    def get_faces(self) -> List[TopoDS_Face]:
        """Return faces for STL (placeholder)."""
        return []

    def get_metadata(self) -> Dict[str, object]:
        """Return STL metadata (placeholder)."""
        return {}


def create_loader(file_path: str) -> BaseModelLoader:
    """Factory for loader based on file extension."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext in (".step", ".stp"):
        return StepLoader()
    if ext in (".iges", ".igs"):
        return IgesLoader()
    if ext == ".stl":
        return StlLoader()
    raise ValueError(f"Unsupported file format: {ext}")
