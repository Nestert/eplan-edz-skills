# FreeCAD Single-Object STEP Reference

Source basis: `STP_SINGLE_OBJECT_INSTRUCTION.md`.

## Correct Target

A valid single-object STP for EPLAN/SolidWorks has:

```text
PRODUCT 1
MANIFOLD_SOLID_BREP 1
NEXT_ASSEMBLY_USAGE_OCCURRENCE 0
```

Known good patterns in the workspace:

- `freecad_rm23812/part_05_single_object.py`
- `freecad_kyland_pts10al/kyland_pts10al_single_object.py`
- single exported shade/base parts in `freecad_tsnii_rtk_lamp/tsnii_rtk_lamp.py`

## Core Helpers

Use boolean helpers that clean the result and reject invalid shapes:

```python
def clean(shape):
    try:
        cleaned = shape.removeSplitter()
        if not cleaned.isNull() and cleaned.isValid():
            return cleaned
    except Exception:
        pass
    return shape


def fuse_all(shapes):
    result = shapes[0]
    for item in shapes[1:]:
        try:
            candidate = result.fuse(item, 0.05)
        except TypeError:
            candidate = result.fuse(item)
        if candidate.isNull() or not candidate.isValid():
            raise RuntimeError("Boolean fuse failed")
        result = candidate
    return clean(result)


def cut_all(shape, cutters):
    result = shape
    for cutter in cutters:
        candidate = result.cut(cutter)
        if candidate.isNull() or not candidate.isValid():
            raise RuntimeError("Boolean cut failed")
        result = candidate
    return clean(result)


def assert_single_solid(shape):
    shape = clean(shape)
    if len(shape.Solids) == 1:
        return shape.Solids[0]
    raise RuntimeError(
        "Single-object export failed: expected 1 solid, got %d" % len(shape.Solids)
    )
```

## Build Pattern

```python
import os
import FreeCAD as App
import Import
import Part


def script_dir():
    return os.path.dirname(os.path.abspath(__file__))


def make_shape():
    base_shapes = []
    cutters = []

    # Build intersecting Part.Shape volumes in base_shapes.
    # Build holes, grooves, and panel cuts in cutters.

    shape = fuse_all(base_shapes)
    shape = cut_all(shape, cutters)
    return assert_single_solid(shape)


def main():
    doc = App.newDocument("MODEL_NAME")
    shape = make_shape()

    obj = doc.addObject("Part::Feature", "MODEL_NAME_SINGLE_OBJECT")
    obj.Label = "MODEL NAME single object"
    obj.Shape = shape
    doc.recompute()

    out_dir = os.path.join(script_dir(), "output")
    os.makedirs(out_dir, exist_ok=True)
    doc.saveAs(os.path.join(out_dir, "MODEL_NAME_single_object.FCStd"))
    Import.export([obj], os.path.join(out_dir, "MODEL_NAME_single_object.stp"))


if __name__ == "__main__":
    main()
```

## Avoid

- Do not pass all document objects to `Import.export()` when a single-object STP is required.
- Do not use `App::Part`, groups, or a visual assembly tree as the final export structure.
- Do not treat `Part.makeCompound([...])` as a true one-solid result; it can create one `PRODUCT` with many `MANIFOLD_SOLID_BREP` entries.
- Do not preserve hundreds of cosmetic pieces as separate solids. Convert important detail into cuts or shallow relief in the same body.
- Do not rely on `.stp` naming. STEP file structure matters more than extension.
