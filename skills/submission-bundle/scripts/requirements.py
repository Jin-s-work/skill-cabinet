"""Compatibility entry point for the renamed Parcel skill."""
from pathlib import Path
import runpy
import sys

scripts = Path(__file__).resolve().parents[2] / "parcel" / "scripts"
sys.path.insert(0, str(scripts))
globals().update(runpy.run_path(str(scripts / Path(__file__).name), run_name=__name__))
