import urllib.request
import json
import re

for url in [
    'https://api.github.com/repos/jimjury/FluxScope/actions/runs',
    'https://jimjury.github.io/FluxScope/',
    'https://api.github.com/repos/jimjury/FluxScope/releases/latest',
    'https://github.com/jimjury/FluxScope/actions',
    'https://github.com/jimjury/FluxScope/releases/tag/v1.1.0',
]:
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'FluxScope-validation'}), timeout=25)
        body = response.read().decode()
        data = json.loads(body) if 'api.github' in url else {}
        print(json.dumps({'url': url, 'status': response.status,
            'runs': [(x['id'], x['name'], x['status'], x['conclusion']) for x in data.get('workflow_runs', [])][:5],
            'assets': [(x['name'], x['size']) for x in data.get('assets', [])],
            'html': body[:120] if not data else '',
            'links': sorted(set(re.findall(r'/jimjury/FluxScope/(?:actions/runs|releases/download)/[^"<> ]+', body)))[:15]}))
    except Exception as exc:
        print(url, str(exc))
