#!/usr/bin/env python3
# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Run the regression suite without reading or writing a personal account."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='signaldesk-tests-') as folder:
        env = dict(os.environ, RESEARCH_DATA_DIR=folder, PYTHONDONTWRITEBYTECODE='1')
        result = subprocess.run(
            [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v'],
            cwd=Path(__file__).resolve().parent, env=env)
    sys.exit(result.returncode)
