import sys
from pathlib import Path

COMMON_ROOT = Path(__file__).resolve().parents[1] / "ioss-common"
if str(COMMON_ROOT) not in sys.path:
    sys.path.insert(0, str(COMMON_ROOT))
