"""Experimental PXF 1.23 writer for one oriented STEP solid. No EPLAN installation."""

import argparse
import hashlib
import io
import itertools
import json
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as E

from OCP.Bnd import Bnd_Box
from OCP.BRep import BRep_Tool
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.BRepTools import BRepTools
from OCP.gp import gp_Trsf, gp_Vec
from OCP.IFSelect import IFSelect_RetDone
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Reader, STEPControl_Writer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS
from OCP.TopTools import TopTools_FormatVersion as Fmt
from PIL import Image, ImageDraw


def require(ok, message):
    if not ok:
        raise ValueError(message)


def walk(shape, kind):
    explorer = TopExp_Explorer(shape, kind)
    while explorer.More():
        yield explorer.Current()
        explorer.Next()


def export_step(shape, path):
    """Reusable for detailed OCP models built from drawings."""
    require(not path.exists(), "STEP already exists")
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder) / "solid.stp"
        writer = STEPControl_Writer()
        require(
            Interface_Static.SetCVal_s("write.step.schema", "AP214IS"),
            "AP214 unavailable",
        )
        require(
            writer.Transfer(shape, STEPControl_AsIs) == IFSelect_RetDone,
            "STEP transfer failed",
        )
        require(writer.Write(str(tmp)) == IFSelect_RetDone, "STEP write failed")
        with path.open("xb") as out:
            out.write(tmp.read_bytes())


def read_step(data, dims, z_up):
    text = data.decode("ascii", errors="ignore").upper()
    schema = re.search(r"FILE_SCHEMA\s*\((.*?)\);", text, re.DOTALL)
    require(
        schema and re.search("AUTOMOTIVE_DESIGN|CONFIG_CONTROL_DESIGN", schema[1]),
        "Expected AP214/AP203",
    )
    for entity, count in (
        ("PRODUCT", 1),
        ("MANIFOLD_SOLID_BREP", 1),
        ("NEXT_ASSEMBLY_USAGE_OCCURRENCE", 0),
    ):
        require(
            len(re.findall(r"=\s*" + entity + r"\s*\(", text)) == count,
            "Expected single solid: " + entity,
        )
    reader = STEPControl_Reader()
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder) / "solid.stp"
        tmp.write_bytes(data)
        require(
            reader.ReadFile(str(tmp)) == IFSelect_RetDone
            and reader.TransferRoots() == 1,
            "Invalid STEP roots",
        )
    solids = list(walk(reader.OneShape(), TopAbs_SOLID))
    require(
        len(solids) == 1 and BRepCheck_Analyzer(solids[0]).IsValid(),
        "Expected one valid solid",
    )
    solid = solids[0]
    if z_up:
        rotation = gp_Trsf()
        rotation.SetValues(1, 0, 0, 0, 0, 0, 1, 0, 0, -1, 0, 0)
        solid = BRepBuilderAPI_Transform(solid, rotation, True).Shape()
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(solid, box, False, False)
    bounds = (*box.CornerMin().Coord(), *box.CornerMax().Coord())
    sizes = [b - a for a, b in zip(bounds[:3], bounds[3:])]
    require(
        all(abs(a - b) <= 0.03 for a, b in zip(sizes, dims)),
        f"STEP dimensions {sizes} differ from {dims}",
    )
    # Preserve the mounting axes. Centre the rear plane on the macro reference.
    shift = (-bounds[0] - sizes[0] / 2, -bounds[1] - sizes[1] / 2, -bounds[2])
    tr = gp_Trsf()
    tr.SetTranslation(gp_Vec(*shift))
    shape = BRepBuilderAPI_Transform(solid, tr, True).Shape()
    require(BRepCheck_Analyzer(shape).IsValid(), "Invalid translated solid")
    return shape, shift


