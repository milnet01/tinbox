#!/usr/bin/env python3
"""Generate the Rolodex release-signing keypair (ROLO-0037, D4).

DO NOT paste a new key over the shipped one: every installed copy accepts only updates signed
with the key it holds, so it would refuse every later release, for good. The real key has been in
place since 2026-09-21. The Windows update test uses this script to make throwaway keys.

It writes the private key to a file you must keep off this repository, and
prints the public half to paste into rolodex.py's RELEASE_PUBLIC_KEY_B64.

    python3 scripts/gen-signing-key.py

Why the halves go to different places:

  * The PUBLIC half is committed into rolodex.py. It is public by definition, and baking it
    in at build time instead would mean each binary trusts whatever key the workflow happened
    to hold — which is the property signing exists to remove.

  * The PRIVATE half never enters the repository. Add it as the repository secret
    ROLODEX_SIGNING_KEY (Settings -> Secrets and variables -> Actions), and keep your local
    copy somewhere backed up. Losing it means future releases cannot be signed by the key
    already shipped in users' binaries, and there is no recovery: those binaries will refuse
    every update that follows. Treat it like the master password.
"""

import base64
import os
import stat
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

OUT = "rolodex-signing.key"


def main() -> int:
    if os.path.exists(OUT):
        print(f"refusing to overwrite {OUT} — move it aside first", file=sys.stderr)
        return 1

    private = Ed25519PrivateKey.generate()

    # 0600 from creation, never a chmod afterwards: a private key must not exist, even for an
    # instant, at a mode another user could read. Same rule the vault's own writes follow.
    fd = os.open(OUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(
            private.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
        )

    public_b64 = base64.b64encode(
        private.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
    ).decode()

    mode = stat.S_IMODE(os.stat(OUT).st_mode)
    print(f"private key written to ./{OUT} (mode {mode:o})")
    print()
    print("For a TEST build only. Replacing the key rolodex.py ships would make every installed")
    print("copy refuse all later updates, with no way back.")
    print()
    print(f'   RELEASE_PUBLIC_KEY_B64 = "{public_b64}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
