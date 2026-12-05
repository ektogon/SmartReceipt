"""Guard that the application starts without importing the ML stack."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCRIPT = r"""
import sys
import tempfile
from pathlib import Path

from config import Settings
from api.main import create_app

workdir = Path(tempfile.mkdtemp())
settings = Settings(
    database_url=f"sqlite:///{(workdir / 'test.db').as_posix()}",
    data_dir=workdir / "data",
    ocr_backend="auto",
    categorizer_backend="keyword",
)
create_app(settings)

heavy = [
    name
    for name in ("paddleocr", "paddle", "torch", "sentence_transformers")
    if name in sys.modules
]
print("heavy modules:", heavy)
assert not heavy, f"ML modules imported at startup: {heavy}"
"""


def test_app_startup_does_not_import_ml() -> None:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONPATH"] = str(ROOT)
    completed = subprocess.run(
        [sys.executable, "-c", SCRIPT],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert "heavy modules: []" in completed.stdout
