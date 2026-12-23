"""Offline smoke test. No vendor data, installed skills, CAD GUI or EPLAN."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1] / "skills"
EDZ = SKILLS / "eplan-edz-2023/scripts/edz.py"
MODEL = SKILLS / "eplan-step-to-ema-2023/scripts/offline.py"
STEP = SKILLS / "create-single-object-stp/scripts/check_single_object_step.py"
SCHEME = EDZ.with_name("box.py")
FACTS = SKILLS / "eplan-edz-2023/examples/module.json"


class Portable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="EDZ test ")
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)

    def cli(self, *args, ok=True, empty=False):
        env = dict(os.environ, PYTHONUTF8="1")
        if empty:
            env["PATH"] = str(self.d)
        p = subprocess.run(
            [sys.executable, *map(str, args)],
            cwd=self.d,
            env=env,
            capture_output=True,
            check=False,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(p.returncode == 0, ok, p.stderr + p.stdout)
        return p.stdout if ok else p.stderr

    def test_no_archive_program(self):
        self.cli(EDZ, "prepare", FACTS, "card", empty=True)
        self.assertTrue((self.d / "card/release.json").exists())

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow")
    def test_even_margins(self):
        self.cli(SCHEME, FACTS, "scheme.ema", empty=True)
        for i, view in enumerate(
            ET.parse(self.d / "scheme.ema").findall("MacroVariant")
        ):
            main, first, last = view.findall(".//O17")
            axis = 1 if i < 2 else 0
            extent = abs(float(main.get("A190" if axis else "A191").split("/")[axis]))
            positions = [
                float(pin.find("S40x1201").get("A762").split("/")[axis])
                for pin in [first, last]
            ]
            self.assertEqual(sum(positions), extent)

    @unittest.skipUnless(
        importlib.util.find_spec("OCP") and importlib.util.find_spec("PIL"), "3D extras"
    )
    def test_portable(self):
        empty = bool(importlib.util.find_spec("py7zr"))
        self.cli(EDZ, "prepare", FACTS, "card", empty=empty)
        self.cli(MODEL, FACTS, "model.ema", "--envelope", "model.stp", empty=empty)
        self.cli(STEP, "model.stp", empty=empty)
        self.cli(MODEL, FACTS, "copy.ema", "--step", "model.stp", empty=empty)
        self.cli(MODEL, FACTS, "copy.ema", "--step", "model.stp", empty=empty, ok=False)
        receipt = json.loads((self.d / "model.ema.json").read_text())
        self.assertEqual(receipt["nativeAcceptance"], "pending")
        self.assertTrue(receipt["envelope"])
        receipt["partNumber"] = "OTHER"
        (self.d / "wrong.json").write_text(json.dumps(receipt))
        error = self.cli(
            EDZ,
            "build",
            "card/part.xml",
            "card/manufacturer.xml",
            "model.ema",
            "other.edz",
            "--step",
            "model.stp",
            "--receipt",
            "wrong.json",
            ok=False,
            empty=empty,
        )
        self.assertIn("Receipt part number", error)
        view = ET.parse(self.d / "copy.ema").find("MacroVariant")
        brep = bytes(map(int, view.find("O229").get("A2983").split(";")))
        self.assertIn(b"CASCADE Topology V1", brep[:100])
        self.cli(SCHEME, FACTS, "scheme.ema", empty=empty)
        self.cli(
            EDZ,
            "build",
            "card/part.xml",
            "card/manufacturer.xml",
            "model.ema",
            "part.edz",
            "--step",
            "model.stp",
            "--receipt",
            "model.ema.json",
            "--points",
            "card/pattern.connectionpoints.xml",
            "--schematic",
            "scheme.ema",
            empty=empty,
        )
        args = [
            EDZ,
            "check",
            "part.edz",
            "--spec",
            "card/release.json",
            "--expect-ema",
            "model.ema",
        ]
        result = json.loads(self.cli(*args, "--passport", "acceptance.md", empty=empty))
        self.assertEqual(result["check"], "offline")
        self.assertIn(
            "Габаритная модель", (self.d / "acceptance.md").read_text(encoding="utf8")
        )
        self.assertEqual(result["validation"]["geometry"]["status"], "checked")
        self.assertEqual(result["validation"]["geometry"]["rays"], 2)
        self.assertEqual(result["validation"]["variants"], 4)
        self.assertEqual(
            set(result["validation"]["nativeChecks"].values()), {"pending"}
        )
        self.assertEqual(json.loads(self.cli(*args)), result)
        facts = json.loads(FACTS.read_text(encoding="utf8"))
        facts["dimensionsMm"].update(height=60, depth=80)
        (self.d / "z.json").write_text(json.dumps(facts))
        self.cli(MODEL, "z.json", "z.ema", "--step", "model.stp", "--z-up", empty=empty)
        self.assertEqual(
            json.loads((self.d / "z.ema.json").read_text())["axes"], "X,Z,-Y"
        )
        facts["dimensionsMm"]["width"] += 1
        facts["deviceClass"] = "sensor"
        (self.d / "bad.json").write_text(json.dumps(facts))
        self.cli(MODEL, "bad.json", "bad.ema", "--step", "model.stp", ok=False)
        self.cli(SCHEME, "bad.json", "sensor.ema", ok=False)
        self.assertFalse((self.d / "sensor.ema").exists())
        self.assertFalse((self.d / "bad.ema").exists())
