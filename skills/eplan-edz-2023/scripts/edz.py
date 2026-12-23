"""Prepare EPLAN PartsManagement XML and assemble/check a single-part EDZ (Python 3.9+, bsdtar or py7zr)."""

import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from acceptance import actions, compare, passport
from engineering import OPTIONS, engineering
from validation import normalize, validate

MAGIC = bytes.fromhex("377abcaf271c")
ROLES = {
    "part": "partxml",
    "manufacturer": "partxml",
    "graphicmacro": "macro",
    "groupsymbolmacro": "macro",
    "picturefile": "picture",
    "connectionpoints": "partxml",
}
LINKS = {
    "graphicmacro": ("P_ARTICLE_MACRO", "$(MD_MACROS)"),
    "groupsymbolmacro": ("P_ARTICLE_GROUPSYMBOLMACRO", "$(MD_MACROS)"),
    "picturefile": ("P_ARTICLE_PICTUREFILE", "$(MD_IMG)"),
}


def need(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def slug(s):
    # File names are independent of the unmodified EPLAN article key.
    cleaned = re.sub(r"[^\w.-]+", "_", s).strip(" .")[:90]
    if (
        cleaned != s
        or not cleaned
        or re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?", cleaned)
    ):
        return (cleaned or "item") + "_" + digest(s.encode())[:10]
    return cleaned


def reqstr(v):
    need(isinstance(v, str) and v.strip(), "Expected a nonempty string")
    return v


def localized(values):
    need(isinstance(values, dict) and values, "Expected a language map")
    for k, v in values.items():
        need(
            re.fullmatch(r"(?:[a-z]{2}_[A-Z]{2}|\?\?_\?\?)", k) and ";" not in reqstr(v),
            "Invalid language or semicolon in translation",
        )
    return "".join(k + "@" + v + ";" for k, v in values.items())


def decimal(v, allow_zero=False):
    need(
        type(v) in (int, float) and math.isfinite(v) and (v >= 0 if allow_zero else v > 0),
        "Invalid physical dimension/mass",
    )
    return str(v)


def document():
    return ET.Element(
        "partsmanagement",
        {"count": "1", "length-unit": "mm", "weight-unit": "kg", "type": "EPLAN.PartsManagement"},
    )


def write_xml(root, path):
    path.parent.mkdir(exist_ok=True, parents=True)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def extra(e, fields, prefix):
    need(isinstance(fields, dict), "Properties must be a map")
    for k, v in fields.items():
        need(
            re.fullmatch(prefix + r"[A-Z0-9_-]+", k) and k not in e.attrib,
            "Invalid or duplicated property: " + k,
        )
        e.set(k, reqstr(v))


def prepare(inp, dest):
    s = json.loads(inp.read_text(encoding="utf-8"))
    required = {
        "partNumber",
        "manufacturerCode",
        "manufacturerName",
        "description",
        "dimensionsMm",
        "sourceUrl",
    }
    optional = OPTIONS | {
        "orderNumber",
        "typeNumber",
        "weightKg",
        "designations2",
        "note",
        "partProperties",
        "variantProperties",
        "manufacturerProperties",
        "partType",
    }
    need(
        isinstance(s, dict) and required <= s.keys() and not (s.keys() - required - optional),
        "Missing or unknown input keys: " + str(required.symmetric_difference(set(s)) - optional),
    )
    need(not dest.exists(), "Output folder exists")
    p, m = document(), document()
    a = ET.SubElement(
        p,
        "part",
        P_ARTICLE_PARTNR=reqstr(s["partNumber"]),
        P_ARTICLE_MANUFACTURER=reqstr(s["manufacturerCode"]),
        P_ARTICLE_DESCR1=localized(s["description"]),
        P_ARTICLE_PARTTYPE=str(s.get("partType", 1)),
    )
    need(a.get("P_ARTICLE_PARTTYPE") in ("1", "4", "5"), "Unknown EPLAN part type")
    need(set(s["dimensionsMm"]) == {"width", "height", "depth"}, "width, height and depth in mm required")
    for k, v in s["dimensionsMm"].items():
        a.set("P_ARTICLE_" + k.upper(), decimal(v))
    for src, attr in [("orderNumber", "ORDERNR"), ("typeNumber", "TYPENR")]:
        if src in s:
            a.set("P_ARTICLE_" + attr, reqstr(s[src]))
    if "weightKg" in s:
        a.set("P_ARTICLE_WEIGHT", decimal(s["weightKg"], True))
    for src, attr in [("designations2", "DESCR2"), ("note", "NOTE")]:
        if src in s:
            a.set("P_ARTICLE_" + attr, localized(s[src]))
    url = reqstr(s["sourceUrl"])
    need(
        urlsplit(url).scheme in ("http", "https")
        and urlsplit(url).netloc
        and not any(c.isspace() for c in url),
        "Invalid source URL",
    )
    a.set("P_ARTICLE_EXTERNAL_DOCUMENT_1", url + "\nru_RU@Страница изделия;")
    extra(a, s.get("partProperties", {}), "P_ARTICLE_")
    v = ET.SubElement(a, "variant", P_ARTICLE_VARIANT="1")
    extra(v, s.get("variantProperties", {}), "P_ARTICLE_")
    addr = ET.SubElement(
        m,
        "address",
        {
            "class": "12",
            "P_PART_ADDRESS_SHORTNAME": s["manufacturerCode"],
            "P_PART_ADDRESS_LONGNAME": reqstr(s["manufacturerName"]),
        },
    )
    extra(addr, s.get("manufacturerProperties", {}), "P_PART_ADDRESS_")
    outputs, spec = engineering(s, a, v, document)
    plan = actions(spec, ["part.xml", "manufacturer.xml", *outputs])
    dest.mkdir(parents=True)
    write_xml(p, dest / "part.xml")
    write_xml(m, dest / "manufacturer.xml")
    for name, doc in outputs.items():
        write_xml(doc, dest / name)
    (dest / "native-actions.txt").write_text(plan, encoding="utf-8-sig")
    (dest / "release.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")


def record(root, tag):
    need(
        root.tag == "partsmanagement" and len(root) == 1 and root[0].tag == tag,
        "Expected one " + tag + " in partsmanagement",
    )
    return root[0]


def macro(data, is3d):
    r = ET.fromstring(data)
    need(r.tag == "EplanPxfRoot" and r.get("Type") == "WindowMacro", "Expected an EPLAN window macro")
    variants = [
        v
        for v in r.findall("MacroVariant")
        if v.get("MacroFuncType") and (v.get("MacroFuncType") == "10") == is3d
    ]
    if is3d:
        variants = [
            v
            for v in variants
            if any((s.text or "").strip() not in ("", "#,1,1{}") for s in v.iter("Stream"))
        ]
    need(variants, "Missing 3D geometry stream or wrong representation" if is3d else "No schematic variant")
    return r.get("Version", "unknown")


def coords(root):
    return reqstr(record(root, "terminal").get("P_PART_TERMINAL_NAME"))


def arcname(kind, loc):
    bits = loc.replace("\\", "/").split("/")
    need(
        kind in set(ROLES.values())
        and all(b and b not in (".", "..") and not re.search(r'[\x00-\x1f:*?"<>|\[\]]', b) for b in bits),
        "Invalid archive locator " + loc,
    )
    return "/".join(["items", kind, *bits])


def tar_program():
    # Some Windows tar.exe builds cannot write 7z archives.
    if os.name == "nt" and importlib.util.find_spec("py7zr") is not None:
        return None
    return shutil.which("bsdtar") or (shutil.which("tar.exe") if os.name == "nt" else None)


def tar(*args, cwd=None):
    p = subprocess.run([tar_program(), *map(str, args)], cwd=cwd, capture_output=True, check=False)
    need(p.returncode == 0, p.stderr.decode(errors="replace"))
    return p.stdout


def seven_zip():
    try:
        import py7zr
    except ImportError as e:
        raise ValueError("7z: use bsdtar or python -m pip install 'py7zr>=1.1.4,<2' in a venv") from e
    return py7zr


def pack(root, archive):
    if tar_program():
        tar("--format", "7zip", "-cf", archive, "manifest.xml", "items", cwd=root)
        return
    z = seven_zip()
    # Use plain LZMA2, without platform-dependent filters.
    with z.SevenZipFile(archive, "x", filters=[{"id": z.FILTER_LZMA2}]) as out:
        out.write(root / "manifest.xml", "manifest.xml")
        out.writeall(root / "items", "items")


def archive_reader(path):
    if tar_program():
        names = tar("-tf", path).decode().splitlines()
        return [n for n in names if not n.endswith("/")], lambda n: tar("-xOf", path, "--", n)

    z = seven_zip()
    from py7zr.io import BytesIOFactory

    # Never extract arbitrary EDZ paths to disk. Read only manifest-selected files.
    with z.SevenZipFile(path) as archive:
        entries = [e for e in archive.list() if not e.is_directory]
        need(all(e.is_file and not e.is_symlink for e in entries), "Unexpected archive entry")

    def read(name):
        size = next(e.uncompressed for e in entries if e.filename == name)
        factory = BytesIOFactory(limit=size + 1)
        with z.SevenZipFile(path) as archive:
            archive.extract(targets=[name], factory=factory)
        buf = factory.get(name)
        buf.seek(0)
        data = buf.read()
        need(len(data) == size, "Invalid size: " + name)
        return data

    return [e.filename for e in entries], read


def read_spec(path):
    if path is None:
        return {}
    result = json.loads(path.read_text(encoding="utf-8-sig"))
    need(isinstance(result, dict), "Expected an object in release.json")
    return result


def check(path, key=None, expected=None, spec=None, structural=False):
    with path.open("rb") as f:
        need(f.read(6) == MAGIC, "Expected a 7z EDZ")
    files, read_member = archive_reader(path)
    need(len(files) == len({x.casefold() for x in files}), "Duplicate member")

    def read(n):
        need(n in files, "Missing " + n)
        return read_member(n)

    manifest = ET.fromstring(read("manifest.xml"))
    packages = manifest.findall("./packages/package")
    need(
        manifest.tag == "manifest" and len(packages) == 1 and packages[0].get("type") == "part",
        "Expected one part package",
    )
    pkg = packages[0]
    assets = {}
    for item in pkg.findall("./items/item"):
        role = item.get("name", "")
        loc = reqstr(item.get("locator"))
        kind = item.get("type")
        need(role not in assets and ROLES.get(role) == kind, "Unsupported or duplicate role: " + role)
        assets[role] = (loc, read(arcname(kind, loc)))
    need({"part", "manufacturer", "graphicmacro"} <= assets.keys(), "Incomplete part package")
    part = record(ET.fromstring(assets["part"][1]), "part")
    if not structural:
        for role in ("part", "connectionpoints"):
            if role in assets:
                need(ET.fromstring(assets[role][1]).get("length-unit", "mm") == "mm", "UNITS: expected mm")
        need(
            not (
                part.get("P_ARTICLE_REF_CONSTRUCTION_NAME") or part.find(".//accessoryposition") is not None
            ),
            "NATIVE: check linked records via native export and compare",
        )
    ident = reqstr(part.get("P_ARTICLE_PARTNR"))
    maker = reqstr(part.get("P_ARTICLE_MANUFACTURER"))
    need(ident == pkg.get("key") and (key is None or key == ident), "Part number mismatch")
    address = record(ET.fromstring(assets["manufacturer"][1]), "address")
    need(
        address.get("P_PART_ADDRESS_SHORTNAME") == maker and address.get("class") == "12",
        "Manufacturer mismatch",
    )
    for role, (attr, prefix) in LINKS.items():
        link = part.get(attr)
        if role in assets:
            loc = assets[role][0]
            need(
                link and link.replace("/", "\\") == prefix + "\\" + loc.replace("/", "\\"), "Broken " + attr
            )
        else:
            need(not link, "Missing asset for " + attr)
    c = part.get("P_ARTICLE_REF_TERMINAL_NAME")
    if "connectionpoints" in assets:
        need(c == coords(ET.fromstring(assets["connectionpoints"][1])), "Connection pattern mismatch")
    else:
        need(not c, "Missing connection pattern")
    if "groupsymbolmacro" in assets:
        macro(assets["groupsymbolmacro"][1], False)
    ema = assets["graphicmacro"][1]
    ver = macro(ema, True)
    if expected is not None:
        need(expected.read_bytes() == ema, "3D EMA bytes differ from the conversion output")
    report = {
        "part": ident,
        "manufacturer": maker,
        "roles": sorted(assets),
        "emaVersion": ver,
        "emaSHA256": digest(ema),
        "check": "structural",
    }

    report["edzSHA256"] = digest(path.read_bytes())
    if not structural:
        terminal = (
            ET.fromstring(assets["connectionpoints"][1]).find("terminal")
            if "connectionpoints" in assets
            else None
        )
        schematic = ET.fromstring(assets["groupsymbolmacro"][1]) if "groupsymbolmacro" in assets else None
        model = ET.fromstring(ema)
        if model.get("Description", "").startswith("ru_RU@Габаритная модель · "):
            report["envelope"] = True
        report["validation"] = validate(part, terminal, schematic, spec, model)
        report["check"] = "offline"
    return report


def build(a):
    need(a.out.suffix.lower() == ".edz" and not a.out.exists(), "Expected a new .edz output")
    need(bool(a.step) == bool(a.receipt), "Use --step and --receipt together")
    need(
        bool(a.receipt) != a.fixture,
        "Supply --step and --receipt for production, or --fixture for a structural test only",
    )
    if a.receipt:
        receipt = json.loads(a.receipt.read_text(encoding="utf-8-sig"))
        for key, path in [("stepSHA256", a.step), ("emaSHA256", a.ema)]:
            need(str(receipt.get(key, "")).lower() == digest(path.read_bytes()), "SHA-256 mismatch: " + key)
    pr = ET.parse(a.part).getroot()
    p = record(pr, "part")
    mr = ET.parse(a.manufacturer).getroot()
    m = record(mr, "address")
    profile = a.part.with_name("release.json")
    spec = read_spec(getattr(a, "spec", None) or (profile if profile.is_file() else None))
    need(
        not (
            spec.get("nativeExport")
            or p.get("P_ARTICLE_REF_CONSTRUCTION_NAME")
            or p.find(".//accessoryposition") is not None
            or p.get("P_ARTICLE_PARTTYPE") in ("4", "5")
        ),
        "NATIVE: use EPLAN export with referenced data",
    )
    ident = reqstr(p.get("P_ARTICLE_PARTNR"))
    if a.receipt:
        need(receipt.get("partNumber", ident) == ident, "Receipt part number mismatch")
    code = reqstr(p.get("P_ARTICLE_MANUFACTURER"))
    need(code == m.get("P_PART_ADDRESS_SHORTNAME"), "Manufacturer mismatch")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=a.out.parent) as t:
        root = Path(t).resolve()
        man = ET.Element("manifest", version="2.0")
        pkg = ET.SubElement(ET.SubElement(man, "packages"), "package", type="part", key=ident, name=ident)
        items = ET.SubElement(pkg, "items")

        def place(role, loc):
            kind = ROLES[role]
            path = root / arcname(kind, loc)
            need(not path.exists(), "Asset filename collision: " + loc)
            path.parent.mkdir(exist_ok=True, parents=True)
            ET.SubElement(items, "item", type=kind, name=role, locator=loc)
            return path

        for role, f in [
            ("graphicmacro", a.ema),
            ("groupsymbolmacro", a.schematic),
            ("picturefile", a.picture),
        ]:
            attr, prefix = LINKS[role]
            if f is None:
                need(not p.get(attr), "Supply the referenced asset for " + attr)
                continue
            if role != "picturefile":
                need(f.suffix.lower() == ".ema", "Expected .ema")
                macro(f.read_bytes(), role == "graphicmacro")
            loc = slug(code) + "\\" + slug(f.stem) + f.suffix.lower()
            target = place(role, loc)
            if role == "groupsymbolmacro":
                target.write_bytes(normalize(f.read_bytes()))
            else:
                shutil.copyfile(f, target)
            p.set(attr, prefix + "\\" + loc)
        if a.points:
            cp = coords(ET.parse(a.points).getroot())
            need(p.get("P_ARTICLE_REF_TERMINAL_NAME") in (None, "", cp), "Connection pattern mismatch")
            p.set("P_ARTICLE_REF_TERMINAL_NAME", cp)
            shutil.copyfile(a.points, place("connectionpoints", slug(cp) + ".connectionpoints.xml"))
        else:
            need(not p.get("P_ARTICLE_REF_TERMINAL_NAME"), "Supply referenced connection points")
        write_xml(pr, place("part", slug(ident) + ".part.xml"))
        write_xml(mr, place("manufacturer", slug(code) + ".manufacturer.xml"))
        write_xml(man, root / "manifest.xml")
        archive = root / "out.edz"
        pack(root, archive)
        report = check(archive, ident, a.ema, spec)
        # Exclusive create prevents replacing an earlier deliverable.
        with a.out.open("xb") as dst, archive.open("rb") as src:
            shutil.copyfileobj(src, dst)
        report["conversionRecord"] = "hashes matched" if a.receipt else "fixture / not checked"
        if a.receipt:
            report["conversionMethod"] = receipt.get("method", "unknown")
            report["stepSHA256"] = receipt["stepSHA256"]
        return report


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="action", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("facts", type=Path)
    p.add_argument("directory", type=Path)
    p = sub.add_parser("build")
    for n in [
        "part",
        "manufacturer",
        "ema",
        "out",
        "--schematic",
        "--picture",
        "--points",
        "--step",
        "--receipt",
    ]:
        p.add_argument(n, type=Path)
    p.add_argument("--spec", type=Path)
    p.add_argument("--passport", type=Path)
    p.add_argument(
        "--fixture",
        action="store_true",
        help="Structural replay with an existing EMA and no STEP conversion record",
    )
    p = sub.add_parser("check")
    p.add_argument("edz", type=Path)
    p.add_argument("--part-number")
    p.add_argument("--expect-ema", type=Path)
    p.add_argument("--spec", type=Path)
    p.add_argument("--passport", type=Path)
    p.add_argument("--structural-only", action="store_true", help="Inspect legacy container only")
    p = sub.add_parser("layers")
    p.add_argument("source", type=Path)
    p.add_argument("output", type=Path)
    p = sub.add_parser("compare")
    p.add_argument("folder", type=Path)
    p.add_argument("exports", nargs="+", type=Path)
    a = cli.parse_args()
    if a.action == "prepare":
        prepare(a.facts, a.directory)
    elif a.action == "compare":
        report = compare(a.folder, a.exports)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["differences"]:
            sys.exit(1)
    elif a.action == "layers":
        data = a.source.read_bytes()
        macro(data, False)
        result = normalize(data)
        with a.output.open("xb") as out:
            out.write(result)
    else:
        if a.passport:
            need(not getattr(a, "structural_only", False), "Passport requires content checks")
            need(not a.passport.exists() and a.passport.suffix.lower() == ".md", "Expected a new .md file")
            a.passport.parent.mkdir(exist_ok=True, parents=True)
        report = (
            build(a)
            if a.action == "build"
            else check(a.edz, a.part_number, a.expect_ema, read_spec(a.spec), a.structural_only)
        )
        if a.passport:
            with a.passport.open("x", encoding="utf-8") as file:
                file.write(passport(report))
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError, ET.ParseError) as err:
        sys.exit("EDZ: " + str(err))
