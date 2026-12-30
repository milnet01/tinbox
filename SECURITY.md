# Security Policy

Genre: prose
Status: active

Tinbox stores credentials. Security is the whole point of the app, so this document
describes both how it protects data and how to report a problem.

## Threat model

**What Tinbox protects against**

- **Theft of the vault file at rest.** `contacts.vault` is encrypted; without the master
  password it is a blob of ciphertext. An attacker who copies the file must brute-force the
  master password against a deliberately slow key-derivation function.
- **Casual shoulder-surfing.** Sensitive fields are masked in the UI until explicitly revealed.

**What Tinbox does *not* protect against**

- **A compromised machine.** Once the vault is unlocked, the master password and decrypted
  data live in this process's memory in plaintext. Malware, a memory scraper, or a root user
  on the same machine can read them. Tinbox is a data-at-rest tool, not an anti-malware tool.
- **A weak master password.** The encryption is only as strong as the password. There is no
  server-side rate limiting — an attacker with the file can guess offline as fast as their
  hardware allows (slowed only by the KDF).
- **Clipboard exposure.** Copied secrets go to the system clipboard, which other applications
  can read and which may be synced by the desktop environment. Tinbox wipes a copied secret after
  a delay and when it locks. It also marks copies as private where the system allows it. On Wayland,
  KDE's clipboard history skips them. On Windows, the Win+V history skips them, and they are marked
  not to sync to your other devices. On macOS, clipboard managers that follow the nspasteboard.org
  convention skip them; others may not. On X11 and WSL there is no mark, and a clipboard history
  can keep a copied secret after the wipe.
- **Plaintext export.** The *Export (decrypted plaintext)* feature writes an unencrypted file
  by design. Treat that output as radioactive. Saving a copy of an attached file does the same for
  that file; Tinbox says so and asks first.

### The update check (ROLO-0037)

Tinbox has one optional network feature: a check for a newer release. It is **off by
default** — nothing runs automatically until you enable it — with one deliberate exception:
choosing *Check for updates...* from the menu checks once regardless of the setting, because
an explicit request is its own consent. This is what that check does and does not do.

**What it protects against.** A malicious or compromised download. Every update is verified
against an Ed25519 public key compiled into your binary. The signature covers the exact bytes
downloaded, the file's name and its version. A tampered binary, a wrong-key signature, a missing
signature, an old release offered as a newer one, or another system's file all result in nothing
being installed. Versions up to 2.5.0 check the bytes only, not the name or version. TLS alone
would not be enough here: it authenticates the host, not the artifact.

**What it does not protect against.** Loss of the release-signing private key. Anyone holding
it can sign an update your binary will accept, so it lives in a repository secret and a backup
and nowhere else. The release workflow signs with it, so someone who takes over the GitHub
account that publishes Tinbox could have a build of their own signed. Someone able to edit the
release page can also hide a new release, or offer a real one that is newer than yours but not
the newest. It also does not hide *that* you check: GitHub sees the request, which is
why the feature is opt-in rather than assumed.

**What it never sends.** Nothing derived from your vault. The request carries a fixed
`User-Agent` and no identifier, account, or query string. The check reads only the plaintext
`.rolodex.conf` and the app's own version, and never touches the vault or the master
password. It runs only once you have unlocked: the app makes no network request at the lock
screen.

**Checking a download yourself.** Each release binary carries build provenance: a signed
record of the workflow run, commit and runner that produced it. With the GitHub CLI,
`gh attestation verify <downloaded file> --repo milnet01/tinbox` confirms it came from this
repository's release workflow. This is separate from the Ed25519 signature the app checks.

**On Windows (ROLO-0042).** Windows will not replace a running `.exe`, so the app verifies the
download, starts a short PowerShell helper, and exits. The helper waits until no copy of
Tinbox is running from that `.exe`, then hashes the downloaded file again and refuses it if
its bytes differ from the ones whose signature was checked. Only then does it rename the old
`.exe` aside and the new one in. All of this happens in the `.exe`'s own folder. The re-hash
guards against accidental change, not against an attacker: a program running as you that can
write to that folder could replace the `.exe` directly anyway. The helper's log is
`.rolodex-update-helper.log` beside the `.exe`.

**The signing key.** Builds from 1.6.0 on carry a real release key (ROLO-0041). The release
workflow checks every signature against it before publishing, so a release signed with the
wrong key fails to publish rather than being refused by every installed copy.

## Cryptographic design

| Element | Choice |
|---------|--------|
| Key derivation | Argon2id: 256 MiB memory, 3 passes, 4 lanes, recorded in the file header |
| Salt | 16 random bytes per vault, stored in the clear in the file header |
| Encryption | Fernet (AES-128-CBC + HMAC-SHA256, authenticated) |
| File format | `VLT2` magic (4 B) + Argon2id parameters (12 B) + salt (16 B) + Fernet token |
| File permissions | `0600` (owner read/write only) — every secret file (vault, export, backup) is created `0600` and moved into place atomically, so it is never briefly readable by anyone else |

Changing the master password rotates the salt and re-encrypts the entire vault.

There is **no password recovery mechanism** — this is intentional. The master password is
never persisted; it exists only transiently as the decryption key.

## Reporting a vulnerability

If you find a security issue, **please do not open a public GitHub issue.**

Instead, use GitHub's private vulnerability reporting:
**Security → Report a vulnerability** on the repository page.

Please include a description, reproduction steps, and the affected version/commit. You can
expect an initial acknowledgement within a reasonable time for a personal-scale project.
Since this is a single-maintainer hobby project, there are no formal SLAs, but security
reports are taken seriously and triaged first.

## Scope

In scope: the encryption/KDF implementation, file-permission handling, the import/export
paths, and any way to recover secrets without the master password.

Out of scope: attacks that assume an already-compromised host or a weak user-chosen master
password (see threat model above).
