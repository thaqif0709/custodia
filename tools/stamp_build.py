"""Write custodia/_build.py for a packaged build: python tools/stamp_build.py CHANNEL COMMIT
The version is custodia.__version__; the updater compares against these values."""
import pathlib
import re
import sys

channel, commit = sys.argv[1], sys.argv[2]
root = pathlib.Path(__file__).resolve().parent.parent
version = re.search(r'__version__\s*=\s*"([^"]+)"', (root / "custodia/__init__.py").read_text()).group(1)
(root / "custodia/_build.py").write_text(
    f"VERSION = {version!r}\nCOMMIT = {commit!r}\nCHANNEL = {channel!r}\n")
print("stamped", version, commit[:7], channel)
