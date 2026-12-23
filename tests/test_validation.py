import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/eplan-edz-2023/scripts"))
import edz


class Content(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = self.d = Path(self.tmp.name)
        self.facts = {
            "partNumber": "T.X",
            "manufacturerCode": "T",
            "manufacturerName": "Test",
            "description": {"ru_RU": "Датчик"},
            "note": {"ru_RU": "Датчик температуры, 60 °C", "en_US": "Temperature sensor, 60 °C"},
            "sourceUrl": "https://example.org/x",
            "dimensionsMm": {"width": 10, "height": 8, "depth": 5},
            "deviceClass": "sensor",
            "mounting": {"left": 2, "snapHeight": 1.5},
            "functions": [
                {"definition": "1303.1.1"},
                {"definition": "1302.1.1", "connectionDesignation": "1"},
            ],
            "points": [
                {
                    "name": "1",
                    "xyz": [0, 4, 2],
                    "vector": [-1, 0, 0],
                    "mincrosssection": 0.5,
                    "maxcrosssection": 2.5,
                    "strippinglength": 8,
                }
            ],
        }
        self.f = d / "facts.json"
        self.f.write_text(json.dumps(self.facts))
        self.card = d / "card"
        edz.prepare(self.f, self.card)
        self.part = ET.parse(self.card / "part.xml").find("part")
        self.cp = ET.parse(self.card / "pattern.connectionpoints.xml").find("terminal")
        self.sch = ET.Element("EplanPxfRoot", Type="WindowMacro")
        directory = ET.SubElement(self.sch, "EplPxfDir")
        for i, (side, xy) in enumerate(zip("3102", ["20/12", "4/12", "12/20", "12/4"])):
            attrs = {"VariantId": str(i), "MacroFuncType": "1"}
            ET.SubElement(directory, "EplPxfDirEntry", attrs)
            ET.SubElement(self.sch, "VariantPreview", attrs, Index=str(i)).text = "preview"
            v = ET.SubElement(self.sch, "MacroVariant", attrs, ReferencePoint="0/24/0")
            ET.SubElement(v, "ESymLib", Name="SPECIAL", ID="0")
            main = ET.SubElement(
                v,
                "O17",
                A1="17/1",
                A1381="1303",
                A1382="1",
                A1383="1",
                A182="1",
                A1261="0",
                A1262="0",
                A191="24/0",
                A190="0/-24",
            )
            ET.SubElement(main, "S40x1201", A762="0/24")
            ET.SubElement(main, "P11", P20100_1="T.X")
            pin = ET.SubElement(
                v,
                "O17",
                A1="17/2",
                A1381="1302",
                A1382="1",
                A1383="1",
                A182="0",
                A185="1",
                A1261="0",
                A1262="17",
                A1263=side,
            )
            ET.SubElement(pin, "S40x1201", A762=xy)
            for o, prop, layer, offset in [(main, "20010", "400", "0/4"), (pin, "20038", "432", "0/0")]:
                s = ET.SubElement(o, "S53x5", A771=prop, A411=layer, A501=offset, R7=o.get("A1"))
                ET.SubElement(s, "S54x505", A961="L", A966="4" if o is main else "5")
        self.spec = json.loads((self.card / "release.json").read_text())

    def audit(self):
        return edz.validate(self.part, self.cp, self.sch, self.spec)

    def test_clean(self):
        self.assertEqual(self.audit()["variants"], 4)
        self.assertEqual(self.cp[0].get("strippinglength"), "8")
        self.assertEqual(self.part.get("P_ARTICLE_SPACING_LEFT"), "2")
        self.assertIsNone(self.cp[0].get("maxtorque"))

    def test_bom_note_in_passport(self):
        text = edz.passport({"part": "T.X", "validation": self.audit(), "edzSHA256": "test"})
        self.assertIn("Датчик температуры, 60 °C", text)
        self.assertNotIn("ru_RU@", text)

    def test_bom_text_reference(self):
        for field in ("P_ARTICLE_NOTE", "P_ARTICLE_DESCR1"):
            with self.subTest(field=field):
                old = self.part.attrib.pop(field)
                with self.assertRaisesRegex(ValueError, field):
                    self.audit()
                self.part.set(field, "ru_RU@Замена;")
                with self.assertRaisesRegex(ValueError, field):
                    self.audit()
                self.part.set(field, old)

    def test_mutations(self):
        for code, mutate in [
            ("EMPTY_POINTS", lambda: self.cp.clear()),
            ("VECTOR", lambda: self.cp[0].set("xdir", "0")),
            ("DUPLICATE", lambda: self.cp.append(copy.deepcopy(self.cp[0]))),
            ("VARIANTS", lambda: self.sch.remove(self.sch.findall("MacroVariant")[-1])),
            ("FUNCTION", lambda: self.sch.find(".//O17").set("A1381", "301")),
            ("TEMPLATES", lambda: self.part.find("variant").clear()),
            ("LAYER", lambda: self.sch.findall(".//S54x505")[-1].set("A961", "2.5")),
            ("BOUNDS", lambda: self.cp[0].set("zpos", "5.1")),
            ("NUMBER", lambda: self.cp[0].set("xdir", "NaN")),
            ("RANGE", lambda: self.cp[0].set("mincrosssection", "3")),
            ("IDENTITY", lambda: self.cp[0].set("devicetag", "-X")),
            ("SIDE", lambda: self.sch.findall(".//O17")[-1].set("A1263", "1")),
            ("MAIN", lambda: self.sch.findall(".//O17")[1].set("A182", "1")),
            ("PROPERTY", lambda: self.sch.find(".//S53x5").set("R7", "bad")),
            ("GRID", lambda: self.sch.find(".//S40x1201").set("A762", "1/24")),
        ]:
            with self.subTest(code=code):
                original = self.part, self.cp, self.sch
                self.part, self.cp, self.sch = copy.deepcopy(original)
                mutate()
                with self.assertRaisesRegex(ValueError, code):
                    self.audit()
                self.part, self.cp, self.sch = original

    def test_build_and_recheck(self):
        import argparse
        import hashlib

        path = self.d / "input.ema"
        for style in self.sch.iter("S54x505"):
            style.set("A961", "3.5")
        path.write_bytes(ET.tostring(self.sch))
        orig = path.read_bytes()
        model = self.d / "model.ema"
        model.write_text(
            '<EplanPxfRoot Type="WindowMacro"><MacroVariant MacroFuncType="10"><Stream>test</Stream></MacroVariant></EplanPxfRoot>'
        )
        step = self.d / "m.stp"
        step.write_text("test")
        receipt = self.d / "record.json"
        receipt.write_text(
            json.dumps(
                {
                    k: hashlib.sha256(v.read_bytes()).hexdigest()
                    for k, v in [("stepSHA256", step), ("emaSHA256", model)]
                }
            )
        )
        a = argparse.Namespace(
            part=self.card / "part.xml",
            manufacturer=self.card / "manufacturer.xml",
            ema=model,
            schematic=path,
            points=self.card / "pattern.connectionpoints.xml",
            step=step,
            receipt=receipt,
            fixture=False,
            picture=None,
            out=self.d / "new.edz",
            spec=None,
        )
        report = edz.build(a)
        self.assertEqual(report["validation"]["layerProperties"], 8)
        self.assertEqual(orig, path.read_bytes())
        self.assertEqual(edz.check(a.out)["validation"]["points"], 1)
        a.out = self.d / "bad.edz"
        self.cp[0].set("xdir", "0")
        tree = ET.parse(a.points)
        tree.find(".//terminalPosition").set("xdir", "0")
        tree.write(a.points)
        with self.assertRaisesRegex(ValueError, "VECTOR"):
            edz.build(a)
        self.assertFalse(a.out.exists())

    def test_native_data(self):
        self.facts.update(
            drilling=[
                {"kind": "rectangle", "x": 5, "y": 4, "width": 8, "height": 6},
                {"kind": "hole", "x": 1, "y": 1, "diameter": 1},
            ],
            accessories=[{"partNumber": "A.1", "variant": "1", "required": True, "quantity": 2}],
        )
        self.f.write_text(json.dumps(self.facts))
        dest = self.d / "new"
        edz.prepare(self.f, dest)
        drill = ET.parse(dest / "construction.xml").find(".//drillingPosition")
        self.assertEqual((drill.get("dimension1"), drill.get("dimension2")), ("6", "8"))
        self.assertEqual(ET.parse(dest / "part.xml").find(".//accessoryposition").get("necessary"), "1")
        self.assertEqual(json.loads((dest / "release.json").read_text())["accessories"][0]["quantity"], 2)
        self.assertTrue(json.loads((dest / "release.json").read_text())["nativeExport"])

    def test_geometry(self):
        from geometry import check_exit

        triangle = [((0, 0, 1), (10, 0, 1), (0, 10, 1))]
        with self.assertRaisesRegex(ValueError, "BLOCKED"):
            check_exit(triangle, "1", (1, 1, 0), (0, 0, 1))
        self.assertTrue(check_exit(triangle, "1", (1, 1, 0), (0, 0, -1)))

    def test_release_reference(self):
        self.cp[0].set("strippinglength", "6")
        with self.assertRaisesRegex(ValueError, "REFERENCE"):
            self.audit()

    def test_no_dummy_points(self):
        self.spec["deviceClass"] = "mechanical"
        with self.assertRaisesRegex(ValueError, "IDENTITY"):
            self.audit()

    def test_plain_text_unchanged(self):
        from validation import normalize

        before = b'<r><O30><S54x505 A961="2.5" /></O30><S53x5><S54x505 A961="3.5" /></S53x5></r>'
        result = ET.fromstring(normalize(before))
        self.assertEqual(result.find("O30/S54x505").get("A961"), "2.5")
        self.assertEqual(result.find("S53x5/S54x505").get("A961"), "L")

    def test_roundtrip_exports(self):
        from acceptance import compare

        out = self.d / "export.xml"
        xml = ET.Element("partsmanagement")
        xml.extend([self.part, self.cp])
        self.cp[0].set("xpos", "0.00")
        ET.ElementTree(xml).write(out, encoding="utf-8")
        self.assertEqual(compare(self.card, [out])["differences"], [])
        self.cp[0].set("xpos", "1")
        ET.ElementTree(xml).write(out, encoding="utf-8")
        self.assertIn("xpos", str(compare(self.card, [out])["differences"]))

    def test_class_rules(self):
        self.spec["deviceClass"] = "plc"
        with self.assertRaisesRegex(ValueError, "CLASS"):
            self.audit()

    def test_missing_layer_display(self):
        self.sch.find(".//S53x5").clear()
        with self.assertRaisesRegex(ValueError, "LAYER"):
            self.audit()

    def test_passport(self):
        from acceptance import passport

        memo = passport({"part": "T.X", "edzSHA256": "hash", "validation": self.audit()})
        self.assertIn("По слою", memo)
        self.assertIn("501", memo)
        self.assertIn("не проверено", memo)

    def test_incomplete_device(self):
        self.sch = None
        self.cp = None
        self.part.find("variant").clear()
        self.spec = {}
        with self.assertRaisesRegex(ValueError, "TEMPLATES"):
            self.audit()

    def test_wrong_bus(self):
        self.part.find('.//functiontemplate[@pos="2"]').set("plcbusinterface", "wrong")
        with self.assertRaisesRegex(ValueError, "IDENTITY"):
            self.audit()

    def test_static_title(self):
        label = ET.SubElement(self.sch.find("MacroVariant"), "O30", A501="4/12", A511="??_??@X;")
        ET.SubElement(label, "S54x505", A961="3.5")
        with self.assertRaisesRegex(ValueError, "TITLE"):
            self.audit()

    def test_corrupt_archives(self):
        # Corrupt the actual archive AFTER packaging, without a release.json next to it.
        root = self.d / "contents"
        root.mkdir()
        source = self.d / "original.edz"
        model = self.d / "3D.ema"
        model.write_text(
            '<EplanPxfRoot Type="WindowMacro"><MacroVariant MacroFuncType="10"><Stream>data</Stream></MacroVariant></EplanPxfRoot>'
        )
        scheme = self.d / "multiline.ema"
        scheme.write_bytes(ET.tostring(self.sch))
        from argparse import Namespace

        edz.build(
            Namespace(
                part=self.card / "part.xml",
                manufacturer=self.card / "manufacturer.xml",
                ema=model,
                schematic=scheme,
                points=self.card / "pattern.connectionpoints.xml",
                picture=None,
                fixture=True,
                step=None,
                receipt=None,
                out=source,
            )
        )
        names, read = edz.archive_reader(source)
        for name in names:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes(read(name))
        cp = next(root.rglob("*.connectionpoints.xml"))
        card = next(root.rglob("*.part.xml"))
        macro = next(root.rglob("multiline.ema"))

        def remove_last(tree):
            tree.remove(tree.findall("MacroVariant")[-1])

        for code, file, mutate in [
            ("EMPTY_POINTS", cp, lambda r: r.find("terminal").remove(r.find(".//terminalPosition"))),
            ("VECTOR", cp, lambda r: r.find(".//terminalPosition").set("xdir", "0")),
            (
                "DUPLICATE",
                cp,
                lambda r: r.find("terminal").append(copy.deepcopy(r.find(".//terminalPosition"))),
            ),
            ("VARIANTS", macro, remove_last),
            ("FUNCTION", macro, lambda r: r.find(".//O17").set("A1381", "301")),
            ("TEMPLATES", card, lambda r: r.find(".//variant").clear()),
            ("LAYER", macro, lambda r: r.findall(".//S54x505")[-1].set("A961", "2.5")),
        ]:
            with self.subTest(code=code):
                original = file.read_bytes()
                tree = ET.fromstring(original)
                mutate(tree)
                file.write_bytes(ET.tostring(tree))
                bad = self.d / (code + ".edz")
                edz.pack(root, bad)
                file.write_bytes(original)
                with self.assertRaisesRegex(ValueError, code):
                    edz.check(bad)

    def test_reject_unpacked_relations(self):
        from argparse import Namespace

        self.facts["accessories"] = [
            {"partNumber": "A.1", "variant": "1", "quantity": 1, "required": False}
        ]
        self.f.write_text(json.dumps(self.facts))
        dest = self.d / "withlink"
        edz.prepare(self.f, dest)
        out = self.d / "bad.edz"
        with self.assertRaisesRegex(ValueError, "NATIVE"):
            edz.build(
                Namespace(
                    part=dest / "part.xml",
                    manufacturer=dest / "manufacturer.xml",
                    fixture=True,
                    step=None,
                    receipt=None,
                    out=out,
                )
            )
        self.assertFalse(out.exists())

    def test_plug_and_layer_links(self):
        pin = self.sch.findall(".//O17")[1]
        ET.SubElement(pin, "P11", P20406="-XR")
        with self.assertRaisesRegex(ValueError, "IDENTITY"):
            self.audit()
        pin.remove(pin.find("P11"))
        del pin.find("S53x5").attrib["A411"]
        with self.assertRaisesRegex(ValueError, "LAYER"):
            self.audit()

    def test_input_without_terminals(self):
        for field in ("functions", "points"):
            del self.facts[field]
        self.facts["deviceClass"] = "mechanical"
        self.f.write_text(json.dumps(self.facts))
        target = self.d / "mount"
        edz.prepare(self.f, target)
        self.assertFalse((target / "pattern.connectionpoints.xml").exists())
        self.assertEqual(
            edz.validate(
                ET.parse(target / "part.xml").find("part"),
                spec=json.loads((target / "release.json").read_text()),
            )["points"],
            0,
        )
