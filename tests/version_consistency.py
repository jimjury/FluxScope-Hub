from pathlib import Path
import json,re
root=Path(__file__).resolve().parents[1]
v=(root/'VERSION').read_text().strip()
assert re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)',v)
assert json.loads((root/'runtime/site/catalog.json').read_text())['version']==v
assert f"VERSION = '{v}'" in (root/'runtime/app/storage.py').read_text()
assert f"'version':'{v}'" in (root/'tools/share_vm.py').read_text()
assert (root/'CHANGELOG.md').read_text().startswith('# V'+v+'\n')
print('PASS: unified semantic release version '+v)
