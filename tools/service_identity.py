"""Shared compatibility import; standalone runtime owns the implementation."""
import sys
from pathlib import Path
if not getattr(sys,"frozen",False):
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"runtime"))
from app.service_identity import *
