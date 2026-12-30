#!/usr/bin/env python3
"""Check every release signature against the public key built into rolodex.py.

    python3 scripts/verify-release-sigs.py <rolodex.py> <artifact dir> <version>

The release job runs this after signing and before publishing. A signing secret that is not
the private half of RELEASE_PUBLIC_KEY_B64 (a bad paste, a regenerated key) still signs
without error, and every shipped install then refuses the update. This makes that a failed
release instead. Needs only `cryptography`: rolodex.py is read as text, never imported,
because importing it needs GTK.

Each artifact needs both: <asset>.sig over its bytes, and <asset>.sig2 over its name, the
version and its SHA-256 (docs/specs/ROLO-0037-auto-update.md, INV-18). <version> must also be
rolodex.py's own __version__: a build that installs as an older version is offered for ever.

Exit 0 when every artifact has both and they verify, or when none has either (signing was
skipped because the secret is unset; the job has already warned). Exit 1 otherwise.
"""

import ast
import base64
import glob
import hashlib
import os
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def shipped_constant(source_path: str, name: str) -> str:
    with open(source_path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and getattr(node.targets[0], "id", None) == name):
            return node.value.value
    raise SystemExit(f"no {name} assignment in {source_path}")


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__, file=sys.stderr)
        return 2
    key = Ed25519PublicKey.from_public_bytes(
        base64.b64decode(shipped_constant(argv[1], "RELEASE_PUBLIC_KEY_B64")))
    built = shipped_constant(argv[1], "__version__")
    if built != argv[3]:
        print(f"the release is tagged {argv[3]}, but rolodex.py says {built}", file=sys.stderr)
        return 1
    artifacts = sorted(p for p in glob.glob(os.path.join(argv[2], "*"))
                       if not p.endswith((".sig", ".sig2")))
    if not artifacts:
        print(f"no artifacts under {argv[2]}", file=sys.stderr)
        return 1
    if not any(os.path.exists(p + s) for p in artifacts for s in (".sig", ".sig2")):
        print("no signatures present: signing was skipped, nothing to verify")
        return 0
    failed = 0
    for path in artifacts:
        with open(path, "rb") as fh:
            data = fh.read()
        # The same text as update_statement() in rolodex.py, which is not importable here.
        statement = (f"tinbox-update-1\n{os.path.basename(path)}\n{argv[3]}\n"
                     f"{hashlib.sha256(data).hexdigest()}\n").encode()
        for suffix, message in ((".sig", data), (".sig2", statement)):
            try:
                with open(path + suffix, "rb") as fh:
                    key.verify(fh.read(), message)
                print(f"verified {path}{suffix}")
            except FileNotFoundError:
                print(f"MISSING signature {path}{suffix}", file=sys.stderr)
                failed += 1
            except InvalidSignature:
                print(f"BAD signature {path}{suffix}: signed with a key other than the one in "
                      "rolodex.py, or for another file name or version", file=sys.stderr)
                failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
