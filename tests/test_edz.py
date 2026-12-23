import json
import hashlib
import subprocess
import sys
import tempfile
import unittest
import os
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / 'skills/eplan-edz-2023/scripts/edz.py'

sys.path.insert(0, str(CLI.parent))
import edz

class PackageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.d = d = Path(cls.tmp.name)
        archive = os.environ.get('EPLAN_TEST_ARCHIVE')
        if archive:
            with zipfile.ZipFile(archive) as z:
                (d/'fixture.edz').write_bytes(z.read('3273110.edz'))
            cls.key = 'PXC.3273110'
        else:
            # Minimal structural test data. These streams are not EPLAN geometry.
            cls.key = 'DEMO.100'
            files = {
                'part.xml': (
                    '<partsmanagement><part P_ARTICLE_PARTNR="DEMO.100" P_ARTICLE_MANUFACTURER="DEMO" '
                    'P_ARTICLE_WIDTH="8" P_ARTICLE_HEIGHT="8" P_ARTICLE_DEPTH="4">'
                    '<variant P_ARTICLE_VARIANT="1"><functiontemplate pos="1" functiondefcategory="100" '
                    'functiondefgroup="99" functiondefid="1" connectionDesignation="1"/>'
                    '</variant></part></partsmanagement>'
                ),
                'manufacturer.xml': '<partsmanagement><address class="12" P_PART_ADDRESS_SHORTNAME="DEMO"/></partsmanagement>',
                'demo_3D.ema': '<EplanPxfRoot Type="WindowMacro"><MacroVariant MacroFuncType="10"><Stream>test</Stream></MacroVariant></EplanPxfRoot>',
                'demo.ema': (
                    '<EplanPxfRoot Type="WindowMacro">'
                    '<EplPxfDir><EplPxfDirEntry MacroFuncType="1" VariantId="0"/></EplPxfDir>'
                    '<VariantPreview MacroFuncType="1" VariantId="0" Index="0">preview</VariantPreview>'
                    '<MacroVariant MacroFuncType="1" VariantId="0">'
                    '<O17 A1="17/1" A182="1" A1381="100" A1382="99" A1383="1" A185="1">'
                    '<S53x5 A771="20038" A411="432" R7="17/1"><S54x505 A961="L"/></S53x5>'
                    '</O17></MacroVariant></EplanPxfRoot>'
                ),
                'demo.connectionpoints.xml': '<partsmanagement><terminal P_PART_TERMINAL_NAME="DEMO.CPP"><terminalPosition pos="1" name="1" xpos="4" ypos="8" zpos="2" xdir="0" ydir="1" zdir="0"/></terminal></partsmanagement>',
                'demo.jpg': 'binary placeholder',
            }
            src = d/'src'
            src.mkdir()
            for name, content in files.items():
                (src/name).write_text(content, encoding='utf-8')
            subprocess.run([sys.executable, CLI, 'build', src/'part.xml', src/'manufacturer.xml',
                            src/'demo_3D.ema', d/'fixture.edz', '--fixture', '--schematic', src/'demo.ema',
                            '--picture', src/'demo.jpg', '--points', src/'demo.connectionpoints.xml'],
                           check=True, capture_output=True)
        names, read = edz.archive_reader(d/'fixture.edz')
        for name in names:
            target = (d / name).resolve()
            if not target.is_relative_to(d.resolve()):
                raise ValueError("Path outside test folder")
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(read(name))
        cls.part = next((d/'items').rglob('*.part.xml'))
        cls.mfr = next((d/'items').rglob('*.manufacturer.xml'))
        cls.ema = next((d/'items').rglob('*_3D.ema'))
        cls.two = next(f for f in (d/'items').rglob('*.ema') if f != cls.ema)
        cls.pic = next((d/'items').rglob('*.jpg'))
        cls.cpp = next((d/'items').rglob('*.connectionpoints.xml'))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def cli(self, *args, ok=True):
        p = subprocess.run([sys.executable, str(CLI), *map(str,args)], capture_output=True,text=True)
        self.assertEqual(p.returncode == 0, ok, p.stderr+p.stdout)
        if not ok: self.assertTrue(p.stderr.strip())
        return p.stdout

    def test_package_fixture(self):
        self.cli('check',self.d/'fixture.edz','--part-number',self.key,'--expect-ema',self.ema)

    def test_roundtrip(self):
        out = self.d/'roundtrip.edz'
        self.cli('build',self.part,self.mfr,self.ema,out,'--fixture','--schematic',self.two,'--picture',self.pic,'--points',self.cpp)
        self.cli('check',out,'--expect-ema',self.ema,'--part-number',self.key)
        self.cli('check',out,'--expect-ema',self.two,ok=False)
        self.cli('check',out,'--part-number','PXC.000',ok=False)

    def test_build_requires_conversion_or_explicit_fixture(self):
        p=subprocess.run([sys.executable,str(CLI),'build',str(self.part),str(self.mfr),str(self.ema),str(self.d/'absent.edz'),
                          '--schematic',str(self.two),'--picture',str(self.pic),'--points',str(self.cpp)],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        self.assertIn('receipt',p.stderr)

    def test_mismatched_receipt(self):
        receipt=self.d/'macro.json'
        step=self.d/'probe.stp'; step.write_bytes(b'probe')
        receipt.write_text(json.dumps({'stepSHA256':hashlib.sha256(b'probe').hexdigest(),'emaSHA256':'0'*64}))
        self.assertIn('SHA-256',self.run_bad_receipt(step,receipt))

    def run_bad_receipt(self,step,receipt):
        p=subprocess.run([sys.executable,str(CLI),'build',str(self.part),str(self.mfr),str(self.ema),str(self.d/'receipt.edz'),
                          '--step',str(step),'--receipt',str(receipt)],capture_output=True,text=True)
        self.assertNotEqual(p.returncode,0)
        return p.stderr

    def test_wrong_geometry(self):
        for f in [self.two,self.part]:
            self.cli('build',self.part,self.mfr,f,self.d/'bad.edz','--fixture',ok=False)
        self.assertFalse((self.d/'bad.edz').exists())

    def test_missing_optional_referenced_asset(self):
        self.cli('build',self.part,self.mfr,self.ema,self.d/'dangling.edz','--fixture',ok=False)

    def test_new_card(self):
        spec = {'partNumber':'TST.A/B-01','orderNumber':'A/B-01','manufacturerCode':'TST',
            'manufacturerName':'Пример & Ко','description':{'ru_RU':'Датчик & корпус'},
            'dimensionsMm':{'width':12,'height':31,'depth':17},
            'sourceUrl':'https://example.org/A-B-01','variantProperties':{'P_ARTICLE_CHARACTERISTICS':'24 В'}}
        inp = self.d/'facts.json'; inp.write_text(json.dumps(spec))
        prep = self.d/'prepared'; self.cli('prepare',inp,prep)
        part = ET.parse(prep/'part.xml').find('part')
        self.assertEqual(part.get('P_ARTICLE_PARTNR'),'TST.A/B-01')
        self.assertIsNone(part.get('P_ARTICLE_WEIGHT'))
        self.assertIn('Датчик & корпус',part.get('P_ARTICLE_DESCR1'))
        self.assertEqual(part.find('variant').get('P_ARTICLE_CHARACTERISTICS'),'24 В')
        self.cli('build',prep/'part.xml',prep/'manufacturer.xml',self.ema,self.d/'synthetic.edz','--fixture')
        self.cli('check',self.d/'synthetic.edz','--part-number','TST.A/B-01','--expect-ema',self.ema)

if __name__ == '__main__': unittest.main()
