import sys
from pathlib import Path

# The module's own code (`module`, `components`) is imported by top-level name, as Pulumi does
_MODULE_HOME: Path = Path(__file__).resolve().parents[1]
_APP_HOME: Path = _MODULE_HOME.parents[3]

for _path in (_MODULE_HOME, _APP_HOME):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
