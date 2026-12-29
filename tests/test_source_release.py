import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('source_release',ROOT/'tools/source_release.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)


class SourceOnlyScope(unittest.TestCase):
    def test_standalone_pairing_page_is_server_source_not_embedded_firmware(self):
        paths=['tools/access_registry.py','tools/access_gateway.py','tools/start_vm.py','web/portal/access.html','web/portal/access.js']
        self.assertTrue(module.validate_paths(paths))
        for path in paths:
            git_api=SimpleNamespace(run=lambda *a,**k:None,check_output=unittest.mock.Mock(side_effect=[path.encode()+b'\0',b'100644 blob '+b'a'*40+b'\t'+path.encode()+b'\n']))
            with patch.object(module,'subprocess',git_api):
                result=module.verify('a'*40,'b'*40,defer_components=True)
                self.assertTrue(result['source_changed'])
        for forbidden in ('web/portal/compute.js','runtime/web/app.js','firmware/main/main.c'):
            with self.assertRaises(ValueError):module.validate_paths([forbidden])

    def test_desktop_product_advances_source_only_after_all_desktop_gates(self):
        for path in ('desktop/manager.py','desktop/flasher_view.py','desktop/versions/manager'):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):module.validate_paths([path])
                self.assertTrue(module.validate_paths([path],desktop_tested=True))
        self.assertFalse(module.validate_paths(['desktop/tests/test_native_flows.py','docs/guide.md'],desktop_tested=True))

    def test_desktop_exception_requires_explicit_tested_mode_and_stays_scoped(self):
        paths=['runtime/app/server.py','tools/diagnostics.py','desktop/manager.py','desktop/versions/manager','tools/windows_version.py','tools/publish_desktop.sh']
        with self.assertRaises(ValueError):module.validate_paths(paths)
        self.assertTrue(module.validate_paths(paths,desktop_tested=True))
        for forbidden in ('firmware/main/main.c','firmware/VERSION','runtime/site/app.js','desktop/private/token.txt','desktop/private/token.py','desktop/secrets.json','runtime/models/private.pt'):
            with self.subTest(path=forbidden),self.assertRaises(ValueError):module.validate_paths([forbidden],desktop_tested=True)
    def test_server_sources_and_support_are_accepted(self):
        self.assertTrue(module.validate_paths(['runtime/app/storage.py','runtime/models/network.py','tools/remote_compute.py','runtime/tests/test_storage_io.py','tests/test_source_release.py','docs/�޸���¼.md','.github/workflows/source-only-release.yml']))

    def test_support_only_is_not_a_product_release(self):
        self.assertFalse(module.validate_paths(['tools/build_manual.py','.github/workflows/guide-screenshots.yml']))
        self.assertFalse(module.validate_paths(['docs/guide.md','README.md','tests/test_x.py']))
        self.assertFalse(module.validate_paths([]))
        self.assertFalse(module.validate_paths(['.github/workflows/hub3-tests.yml','.github/workflows/v1212-validation.yml']))

    def test_firmware_frontends_binaries_versions_and_unknown_changes_are_rejected(self):
        for path in ('firmware/VERSION','firmware/main/main.c','runtime/site/app.js','runtime/web/app.js','runtime/browser/bridge.js','web/portal/compute.js','desktop/manager.py','desktop/versions/manager','VERSION','runtime/models/private.pt','config/secret.json','.github/workflows/esp32-release.yml','.github/workflows/publish-hub.yml'):
            with self.subTest(path=path),self.assertRaises(ValueError):module.validate_paths([path])

    def test_path_aliases_do_not_bypass_scope(self):
        for path in ('/runtime/app/storage.py','runtime/app/../site/app.py','runtime//app/x.py','runtime\\app\\x.py','./runtime/app/x.py'):
            with self.subTest(path=path),self.assertRaises(ValueError):module.validate_paths([path])

    def test_real_git_diff_handles_deletion_and_rejects_component_rename(self):
        with tempfile.TemporaryDirectory() as folder:
            def git(*args):return subprocess.check_output(['git',*args],cwd=folder).decode().strip()
            git('init','-q');git('config','user.name','Source fixture');git('config','user.email','fixture@example.invalid')
            p=Path(folder);(p/'runtime/app').mkdir(parents=True);(p/'firmware').mkdir()
            (p/'runtime/app/old.py').write_text('old=1\n');(p/'firmware/VERSION').write_text('1.2.21\n');git('add','.');git('commit','-qm','base');base=git('rev-parse','HEAD')
            (p/'runtime/app/old.py').unlink();(p/'runtime/app/new.py').write_text('new=2\n');git('add','-A');git('commit','-qm','server');server=git('rev-parse','HEAD')
            original_run=subprocess.run;original_output=subprocess.check_output
            git_api=SimpleNamespace(run=lambda args,**kw:original_run(args,cwd=folder,**kw),check_output=lambda args,**kw:original_output(args,cwd=folder,**kw))
            with patch.object(module,'subprocess',git_api):
                result=module.verify(base,server)
                self.assertTrue(result['source_changed']);self.assertIn('runtime/app/old.py',result['paths'])
                self.assertTrue(module.verify(base,server,defer_components=True)['source_changed'])
                (p/'firmware/main.c').write_text('/* component integration */\n');git('add','.');git('commit','-qm','component');mixed=git('rev-parse','HEAD')
                with self.assertRaises(ValueError):module.verify(base,mixed)
                plan=module.verify(base,mixed,defer_components=True)
                self.assertFalse(plan['source_changed']);self.assertTrue(plan['deferred_to_component_release'])
                self.assertEqual(plan['component_paths'],['firmware/main.c'])
                git('mv','firmware/VERSION','runtime/app/renamed.py');git('commit','-qm','forbidden rename');head=git('rev-parse','HEAD')
                with self.assertRaises(ValueError):module.verify(base,head)

    def test_invalid_commit_input_is_rejected_before_subprocess(self):
        with patch.object(module.subprocess,'run') as run:
            with self.assertRaises(ValueError):module.verify('--help','a'*40)
            run.assert_not_called()

    def test_symlink_cannot_masquerade_as_python_source(self):
        git_api=SimpleNamespace(run=lambda *a,**k:None,check_output=unittest.mock.Mock(side_effect=[b'runtime/app/link.py\0',b'120000 blob '+b'a'*40+b'\truntime/app/link.py\n']))
        with patch.object(module,'subprocess',git_api),self.assertRaisesRegex(ValueError,'regular source file'):
            module.verify('a'*40,'b'*40)

    def test_component_deferral_does_not_accept_unknown_only_changes(self):
        git_api=SimpleNamespace(run=lambda *a,**k:None,check_output=unittest.mock.Mock(side_effect=[b'config/secret.json\0',b'100644 blob '+b'a'*40+b'\tconfig/secret.json\n']))
        with patch.object(module,'subprocess',git_api),self.assertRaises(ValueError):
            module.verify('a'*40,'b'*40,defer_components=True)


if __name__=='__main__':unittest.main()