def preview(points, faces):
    # Orthographic preview, X right, Y up, Z towards viewer.
    projected = [
        (x - 0.48 * z, -y + 0.32 * z, 0.48 * x + 0.32 * y + z) for x, y, z in points
    ]
    xs, ys, _ = zip(*projected)
    scale = min(292 / (max(xs) - min(xs)), 176 / (max(ys) - min(ys)))
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    coords = [
        (round(4 * (160 + scale * (x - cx))), round(4 * (100 + scale * (y - cy))))
        for x, y, _ in projected
    ]
    image = Image.new("RGB", (1280, 800), "white")
    draw = ImageDraw.Draw(image)
    for f in sorted(faces, key=lambda f: sum(projected[i][2] for i in f)):
        a, b, c = [points[i] for i in f]
        x, y, z = [u - v for u, v in zip(b, a)]
        i, j, k = [u - v for u, v in zip(c, a)]
        normal = (y * k - z * j, z * i - x * k, x * j - y * i)
        length = math.hypot(*normal)
        if length and 0.48 * normal[0] + 0.32 * normal[1] + normal[2] > 0:
            lum = round(142 + 71 * (0.57 * normal[1] + 0.82 * normal[2]) / length)
            draw.polygon([coords[n] for n in f], fill=(lum - 25, lum, lum + 12))
    buf = io.BytesIO()
    image.resize((320, 200), Image.Resampling.LANCZOS).save(buf, format="PNG")
    return buf.getvalue()


def position(p):
    return tuple(round(q, 9) or 0 for q in p.Coord())


def vector(p):
    return "/".join(format(v, ".12g") for v in p)


def encode(s):
    BRepMesh_IncrementalMesh(s, 0.024, False, 0.093, False)
    pts = []
    index = {}
    ids = []
    seq = itertools.count(2)
    blocks = []
    triangles = 0
    faces = []
    for obj in walk(s, TopAbs_FACE):
        face = TopoDS.Face(obj)
        loc = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(face, loc)
        require(mesh and mesh.NbTriangles(), "Missing tessellation")
        fid = next(seq)
        t = []
        boundary = Counter()
        for i in range(1, mesh.NbTriangles() + 1):
            verts = mesh.Triangle(i).Get()
            if face.Orientation() == TopAbs_REVERSED:
                verts = (verts[0], verts[2], verts[1])
            corners = []
            for j in verts:
                p = position(mesh.Node(j).Transformed(loc.Transformation()))
                if p not in index:
                    index[p] = len(pts)
                    pts.append(p)
                    ids.append(next(seq))
                corners.append(index[p])
            if len(set(corners)) != 3:
                continue
            t.append(corners)
            for a, b in zip(corners, corners[1:] + corners[:1]):
                boundary[tuple(sorted((a, b)))] += 1
        require(t, "Degenerate face")
        color = 0x907661
        faces.extend(t)
        b = [84, fid, color, "*", len(t)]
        for f in t:
            for a in f:
                b.extend((a, ids[a]))
        b.append(len(t))
        b.extend([4294967295] * (6 * len(t)))
        outline = [e for e, c in boundary.items() if c == 1]
        b.append(len(outline))
        for a, c in outline:
            b.extend((next(seq), 2, a, c))
        blocks.append(b)
        triangles += len(t)
    snaps = sorted(
        {position(BRep_Tool.Pnt_s(TopoDS.Vertex(v))) for v in walk(s, TopAbs_VERTEX)}
    )
    tail = [len(snaps)]
    for p in snaps:
        tail.extend((vector(p), 0, 0, 0, next(seq)))
    tail.extend([len(pts), *ids])
    payload = [next(seq) - 1, len(pts), *map(vector, pts), 0, len(blocks)]
    for b in blocks:
        payload.extend(b)
    payload.extend(tail)
    return (
        "#,1,1{33,2,16,1>{}{}" + ",".join(map(str, payload)) + "}",
        (len(pts), triangles, len(blocks), len(snaps)),
        preview(pts, faces),
    )


