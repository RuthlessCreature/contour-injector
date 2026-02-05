from __future__ import annotations

import os
from typing import List, Tuple
from functools import partial

try:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import (
        QApplication,
        QAbstractItemView,
        QFileDialog,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QMainWindow,
        QPushButton,
        QSizePolicy,
        QSpinBox,
        QDoubleSpinBox,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
        QComboBox,
        QMessageBox,
    )
except Exception:  # pragma: no cover - fallback for PyQt5
    from PyQt5.QtCore import Qt, QTimer
    from PyQt5.QtWidgets import (
        QApplication,
        QAbstractItemView,
        QFileDialog,
        QHBoxLayout,
        QHeaderView,
        QLabel,
        QMainWindow,
        QPushButton,
        QSizePolicy,
        QSpinBox,
        QDoubleSpinBox,
        QTableWidget,
        QTableWidgetItem,
        QVBoxLayout,
        QWidget,
        QComboBox,
        QMessageBox,
    )

from exporter import export_points_to_json, export_points_to_pcd, order_points_for_export
from face_manager import FaceManager
from loader import BaseModelLoader, create_loader
from point_generator import FacePointSpec, generate_points_for_faces
from viewer import Viewer3D


class MainWindow(QMainWindow):
    """Main application window."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Face Selection & Point Generator")

        self._loader: BaseModelLoader | None = None
        self._source_file: str = ""

        self._load_btn = QPushButton("Load STEP")
        self._export_btn = QPushButton("Export JSON")
        self._export_pcd_btn = QPushButton("Export PCD")
        self._export_btn.setEnabled(False)
        self._export_pcd_btn.setEnabled(False)

        self._global_axis_box = QComboBox()
        self._global_axis_box.addItems(["X", "Y", "Z"])
        self._global_axis_box.setCurrentText("Y")
        self._global_spacing_box = QDoubleSpinBox()
        self._global_spacing_box.setRange(0.1, 1000.0)
        self._global_spacing_box.setDecimals(2)
        self._global_spacing_box.setValue(0.5)
        self._apply_global_btn = QPushButton("Apply Global")

        self._start_axis_box = QComboBox()
        self._start_axis_box.addItems(["X", "Y", "Z"])
        self._start_axis_box.setCurrentText("Y")

        self._point_size_box = QDoubleSpinBox()
        self._point_size_box.setRange(0.1, 50.0)
        self._point_size_box.setDecimals(2)
        self._point_size_box.setValue(1.0)

        self._play_btn = QPushButton("Play")
        self._stop_btn = QPushButton("Stop")
        self._stop_btn.setEnabled(False)
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(50)
        self._play_timer.timeout.connect(self._on_play_step)
        self._play_points: List[Tuple[float, float, float]] = []
        self._play_index = 0

        self._face_table = QTableWidget(0, 5)
        self._face_table.setHorizontalHeaderLabels(
            ["Order", "Face ID", "Axis", "Spacing", "Delete"]
        )
        self._face_table.verticalHeader().setVisible(False)
        self._face_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self._face_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._face_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self._face_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self._face_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self._face_table.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self._face_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        self._face_table.horizontalHeader().setSectionResizeMode(
            4, QHeaderView.ResizeMode.ResizeToContents
        )

        self._move_up_btn = QPushButton("Move Up")
        self._move_down_btn = QPushButton("Move Down")

        self._viewer = Viewer3D(self)
        self._viewer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._face_manager = FaceManager(
            on_highlight=self._viewer.highlight_face,
            on_unhighlight=self._viewer.unhighlight_face,
        )
        self._viewer.set_selection_changed_callback(self._on_selection_changed)

        self._build_layout()
        self._bind_events()

    def _build_layout(self) -> None:
        """Build UI layout."""
        root = QWidget(self)
        self.setCentralWidget(root)

        top = QHBoxLayout()
        top.addWidget(self._load_btn)
        top.addWidget(self._export_btn)
        top.addWidget(self._export_pcd_btn)

        left = QVBoxLayout()
        left.addWidget(QLabel("Selected Faces"))
        left.addWidget(self._face_table, 1)
        left_btns = QHBoxLayout()
        left_btns.addWidget(self._move_up_btn)
        left_btns.addWidget(self._move_down_btn)
        left.addLayout(left_btns)
        global_box = QHBoxLayout()
        global_box.addWidget(QLabel("Global Axis"))
        global_box.addWidget(self._global_axis_box)
        global_box.addWidget(QLabel("Global Spacing"))
        global_box.addWidget(self._global_spacing_box)
        left.addLayout(global_box)
        left.addWidget(self._apply_global_btn)
        start_box = QHBoxLayout()
        start_box.addWidget(QLabel("Start Axis"))
        start_box.addWidget(self._start_axis_box)
        left.addLayout(start_box)
        size_box = QHBoxLayout()
        size_box.addWidget(QLabel("Point Radius (mm)"))
        size_box.addWidget(self._point_size_box)
        left.addLayout(size_box)
        anim_box = QHBoxLayout()
        anim_box.addWidget(self._play_btn)
        anim_box.addWidget(self._stop_btn)
        left.addLayout(anim_box)
        left_widget = QWidget(self)
        left_widget.setLayout(left)
        left_widget.setMinimumWidth(260)

        body = QHBoxLayout()
        body.addWidget(left_widget)
        body.addWidget(self._viewer, 1)

        layout = QVBoxLayout()
        layout.addLayout(top)
        layout.addLayout(body, 1)

        root.setLayout(layout)

    def _bind_events(self) -> None:
        """Bind UI events."""
        self._load_btn.clicked.connect(self._on_load)
        self._export_btn.clicked.connect(self._on_export)
        self._export_pcd_btn.clicked.connect(self._on_export_pcd)
        self._move_up_btn.clicked.connect(partial(self._move_selected_face, -1))
        self._move_down_btn.clicked.connect(partial(self._move_selected_face, 1))
        self._face_table.itemSelectionChanged.connect(self._on_face_row_selected)
        self._apply_global_btn.clicked.connect(self._apply_global_settings)
        self._point_size_box.valueChanged.connect(self._on_point_size_changed)
        self._play_btn.clicked.connect(self._start_animation)
        self._stop_btn.clicked.connect(self._stop_animation)

    def _on_load(self) -> None:
        """Load STEP file."""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Open STEP File", "", "STEP Files (*.step *.stp)"
        )
        if not file_path:
            return

        loader = create_loader(file_path)
        shape = loader.load(file_path)
        self._loader = loader
        self._source_file = os.path.basename(file_path)

        self._viewer.display_shape(shape)
        self._viewer.force_resize()
        self._face_manager.clear()
        self._refresh_face_table()
        self._viewer.clear_points()
        self._update_active_face_highlight()
        self._export_btn.setEnabled(False)
        self._export_pcd_btn.setEnabled(False)
        self._stop_animation(restore_preview=False)
        self._viewer.set_point_size(float(self._point_size_box.value()))

    def _on_selection_changed(self, faces: List) -> None:
        """Add newly selected faces into the persistent list."""
        if self._loader is None:
            return
        added_id = None
        for face in faces:
            face_id = self._loader.get_face_id(face)
            if face_id is None:
                continue
            if self._face_manager.add(face_id, face):
                added_id = face_id
        if added_id is not None:
            self._refresh_face_table(select_face_id=added_id)
            self._refresh_points_preview()
            self._update_active_face_highlight()
        self._export_btn.setEnabled(len(self._face_manager) > 0)
        self._export_pcd_btn.setEnabled(len(self._face_manager) > 0)

    def _on_export(self) -> None:
        """Generate points and export JSON."""
        if self._loader is None:
            QMessageBox.warning(self, "No model", "Please load a STEP model first.")
            return

        face_specs = self._build_face_specs()
        faces = [(spec.face_id, spec.face) for spec in face_specs]
        if not faces:
            QMessageBox.warning(self, "No faces", "Please select at least one face.")
            return

        points = generate_points_for_faces(face_specs)
        axis_map = {spec.face_id: spec.axis for spec in face_specs}

        save_path, _ = QFileDialog.getSaveFileName(
            self, "Save JSON", "", "JSON Files (*.json)"
        )
        if not save_path:
            return

        export_points_to_json(
            save_path,
            points=points,
            face_order=self._face_manager.selected_face_ids(),
            axis_map=axis_map,
            start_axis=self._start_axis_box.currentText(),
        )
        QMessageBox.information(self, "Exported", f"Saved to: {save_path}")

    def _on_export_pcd(self) -> None:
        """Generate points and export PCD."""
        if self._loader is None:
            QMessageBox.warning(self, "No model", "Please load a STEP model first.")
            return

        face_specs = self._build_face_specs()
        if not face_specs:
            QMessageBox.warning(self, "No faces", "Please select at least one face.")
            return

        points = generate_points_for_faces(face_specs)
        axis_map = {spec.face_id: spec.axis for spec in face_specs}

        save_path, _ = QFileDialog.getSaveFileName(
            self, "Save PCD", "", "Point Cloud (*.pcd)"
        )
        if not save_path:
            return

        export_points_to_pcd(
            save_path,
            points=points,
            face_order=self._face_manager.selected_face_ids(),
            axis_map=axis_map,
            start_axis=self._start_axis_box.currentText(),
        )
        QMessageBox.information(self, "Exported", f"Saved to: {save_path}")

    def _refresh_face_table(self, select_face_id: int | None = None) -> None:
        """Rebuild face table based on current selection."""
        selected_face_id = None
        current_row = self._face_table.currentRow()
        if current_row >= 0:
            item = self._face_table.item(current_row, 0)
            if item is not None:
                selected_face_id = item.data(Qt.UserRole)

        self._face_table.setRowCount(0)
        rows = self._face_manager.ordered_face_settings()
        for row_idx, (face_id, _face, settings) in enumerate(rows):
            self._face_table.insertRow(row_idx)

            order_item = QTableWidgetItem(str(row_idx))
            order_item.setData(Qt.UserRole, face_id)
            face_item = QTableWidgetItem(str(face_id))

            self._face_table.setItem(row_idx, 0, order_item)
            self._face_table.setItem(row_idx, 1, face_item)

            axis_box = QComboBox()
            axis_box.addItems(["X", "Y", "Z"])
            axis_box.setCurrentText(settings.axis.upper())
            axis_box.currentTextChanged.connect(
                partial(self._on_face_axis_changed, face_id)
            )
            self._face_table.setCellWidget(row_idx, 2, axis_box)

            spacing_box = QDoubleSpinBox()
            spacing_box.setRange(0.1, 1000.0)
            spacing_box.setDecimals(2)
            spacing_box.setValue(float(settings.spacing))
            spacing_box.valueChanged.connect(
                partial(self._on_face_spacing_changed, face_id)
            )
            self._face_table.setCellWidget(row_idx, 3, spacing_box)

            delete_btn = QPushButton("Delete")
            delete_btn.clicked.connect(partial(self._remove_face, face_id))
            self._face_table.setCellWidget(row_idx, 4, delete_btn)

        if select_face_id is not None:
            selected_face_id = select_face_id

        if selected_face_id is not None:
            for row_idx in range(self._face_table.rowCount()):
                item = self._face_table.item(row_idx, 0)
                if item is not None and item.data(Qt.UserRole) == selected_face_id:
                    self._face_table.selectRow(row_idx)
                    break
        elif self._face_table.rowCount() > 0:
            self._face_table.selectRow(0)
        self._update_active_face_highlight()
        has_faces = len(self._face_manager) > 0
        self._export_btn.setEnabled(has_faces)
        self._export_pcd_btn.setEnabled(has_faces)

    def _on_face_axis_changed(self, face_id: int, axis: str) -> None:
        """Update axis for a specific face."""
        self._face_manager.set_settings(face_id, axis=axis)
        self._refresh_points_preview()

    def _on_face_spacing_changed(self, face_id: int, spacing: float) -> None:
        """Update spacing for a specific face."""
        self._face_manager.set_settings(face_id, spacing=float(spacing))
        self._refresh_points_preview()

    def _move_selected_face(self, delta: int) -> None:
        """Move selected face up or down in the order."""
        row = self._face_table.currentRow()
        if row < 0:
            return
        order = self._face_manager.selected_face_ids()
        if row + delta < 0 or row + delta >= len(order):
            return
        order[row], order[row + delta] = order[row + delta], order[row]
        self._face_manager.set_order(order)
        self._refresh_face_table()
        self._face_table.selectRow(row + delta)
        self._refresh_points_preview()
        self._update_active_face_highlight()

    def _build_face_specs(self) -> List[FacePointSpec]:
        """Build face specs for point generation."""
        specs: List[FacePointSpec] = []
        for face_id, face, settings in self._face_manager.ordered_face_settings():
            specs.append(
                FacePointSpec(
                    face_id=face_id,
                    face=face,
                    axis=settings.axis,
                    spacing=settings.spacing,
                )
            )
        return specs

    def _remove_face(self, face_id: int) -> None:
        """Remove a face from the persistent list."""
        if self._face_manager.remove(face_id):
            self._refresh_face_table()
            self._refresh_points_preview()
            self._update_active_face_highlight()

    def _on_face_row_selected(self) -> None:
        """Update highlight when row selection changes."""
        self._update_active_face_highlight()

    def _update_active_face_highlight(self) -> None:
        """Highlight the active row face in blue, others in yellow."""
        faces = self._face_manager.selected_faces()
        for sf in faces:
            self._viewer.set_face_highlight_color(sf.face, "yellow")

        row = self._face_table.currentRow()
        if row < 0:
            return
        item = self._face_table.item(row, 0)
        if item is None:
            return
        face_id = item.data(Qt.UserRole)
        face = self._face_manager.get_face(face_id)
        if face is not None:
            self._viewer.set_face_highlight_color(face, "blue")

    def _refresh_points_preview(self) -> None:
        """Generate and display preview points."""
        if self._play_timer.isActive():
            return
        specs = self._build_face_specs()
        if not specs:
            self._viewer.clear_points()
            return
        points = generate_points_for_faces(specs)
        positions = [p.position for p in points]
        self._viewer.display_points(positions)

    def _apply_global_settings(self) -> None:
        """Apply global axis/spacing to all selected faces once."""
        axis = self._global_axis_box.currentText()
        spacing = float(self._global_spacing_box.value())
        for face_id in self._face_manager.selected_face_ids():
            self._face_manager.set_settings(face_id, axis=axis, spacing=spacing)
        self._refresh_face_table()
        self._refresh_points_preview()

    def _on_point_size_changed(self, value: float) -> None:
        """Update preview point size."""
        self._viewer.set_point_size(float(value))

    def _start_animation(self) -> None:
        """Start contour playback animation."""
        specs = self._build_face_specs()
        if not specs:
            return
        points = generate_points_for_faces(specs)
        axis_map = {spec.face_id: spec.axis for spec in specs}
        ordered = order_points_for_export(
            points,
            face_order=self._face_manager.selected_face_ids(),
            axis_map=axis_map,
            start_axis=self._start_axis_box.currentText(),
        )
        self._play_points = [p.position for p in ordered]
        if not self._play_points:
            return
        self._play_index = 1
        self._play_btn.setEnabled(False)
        self._stop_btn.setEnabled(True)
        self._play_timer.start()
        self._viewer.clear_points()
        self._viewer.display_animation_points(self._play_points[:1])

    def _on_play_step(self) -> None:
        """Play one animation step."""
        if not self._play_points:
            self._stop_animation()
            return
        if self._play_index >= len(self._play_points):
            self._stop_animation(restore_preview=True)
            return
        self._play_index += 1
        self._viewer.display_animation_points(self._play_points[: self._play_index])

    def _stop_animation(self, checked: bool = False, restore_preview: bool = True) -> None:
        """Stop contour playback animation."""
        if self._play_timer.isActive():
            self._play_timer.stop()
        self._play_btn.setEnabled(True)
        self._stop_btn.setEnabled(False)
        self._viewer.clear_animation_points()
        if restore_preview:
            self._refresh_points_preview()
        self._play_points = []
        self._play_index = 0


def main() -> None:
    """Application entry point."""
    app = QApplication([])
    win = MainWindow()
    win.resize(1200, 800)
    win.show()
    app.exec()


if __name__ == "__main__":
    main()
