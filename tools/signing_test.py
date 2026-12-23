"""CI check for signed updates (custodia/signing.py, the updater and tools/sign_release.py),
with a throwaway key and a fake release server: a correctly signed update installs, and a
tampered file, a missing signature, a signature made with another key, one for another
version and one for the other system's file are all refused."""
import io
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from custodia import signing, updater  # noqa: E402

results = []


def check(name, ok, detail=""):
    results.append((name, ok))
    print("PASS" if ok else "FAIL", name, detail, flush=True)


def new_key():
    out = subprocess.run([sys.executable, str(ROOT / "tools/sign_release.py"), "--new-key"],
                         capture_output=True, text=True, check=True).stdout
    priv = out.split("private:")[1].split()[0]
    pub = out.split("public:")[1].split()[0]
    return priv, pub


priv, pub = new_key()
other_priv, _ = new_key()
tmp = Path(tempfile.mkdtemp())
asset = tmp / updater.ASSET
asset.write_bytes(os.urandom(200_000))


sys.path.insert(0, str(ROOT / "tools"))
import contextlib  # noqa: E402
import sign_release  # noqa: E402


def sign(key, version, path=asset):
    """Run the build's signing tool (in this process, so it sees signing.PUBLIC_KEY)."""
    saved_argv, saved_env = sys.argv, os.environ.get("UPDATE_SIGNING_KEY")
    sys.argv = ["sign_release.py", version, str(path)]
    if key is None:
        os.environ.pop("UPDATE_SIGNING_KEY", None)
    else:
        os.environ["UPDATE_SIGNING_KEY"] = key
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = sign_release.main()
    finally:
        sys.argv = saved_argv
        if saved_env is None:
            os.environ.pop("UPDATE_SIGNING_KEY", None)
        else:
            os.environ["UPDATE_SIGNING_KEY"] = saved_env
    return code, buf.getvalue()


code, out = sign(priv, "9.9.9")
check("the build's signing tool signs", code == 0 and Path(str(asset) + ".sig").exists(), out.strip())

# ----- a fake github.com for the updater -----
FILES = {}


class Resp(io.BytesIO):
    def __init__(self, data, url, status=200, headers=None):
        super().__init__(data)
        self.status, self._url, self.headers = status, url, headers or {}

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def fake_get(url, timeout=20, method="GET", headers=None):
    if url.endswith("/releases/latest"):
        return Resp(b"", f"https://github.com/{updater.REPO}/releases/tag/v9.9.9")
    if url not in FILES:
        raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
    data = FILES[url]
    if headers and headers.get("Range") == "bytes=0-0":
        return Resp(data[:1], url, 206, {"Content-Range": f"bytes 0-0/{len(data)}"})
    return Resp(data, url, 200, {"Content-Length": str(len(data))})


updater._get = fake_get
updater.VERSION, updater.CHANNEL = "1.0.0", updater.STABLE
updater.target = lambda: tmp / "installed" / updater.ASSET
(tmp / "installed").mkdir()
URL = f"{updater.DOWNLOAD}/v9.9.9/{updater.ASSET}"


def publish(data, sig):
    FILES.clear()
    FILES[URL] = data
    if sig is not None:
        FILES[URL + ".sig"] = sig


def attempt():
    """check + download, as the app does: the update, or the error that stopped it."""
    try:
        u = updater.check(updater.STABLE)
        if u is None:
            return None, "no update"
        return updater.download(u), ""
    except OSError as ex:
        return None, str(ex)


good_data, good_sig = asset.read_bytes(), Path(str(asset) + ".sig").read_bytes()
signing.PUBLIC_KEY = pub

publish(good_data, good_sig)
got, err = attempt()
check("a correctly signed update downloads", got is not None and got.read_bytes() == good_data, err)

publish(good_data[:-1] + bytes([good_data[-1] ^ 1]), good_sig)
got, err = attempt()
check("a tampered update is refused", got is None and "doesn't match" in err, err)

publish(good_data, None)
got, err = attempt()
check("an unsigned update is refused", got is None and "isn't signed" in err, err)

forged = signing.sign(other_priv, updater.ASSET, signing.sha256_file(asset), "9.9.9")
publish(good_data, json.dumps(forged).encode())       # made with someone else's key
got, err = attempt()
check("a signature made with another key is refused", got is None and "not valid" in err, err)

sign(priv, "9.9.8")
publish(good_data, Path(str(asset) + ".sig").read_bytes())
got, err = attempt()
check("a signature for another version is refused", got is None and "9.9.8" in err, err)

other_name = "Custodia.exe" if updater.ASSET != "Custodia.exe" else "Custodia-macOS.zip"
other = tmp / other_name
other.write_bytes(good_data)
sign(priv, "9.9.9", other)
publish(good_data, Path(str(other) + ".sig").read_bytes())
got, err = attempt()
check("a signature for the other system's file is refused", got is None and other_name in err, err)

publish(good_data, b"{not json")
got, err = attempt()
check("a garbled signature file is refused", got is None and "unreadable" in err, err)

# the build tool must refuse to sign with a key that doesn't match the app's public key
code, out = sign(other_priv, "9.9.9")
check("the build fails when its key doesn't match the app", code != 0 and "does not match" in out,
      out.strip()[:120])
code, out = sign(None, "9.9.9")
check("the build fails without the key once the app requires signatures",
      code != 0 and "requires signed updates" in out, out.strip()[:120])
signing.PUBLIC_KEY = None
code, out = sign(None, "9.9.9")
check("before signing is set up, the build only warns", code == 0 and "not signed yet" in out,
      out.strip()[:120])

# before signing is set up, updates work as they did
signing.PUBLIC_KEY = None
publish(good_data, None)
got, err = attempt()
check("without a public key in the app, updates work as before", got is not None, err)

failed = [n for n, ok in results if not ok]
print("RESULT", "ok" if not failed else "FAIL " + ", ".join(failed))
sys.exit(1 if failed else 0)
