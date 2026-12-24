"""Semantic navigation assertions shared only by browser acceptance tests."""
from urllib.parse import parse_qs,urlsplit

def saved_run_matches(url,origin,*,expected_run=None,profile='soc'):
    target=urlsplit(str(url));query=parse_qs(target.query,keep_blank_values=True)
    runs=query.get('run',[]);profiles=query.get('profile',['soc'])
    return (target.scheme,target.netloc)==(origin.scheme,origin.netloc) and target.path=='/fluxscope/' and len(runs)==1 and bool(runs[0]) and (expected_run is None or runs[0]==expected_run) and profiles==[profile]

def wait_for_saved_run(page,*,origin,expected_run=None,profile='soc',timeout=30000):
    expected_origin=urlsplit(origin)
    try:page.wait_for_url(lambda url:saved_run_matches(url,expected_origin,expected_run=expected_run,profile=profile),timeout=timeout)
    except Exception as error:
        error.add_note('Expected saved run '+str(expected_run)+' in '+profile+'; actual URL: '+page.url)
        raise
    return parse_qs(urlsplit(page.url).query)['run'][0]
