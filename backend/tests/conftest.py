"""Tests run fully offline against a throwaway storage directory."""
import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="gapfinder-test-")
os.environ["STORAGE_DIR"] = _tmp
os.environ["LLM_PROVIDER"] = "offline"
os.environ["GEMINI_API_KEY"] = ""

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
