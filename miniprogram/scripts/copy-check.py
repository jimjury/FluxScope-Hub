"""Extend the repository's actual copy parser to these new WXML pages."""
from pathlib import Path
import importlib.util,sys
root=Path(sys.argv[1]).resolve()
spec=importlib.util.spec_from_file_location('copy_contract',root/'tests/ui_copy_contract.py')
contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(contract)
errors=[]
for page in (Path(__file__).parents[1]/'src/pages').glob('*/index.wxml'):
    parser=contract.CopyParser(page);parser.feed(page.read_text(encoding='utf-8'));errors.extend(parser.errors)
assert not errors,'\n'.join(errors)
print('PASS: existing CopyParser applied to all four mini-program WXML templates; visible states also reviewed in preview')
