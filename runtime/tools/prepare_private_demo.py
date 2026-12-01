"""Prepare local-only demonstration files. Never used by publication workflows."""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
catalog = json.loads((ROOT / 'config/catalog.json').read_text(encoding='utf-8'))
stage = ROOT / 'publish/FluxScope'
output = ROOT / 'packages/FluxScope_PrivateDemo'
output.mkdir(parents=True, exist_ok=True)
manifest = []
for model_file in sorted((stage / 'library/weights').glob('*.flux.json')):
    weight = next(w for w in catalog['weights'] if w['id'] == model_file.name.removesuffix('.flux.json')) if hasattr(str, 'removesuffix') else next(w for w in catalog['weights'] if w['id'] == model_file.name[:-10])
    level = 'Bottleneck-level' if 'final8' in weight['collection'] else 'GRU-level'
    family = 'LG' if weight['dataset'] == 'lg' else 'Panasonic'
    name = '{}_{}_{}C_{}'.format(family, level, weight['temperature'], weight['condition'])
    folder = output / name
    folder.mkdir(exist_ok=True)
    data = next(d for d in catalog['datasets'] if d['dataset'] == weight['dataset'] and d['temperature'] == weight['temperature'] and d['condition'] == weight['condition'] and d['kind'] == 'raw')
    shutil.copy2(str(model_file), str(folder / (name + '.flux.json')))
    shutil.copy2(str(stage / data['path']), str(folder / (name + '_2000points.csv')))
    manifest.append({'name': name, 'points': 2000, 'model': name + '/' + name + '.flux.json', 'data': name + '/' + name + '_2000points.csv'})
(output / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
(output / 'README.txt').write_text('仅限本地演示，不上传GitHub。\n网址：https://jimjury.github.io/FluxScope/\n打开资源管理，先导入同一子文件夹中的CSV数据，再导入.flux.json模型，模型名称可填子文件夹名称。\n模型文件已包含训练时的归一化参数，选择原始输入，无需另选scaler。\n返回推理页面，确认信任自己导入的模型，再开始。速度可调为1倍或最快。\n数据为前2000点节选；浏览器推理在本机执行，文件不发送到GitHub。\n.flux.json为兼容GRU的浏览器格式，不能直接用.pt替代；其他模型可用本地完整版。\n', encoding='utf-8')
archive = ROOT / 'Archive/20261128_publication_source_only'
archive.mkdir(parents=True, exist_ok=True)
shutil.copy2(str(ROOT / 'app/web_export.py'), str(archive / 'web_export.py'))
print(json.dumps({'output': str(output), 'groups': len(manifest)}, ensure_ascii=True))
