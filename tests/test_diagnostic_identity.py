"""Failure identity should ignore run metadata, not changes in the assertion."""
import importlib.util
import unittest
from io import StringIO
from pathlib import Path
from xml.sax.saxutils import quoteattr

spec = importlib.util.spec_from_file_location('facts', Path(__file__).parents[1] / 'skills/run/bin/cpipe.py')
assert spec and spec.loader
facts = importlib.util.module_from_spec(spec)
spec.loader.exec_module(facts)


def signature(message):
    xml = f'<testcase name="example"><failure message={quoteattr(message)}/></testcase>'
    return facts._junit([StringIO(xml)], Path.cwd())['diagnostics']['::example']


class DiagnosticIdentity(unittest.TestCase):
    def test_browser_crash_metadata_only(self):
        crash = ('Failed to launch the browser process: Code: null\n\nstderr:\n'
                 '[123:456:0102/031415.123456:FATAL:engine.cc:42] Sandbox unavailable\n'
                 'Received signal 6\n#0 0x12345678 (/bin/engine+0xabc)\n'
                 '  ax: 0000000000000001  bx: 0000000000000002\n[end of stack trace]')
        other = (crash.replace('123:456:0102/031415.123456', '987:321:1212/213000.987654')
                 .replace('12345678', 'deadbeef').replace('00000000', 'abcdefab'))
        self.assertEqual(signature(crash), signature(other))
        for old, new in [('signal 6', 'signal 9'), ('Sandbox', 'Device'), ('abc)', 'def)'),
                         ('engine.cc:42', 'engine.cc:43'), ('null', '1')]:
            self.assertNotEqual(signature(crash), signature(other.replace(old, new)))
        self.assertNotEqual(signature('ax: 0000000000000001'), signature('ax: 0000000000000002'))

    def test_generated_report_clock_only(self):
        report = 'GENERATED Mar 2, 2025 9:05  AM 3 records dated Mar 1, 2025 9:05 AM'
        later = report.replace('Mar 2, 2025 9:05  AM', 'Apr 12, 2026 11:42 PM')
        self.assertEqual(signature(report), signature(later))
        footer = 'Report generated on  '
        self.assertEqual(signature(report.replace('GENERATED ', footer)),
                         signature(later.replace('GENERATED ', footer)))
        for changed in (later.replace('3 records', '4 records'), later.replace('9:05', '9:06')):
            self.assertNotEqual(signature(report), signature(changed))

    def test_generated_path_ids_preserve_relationships(self):
        a, b, c, d = (char * 24 for char in 'abcd')
        route = '/groups/{}/items/{}/owner/{}\n\n500 !== 403'
        original = signature(route.format(a, b, a))
        self.assertEqual(original, signature(route.format(c, d, c)))
        for changed in (route.format(c, d, d), route.format(c, c, c),
                        route.format(c, d, c).replace('403', '200'),
                        route.format(c, d, c).replace('items', 'orders')):
            self.assertNotEqual(original, signature(changed))
        for template in ('/items/{}0\n500 !== 403', '/items/{}-suffix\n500 !== 403',
                         '/items/{}\nexpected object', '/artifacts/{}\nother error\n500 !== 403',
                         '/items/{}\n500 !== 403\nexpected ' + a, 'digest={}', 'expected {}'):
            self.assertNotEqual(signature(template.format(a)), signature(template.format(b)))
