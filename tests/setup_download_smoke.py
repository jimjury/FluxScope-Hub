"""Official download/signature only. Never install or change the CI host."""
from pathlib import Path
import sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'desktop'))
from setup_wizard import download_tailscale
with tempfile.TemporaryDirectory() as d:
    path=download_tailscale(Path(d))
    assert path.is_file()
    print('PASS: official Tailscale installer downloaded; Authenticode and publisher verified; no installation')
