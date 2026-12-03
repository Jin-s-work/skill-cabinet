"""Explicit test-fixture allocation; importing this helper never writes."""
from pathlib import Path

def workspace(root):
 path=Path(root)/'.tmp'
 path.mkdir(parents=True,exist_ok=True)
 return path
