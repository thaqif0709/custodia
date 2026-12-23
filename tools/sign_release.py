"""Sign update files for the updater (see custodia/signing.py). Used by the build workflows.

    python tools/sign_release.py VERSION FILE [FILE ...]

Writes FILE.sig next to each file. The private key comes from the UPDATE_SIGNING_KEY
environment variable (a GitHub Actions secret). Without it nothing is signed and a warning
is printed, so builds keep working before signing is set up; but once the app has a
public key (custodia.signing.PUBLIC_KEY), a missing or mismatched key fails the build,
because the app would refuse the update.

    python tools/sign_release.py --new-key     makes a key pair (prints both halves)
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from custodia import signing  # noqa: E402


def main():
    if sys.argv[1:] == ["--new-key"]:
        import base64
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import (Encoding, NoEncryption,
                                                                  PrivateFormat)
        raw = Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw,
                                                         NoEncryption())
        priv = base64.b64encode(raw).decode()
        print("private:", priv)
        print("public: ", signing.public_of(priv))
        return 0
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    version, files = sys.argv[1], sys.argv[2:]
    key = os.environ.get("UPDATE_SIGNING_KEY", "").strip()
    if not key:
        if signing.PUBLIC_KEY:
            print("::error::UPDATE_SIGNING_KEY is not set, but the app requires signed updates")
            return 1
        print("::warning::UPDATE_SIGNING_KEY is not set: update files are not signed yet")
        return 0
    if signing.PUBLIC_KEY and signing.public_of(key) != signing.PUBLIC_KEY:
        print("::error::UPDATE_SIGNING_KEY does not match the public key in custodia/signing.py")
        return 1
    for f in files:
        p = Path(f)
        d = signing.sign(key, p.name, signing.sha256_file(p), version)
        sig = json.dumps(d, indent=1).encode()
        # prove it checks out the way the app will check it
        pub = signing.PUBLIC_KEY or signing.public_of(key)
        assert signing.verify(sig, p.name, version, pub) == d["sha256"]
        Path(f + ".sig").write_bytes(sig)
        print(f"signed {p.name} {version} sha256={d['sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
