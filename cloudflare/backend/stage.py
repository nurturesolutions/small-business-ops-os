"""Stage the shared local/Worker validation code; do not edit the generated copy."""
from pathlib import Path
from shutil import copyfile

here = Path(__file__).resolve().parent
copyfile(here.parent.parent / "app" / "core.py", here / "src" / "core.py")
