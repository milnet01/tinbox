"""scripts/verify-release-sigs.py: the release job's last check before publishing.

It must fail a release signed by any key other than the one rolodex.py ships, because shipped
installs refuse every update such a release offers.
"""

import base64
import hashlib
import os
import subprocess
import sys

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

import rolodex

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "scripts", "verify-release-sigs.py")


def _run(source, out_dir, version="9.9.9"):
    return subprocess.run([sys.executable, SCRIPT, str(source), str(out_dir), version],
                          capture_output=True, text=True, check=False)


def _release(tmp_path, signer, shipped):
    """A fake rolodex.py shipping `shipped`'s public key, and two artifacts signed by `signer`."""
    pub = shipped.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    source = tmp_path / "rolodex.py"
    source.write_text('__version__ = "9.9.9"\n'
                      f'RELEASE_PUBLIC_KEY_B64 = "{base64.b64encode(pub).decode()}"\n')
    out = tmp_path / "out"
    out.mkdir()
    for name in ("rolodex-linux-x86_64", "rolodex.flatpak"):
        data = name.encode() * 100
        (out / name).write_bytes(data)
        (out / (name + ".sig")).write_bytes(signer.sign(data))
        digest = hashlib.sha256(data).hexdigest()
        statement = f"tinbox-update-1\n{name}\n9.9.9\n{digest}\n".encode()
        (out / (name + ".sig2")).write_bytes(signer.sign(statement))
    return source, out


def test_signatures_from_the_shipped_key_pass(tmp_path):
    key = Ed25519PrivateKey.generate()
    result = _run(*_release(tmp_path, key, key))
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("verified") == 4


def test_signatures_from_another_key_fail_the_release(tmp_path):
    result = _run(*_release(tmp_path, Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()))
    assert result.returncode == 1
    assert "BAD signature" in result.stderr


@pytest.mark.parametrize("suffix", [".sig", ".sig2"])
def test_one_bad_signature_fails_the_release(tmp_path, suffix):
    """Each kind alone: builds up to 2.5.0 check only .sig, later ones only .sig2."""
    key = Ed25519PrivateKey.generate()
    source, out = _release(tmp_path, key, key)
    (out / f"rolodex.flatpak{suffix}").write_bytes(key.sign(b"something else"))
    result = _run(source, out)
    assert result.returncode == 1
    assert f"BAD signature {out}/rolodex.flatpak{suffix}" in result.stderr


def test_a_tag_that_is_not_the_builds_own_version_fails_the_release(tmp_path):
    """Installed, such a build would still call itself the old version and be offered the same
    update for ever."""
    key = Ed25519PrivateKey.generate()
    source, out = _release(tmp_path, key, key)
    source.write_text(source.read_text().replace("9.9.9", "9.9.8"))
    result = _run(source, out)
    assert result.returncode == 1
    assert "9.9.8" in result.stderr


@pytest.mark.parametrize("suffix", [".sig", ".sig2"])
def test_one_missing_signature_fails_the_release(tmp_path, suffix):
    key = Ed25519PrivateKey.generate()
    source, out = _release(tmp_path, key, key)
    (out / f"rolodex.flatpak{suffix}").unlink()
    result = _run(source, out)
    assert result.returncode == 1
    assert "MISSING signature" in result.stderr


def test_unsigned_release_is_left_to_the_signing_step_warning(tmp_path):
    key = Ed25519PrivateKey.generate()
    source, out = _release(tmp_path, key, key)
    for sig in out.glob("*.sig*"):
        sig.unlink()
    assert _run(source, out).returncode == 0


def test_reads_the_real_shipped_key(tmp_path):
    # A rename or reformat of either constant in rolodex.py must break this, not the release job.
    (tmp_path / "out").mkdir()
    (tmp_path / "out" / "a").write_bytes(b"x")
    result = _run(os.path.join(REPO, "rolodex.py"), tmp_path / "out", rolodex.__version__)
    assert result.returncode == 0, result.stderr
