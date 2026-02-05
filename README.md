# EJECTOR - Face Selection & Point Generator (MVP)

Industrial-style MVP for selecting faces on a STEP model and generating contour points with geodesic spacing.

## Features
- Load STEP/STP models.
- 3D viewer with rotate/pan/zoom and double-click Fit All.
- Face selection: click, Ctrl+click multi-select, Shift+drag rubber-band selection.
- Persistent face list with per-face axis and spacing.
- Global axis/spacing apply (one-click for all selected faces).
- Start axis for ordering (X/Y/Z, max coordinate point as start).
- Preview points as red spheres (size adjustable in mm).
- Playback animation of contour points in order.
- Export JSON (contour + centroid) and PCD (with centroid).

## Requirements
- Windows
- Python 3.10+ (recommended 3.10)
- pythonocc-core (OpenCascade)
- PySide6
- numpy

## Installation (recommended)
Use conda for OpenCascade/Qt bindings on Windows.

```
conda create -n p310 python=3.10
conda activate p310
conda install -c conda-forge pythonocc-core pyside6 numpy
```

`pip install -r requirements.txt` may fail on Windows because `pythonocc-core` is not available on PyPI for win-64. Use conda as above.

## Run
```
python -m main
```

## Controls
- Left drag: rotate
- Middle drag: pan
- Wheel: zoom
- Double-click: Fit All
- Shift + drag: rubber-band select
- Ctrl + click: multi-select

## UI Notes
- Selected faces are persistent in the left list.
- Each face has its own axis/spacing and can be deleted or reordered.
- Point Radius (mm) controls preview sphere size.
- Start Axis controls the start point for path ordering (max coordinate on that axis).

## Export Formats
### JSON
```
{
  "contour": [
    {"x": 0.0, "y": 0.0, "z": 0.0, "id": 0}
  ],
  "centroid": {"x": 0.0, "y": 0.0, "z": 0.0}
}
```

### PCD
- ASCII PCD with fields: `x y z nx ny nz face_id order`
- Centroid is added as the last point with `face_id = -1` and `order = -1`
- A comment line is added: `# CENTROID cx cy cz`

## Default Settings
- Axis: Y
- Spacing: 0.5 mm

## Troubleshooting
- If Qt backend fails to load, ensure you use the conda `pyside6` package and do not mix PyQt5/PySide6 in the same env.
- If points are too small, increase "Point Radius (mm)".
