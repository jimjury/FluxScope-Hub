"""Scope gate for the existing independently tested source update channel.

Server fixes may advance source-stable after regressions and verification of
unchanged published firmware bytes. Desktop sources additionally require explicit
all-desktop validation and independent component releases. Device firmware/UI
remain excluded. This module does not move refs or publish assets.
"""
import argparse
import json
from pathlib import PurePosixPath
import re
import subprocess

PRODUCT_FILES={'tools/start_vm.py','tools/access_registry.py','tools/access_gateway.py','web/portal/access.html','web/portal/access.js','tools/fluxscope_cli.py','runtime/app/requirements-serial.txt','tools/share_vm.py','tools/remote_compute.py','tools/resource_catalog.py',
               'tools/prepare_cache.py','tools/cache_io.py','tools/browser_assets.py',
               'tools/service_identity.py','tools/diagnostics.py','tools/ota_mirror.py'}
SUPPORT_FILES={'README.md','CHANGELOG.md','AGENTS.md','tools/source_release.py',
               'tools/build_manual.py','.github/workflows/guide-screenshots.yml',
               '.github/workflows/source-only-release.yml','.github/workflows/source-validation.yml',
               '.github/workflows/hub3-tests.yml','.github/workflows/v1212-validation.yml'}


def validate_paths(paths,desktop_tested=False):
    product=False
    for path in paths:
        parts=path.split('/')
        if not path or PurePosixPath(path).is_absolute() or '\\' in path or any(p in ('','.','..') for p in parts):
            raise ValueError('Invalid source path: '+path)
        backend=path.endswith('.py') and path.startswith(('runtime/app/','runtime/models/','runtime/sdk/'))
        if backend or path in PRODUCT_FILES:
            product=True
        elif desktop_tested and (((len(parts)==2 and parts[0]=='desktop' or len(parts)==3 and parts[:2]==['desktop','tests']) and path.endswith('.py') or path in ('desktop/compatibility.json','desktop/requirements-build.txt','desktop/versions/manager','desktop/versions/pc','desktop/versions/flasher')) or path in ('tools/windows_version.py','tools/build_manager.py','tools/publish_desktop.sh','.github/workflows/desktop-components.yml','.github/workflows/desktop-validation.yml','.github/workflows/windows-tools.yml')):
            # Only used by the workflow requiring all three packaged desktop builds.
            # Desktop program files are also distributed by source-stable.
            if path.startswith('desktop/') and not path.startswith('desktop/tests/'):product=True
            # Firmware, device web bundle and inference mathematics remain outside this exception.
            continue
        elif path in SUPPORT_FILES or path.startswith(('tests/','runtime/tests/','docs/')):
            continue
        else:
            raise ValueError('Requires component release, not source-only publication: '+path)
    return product


def verify(baseline,commit,desktop_tested=False,defer_components=False):
    for value in (baseline,commit):
        if not re.fullmatch('[a-f0-9]{40}',value):raise ValueError('Expected exact commit SHA')
    subprocess.run(['git','merge-base','--is-ancestor',baseline,commit],check=True)
    raw=subprocess.check_output(['git','diff','--name-only','--no-renames','-z',baseline,commit])
    paths=[p for p in raw.decode('utf-8').split('\0') if p]
    # Do not let a new symlink masquerade as a Python source file.
    for path in paths:
        entry=subprocess.check_output(['git','ls-tree',commit,'--',path]).decode('utf-8').strip()
        if entry and entry.split()[0] not in ('100644','100755'):raise ValueError('Not a regular source file: '+path)
    # Main may integrate component work without publishing its installation assets.
    # Such a tree is never eligible for source-stable; keep the strict publisher
    # unchanged and report a deliberate deferral, not a successful source release.
    gateway_pages={'web/portal/access.html','web/portal/access.js'}
    component_paths=[p for p in paths if p not in gateway_pages and p.startswith(('firmware/','runtime/site/','runtime/web/','web/portal/'))]
    if defer_components and component_paths:
        return {'baseline':baseline,'commit':commit,'source_changed':False,
                'deferred_to_component_release':True,'component_paths':component_paths,'paths':paths}
    changed=validate_paths(paths,desktop_tested)
    return {'baseline':baseline,'commit':commit,'source_changed':changed,'paths':paths}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('baseline');parser.add_argument('commit')
    parser.add_argument('--desktop-tested',action='store_true')
    parser.add_argument('--defer-components',action='store_true',
                        help='Record mixed component integration without publishing source-stable')
    args=parser.parse_args()
    print(json.dumps(verify(args.baseline,args.commit,args.desktop_tested,args.defer_components),ensure_ascii=False,indent=2))


if __name__=='__main__':main()
