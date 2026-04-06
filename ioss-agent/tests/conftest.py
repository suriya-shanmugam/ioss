import sys
from pathlib import Path


TESTS_DIR = Path(__file__).resolve().parent
AGENT_ROOT = TESTS_DIR.parent
REPO_ROOT = AGENT_ROOT.parent
COMMON_ROOT = REPO_ROOT / "ioss-common"

for path in (str(AGENT_ROOT), str(COMMON_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)
