import io
import json
import urllib.request
import zipfile
from pathlib import Path

url = 'https://github.com/jimjury/FluxScope/releases/download/v1.1.0/FluxScope-local-v1.1.0.zip'
response = urllib.request.urlopen(url, timeout=40)
payload = response.read()
archive = zipfile.ZipFile(io.BytesIO(payload))
names = archive.namelist()
result = {'repository': 'https://github.com/jimjury/FluxScope', 'release_url': url,
          'release_http_status': response.status, 'release_bytes': len(payload),
          'release_files': len(names), 'archive_integrity_error': archive.testzip(),
          'private_assets_in_archive': [x for x in names if '/library/' in '/' + x],
          'pages_status': 'blocked: owner must enable Settings > Pages > GitHub Actions',
          'pages_workflow_run': 46120710060,
          'release_workflow_run': 46120704925}
assert not result['private_assets_in_archive']
assert any(x.endswith('main.py') for x in names)
assert any(x.endswith('browser/gru-worker.js') for x in names)
Path('reports/GITHUB_PUBLICATION.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result))
