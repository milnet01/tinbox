# Spec: Vault Format & Cryptography

Genre: spec
Status: active
Describes: current

Retroactive spec for the encryption layer (`derive_key`, `save_vault`, `load_vault`,
`create_vault`, `migrate_vault`, and the `save_vault_with_key` / `load_vault_with_key` /
`create_vault_with_key` siblings that keep the KDF to once per credential — see INV-17).

An invariant below naming `save_vault`, `load_vault` or `create_vault` describes behaviour
implemented in the corresponding `_with_key` sibling and inherited by the wrapper, which only
delegates. INV-13 is the one place that distinction changes what a caller must do.

## Behaviour

### File format

- **INV-1** A `VLT1` vault file is exactly `MAGIC (4 bytes, b"VLT1")` + `salt (16 bytes)` +
  `Fernet token (remaining bytes)`, in that order. `VLT2` is INV-20.
- **INV-2** `load_vault_with_key` reads the first 4 bytes and raises `ValueError("Not a valid vault
  file")` if they are not a magic it recognises — `b"VLT1"` and `b"VLT2"` — nor a newer member
  of their family (INV-21). A successor format joins that set rather than replacing the check.
  It then requires the rest of that magic's header — for `VLT1`, exactly
  16 salt bytes and raises `ValueError("Vault file is truncated or corrupt")` if fewer remain —
  also before deriving, because the vault would otherwise fail as `InvalidToken`, which
  INV-8's unlock path renders as "Wrong password." Reporting
  a truncated file as a forgotten password is the worst available error for an app with no
  recovery path.
- **INV-3** The salt is stored in the clear (unencrypted) in the header; it is not secret.

### Key derivation

