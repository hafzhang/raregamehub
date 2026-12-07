import sys, importlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
other = importlib.import_module("other_spiders")

def fetch_today():
    return other.fetch_fortkrillion()