def mates(width, height):
    tags = ["V1", "M1", "V2", "M4", "C", "M2", "V4", "M3", "V3"]
    rows = []
    for n, (tag, code) in enumerate(
        zip(tags, [113, 114, 115, 110, 111, 112, 108, 109, 107])
    ):
        p = vector(((n % 3 - 1) * width / 2, (n // 3 - 1) * height / 2, 0))
        links = r"\*-" + (r"#R\*" if n // 3 != 1 else "") + "#L1MP#L2MP#L3MP#L4MP"
        rows.append(
            f"{{80,7,16,4294967295>,1,{p},1,0,0,0,1,0,0,0,1,0,4,F1_#{tag},{links},##_##@{code}/Ged3DMateEditorLog;,2,1,0/0/0,0,1003}}"
        )
    rows.append(r"{80,7,16,1>,1,0/0/0,1,0,0,0,1,0,0,0,1,0,4,G1,\*,*,2,1,0/0/0,0,1001}")
    return "#,1,1{5,0,16,10" + "".join(rows) + "}"


def macro(shape, step, name, facts, dims, envelope):
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder) / "solid.brep"
        require(
            BRepTools.Write_s(
                shape, str(tmp), False, False, Fmt.TopTools_FormatVersion_VERSION_1
            ),
            "BREP write failed",
        )
        brep = tmp.read_bytes()
    require(b"CASCADE Topology V1" in brep[:100], "Wrong BREP version")
    stream, summary, img = encode(shape)
    root = E.parse(Path(__file__).with_name("model.xml")).getroot()
    view = root.find("MacroVariant")
    key = facts["partNumber"]
    stamp = str(int(step.stat().st_mtime))
    label = "Габаритная модель" if envelope else "STEP"
    for node in (root, view):
        node.set("Description", f"ru_RU@{label} · {key};")
    root.set("Name", name)
    view.set("ReferencePoint", "0/0/0")
    attrs = {"MacroFuncType": "10", "VariantId": "0"}
    directory = E.Element("EplPxfDir")
    E.SubElement(directory, "EplPxfDirEntry", attrs)
    root.insert(0, directory)
    pic = E.Element("VariantPreview", attrs, Index="0")
    pic.text = "#,1,1{1,2,16,1,1," + str(len(img)) + "," + ",".join(map(str, img)) + "}"
    root.insert(1, pic)
    view.find("O14").set("A133", name + "@" + stamp)
    view.find("O14/P11").set("P10000", facts["manufacturerCode"])
    for tag in ("O161", "O229"):
        view.find(tag).attrib.update(A62=stamp, A63=name, A67=step.name)
    view.find("O161/Stream[@Id='62491']").text = stream
    view.find("O229").set("A2983", ";".join(map(str, brep)))
    view.find("O180/P11").attrib.update(
        P20216="0", P36014="0", P36018="??_??@" + key + ";", P36043=key
    )
    view.find("O180/Stream").text = mates(*dims[:2])
    return E.tostring(root, encoding="utf-8", xml_declaration=True), summary


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("facts", type=Path)
    cli.add_argument("ema", type=Path)
    inputs = cli.add_mutually_exclusive_group(required=True)
    inputs.add_argument(
        "--step", type=Path, help="Existing AP203/AP214 in mounting orientation"
    )
    inputs.add_argument(
        "--envelope", type=Path, help="New STEP for a simplified bounding box only"
    )
    cli.add_argument(
        "--z-up", action="store_true", help="Map STEP axes to X,Z,-Y before centring"
    )
    args = cli.parse_args()
    if args.envelope and args.z_up:
        cli.error("--z-up needs --step")
    facts = json.loads(args.facts.read_text(encoding="utf8"))
    dims = [facts["dimensionsMm"][k] for k in ("width", "height", "depth")]
    require(
        all(math.isfinite(n) and n > 0 for n in dims), "Expected positive dimensions"
    )
    out = args.ema
    step = args.step or args.envelope
    receipt = Path(str(out) + ".json")
    require(
        out.suffix.lower() == ".ema" and not out.exists() and not receipt.exists(),
        "Expected new .ema and receipt",
    )
    require(step.suffix.lower() in (".step", ".stp"), "Expected .stp or .step")
    if args.envelope:
        export_step(BRepPrimAPI_MakeBox(*dims).Shape(), step)
    data = step.read_bytes()
    shape, shift = read_step(data, dims, args.z_up)
    xml, counts = macro(shape, step, out.stem, facts, dims, args.envelope)
    record = {
        "method": "Experimental Open CASCADE BREP V1 + PXF 1.23 Mesh3dX 2",
        "partNumber": facts["partNumber"],
        "stepSHA256": hashlib.sha256(data).hexdigest(),
        "emaSHA256": hashlib.sha256(xml).hexdigest(),
        "nativeAcceptance": "pending",
        "envelope": bool(args.envelope),
        "axes": "X,Z,-Y" if args.z_up else "X,Y,Z",
        "translationMm": shift,
        "dimensionsMm": dims,
        "vertices": counts[0],
        "triangles": counts[1],
        "faces": counts[2],
        "snapPoints": counts[3],
    }
    with out.open("xb") as f:
        f.write(xml)
    with receipt.open("x", encoding="utf-8") as f:
        json.dump(record, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, KeyError, OSError, TypeError) as exc:
        sys.exit("STEP: " + str(exc))
