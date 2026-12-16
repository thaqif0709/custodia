"""CI check of the updater's swap: python tools/update_swap_test.py INSTALLED UPDATE_FILE
Starts the same swap the app does when it installs an update (as if INSTALLED were the
running app and UPDATE_FILE the download), then exits so the swap can go ahead."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from custodia import updater  # noqa: E402

installed, update = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
updater.target = lambda: installed
updater.install(update)
print("swap started for", installed)