- **INV-4** A `VLT1` vault's encryption key is `base64.urlsafe_b64encode(PBKDF2HMAC(SHA256, length=32,
  salt, iterations=600_000).derive(password_utf8))`. `derive_key_pbkdf2` computes it, and only
  the `VLT1` reader calls it. A `VLT2` vault's key is INV-22.
- **INV-5** `ITERATIONS` is 600,000 and is fixed: `VLT1` implies it, because that header has no
  field to record a count, and an existing `VLT1` vault re-read at another count fails as
  `InvalidToken`, indistinguishable from a wrong password. Nothing writes `VLT1` any more
  (INV-24), so stronger key derivation comes from `VLT2`'s recorded parameters (INV-22), never
  from changing this constant.
- **INV-6** The salt passed to the key derivation is the exact 16 bytes read from (or written
  to) the file header for that vault, in either format (INV-1, INV-20).

### Encryption / decryption

- **INV-7** Plaintext is `json.dumps(vault_data, ensure_ascii=False)` UTF-8 encoded, encrypted
  with `Fernet(key)` (AES-128-CBC + HMAC-SHA256, authenticated).
- **INV-8** Decrypting with the wrong password raises `cryptography.fernet.InvalidToken`. The
  unlock path surfaces this as "Wrong password."; the restore path surfaces "Wrong password for
  this backup." A corrupted/tampered file also fails authentication rather than returning garbage.

### File permissions

- **INV-9** Every secret write ends owner-only (`0o600`), regardless of umask, **and so does an
  overwrite**. `save_vault`, the plaintext export and the backup all go through
  `write_private_file`, which stages the bytes in a `tempfile.mkstemp` temp — created `0600` — in
  the destination's own directory and `os.replace`s it into place, so the replacing inode's `0600`
  carries onto the destination whatever mode the previous file had. The backup does **not**
  `shutil.copy2` then `chmod`: `copyfile` creates the destination through `open(dst, 'wb')` and
  writes the whole payload before `copystat` narrows it, and it truncates an existing backup
  first, so an interrupted backup destroyed the previous good one.
  (Before 1.3.1 the write was `os.open(path, O_WRONLY | O_CREAT | O_TRUNC, 0o600)`, under which an
  overwrite *kept* the existing file's permissions. That is no longer true; see
  `import-export-backup.md` INV-15.)
- **INV-10** A write error propagates to the caller rather than being silently swallowed, and
  the *original* error surfaces (not a masking one). `write_private_file` writes the temp inside a
  `with os.fdopen(fd, "wb")` block, so the fd is closed exactly once on every path; on any failure
  it unlinks the temp — suppressing only the unlink's own `OSError` — and re-raises the original
  exception (regression-tested in `tests/test_vault.py`).

### Creation & migration

- **INV-11** `create_vault` generates a fresh 16-byte `os.urandom` salt and writes an empty
  v3 vault, in the `VLT2` format with the current parameters, `{"version": 3, "categories": [], "entries": {}, "trash": {}}`. It raises `FileExistsError`,
  writing nothing, when a file already exists at the path (ROLO-0044).
- **INV-12** `migrate_vault` refuses before it migrates. A vault that is not a dict, or whose
  `entries` is not a dict, raises `ValueError("Vault contents are not a valid vault")`. A vault
  whose `version` is an int greater than `VAULT_VERSION` (3), or whose `trash` is present and
  not a dict, raises a `ValueError` — the first naming that version and saying to upgrade
  Tinbox — **before** any key is written, because migration is one-way and a newer vault
  relabelled cannot be recovered. Otherwise it is idempotent: it ensures `categories` and
  `trash` exist, backfills every entry in `entries` and `trash` (the v2 keys, then the five v3
  keys of `ROLO-0116-vault-v3-layout.md` § 4.3), and sets `version = 3`. Running it twice
  yields the same result.
- **INV-13** `migrate_vault` is called after every successful load, before the data is used — on
  the unlock path, on the restore path, and on a freshly created vault. The invariant is over
  every load path, not over `load_vault`: the application calls the `_with_key` siblings and
  never the plain wrappers, so a new caller of those siblings owes this call too.

- **INV-17** The KDF runs once per credential, not once per save. `save_vault_with_key` takes an
  already-derived key and does no derivation. `load_vault_with_key` and `create_vault_with_key`
  cannot take one, for two different reasons: a vault's salt lives inside the file being opened,
  and a new vault's salt does not exist until `create_vault_with_key` mints it. Both therefore
  take a password, derive once, and **return** the key alongside the data:
  `(vault, salt, key)` and `(vault_data, salt, key)`. The pair `load_vault_with_key` returns
  is always a current-format pair, which may not be the file's own (INV-24); for a stale file
  that costs a second derivation, once. `save_vault`, `load_vault` and
  `create_vault` remain, keeping their original signatures and return shapes, so no existing
  caller changed. An
  open session holds the key for its current `(password, salt)` pair and re-derives only where
  the salt rotates — a master-password change and a backup restore. Two consequences bind any
  new caller. A key must only ever be written alongside the salt it was derived from, because
  the header salt is what a later unlock derives against and a mismatched pair yields a vault
  no password opens (INV-6 is the same rule stated from the reading side). And the derived key
  is the master password in another form: it lives only in memory, is never written, and is
  cleared wherever the password is.

- **INV-16** A secret write is **atomic**: the bytes are written to a temp in the destination's
  own directory, `flush`ed and `os.fsync`ed, then `os.replace`d into place. An interrupted write —
  a crash, a full disk, a power cut — therefore leaves the previous file byte-for-byte intact
  rather than truncating it. The rename is not itself followed by a directory `fsync`, so a power
  cut may lose the *new* contents; it can never corrupt the old.
  Removing the temp is a handler, so it covers what a handler can reach: any exception, and a
  signal that raises (`KeyboardInterrupt`, `SystemExit`) — hence `except BaseException`, since
  neither of those is an `Exception` subclass. A power cut or `SIGKILL` runs no handler and can
  strand a `.rolodex-*.tmp` holding the complete ciphertext; it is `0600` (INV-9) so it is not
  world-readable, but nothing removes it later. Regression-tested in `tests/test_vault.py`.
  A destination that is a symlink is written **through**: the temp is staged beside the file
  the link resolves to, and the link survives (ROLO-0078). The write needs permission to
  create a file in that directory, not only to write the vault file itself.

### Argon2id and the `VLT2` format (ROLO-0005)

- **INV-20** A `VLT2` vault file is exactly `b"VLT2"` + `memory_cost` + `iterations` + `lanes` +
  `salt (16 bytes)` + `Fernet token (remaining bytes)`, in that order. Each of the three
  parameters is a 4-byte big-endian unsigned integer; `memory_cost` is in KiB. The 32-byte
  header is in the clear, and its parameters are no more secret than the salt (INV-3). Broken
  by: a writer that orders or sizes the fields differently, which a reader built to this
  layout then decrypts under the wrong salt or parameters.
- **INV-21** Every vault magic is `b"VLT"` followed by one ASCII digit. A magic of that shape
  whose digit is above the newest this build writes raises `VaultTooNewError`, a `ValueError`
  subclass, with the message "This vault was made by a newer version of Rolodex. Update Rolodex
  to open it." Any other unrecognised 4 bytes still raise "Not a valid vault file" (INV-2).
  `VaultTooNewError` is not a damaged file, so the unlock screen shows it without the restore
  and start-fresh options it offers for an unreadable vault (`master-password.md` INV-7a
  excepts it), and the restore dialog and
  `adopt_vault_file` report it the same way. Builds 1.6 and older predate this rule and call a
  `VLT2` file "Not a valid vault file"; that is accepted. Broken by: a `b"VLT9"` file reported
  as not a vault, or one that opens the unlock screen's recovery options.
- **INV-22** A `VLT2` vault's key is `base64.urlsafe_b64encode(Argon2id(salt, length=32,
  iterations, lanes, memory_cost).derive(password_utf8))`, using the parameters its own header
  records. `derive_key(password, salt)` derives with the current parameters:
  `ARGON2_MEMORY_KIB = 262_144` (256 MiB), `ARGON2_ITERATIONS = 3` and `ARGON2_LANES = 4`.
  Those are a floor. They may rise and never fall, and raising them is not a format change,
  because every `VLT2` header records the values it was written with. Argon2id comes from the
  `cryptography` package already required, so this adds no dependency. Broken by: a reader
  that derives a `VLT2` key from the constants instead of the header, which opens no vault
  written before a raise.
- **INV-23** Before deriving, the `VLT2` reader checks the header. Fewer than the 28 bytes
  after the magic raises "Vault file is truncated or corrupt", as INV-2 does for `VLT1`. So
  does `lanes` or `iterations` of zero, or `memory_cost` below `8 × lanes`, which Argon2id
  itself rejects. A value above its cap raises `VaultTooNewError`: `memory_cost` above
  `ARGON2_MAX_MEMORY_KIB = 4_194_304` (4 GiB), `iterations` above `ARGON2_MAX_ITERATIONS = 64`,
  or `lanes` above `ARGON2_MAX_LANES = 64`. So a damaged header can never make an unlock
  allocate unbounded memory or run without end, and a later build that raises past a cap is
  reported as newer rather than as corrupt. Broken by: a header with `memory_cost` of
  `0xFFFFFFFF` reaching `Argon2id`.
- **INV-24** `save_vault_with_key` always writes `VLT2` with the current parameters. So the key
  a session holds must always belong to those parameters, and `load_vault_with_key` makes it
  so. When the file is current — `VLT2` with exactly the current parameters — it returns the
  file's salt and key. Otherwise — `VLT1`, or `VLT2` with other parameters — it derives the
  file's own key to decrypt, then mints a fresh `os.urandom(16)` salt and derives a current
  key, and returns that pair. *Other* includes higher parameters from a newer build; this build
  then writes its own, which are never below its floor, and the newer build raises them again
  at its next unlock. Broken by: a session that unlocked a `VLT1` vault and whose first save
  writes a vault the same password does not open.
- **INV-25** Unlocking upgrades the file. `unlock_vault(password, path)` in the pure layer
  calls `_read_vault(password, path)`, the reader `load_vault_with_key` wraps. It returns
  `(vault, salt, key, current)`, where `current` is true exactly when INV-24 finds the file
  current; `load_vault_with_key` returns the first three. When `current` is false,
  `unlock_vault` writes the decrypted vault back with `save_vault_with_key` and the returned
  pair. It returns `(vault, salt, key, fingerprint)`.
  It writes the vault as it decrypted, before `migrate_vault`. The unlock dialog's background
  thread calls it while holding `VaultLock` (INV-18). `unlock_vault` takes `vault_fingerprint`
  before the read, and the window starts from that value (INV-19), not from its own. When the
  file's fingerprint has changed by the time of the rewrite, the rewrite is skipped. After a
  rewrite, the returned fingerprint is the rewritten file's (ROLO-0098). A skipped rewrite, or
  an `OSError` from it, is not an unlock failure: the vault opens, the file keeps its old
  format, and the session's first save writes `VLT2`. The restore
  path calls `load_vault_with_key` and never `unlock_vault`, so a backup file it reads is never
  rewritten. Broken by: a `VLT1` vault whose first bytes are still `VLT1` after a successful
  unlock into a writable folder that nothing else wrote meanwhile; or a change to the file
  during the unlock that the session's first save overwrites without `VaultChangedError`.
- **INV-26** `adopt_vault_file` accepts any header that passes INV-2, INV-21 and INV-23, and
  copies the bytes verbatim. It does not upgrade; the unlock that follows does. Broken by: a
  `VLT2` backup refused at the unlock screen's restore option.

### Concurrent writers

- **INV-18** A session holds an exclusive, non-blocking advisory lock (`VaultLock`) on a
  `<real vault path>.lock` sidecar from the moment it commits to unlocking or creating until
  its window closes or locks. A second session asking for the same lock gets `VaultBusyError`,
  and the unlock screen shows its message instead of unlocking. The sidecar is never deleted.
  A lock file that cannot be created (a read-only directory) does not block unlocking.
- **INV-19** Every write from an open session goes through `MainWindow._write_vault`, which
  compares `vault_fingerprint` — `(inode, size, mtime_ns)` of the real file — with the value
  recorded at unlock and after the session's own last write. On a mismatch it raises
  `VaultChangedError` and writes nothing. A save then asks whether to reload from disk or
  overwrite; the password change and the restore abort with a message. This is what covers a
  vault on a network or synced folder, where INV-18's lock does not reach (ROLO-0044).

## Notes

- There is no password recovery by design (see `SECURITY.md`); the password is never stored.
- Changing the master password rotates the salt (`os.urandom(16)`) and re-encrypts immediately.
  Its handler writes through `_write_vault` directly rather than through `_save`, so the
  write is ordered before the new credentials are adopted and a failed write leaves the session
  on the old pair — see `master-password.md`.
- The KDF upgrade (ROLO-0005) lives in the header, not in `migrate_vault`, which sees only the
  decrypted dict. INV-24 and INV-25 carry it.
- Measured 2026-10-19 on the maintainer's desktop, one derivation each: Argon2id at the INV-22
  parameters took 0.215 s, and PBKDF2 at 600,000 iterations took 0.066 s. Refute by timing
  `derive_key` and `derive_key_pbkdf2` on the same machine.

## 12. Cold-eyes loop log

Rows live in `../reviews/vault-format-and-crypto-loop-log.md`.
