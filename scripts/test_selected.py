"""Run selected tests using only the existing disposable test database."""

import os
import sys

from phase3 import ROOT, database

os.chdir(ROOT)
engine = database("careerpilot_test")
try:
    os.environ["TEST_DATABASE_URL"] = os.environ["DATABASE_URL"]
    import pytest

    raise SystemExit(pytest.main(["-q", *sys.argv[1:]]))
finally:
    engine.dispose()
