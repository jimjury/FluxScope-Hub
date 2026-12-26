import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_manual', ROOT / 'tools/build_manual.py')
manual = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manual)


class ManualPackageTests(unittest.TestCase):
    def test_repository_references_keep_working_outside_offline_docs(self):
        text = '<a href="../runtime/docs/DATA_FORMAT.md#schema">contract</a><a href="../OPERATIONS_CN.md">maintenance</a>'
        rewritten = manual.offline_links(text, 'USER_GUIDE_CN.md')
        self.assertIn('https://github.com/jimjury/FluxScope-Hub/blob/main/runtime/docs/DATA_FORMAT.md#schema', rewritten)
        nested = manual.offline_links('<a href="../OPERATIONS_CN.md">maintenance</a>', 'history/README.md')
        self.assertIn('href="../OPERATIONS_CN.html"', nested)

    def test_links_assets_and_existing_validation_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); docs = root / 'docs'; out = root / 'out'
            docs.mkdir(); (docs / 'history').mkdir(); (docs / 'images').mkdir()
            (docs / 'USER_GUIDE_CN.md').write_text('[维护](OPERATIONS_CN.md#start) [外部](https://example.invalid/x.md) ![图](images/a.png)', encoding='utf-8')
            (docs / 'OPERATIONS_CN.md').write_text('[历史](history/README.md)', encoding='utf-8')
            (docs / 'history/README.md').write_text('[返回](../OPERATIONS_CN.md)', encoding='utf-8')
            (docs / 'images/a.png').write_bytes(b'image')
            (out / 'screenshots').mkdir(parents=True)
            (out / 'screenshots/browser-result.png').write_bytes(b'screenshot')
            (out / 'VALIDATION.json').write_text('{}')
            (out / 'FluxScope_Guide_Example.zip').write_bytes(b'example')
            manual.build(out, docs)
            guide = (out / 'FluxScope_Manual_CN.html').read_text(encoding='utf-8')
            self.assertIn('OPERATIONS_CN.html#start', guide)
            self.assertIn('https://example.invalid/x.md', guide)
            self.assertIn('screenshots/browser-result.png', guide)
            self.assertIn('images/a.png', guide)
            self.assertEqual((out / 'FluxScope_Guide_Example.zip').read_bytes(), b'example')
            self.assertEqual((out / 'images/a.png').read_bytes(), b'image')
            self.assertTrue((out / 'history/README.html').is_file())

    def test_overlapping_output_is_rejected_before_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            docs = Path(directory) / 'docs'; docs.mkdir()
            for out in (docs, docs / 'output', docs.parent):
                with self.subTest(out=out), self.assertRaises(ValueError):
                    manual.build(out, docs)

    def test_current_maintenance_entries_are_in_offline_package(self):
        with tempfile.TemporaryDirectory() as directory:
            out = manual.build(Path(directory) / 'manual')
            for name in ('OPERATIONS_CN', 'FIRST_RUN_SETUP', 'VM_DEPLOY', 'MANAGER_SERVICE_LIFECYCLE', 'COMPONENT_RELEASE_POLICY_CN', 'SYSTEM_MAINTENANCE_CN', 'history/README'):
                self.assertTrue((out / (name + '.html')).is_file(), name)


if __name__ == '__main__':
    unittest.main()
