---
name: create-single-object-stp
description: Create FreeCAD single-object STP/STEP models for EPLAN and SolidWorks imports. Use when a user asks for one importable object, one PRODUCT and one MANIFOLD_SOLID_BREP, no assembly tree, MODEL_single_object.stp output, or conversion from visual FreeCAD assemblies and compounds into a true one-solid STEP export.
---

# Create Single Object STP

## Overview

Build FreeCAD models that export as a single importable STP/STEP solid for EPLAN/SolidWorks rather than as an assembly, compound, or multi-body STEP file.

## Required Workflow

1. Read `references/freecad-single-object.md` before implementing or repairing a model.
2. Fix dimensions in millimeters first: width, height, depth, mounting holes, protrusions, connector zones, and simplified visual details.
3. Build geometry as `Part.Shape` values. Fuse additions into one final shape and cut details from that shape.
4. Make every fused volume overlap the main body by roughly `0.2-0.8 mm`; face-to-face contact can survive as multiple solids after boolean fuse.
5. Convert detail to same-body geometry:
   - use `cut()` for grooves, slots, ports, holes, panel lines, and shallow relief;
   - use `fuse()` for handles, latches, bosses, connectors, ears, ribs, and raised details;
   - avoid separate colored cosmetic objects in the single-object version.
6. Enforce `len(shape.Solids) == 1` before export. Fail loudly if the result is not one solid.
7. Create exactly one `Part::Feature`, assign the final shape, recompute, save `FCStd`, and export only `[obj]`.
8. Verify the exported `.stp` or `.step` with `python3 scripts/check_single_object_step.py output/MODEL_single_object.stp`.

## Project Shape

Use this structure unless the existing project already has a compatible pattern:

```text
freecad_model_name/
  README_MODEL_NAME.md
  model_name_single_object.py
  output/
    MODEL_NAME_single_object.FCStd
    MODEL_NAME_single_object.stp
```

For complex models, split reusable code, but keep final single-object export in `model_name_single_object.py`:

```text
freecad_model_name/
  model_name_params.py
  model_name_common.py
  model_name_single_object.py
```

## Export Rule

Export one document object only:

```python
obj = doc.addObject("Part::Feature", "MODEL_SINGLE_OBJECT")
obj.Shape = shape
doc.recompute()
Import.export([obj], "output/MODEL_single_object.stp")
```

Do not export all document objects, groups, `App::Part`, or a list of visual parts when the target is a single-object STP.

## Local FreeCAD Command

From the project folder on this Mac:

```sh
/Applications/FreeCAD.app/Contents/Resources/bin/freecadcmd -c <<'PY'
import os, runpy, sys
sys.path.insert(0, os.getcwd())
runpy.run_path("model_name_single_object.py", run_name="__main__")
PY
```

## Completion Criteria

- `output/MODEL_NAME_single_object.stp` exists.
- STEP inspection reports `PRODUCT 1`, `MANIFOLD_SOLID_BREP 1`, and `NEXT_ASSEMBLY_USAGE_OCCURRENCE 0`.
- `output/MODEL_NAME_single_object.FCStd` exists when FreeCAD saved successfully.
- README or final response states dimensions, simplifications, and any visual details intentionally removed from the single-object version.

If a visual assembly is also useful, create it separately as `MODEL_assembly.step` or `MODEL.step`; do not mix it with the single-object deliverable.
