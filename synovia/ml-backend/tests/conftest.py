"""Put synovia/ml-backend on sys.path; the modules are flat files, not a package."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
