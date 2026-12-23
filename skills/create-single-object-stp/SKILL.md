---
name: create-single-object-stp
description: Use when a user needs a single-solid STP or STEP for EPLAN or SolidWorks, with an existing part, a dimensioned drawing or a CAD assembly.
---

# Одно тело STEP для EPLAN и SolidWorks

По умолчанию подготовь STEP без установки FreeCAD. Сохрани исходник, чертёж, габариты Ш × В × Г, ориентацию и список упрощений. Открывай соседние SKILL.md как файлы, если среда не поддерживает навыки.

1. Проверь заводской STEP точного исполнения. Сопоставь размеры, посадку и места подключений. Для текстовой проверки достаточно Python. Из корня репозитория выполни `python skills/create-single-object-stp/scripts/check_single_object_step.py model.stp`. Ожидай 1 PRODUCT, 1 MANIFOLD_SOLID_BREP и 0 NEXT_ASSEMBLY_USAGE_OCCURRENCE. Счётчик не проверяет валидность геометрии.
2. По чертежу построй одно тело в миллиметрах средствами доступного CAD-ядра. В переносимом окружении применяй OCP из `cadquery-ocp-novtk`. Объединяй выступы и вычитай пазы и отверстия. Сохрани скрипт построения. Не выбрасывай части сборки ради одного тела. Проверь BRepCheck, габариты и число тел после обратного чтения. Для EPLAN используй AP214 или AP203.
3. Для EDZ следуй [автономному преобразованию](../eplan-step-to-ema-2023/SKILL.md). В Python-скрипте рядом с `offline.py` доступны `export_step(shape, Path("model.stp"))` и `read_step(Path("model.stp").read_bytes(), (width, height, depth), False)`. Последняя функция возвращает тело в координатах EMA и перенос. Габаритный параллелепипед допустим только как явно обозначенное упрощение. При недостатке размеров сохрани подтверждённые данные, опиши пробелы.
4. FCStd нужен только при работе в FreeCAD. Не требуй его ради STEP или EDZ. Если пользователь запросил редактируемый FCStd, отдельно обозначь статус этой части.

## Optional FreeCAD workflow

Use this section only when working in an available FreeCAD environment.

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

Use the available FreeCAD console or its local command line if needed. Keep the same application session.

## Completion Criteria

- `output/MODEL_NAME_single_object.stp` exists.
- STEP inspection reports `PRODUCT 1`, `MANIFOLD_SOLID_BREP 1`, and `NEXT_ASSEMBLY_USAGE_OCCURRENCE 0`.
- For this FreeCAD route, retain the editable FCStd when saved.
- README or final response states dimensions, simplifications, and any visual details intentionally removed from the single-object version.

If a visual assembly is also useful, create it separately as `MODEL_assembly.step` or `MODEL.step`; do not mix it with the single-object deliverable.
