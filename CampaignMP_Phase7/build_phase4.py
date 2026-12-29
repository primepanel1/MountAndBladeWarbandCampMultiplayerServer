"""Safety stub: this folder is Phase 5. Do not compile into Phase 4 modules."""
from __future__ import print_function

import subprocess
import sys
from pathlib import Path

print("CampaignMP_Phase5/build_phase4.py will NOT touch Phase 4.")
print("Compiling Phase 5 instead. Use build_phase5.py a|b next time.")
here = Path(__file__).resolve().parent
rc = subprocess.call([sys.executable, str(here / "build_phase5.py")] + sys.argv[1:])
sys.exit(rc)
