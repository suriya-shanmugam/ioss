import sys
from pathlib import Path

# This file is required to make Python treat the directory as a package.

COMMON_ROOT = Path(__file__).resolve().parents[2] / "ioss-common"
if str(COMMON_ROOT) not in sys.path:
    sys.path.insert(0, str(COMMON_ROOT))
