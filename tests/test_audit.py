import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from es_cif_validation_claim_audit.audit import audit, claims, evidence, prose
from es_cif_validation_claim_audit.phrases import CIFVALIDATION, NOCIFVALIDATION, GENERIC_NAMES


class AuditTests(unittest.TestCase):
    def test_phrases(self):
        for items, count in ((CIFVALIDATION, 50), (NOCIFVALIDATION, 24), (GENERIC_NAMES, 24)):
            self.assertEqual(len(items), count)
            self.assertEqual(len(set(items)), count)
        for phrase in NOCIFVALIDATION:
            self.assertTrue(any(p in phrase for p in CIFVALIDATION), phrase)
            self.assertEqual(claims(phrase), (False, True))
        for phrase in CIFVALIDATION:
            self.assertEqual(claims(phrase), (True, False), phrase)
        self.assertEqual(claims('Does not validate CIF; verify CIF number.'), (True, True))
        self.assertEqual(claims(prose('```\nvalidate cif\n```')), (False, False))

    def test_evidence(self):
        for source in ('import stdnum.es.cif\nstdnum.es.cif.validate(x)', 'from stdnum.es import cif as card\ncard.is_valid(x)', 'from stdnum.es.cif import validate as check\ncheck(x)', 'from custom import is_valid_cif\nis_valid_cif(x)', 'obj.check_codigo_de_identificacion_fiscal(x)'):
            self.assertTrue(evidence(source), source)
        for source in ('from stdnum.es.cif import validate\nvalidate = other\nvalidate(x)', 'from stdnum.es import cif\ncif = other\ncif.validate(x)', 'def validate(x): pass\nvalidate(x)', 'broken !'):
            self.assertFalse(evidence(source), source)

    def test_findings_and_cli(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'README.md').write_text('We validate CIF.\n')
            (root / 'tests').mkdir()
            (root / 'tests/test_sample.py').write_text('from stdnum.es.cif import validate\nvalidate(x)\n')
            self.assertEqual(audit(root)['findings'][0]['severity'], 'MEDIUM')
            cmd = [sys.executable, '-m', 'es_cif_validation_claim_audit', 'audit', temp]
            env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
            def run(*args):
                return subprocess.run(cmd + list(args), env=env, text=True, capture_output=True)
            finding = 'documented-es-cif-validation-claim-false'
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--fail-on', finding).returncode, 1)
            self.assertEqual(run('--ignore', finding).returncode, 0)
            self.assertEqual(json.loads(run('--json', '--verbose').stdout)['findings'][0]['id'], finding)
            (root / 'app.py').write_text('from stdnum.es.cif import is_valid\nis_valid(x)\n')
            (root / 'README.md').write_text('It does not validate CIF.\n')
            self.assertEqual(audit(root)['findings'][0]['id'], 'documented-no-es-cif-validation-claim-false')
            self.assertEqual(run().returncode, 2)
            self.assertEqual(run('--bad').returncode, 1)
            self.assertEqual(run(str(root / 'missing')).returncode, 1)

    def test_self_audit_and_text(self):
        self.assertFalse(audit(ROOT)['findings'])
        self.assertEqual(claims(prose((ROOT / 'README.md').read_text())), (False, False))
        for path in ROOT.rglob('*'):
            if path.is_file() and '__pycache__' not in path.parts and path.suffix != '.pyc' and 'dist' not in path.parts:
                text = path.read_text(errors='ignore').lower()
                for banned in ('indo' + 'nesia', 'n' + 'pwp', 'no' + 'mor'):
                    self.assertIsNone(re.search(r'(?<![a-z])' + banned + r'(?![a-z])', text), str(path))

    def test_version(self):
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        result = subprocess.run([sys.executable, '-m', 'es_cif_validation_claim_audit', '--version'], env=env, text=True, capture_output=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, '0.1.0'))


@unittest.skipUnless(importlib.util.find_spec('stdnum'), 'python-stdnum not installed')
class LiveFacts(unittest.TestCase):
    def test_cif(self):
        from stdnum.es import cif
        from stdnum.exceptions import InvalidLength, InvalidFormat, InvalidChecksum
        for name in ('validate', 'is_valid', 'compact', 'calc_check_digits', 'split'):
            self.assertTrue(callable(getattr(cif, name)))
        for name in ('format', 'clean', 'mask', 'info', 'calc_check_digit', 'checksum'):
            self.assertFalse(hasattr(cif, name), name)
        for value in ('J99216582', 'J9921658B', 'A13585625', 'A1358562E',
                      'A13 585 625', 'a13585625', 'A-1358562-5',
                      'A00000000', 'A0000000J', ' B99216582 '):
            self.assertTrue(cif.is_valid(value), value)
        cases = ((InvalidFormat, ('', 'A/1358562/5', 'A.1358562.5',
                                  '123456789', 'M-1234567-L', 'O-1234567-L',
                                  'K99216582', 'X99216582',
                                  '\uff21\uff11\uff13\uff15\uff18\uff15\uff16\uff12\uff15')),
                 (InvalidLength, ('A1358562', 'J992165831')),
                 (InvalidChecksum, ('J99216583', 'A1358562A')))
        for exception, values in cases:
            for value in values:
                with self.subTest(value=value), self.assertRaises(exception):
                    cif.validate(value)
        self.assertEqual(cif.compact('A-1358562-5'), 'A13585625')
        self.assertEqual(cif.validate('a13585625'), 'A13585625')
        self.assertEqual(cif.calc_check_digits('J9921658'), '2B')
        self.assertEqual(cif.calc_check_digits('A1358562'), '5E')
        self.assertEqual(cif.split('A13 585 625'), ('A', '13', '58562', '5'))

if __name__ == '__main__':
    unittest.main()
