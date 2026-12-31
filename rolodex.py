#!/usr/bin/env python3
"""Tinbox - Encrypted credential manager with GTK4/Adwaita GUI."""

import base64
import copy
import csv
import gettext
import hashlib
import hmac
import html
import io
import json
import math
import os
import re
import secrets
import shutil
import string
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import IO, TYPE_CHECKING, Any, Callable, ClassVar, Collection, Iterable, Mapping, NamedTuple, NoReturn

if TYPE_CHECKING:  # for annotations only: INV-12 keeps these network modules out at runtime
    import ssl
    import urllib.request

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

import gi

# gi.require_version() must run before the gi.repository imports, so these imports
# cannot sit at the top of the file; E402 is silenced on exactly those lines.
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango  # noqa: E402

from cryptography.fernet import Fernet, InvalidToken  # noqa: E402
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id  # noqa: E402
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC  # noqa: E402
from cryptography.hazmat.primitives import hashes  # noqa: E402

# ---------------------------------------------------------------------------
# Translations (ROLO-0028)
# ---------------------------------------------------------------------------

GETTEXT_DOMAIN = "rolodex"
# Bundled data sits beside the script, or inside a frozen build's bundle.
BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
# Compiled catalogs: locale/<lang>/LC_MESSAGES/rolodex.mo. scripts/update-translations.sh
# builds them from po/*.po.
LOCALE_DIR = os.path.join(BUNDLE_DIR, "locale")


def _os_ui_languages() -> list[str] | None:
    """The language to translate into, or None to let gettext read the environment.

    gettext reads LANGUAGE, LC_ALL, LC_MESSAGES and LANG. A Linux desktop sets them; Windows
    and a macOS app launched from Finder usually set none, so there the OS is asked instead."""
    if any(os.environ.get(var) for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")):
        return None
    name = ""
    try:
        if sys.platform == "win32":
            import ctypes
            import locale
            # The display language. GetUserDefaultLocaleName gives the region's formats instead.
            language = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            name = locale.windows_locale.get(language, "")  # 0x0407 -> "de_DE"
        elif sys.platform == "darwin":
            out = subprocess.run(["defaults", "read", "-g", "AppleLocale"],
                                 capture_output=True, text=True, timeout=5, check=False)
            if out.returncode == 0:
                name = out.stdout.strip().split("@")[0]  # "de_DE@rg=dezzzz" -> "de_DE"
    except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
        return None
    return [_without_script(name)] if name else None


def _without_script(name: str) -> str:
    """"zh-Hans_CN" -> "zh_CN" (ROLO-0100). gettext matches language_REGION, and macOS and
    Windows can put a four-letter script between them. Chinese with a script but no region
    gets the region that script implies, so Traditional never lands on the Simplified catalog."""
    parts = name.replace("-", "_").split("_")
    script = next((p for p in parts[1:] if len(p) == 4 and p.isalpha()), None)
    if script is None:
        return "_".join(parts)
    parts.remove(script)
    if parts == ["zh"]:
        parts.append({"Hans": "CN", "Hant": "TW"}.get(script.title(), ""))
    return "_".join(p for p in parts if p)


def _install_translations() -> gettext.NullTranslations:
    """The catalog for the user's language; English (the msgids themselves) when none ships."""
    return gettext.translation(GETTEXT_DOMAIN, LOCALE_DIR, languages=_os_ui_languages(),
                               fallback=True)


# Languages written right to left. The window mirrors when the catalog in use is one of these.
RTL_LANGUAGES = frozenset({"ar", "fa", "he", "ps", "ur", "yi"})


def catalog_is_rtl(translations: gettext.NullTranslations) -> bool:
    """Whether the window should mirror (ROLO-0101). The catalog decides, not the environment:
    on Windows and macOS GTK sees no language at all, and where no catalog ships the text is
    English and stays left to right."""
    language = translations.info().get("language", "")
    return _without_script(language).split("_")[0].lower() in RTL_LANGUAGES


_translations = _install_translations()
_ = _translations.gettext
ngettext = _translations.ngettext

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

APP_ID = "io.github.milnet01.Tinbox"

# The running app's own version (ROLO-0037). Before this existed the version lived only in the
# CHANGELOG heading and the git tag, and an updater cannot compare against a version the process
# cannot read. .claude/bump.json rewrites this line and its post_check asserts it matches the
# topmost dated CHANGELOG heading, so the two cannot drift.
__version__ = "2.7.0"

if getattr(sys, "frozen", False) or os.environ.get("FLATPAK_ID"):
    # Packaged (PyInstaller) build: __file__ lives in a temp extraction dir that is deleted on
    # exit, so persist user data in the per-user data directory — ~/.local/share/Rolodex on
    # Linux, ~/Library/Application Support/Rolodex on macOS, %LOCALAPPDATA%\Rolodex on Windows
    # (seen on a Windows 10 PC, ROLO-0042).
    # A Flatpak (ROLO-0010) installs the script under the read-only /app, so it does the same;
    # there the data dir is ~/.var/app/<app id>/data/Rolodex.
    APP_DIR = os.path.join(GLib.get_user_data_dir(), "Rolodex")
    os.makedirs(APP_DIR, exist_ok=True)
else:
    # Running from source: keep data next to the script (portable, unchanged behaviour).
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
VAULT_FILE = os.path.join(APP_DIR, "contacts.vault")
CONFIG_FILE = os.path.join(APP_DIR, ".rolodex.conf")
# Vault formats (docs/specs/vault-format-and-crypto.md). Every magic is b"VLT" plus one digit,
# so a build meeting a newer digit can say "update Rolodex" rather than "not a vault" (INV-21).
MAGIC_VLT1 = b"VLT1"  # PBKDF2; read and upgraded, never written (INV-24)
MAGIC_VLT2 = b"VLT2"  # Argon2id, its parameters in the header (INV-20)
NEWEST_FORMAT = 2
ITERATIONS = 600_000  # VLT1's PBKDF2 count; fixed, because that header cannot record it (INV-5)
# Argon2id parameters every new write uses (INV-22). A floor: they may rise and never fall.
ARGON2_MEMORY_KIB = 262_144  # 256 MiB
ARGON2_ITERATIONS = 3
ARGON2_LANES = 4
# A header above any of these is from a newer build, and is never handed to Argon2id: a damaged
# memory_cost of 0xFFFFFFFF would otherwise ask for 4 TiB (INV-23).
ARGON2_MAX_MEMORY_KIB = 4_194_304  # 4 GiB
ARGON2_MAX_ITERATIONS = 64
ARGON2_MAX_LANES = 64
# "Password" in the shipped languages whose word holds no English keyword (ROLO-0154). Labels are
# stored as typed or imported, so these are matched whatever language Tinbox runs in.
PASSWORD_WORDS = {
    "kennwort", "contraseña", "contrasena", "clave", "clé", "密码", "密碼", "口令", "密钥", "密鑰",
    "パスワード", "パスコード", "暗証番号", "סיסמה", "סיסמא", "סיסמת", "קוד סודי",
    "كلمة المرور", "كلمة مرور", "كلمة السر", "رمز المرور", "الرقم السري",
}
SENSITIVE_KEYWORDS = {"password", "pass", "secret", "key", "token", "pin", "authenticator", "seed",
                      "mnemonic", "cvv", "cvc", "backup code", "recovery code"} | PASSWORD_WORDS
MIN_PASSWORD_LENGTH = 12
MASK = "\u2022\u2022\u2022\u2022\u2022\u2022\u2022\u2022"

# Password generator (ROLO-0004): character classes and default length.
PW_GEN_LENGTH = 20
PW_GEN_SYMBOLS = "!@#$%^&*()-_=+[]{};:,.?"
PW_GEN_CLASSES = {
    "lower": string.ascii_lowercase,
    "upper": string.ascii_uppercase,
    "digits": string.digits,
    "symbols": PW_GEN_SYMBOLS,
}

# Passphrases (ROLO-0112): the EFF large word list (CC BY 3.0 US), one word per line. Its 7776
# words give about 12.9 bits each, so the default five words give about 64.
WORDLIST_PATH = os.path.join(BUNDLE_DIR, "data", "wordlist.txt")
PASSPHRASE_WORDS = 5
PASSPHRASE_MIN_WORDS = 4
PASSPHRASE_MAX_WORDS = 12

# Security timeouts, both user-configurable via .rolodex.conf (0 disables).
DEFAULT_CLIPBOARD_CLEAR_SECONDS = 20  # ROLO-0003: wipe a copied secret after this delay
DEFAULT_IDLE_LOCK_SECONDS = 300  # ROLO-0002: auto-lock after this much inactivity
ASK_AGAIN_KEY = "ask_password_again"  # ROLO-0123, in .rolodex.conf; false unless it is true
LEAKED_LIST_KEY = "leaked_passwords_file"
ASK_AGAIN_AFTER_SECONDS = 120  # how long a typed master password counts
# ROLO-0130: the times Preferences offers; 0 is "Never".
CLIPBOARD_CLEAR_CHOICES = (10, 20, 30, 60, 120, 0)
IDLE_LOCK_CHOICES = (60, 120, 300, 600, 900, 1800, 3600, 0)

# ROLO-0018: coalesce rapid search keystrokes — rebuild the list once typing pauses, rather
# than on every character (each rebuild re-scans every entry).
SEARCH_DEBOUNCE_MS = 150

# ROLO-0026: .rolodex.conf key for the entry to reopen on (an entry id, never a name).
LAST_ENTRY_KEY = "last_entry_id"

# ROLO-0050: the largest text file the importer will read. Far above any real credential
# export, and far below what would exhaust memory.
MAX_IMPORT_BYTES = 10 * 1024 * 1024
MAX_IMPORT_ENTRIES = 2000  # ROLO-0070: rows the import preview will build in one go
_IMPORT_TOO_LARGE = _("That file is too large to import (the limit is 10 MB).")

# Said before a text or a CSV export.
_PLAIN_EXPORT_LEAVES_OUT = _(
    "Pins, tags, expiry dates, earlier versions and attached files are not in the file.")

# ---------------------------------------------------------------------------
# Encryption layer
# ---------------------------------------------------------------------------


Argon2Params = tuple[int, int, int]  # (memory_cost KiB, iterations, lanes), header order


def current_argon2_params() -> Argon2Params:
    return (ARGON2_MEMORY_KIB, ARGON2_ITERATIONS, ARGON2_LANES)


def derive_key(password: str, salt: bytes, params: Argon2Params | None = None) -> bytes:
    """The Fernet key for a VLT2 vault: Argon2id over the password and salt (INV-22).

    *params* are the ones a vault's header records; omitted, they are the current ones, which
    every write uses."""
    memory, iterations, lanes = params or current_argon2_params()
    kdf = Argon2id(salt=salt, length=32, iterations=iterations, lanes=lanes, memory_cost=memory)
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def derive_key_pbkdf2(password: str, salt: bytes) -> bytes:
    """The Fernet key for a VLT1 vault (INV-4). Only the VLT1 reader calls it."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=ITERATIONS,
    )
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def _flush_to_disk(fd: int) -> None:
    """fsync, and on macOS F_FULLFSYNC, since there fsync leaves the data in the drive's cache."""
    if sys.platform == "darwin":
        import fcntl

        try:
            fcntl.fcntl(fd, fcntl.F_FULLFSYNC)
            return
        except OSError:  # a drive without it, such as a network share
            pass
    os.fsync(fd)


def write_private_file(path: str, data: bytes) -> None:
    """Atomically write bytes to path with owner-only (0600) permissions.

    Every secret-writing path (the vault, the plaintext export) goes through here so the
    0600 mode and the write live in exactly one place (ROLO-0019). The write is atomic:
    data lands in a temp file in the same directory, is fsync'd, then os.replace()'d into
    place — so an interrupted write (crash, disk-full, power loss) can never truncate or
    partially overwrite an existing file. That matters most for the vault, which is the
    user's only copy of their credentials. mkstemp creates the temp 0600, and os.replace
    carries that mode onto the destination.
    """
    # A symlinked destination is written THROUGH, to the file it points at (ROLO-0078). 1.3.1's
    # move to os.replace had started replacing the link itself with a regular file, silently
    # detaching a vault kept as a link into a synced folder. The temp is staged beside the real
    # file, so the replace stays same-filesystem.
    path = os.path.realpath(path)
    directory = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".rolodex-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fp:
            fp.write(data)
            fp.flush()
            _flush_to_disk(fp.fileno())
        os.replace(tmp, path)
    except BaseException:
        # BaseException, not Exception: KeyboardInterrupt and SystemExit are not Exceptions,
        # and a Ctrl-C after the fsync would otherwise strand a temp holding the complete
        # ciphertext next to the vault (ROLO-0060). Nothing can cover a power cut or SIGKILL
        # -- no handler runs -- which is why INV-16 states that limit rather than hiding it.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class VaultBusyError(Exception):
    """Another Rolodex process holds this vault unlocked (ROLO-0044)."""


class VaultChangedError(Exception):
    """The vault on disk changed since this session read or last wrote it (ROLO-0044)."""


class VaultTooNewError(ValueError):
    """The vault was written by a newer Rolodex (INV-21).

    A ValueError, so every handler that reports an unreadable file reports this too. The unlock
    screen catches it first: the file is not damaged, so it must not offer to set it aside."""

    def __init__(self) -> None:
        super().__init__(
            _("This vault was made by a newer version of Tinbox. Update Tinbox to open it."))


# Automatic backups (ROLO-0115): copies of the vault file, kept beside it.
AUTO_BACKUP_DIR = "auto-backups"
# The permanent copy of a vault's first pre-v3 file (ROLO-0116 § 4.8). Its name does not start
# with <stem>_auto_, so auto_backup's pruning never reaches it.
PRE_V3_SUFFIX = "_pre_v3.vault"
AUTO_BACKUP_KEEP = 5
# A session backs up before its first save, and again once this long has passed.
AUTO_BACKUP_INTERVAL_SECONDS = 24 * 3600


def _auto_backup_folder(vault_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(vault_path)), AUTO_BACKUP_DIR)


def auto_backup(vault_path: str, now: datetime | None = None,
                keep: int = AUTO_BACKUP_KEEP) -> str | None:
    """Copy the vault file byte for byte into auto-backups/ beside it, then delete all but the
    *keep* newest copies. Returns the copy's path, or None when there is no vault file yet.

    The copy is ciphertext under whatever password the file had, written 0600 through
    write_private_file; the folder is made 0700. Copies are named <stem>_auto_<YYYYMMDD_HHMMSS>
    .vault in UTC, so name order is age order across a clock change; a second copy in the same
    second takes a _2, _3 ... suffix, which sorts after it. Anything else in the folder is left
    alone. Raises OSError when the copy cannot be written; a failed prune is ignored, since the
    copy itself landed."""
    try:
        with open(vault_path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return None
    folder = _auto_backup_folder(vault_path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    prefix = os.path.splitext(os.path.basename(vault_path))[0] + "_auto_"
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%d_%H%M%S")
    target = os.path.join(folder, f"{prefix}{stamp}.vault")
    clash = 1
    while os.path.exists(target):
        clash += 1
        target = os.path.join(folder, f"{prefix}{stamp}_{clash}.vault")
    write_private_file(target, data)
    ours = re.compile(re.escape(prefix) + r"(\d{8}_\d{6})(?:_(\d+))?\.vault")
    try:
        others = [m for m in map(ours.fullmatch, os.listdir(folder))
                  if m and m[0] != os.path.basename(target)]
        others.sort(key=lambda m: (m[1], int(m[2] or 1)), reverse=True)
        # The new copy counts as one of *keep* even when a clock set back makes it sort oldest.
        for old in others[keep - 1:]:
            os.unlink(os.path.join(folder, old[0]))
    except OSError:
        pass
    return target


def keep_pre_v3_copy(vault_path: str) -> str | None:
    """Copy the vault file byte for byte to auto-backups/<stem>_pre_v3.vault, returning the
    copy's path, or None when that copy already exists or there is no vault file. An existing copy is never replaced: the
    first one kept is the oldest layout. Raises OSError when the copy cannot be written, and the
    caller then writes nothing (ROLO-0116 INV-19)."""
    folder = _auto_backup_folder(vault_path)
    target = os.path.join(folder, os.path.splitext(os.path.basename(vault_path))[0] + PRE_V3_SUFFIX)
    if os.path.exists(target):
        return None
    try:
        with open(vault_path, "rb") as fh:
            data = fh.read()
    except FileNotFoundError:
        return None  # no old-layout file left to keep, as auto_backup finds
    os.makedirs(folder, mode=0o700, exist_ok=True)
    write_private_file(target, data)
    return target


def vault_fingerprint(path: str) -> tuple[int, int, int] | None:
    """What the session last saw of the vault file: (inode, size, mtime_ns), or None if absent.

    Compared before every write. A different value means something else -- a second copy of
    Rolodex, a sync client, a restore by hand -- wrote the file, and saving the whole in-memory
    vault over it would silently destroy that write (ROLO-0044). os.stat follows a symlink, so
    this fingerprints the real file (ROLO-0078).
    """
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return None
    return (st.st_ino, st.st_size, st.st_mtime_ns)


class VaultLock:
    """An exclusive advisory lock on a vault, held for as long as the vault is unlocked.

    The lock is taken on a `<vault>.lock` sidecar, never on the vault itself: os.replace swaps
    the vault's inode on every save, so a lock on the vault file would stop covering it after
    the first write. The sidecar is never deleted -- unlinking a lock file is how two processes
    come to lock two different files. The lock follows the real path, so two symlinks to one
    vault share one lock. A lock does not reach across a network or synced folder; that case is
    what vault_fingerprint's check on every save is for (ROLO-0044).
    """

    def __init__(self, vault_path: str) -> None:
        self.path = os.path.realpath(vault_path) + ".lock"
        self._fd: int | None = None

    def acquire(self) -> None:
        """Take the lock or raise VaultBusyError. Safe to call when already held."""
        if self._fd is not None:
            return
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            _lock_fd(fd)
        except (BlockingIOError, PermissionError):
            os.close(fd)
            raise VaultBusyError(_("This vault is already open in another Tinbox window.")) from None
        except OSError:  # this drive has no file locking; the caller goes on without
            os.close(fd)
            raise
        self._fd = fd

    def release(self) -> None:
        if self._fd is not None:
            os.close(self._fd)  # closing the descriptor drops the lock
            self._fd = None

    @property
    def held(self) -> bool:
        return self._fd is not None


def _lock_fd(fd: int) -> None:
    """Non-blocking exclusive lock on *fd*; raises OSError when another process holds it."""
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def save_vault_with_key(vault_data: dict, key: bytes, salt: bytes, path: str) -> None:
    """Encrypt and write the whole vault under an ALREADY-DERIVED key.

    derive_key is deliberately expensive, so a caller that already holds the key for this
    salt -- an open window, which derived it at unlock -- must not pay for it again on every
    save (ROLO-0043). `key` and `salt` must be the pair that belong together: the salt is
    stored in the clear beside the ciphertext, so writing a key derived from a different salt
    produces a vault no password can open.

    The file is always VLT2 at the current Argon2id parameters, so `key` must be a current
    key: load_vault_with_key and create_vault_with_key only ever return one (INV-24).
    """
    f = Fernet(key)
    plaintext = json.dumps(vault_data, ensure_ascii=False).encode("utf-8")
    ciphertext = f.encrypt(plaintext)
    header = MAGIC_VLT2 + struct.pack(">III", *current_argon2_params())
    write_private_file(path, header + salt + ciphertext)


def save_vault(vault_data: dict, password: str, salt: bytes, path: str) -> None:
    save_vault_with_key(vault_data, derive_key(password, salt), salt, path)


_CORRUPT = _("Vault file is truncated or corrupt")


def read_vault_header(fp: IO[bytes]) -> tuple[Argon2Params | None, bytes]:
    """Read and check a vault header, leaving *fp* at the ciphertext: (params, salt).

    params is None for VLT1. Every check runs before any derivation (INV-2, INV-21, INV-23).
    A short header must fail as corrupt here: past this point it fails as InvalidToken, which
    the unlock dialog renders as "Wrong password." Reporting a corrupt file as a forgotten
    password is the worst available error for an app with no recovery path -- the plausible
    response is to delete and start again, destroying a file a backup could have salvaged.
    """
    magic = fp.read(4)
    if magic == MAGIC_VLT1:
        params = None
    elif magic == MAGIC_VLT2:
        raw = fp.read(12)
        if len(raw) != 12:
            raise ValueError(_CORRUPT)
        memory, iterations, lanes = struct.unpack(">III", raw)
        if (memory > ARGON2_MAX_MEMORY_KIB or iterations > ARGON2_MAX_ITERATIONS
                or lanes > ARGON2_MAX_LANES):
            raise VaultTooNewError()
        # Argon2id's own minimums. Below them the file is damaged, not newer.
        if lanes == 0 or iterations == 0 or memory < 8 * lanes:
            raise ValueError(_CORRUPT)
        params = (memory, iterations, lanes)
    elif (len(magic) == 4 and magic[:3] == b"VLT" and magic[3:].isdigit()
          and int(magic[3:]) > NEWEST_FORMAT):
        raise VaultTooNewError()
    else:
        raise ValueError(_("Not a valid vault file"))
    salt = fp.read(16)
    if len(salt) != 16:
        raise ValueError(_CORRUPT)
    return params, salt


def _read_vault(password: str, path: str) -> tuple[dict, bytes, bytes, bool]:
    """Decrypt the vault: (vault, salt, key, current).

    The (salt, key) pair returned is always a current-format pair (INV-24). When the file is
    VLT2 at exactly the current parameters, `current` is True and the pair is the file's own.
    Otherwise -- VLT1, or VLT2 at other parameters -- the file's own key decrypts it, then a
    fresh salt and a current key are minted, so the session's first save writes a vault the
    same password opens. That costs a second derivation, once per stale file.
    """
    with open(path, "rb") as fp:
        params, salt = read_vault_header(fp)
        ciphertext = fp.read()
    if not ciphertext:
        raise ValueError(_CORRUPT)
    if params is None:
        file_key = derive_key_pbkdf2(password, salt)
    else:
        file_key = derive_key(password, salt, params)
    plaintext = Fernet(file_key).decrypt(ciphertext)
    vault = json.loads(plaintext.decode("utf-8"))
    if params == current_argon2_params():
        return vault, salt, file_key, True
    new_salt = os.urandom(16)
    return vault, new_salt, derive_key(password, new_salt), False


def load_vault_with_key(password: str, path: str) -> tuple[dict, bytes, bytes]:
    """Decrypt the vault, returning a current (salt, key) pair alongside it (INV-17, INV-24).

    Unlocking already runs the KDF. Handing the key back lets the session keep it instead of
    deriving it again for the first save (ROLO-0043). Never rewrites the file: the restore
    path reads backups through here. unlock_vault is the path that upgrades.
    """
    vault, salt, key, _current = _read_vault(password, path)
    return vault, salt, key


def unlock_vault(password: str, path: str
                 ) -> tuple[dict, bytes, bytes, tuple[int, int, int] | None]:
    """Open the live vault, rewriting a stale one in the current format (INV-25).

    Returns (vault, salt, key, fingerprint). The fingerprint is taken before the read, so a
    file a sync client changes while the KDF runs is seen by the session's first save rather
    than adopted as its baseline (ROLO-0098). For the same reason the rewrite is skipped when
    the file changed in between.

    The rewrite carries the vault as decrypted, before migrate_vault. A write that fails or is
    skipped is not an unlock failure: the vault opens, the file keeps its old format, and the
    session's first save writes VLT2 anyway, since the returned pair is current.
    """
    fingerprint = vault_fingerprint(path)
    vault, salt, key, current = _read_vault(password, path)
    if not current and vault_fingerprint(path) == fingerprint:
        try:
            # The rewrite replaces the only copy in the old format; keep one (ROLO-0115). A
            # backup that fails skips the rewrite, and the session's first save backs up again.
            auto_backup(path)
            if vault_fingerprint(path) == fingerprint:  # again: the copy takes time
                save_vault_with_key(vault, key, salt, path)
                fingerprint = vault_fingerprint(path)
        except OSError:
            pass
    return vault, salt, key, fingerprint


def load_vault(password: str, path: str) -> tuple[dict, bytes]:
    vault, salt, _key = load_vault_with_key(password, path)
    return vault, salt


def create_vault_with_key(password: str, path: str) -> tuple[dict, bytes, bytes]:
    """Create an empty vault, returning its derived key alongside (see load_vault_with_key).

    Refuses when a vault already exists. Whether to create was decided when the unlock screen
    opened, and the write is an unconditional os.replace, so a vault that appeared in between
    -- restored by hand, synced down -- was destroyed (ROLO-0044).
    """
    if os.path.exists(path):
        raise FileExistsError(_("A vault already exists here. Restart Tinbox to unlock it."))
    salt = os.urandom(16)
    key = derive_key(password, salt)
    vault_data = {"version": VAULT_VERSION, "categories": [], "entries": {}, "trash": {}}
    if os.path.exists(path):  # again: deriving the key takes long enough for one to arrive
        raise FileExistsError(_("A vault already exists here. Restart Tinbox to unlock it."))
    save_vault_with_key(vault_data, key, salt, path)
    return vault_data, salt, key


def create_vault(password: str, path: str) -> tuple[dict, bytes]:
    vault_data, salt, _key = create_vault_with_key(password, path)
    return vault_data, salt


def set_aside_vault(path: str) -> str | None:
    """Rename an unreadable vault out of the way, returning its new path (None if absent).

    Never deletes: a vault that will not open may still be recoverable by hand, and it may be
    the user's only copy. The new name sits beside the old one, timestamped (ROLO-0045).
    """
    if not os.path.exists(path):
        return None
    real = os.path.realpath(path)
    base = aside = f"{real}.unreadable-{datetime.now().astimezone().strftime('%Y%m%d-%H%M%S')}"
    clash = 1
    while os.path.exists(aside):
        clash += 1
        aside = f"{base}_{clash}"
    os.replace(real, aside)
    return aside


def adopt_vault_file(source: str, path: str) -> str | None:
    """Make the vault file at *source* -- a backup, or an existing vault -- the vault at *path*.

    Checks only the header, as the reader does; the password is checked by the normal
    unlock that follows, so this never needs it. The bytes are copied verbatim -- that unlock
    upgrades the format (INV-26). Any vault already at *path* is set aside first, and its new
    path is returned (ROLO-0045, ROLO-0078).
    """
    with open(source, "rb") as fp:
        data = fp.read(MAX_IMPORT_BYTES * 10 + 1)
    if len(data) > MAX_IMPORT_BYTES * 10:
        raise ValueError(_("That file is too large to be a Tinbox vault."))
    header = io.BytesIO(data)
    try:
        read_vault_header(header)
    except VaultTooNewError:
        raise
    except ValueError:
        raise ValueError(_("That file is not a Tinbox vault.")) from None
    if header.tell() == len(data):  # a header and no ciphertext
        raise ValueError(_("That file is not a Tinbox vault."))
    aside = set_aside_vault(path)
    try:
        write_private_file(path, data)
    except OSError:
        if aside is not None:
            os.replace(aside, os.path.realpath(path))  # as it was, not a missing vault
        raise
    return aside


VAULT_VERSION = 3  # the decrypted vault's layout (docs/specs/ROLO-0116-vault-v3-layout.md)
HISTORY_KEEP = 10  # earlier versions kept per entry (ROLO-0118)
EXPIRY_WARN_DAYS = 30  # an entry is reported this long before it expires (ROLO-0120)
# ROLO-0121: every save writes the whole vault again, so attached files are kept small.
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024
MAX_ATTACHMENTS_TOTAL_BYTES = 10 * 1024 * 1024  # in the whole vault, recycle bin included


def layout_version(vault: Any) -> int:
    """The layout version a decrypted vault was written in: its int `version`, or 1 when that is
    missing or not an int (a hand-edited `null` included), which reads as an old layout."""
    version = vault.get("version", 1) if isinstance(vault, dict) else 1
    return version if isinstance(version, int) else 1


def normalize_tags(tags: Any) -> list[str]:
    """Each string stripped, empty and non-string items dropped, and the first spelling of each
    casefold() kept, in order. A non-list is no tags."""
    if not isinstance(tags, list):
        return []
    kept: dict[str, str] = {}
    for tag in tags:
        if isinstance(tag, str) and tag.strip():
            kept.setdefault(tag.strip().casefold(), tag.strip())
    return list(kept.values())


def _fill_text_and_fields(record: dict) -> None:
    """Give an entry, or an earlier version of one, the name, notes and well-formed fields that
    the editor, search and the password audit index directly. A legacy or hand-edited vault can
    lack them, which surfaced as a dead Edit button rather than an error (ROLO-0071). Filling
    the gaps once, at load, is what lets every reader stay simple. Text that is present stays; a
    number typed in by hand becomes text and null becomes "", so this stays idempotent."""
    def make_text(holder: dict, key: str) -> None:
        value = holder.get(key)
        if not isinstance(value, str):
            holder[key] = "" if value is None else str(value)

    make_text(record, "name")
    make_text(record, "notes")
    fields = record.get("fields")
    if not isinstance(fields, list):
        fields = []
    record["fields"] = [f for f in fields if isinstance(f, dict)]
    for f in record["fields"]:
        make_text(f, "label")
        make_text(f, "value")
        f.setdefault("sensitive", is_sensitive_label(f["label"]))


def migrate_vault(vault: dict) -> dict:
    """Upgrade vault data to the latest version (VAULT_VERSION). Idempotent.

    Refuses a vault newer than this build understands rather than relabelling it: the version
    stamp was unconditional, so a newer vault opened here was relabelled as this version and the
    lie persisted on the next save. Migration is one-way by design (DESIGN.md), so there is no
    recovering from that.
    """
    if not isinstance(vault, dict) or not isinstance(vault.get("entries"), dict):
        raise ValueError(_("Vault contents are not a valid vault"))
    version = vault.get("version", 1)
    if isinstance(version, int) and version > VAULT_VERSION:
        raise ValueError(
            _("This vault was written by a newer version of Tinbox (format v{version}). "
              "Upgrade Tinbox to open it.").format(version=version)
        )
    if not isinstance(vault.get("trash", {}), dict):
        raise ValueError(_("Vault contents are not a valid vault"))
    if "categories" not in vault:
        vault["categories"] = []
    # categories.md INV-1 says names are unique and non-empty. A hand-edited or legacy list
    # holding "" or a repeat made _refresh_list draw that header and its entries twice
    # (ROLO-0070); keep the first of each, in order.
    raw = vault["categories"] if isinstance(vault["categories"], list) else []
    vault["categories"] = list(dict.fromkeys(c for c in raw if isinstance(c, str) and c))
    trash = vault.setdefault("trash", {})
    for entry in [*vault["entries"].values(), *trash.values()]:
        if not isinstance(entry, dict):
            raise ValueError(_("Vault contents are not a valid vault"))
        if not isinstance(entry.get("category"), str):
            entry["category"] = str(entry.get("category") or "")
        _fill_text_and_fields(entry)
        # v3 (ROLO-0116 § 4.3): every entry, live or binned, carries the five new keys, so
        # readers index them directly. A wrong-typed value reads as the empty one.
        entry["pinned"] = entry.get("pinned") is True
        entry["tags"] = normalize_tags(entry.get("tags"))
        if not isinstance(entry.get("expires"), str):
            entry["expires"] = ""
        history = entry.get("history")
        entry["history"] = ([v for v in history if isinstance(v, dict)]
                            if isinstance(history, list) else [])
        for version in entry["history"]:
            _fill_text_and_fields(version)
            version.setdefault("modified", "")
        attachments = entry.get("attachments")
        entry["attachments"] = ([a for a in attachments if isinstance(a, dict)]
                                if isinstance(attachments, list) else [])
        _repair_attachments(entry["attachments"])
    vault["version"] = VAULT_VERSION
    return vault


# ---------------------------------------------------------------------------
# Data operations
# ---------------------------------------------------------------------------


def _label_text(label: str) -> str:
    """*label* ready to look for a keyword in. An accent can be stored as a character of its own
    (macOS does), which would hide "contraseña" from the search."""
    return unicodedata.normalize("NFC", label).lower()


def is_sensitive_label(label: str) -> bool:
    label_lower = _label_text(label)
    return any(kw in label_lower for kw in SENSITIVE_KEYWORDS)


# Field category classification — order matters (first match wins)
FIELD_CATEGORIES = [
    ("credential", {"password", "pass", "pin", "authenticator", "guard"} | PASSWORD_WORDS),
    ("key",        {"key", "token", "secret", "seed", "2fa", "totp", "otp"}),  # ROLO-0094
    ("identity",   {"username", "user", "email", "mail", "account", "id", "gamertag", "tag"}),
    ("url",        {"url", "website", "link", "domain", "http"}),
    ("date",       {"date", "expires", "expiry", "plus", "subscription", "renewal", "expire"}),
]


def field_category(label: str) -> str:
    """Classify a field label into a category for its colour bar and type icon."""
    label_lower = _label_text(label)
    for category, keywords in FIELD_CATEGORIES:
        if any(kw in label_lower for kw in keywords):
            return category
    return "other"


def web_url(value: str) -> str | None:
    """The address in *value* when it is a web address Tinbox may hand to the browser, else None
    (ROLO-0131). Only http:// and https:// with a host: a vault or an imported file can hold any
    scheme, and the desktop would start whatever program claims it. Pure, and never raises."""
    url = value.strip()
    # urlsplit drops tabs and newlines without saying so, and would check another address.
    if any(c.isspace() or not c.isprintable() for c in url):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        return url if parts.scheme in ("http", "https") and parts.hostname else None
    except ValueError:  # such as an unclosed [ in the host
        return None


def web_url_of_field(field: dict) -> str | None:
    """web_url() for a field that is not hidden. A hidden one never goes to another program."""
    return None if field_is_sensitive(field) else web_url(field["value"])


def first_field_of(fields: list[dict], category: str) -> dict | None:
    """The first filled-in field of *category* that is not hidden (ROLO-0132). A label holding
    one of its keywords as a whole word comes first: field_category matches inside words too, so
    it calls "Provider" an identity, for its "id"."""
    keywords = dict(FIELD_CATEGORIES)[category]
    shown = [f for f in fields if f["value"] and not field_is_sensitive(f)]
    return next((f for f in shown if keywords & set(re.findall(r"\w+", f["label"].lower()))),
                next((f for f in shown if field_category(f["label"]) == category), None))


def username_field(fields: list[dict]) -> dict | None:
    """The field to copy as an entry's username: the first labelled as a user name, else the
    first other field that says who the user is, such as an email address."""
    users = [f for f in fields if "user" in f["label"].lower()]
    return first_field_of(users, "identity") or first_field_of(fields, "identity")


# The non-colour half of the field-category cue (ROLO-0016). Colour alone fails WCAG 1.4.1,
# so every category also carries a distinct shape and a name a screen reader can speak. One
# icon per category, never shared: a repeated icon tells two categories apart no better than
# the border colour does.
#
# Two rules picked these names, and both were learnt by rendering the alternatives rather
# than by reading the icon-naming spec.
#
# 1. Every name is one GTK 4 carries INSIDE the library (its own gresource icon set). The
#    icon theme is whatever the desktop supplies — a KDE session hands GTK breeze-dark,
#    which has no x-office-calendar-symbolic at all, so the obvious calendar name renders as
#    a broken-image square. A theme may override any of these with its own drawing; what it
#    cannot do is leave one missing. It also keeps the icons in the frozen build, which
#    bundles GTK but no system icon theme (ROLO-0088).
# 2. The six must stay distinct FROM EACH OTHER under whichever theme draws them, since the
#    shape is the cue. That rules out the semantically obvious pairing: breeze-dark draws
#    both dialog-password and changes-prevent as a padlock, so credential and key became
#    indistinguishable — the exact failure this item exists to fix, in greyscale or not.
#    Checked by rendering the set under breeze-dark and Adwaita.
#
# test_ROLO0016_every_cue_icon_resolves_on_this_theme holds rule 1. Nothing can hold rule 2
# mechanically — no tool compares two drawings — so changing a name here means rendering
# the set again and looking at it.
FIELD_CATEGORY_CUES = {
    "credential": ("dialog-password-symbolic",   _("Credential field")),     # key / padlock
    "key":        ("emblem-system-symbolic",     _("Key or token field")),   # a cog
    "identity":   ("emoji-people-symbolic",      _("Identity field")),       # a face
    "url":        ("network-workgroup-symbolic", _("Link field")),           # a network
    "date":       ("emoji-recent-symbolic",      _("Date field")),           # a clock
    "other":      ("text-x-generic-symbolic",    _("Uncategorised field")),  # a document
}


# TOTP / 2FA codes (ROLO-0006) — pure RFC 6238, no new dependency (stdlib hmac/hashlib).
# A bare base32 seed only becomes a live code when its label hints 2FA; an otpauth:// URI
# always qualifies. This keeps a random base32-looking password from sprouting a fake code.
TOTP_LABEL_KEYWORDS = {"authenticator", "2fa", "mfa", "totp", "otp", "one-time", "one time",
                       "两步验证", "兩步驗證", "二段階認証"}
_TOTP_HASHES = {"sha1": hashlib.sha1, "sha256": hashlib.sha256, "sha512": hashlib.sha512}


def _decode_base32(s: str) -> bytes | None:
    """Decode a base32 secret, tolerating lower-case, spaces/dashes, and padding present or
    missing.

    Returns None (rather than raising) on anything that isn't valid base32, so the detection
    path can treat "not a seed" and "malformed seed" identically.
    """
    # Strip any whitespace, not just U+0020: the docstring promises tolerance, and a seed pasted
    # with a tab, newline or non-breaking space would otherwise be rejected as "not a seed".
    stripped = re.sub(r"[\s\-]+", "", s).rstrip("=")
    if not stripped:
        return None
    # Validate BEFORE folding case, and against the ASCII ranges only. str.upper() applies full
    # Unicode case mapping, so characters outside base32 fold INTO it ('ı' -> 'I',
    # 'ſ' -> 'S') and would decode silently to a WRONG secret rather than failing. Checking
    # after .upper() cannot catch that -- by then the fold has already happened and the
    # character is a legitimate base32 letter.
    if not re.fullmatch(r"[A-Za-z2-7]*", stripped):
        return None
    cleaned = stripped.upper()
    padded = cleaned + "=" * (-len(cleaned) % 8)
    try:
        decoded = base64.b32decode(padded, casefold=True)  # binascii.Error subclasses ValueError
    except ValueError:
        return None
    return decoded or None


def totp_code(secret: bytes, timestamp: float, digits: int = 6,
              period: int = 30, algorithm: str = "sha1") -> str:
    """Compute the RFC 6238 TOTP code for a raw (base32-decoded) secret at a unix time.

    Raises ValueError on arguments no real configuration produces. Both callers pass a config
    already validated by _parse_otpauth_uri, but this is a public function, and the raw
    failures -- KeyError, ZeroDivisionError, struct.error for a clock before 1970 -- say
    nothing about the cause (ROLO-0068).
    """
    if algorithm not in _TOTP_HASHES:
        raise ValueError(f"unsupported TOTP algorithm {algorithm!r}")
    if digits not in (6, 7, 8):
        raise ValueError("TOTP digits must be 6, 7 or 8")
    if not 1 <= period <= 300:
        raise ValueError("TOTP period must be 1-300 seconds")
    if timestamp < 0:
        raise ValueError("TOTP needs a clock set after 1970")
    counter = int(timestamp) // period
    mac = hmac.new(secret, struct.pack(">Q", counter), _TOTP_HASHES[algorithm]).digest()
    offset = mac[-1] & 0x0F
    binary = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(binary % (10 ** digits)).zfill(digits)


def totp_remaining(timestamp: float, period: int = 30) -> int:
    """Seconds left in the current code's window (equals period exactly on a boundary)."""
    return period - int(timestamp) % period


def clock_synchronized() -> bool | None:
    """Whether the system clock is network-synchronised: True, False, or None for unknown.

    RFC 6238 §6 needs prover and validator to agree on time, and a drifted clock makes every
    code wrong in a way that looks like "the site rejected my code" (ROLO-0068). Only an
    explicit "no" is False. A platform without timedatectl, or any failure, is None, and the
    UI shows nothing for None -- a hint that fires on uncertainty would be a false alarm.
    Runs a subprocess, so callers keep it off the GTK main thread.
    """
    if not shutil.which("timedatectl"):
        return None
    try:
        proc = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                              capture_output=True, text=True, timeout=5, check=False,
                              env=_child_env())
    except (subprocess.TimeoutExpired, OSError):
        return None
    answer = proc.stdout.strip()
    if proc.returncode != 0 or answer not in ("yes", "no"):
        return None
    return answer == "yes"


def _parse_otpauth_uri(uri: str) -> dict | None:
    try:
        parsed = urllib.parse.urlparse(uri)
    except ValueError:
        # urlsplit raises on an unbalanced or invalid bracketed host ("otpauth://[totp"). This
        # runs per field from the detail-view render, so an exception here strands the whole
        # entry behind an undrawable pane -- and parse_totp_field's docstring promises it never
        # raises on user data.
        return None
    if parsed.scheme != "otpauth" or parsed.netloc.lower() != "totp":
        return None  # only time-based OTP; HOTP (counter-based) is out of scope
    q = urllib.parse.parse_qs(parsed.query)
    secret = _decode_base32((q.get("secret") or [""])[0])
    if not secret:
        return None
    algorithm = (q.get("algorithm") or ["SHA1"])[0].lower()
    if algorithm not in _TOTP_HASHES:
        return None
    try:
        digits = int((q.get("digits") or ["6"])[0])
        period = int((q.get("period") or ["30"])[0])
    except ValueError:
        return None
    # RFC 4226 defines Digit as 6-8 and its DIGITS_POWER table stops at 10^8; the Key URI Format
    # names 6 and 8. Dynamic truncation yields at most 2147483647, so a 9- or 10-digit code is
    # degenerate -- its leading digits can never span their full range. An unbounded period
    # likewise produces a countdown the ring cannot render.
    if digits not in (6, 7, 8) or not (1 <= period <= 300):
        return None
    return {"secret": secret, "digits": digits, "period": period, "algorithm": algorithm}


def parse_totp_field(label: str, value: str) -> dict | None:
    """Return a TOTP config {secret, digits, period, algorithm} if this field holds a 2FA seed.

    An otpauth://totp/... URI always qualifies (any label); a bare base32 seed qualifies only
    when the label contains a 2FA keyword. Returns None for everything else. Pure and total —
    never raises on user data.
    """
    if not value or not value.strip():
        return None
    value = value.strip()
    if value.lower().startswith("otpauth://"):
        return _parse_otpauth_uri(value)
    if not any(kw in _label_text(label) for kw in TOTP_LABEL_KEYWORDS):
        return None
    secret = _decode_base32(value)
    # Require ≥80 bits. NOT an RFC floor -- RFC 4226 §4 R6 requires at least 128 bits and
    # recommends 160, but Google Authenticator's standard 16-character seed decodes to 80, so
    # raising this to match the RFC would reject the most common seed in existence. It is a
    # heuristic threshold chosen to keep short base32-valid prose
    # like "just some words" from being mistaken for a seed when guessing off a bare value.
    if not secret or len(secret) < 10:
        return None
    return {"secret": secret, "digits": 6, "period": 30, "algorithm": "sha1"}


# ROLO-0097: a wallet's recovery phrase. No TOTP parse recognises one, and a field saved before
# these words were masking keywords holds sensitive=False, so the label decides at render too.
ALWAYS_HIDDEN_KEYWORDS = {"seed", "mnemonic"}


# Password health (ROLO-0008) — all analysis runs in-process over the decrypted vault.
def field_is_sensitive(field: dict) -> bool:
    """Whether a stored field must be masked in the UI.

    The stored `sensitive` flag OR a seed-phrase label (ALWAYS_HIDDEN_KEYWORDS) OR a recognised
    TOTP seed. The two keyword sets do not agree --
    SENSITIVE_KEYWORDS and TOTP_LABEL_KEYWORDS overlap only on "authenticator" -- so a field
    labelled "2FA", "TOTP", "OTP" or "One-time" was stored non-sensitive and then rendered in
    permanent cleartext beside the live code derived from it. Routing through parse_totp_field
    also covers an otpauth:// URI pasted under ANY label, whose secret= parameter no keyword
    list could have caught. Checked at render as well as at save, so entries already sitting in
    a vault are masked too rather than only newly edited ones.
    """
    if field.get("sensitive"):
        return True
    label = field.get("label", "")
    if any(kw in label.lower() for kw in ALWAYS_HIDDEN_KEYWORDS):
        return True
    value = field.get("value", "")
    # Any otpauth address holds a secret, also one no code can be made from: a counter-based one,
    # odd settings, or an authenticator app's export.
    if value.strip().lower().startswith(("otpauth://", "otpauth-migration://")):
        return True
    return parse_totp_field(label, value) is not None


# ROLO-0093: the most-guessed passwords, which length and variety alone rate Fair or better
# ("password1" is 9 characters in two classes). The first 1000 lines of SecLists'
# Passwords/Common-Credentials/10k-most-common.txt (MIT License, github.com/danielmiessler/SecLists),
# itself drawn from Mark Burnett's public-domain password corpus. Matched case-insensitively, whole
# or with trailing digits and symbols stripped, so "Qwerty123!" is caught as well as "qwerty".
COMMON_PASSWORDS = frozenset("""
password 123456 12345678 1234 qwerty 12345 dragon pussy baseball football letmein monkey 696969
abc123 mustang michael shadow master jennifer 111111 2000 jordan superman harley 1234567 fuckme
hunter fuckyou trustno1 ranger buster thomas tigger robert soccer fuck batman test pass killer
hockey george charlie andrew michelle love sunshine jessica asshole 6969 pepper daniel access
123456789 654321 joshua maggie starwars silver william dallas yankees 123123 ashley 666666
hello amanda orange biteme freedom computer sexy thunder nicole ginger heather hammer summer
corvette taylor fucker austin 1111 merlin matthew 121212 golfer cheese princess martin chelsea
patrick richard diamond yellow bigdog secret asdfgh sparky cowboy camaro anthony matrix falcon
iloveyou bailey guitar jackson purple scooter phoenix aaaaaa morgan tigers porsche mickey
maverick cookie nascar peanut justin 131313 money horny samantha panties steelers joseph snoopy
boomer whatever iceman smokey gateway dakota cowboys eagles chicken dick black zxcvbn please
andrea ferrari knight hardcore melissa compaq coffee booboo bitch johnny bulldog xxxxxx welcome
james player ncc1701 wizard scooby charles junior internet bigdick mike brandy tennis blowjob
banana monster spider lakers miller rabbit enter mercedes brandon steven fender john yamaha
diablo chris boston tiger marine chicago rangers gandalf winter bigtits barney edward raiders
porn badboy blowme spanky bigdaddy johnson chester london midnight blue fishing 000000 hannah
slayer 11111111 rachel sexsex redsox thx1138 asdf marlboro panther zxcvbnm arsenal oliver
qazwsx mother victoria 7777777 jasper angel david winner crystal golden butthead viking jack
iwantu shannon murphy angels prince cameron girls madison wilson carlos hooters willie startrek
captain maddog jasmine butter booger angela golf lauren rocket tiffany theman dennis liverpoo
flower forever green jackie muffin turtle sophie danielle redskins toyota jason sierra winston
debbie giants packers newyork jeremy casper bubba 112233 sandra lovers mountain united cooper
driver tucker helpme fucking pookie lucky maxwell 8675309 bear suckit gators 5150 222222
shithead fuckoff jaguar monica fred happy hotdog tits gemini lover xxxxxxxx 777777 canada
nathan victor florida 88888888 nicholas rosebud metallic doctor trouble success stupid tomcat
warrior peaches apples fish qwertyui magic buddy dolphins rainbow gunner 987654 freddy alexis
braves cock 2112 1212 cocacola xavier dolphin testing bond007 member calvin voodoo 7777 samson
alex apollo fire tester walter beavis voyager peter porno bonnie rush2112 beer apple scorpio
jonathan skippy sydney scott red123 power gordon travis beaver star jackass flyers boobs 232323
zzzzzz steve rebecca scorpion doggie legend ou812 yankee blazer bill runner birdie bitches
555555 parker topgun asdfasdf heaven viper animal 2222 bigboy 4444 arthur baby private godzilla
donald williams lifehack phantom dave rock august sammy cool brian platinum jake bronco paul
mark frank heka6w2 copper billy cumshot garfield willow cunt little carter slut albert 69696969
kitten super jordan23 eagle1 shelby america 11111 jessie house free 123321 chevy bullshit white
broncos horney surfer nissan 999999 saturn airborne elephant marvin shit action adidas qwert
kevin 1313 explorer walker police christin december benjamin wolf sweet therock king online
dickhead brooklyn teresa cricket sharon dexter racing penis gregory 0000 teens redwings dreams
michigan hentai magnum 87654321 nothing donkey trinity digital 333333 stella cartman guinness
123abc speedy buffalo kitty pimpin eagle einstein kelly nelson nirvana vampire xxxx playboy
louise pumpkin snowball test123 girl sucker mexico beatles fantasy ford gibson celtic marcus
cherry cassie 888888 natasha sniper chance genesis hotrod reddog alexande college jester
passw0rd bigcock smith lasvegas carmen slipknot 3333 death kimberly 1q2w3e eclipse 1q2w3e4r
stanley samuel drummer homer montana music aaaa spencer jimmy carolina colorado creative hello1
rocky goober friday bollocks scotty abcdef bubbles hawaii fluffy mine stephen horses thumper
5555 pussies darkness asdfghjk pamela boobies buddha vanessa sandman naughty douglas honda matt
azerty 6666 shorty money1 beach loveme 4321 simple poohbear 444444 badass destiny sarah denise
vikings lizard melanie assman sabrina nintendo water good howard time 123qwe november xxxxx
october leather bastard young 101010 extreme hard password1 vincent pussy1 lacrosse hotmail
spooky amateur alaska badger paradise maryjane poop crazy mozart video russell vagina spitfire
anderson norman eric cherokee cougar barbara long 420420 family horse enigma allison raider
brazil blonde jones 55555 dude drowssap jeff school marshall lovely 1qaz2wsx jeffrey caroline
franklin booty molly snickers leslie nipples courtney diesel rocks eminem westside suzuki daddy
passion hummer ladies zachary frankie elvis reggie alpha suckme simpson patricia 147147 pirate
tommy semperfi jupiter redrum freeuser wanker stinky ducati paris natalie babygirl bishop
windows spirit pantera monday patches brutus houston smooth penguin marley forest cream 212121
flash maximus nipple bobby bradley vision pokemon champion fireman indian softball picard
system clinton cobra enjoy lucky1 claire claudia boogie timothy marines security dirty admin
wildcats pimp dancer hardon veronica fucked abcd1234 abcdefg ironman wolverin remember great
freepass bigred squirt justice francis hobbes kermit pearljam mercury domino 9999 denver brooke
rascal hitman mistress simon tony bbbbbb friend peekaboo naked budlight electric sluts stargate
saints bondage brittany bigman zombie swimming duke qwerty1 babes scotland disney rooster
brenda mookie swordfis candy duncan olivia hunting blink182 alicia 8888 samsung bubba1 whore
virginia general passport aaaaaaaa erotic liberty arizona jesus abcd newport skipper rolltide
balls happy1 galore christ weasel 242424 wombat digger classic bulldogs poopoo accord popcorn
turkey jenny amber bunny mouse 007007 titanic liverpool dreamer everton friends chevelle carrie
gabriel psycho nemesis burton pontiac connor eatme lickme roland cumming mitchell ireland
lincoln arnold spiderma patriots goblue devils eugene empire asdfg cardinal brown shaggy froggy
qwer kawasaki kodiak people phpbb light 54321 kramer chopper hooker honey whynot lesbian lisa
baxter adam snake teen ncc1701d qqqqqq airplane britney avalon sandy sugar sublime stewart
wildcat raven scarface elizabet 123654 trucks wolfpack pervert lawrence raymond redhead
american alyssa bambam movie woody shaved snowman tiger1 chicks raptor 1969 stingray shooter
france stars madmax kristen sports jerry 789456 garcia simpsons lights ryan looking chronic
alison hahaha packard hendrix perfect service spring srinivas spike katie 252525 oscar brother
bigmac suck single cannon georgia popeye tattoo texas party bullet taurus sailor wolves
panthers japan strike flowers pussycat chris1 loverboy berlin sticky marina tarheels fisher
russia connie wolfgang testtest mature bass catch22 juice michael1 nigger 159753 women alpha1
trooper hawkeye head freaky dodgers pakistan machine pyramid vegeta katana moose tinker coyote
infinity inside pepsi letmein1 bang control
""".split())


_LONGEST_COMMON = max(map(len, COMMON_PASSWORDS))


def is_common_password(secret: str) -> bool:
    """Whether *secret* is a common password, or one with digits or symbols tacked on the end."""
    text = secret.lower()
    end = len(text)  # where the digits and symbols at the end begin
    while end and not text[end - 1].isalpha():
        end -= 1
    digits = text.rstrip(string.punctuation + " ")
    in_order = ("1234567890" * (len(text) // 10 + 1)).startswith(digits)
    for cut in range(max(end, 1), min(len(text), _LONGEST_COMMON) + 1):
        # A listed number with more than its own length added is a long number, not a common one,
        # unless what was added is only symbols or the digits that come next.
        if text[:cut] in COMMON_PASSWORDS and (
                end or len(text) <= 2 * cut or len(digits) <= cut or in_order):
            return True
    return False


STRENGTH_LABELS = {0: _("Empty"), 1: _("Weak"), 2: _("Fair"), 3: _("Good"), 4: _("Strong")}


def password_strength(secret: str) -> int:
    """Rate a secret 0-4 on length and character-class variety (0 empty … 4 strong).

    A lightweight heuristic — not zxcvbn — but it reliably separates short or single-class
    secrets from long, mixed ones. Anything shorter than 8 characters is weak; so is a common
    password (`is_common_password`), whatever its length and variety, and so is a single
    class. From 20 characters with two classes and at least 8 distinct characters, length
    outweighs variety, so a word passphrase (ROLO-0112) rates strong (ROLO-0113); the distinct
    count keeps a long run of one character out.
    """
    if not secret:
        return 0
    if is_common_password(secret):
        return 1
    classes = sum((
        any(c.islower() for c in secret),
        any(c.isupper() for c in secret),
        any(c.isdigit() for c in secret),
        any(not c.isalnum() for c in secret),
        any(c.isalpha() and not c.islower() and not c.isupper() for c in secret),  # no capitals
    ))
    length = len(secret)
    if length >= 20 and classes >= 2 and len(set(secret)) >= 8:
        return 4
    if length < 8 or classes == 1:
        return 1
    if length < 12 or classes == 2:
        return 2
    if length < 16 or classes == 3:
        return 3
    return 4


# Labels, as name_key() gives them, of numbers a bank or an office issues. They are short by
# nature and the user cannot choose a stronger one, so they get no strength rating.
ISSUED_NUMBER_LABELS = {"pin", "security code", "cvv", "cvc", "card number", "document number",
                        "backup code", "backup codes", "recovery code", "recovery codes"}


LEAKED_SEARCH_BLOCK = 64 * 1024
LEAKED_LIST_SAMPLES = 32
LEAKED_LIST_DRIFT = 0.02  # how far from its expected place a sample may be, as a share of the list
# Allows more count digits than the downloader needs while bounding reads of malformed lines.
LEAKED_LINE_LIMIT = 128
LEAKED_LINE = re.compile(rb"([0-9A-Fa-f]{40}):[0-9]+(?:\r?\n)?")


class LeakedListError(ValueError):
    """The file does not look like a complete, hash-sorted Pwned Passwords list."""


def password_sha1(password: str) -> str:
    """Return the uppercase digest used by Pwned Passwords."""
    return hashlib.sha1(password.encode("utf-8", errors="surrogatepass"),
                        usedforsecurity=False).hexdigest().upper()


def _leaked_line_hash(line: bytes) -> bytes:
    match = LEAKED_LINE.fullmatch(line) if len(line) <= LEAKED_LINE_LIMIT else None
    if match is None:
        raise LeakedListError(_("The list has a line that is not a SHA-1 hash and count."))
    return match[1].upper()


def _leaked_line_at(file: IO[bytes], offset: int, size: int) -> tuple[int, int, bytes]:
    """Return the start, end and hash of the line containing this byte."""
    start = max(0, offset - LEAKED_LINE_LIMIT)
    file.seek(start)
    data = file.read(min(size - start, 2 * LEAKED_LINE_LIMIT))
    middle = offset - start
    previous = data.rfind(b"\n", 0, middle)
    following = data.find(b"\n", middle)
    if (previous < 0 and start) or (following < 0 and start + len(data) != size):
        raise LeakedListError(_("The list has a line that is not a SHA-1 hash and count."))
    end = following + 1 if following >= 0 else len(data)
    return start + previous + 1, start + end, _leaked_line_hash(data[previous + 1:end])


def find_leaked_hashes(path: str | os.PathLike[str], hashes: Collection[str],
                       stop: threading.Event | None = None) -> set[str]:
    """Find uppercase SHA-1 hashes in a local Pwned Passwords file using bounded reads.

    Raises LeakedListError for an unusable list and propagates OSError. A stop request can
    return partial results.
    """
    with open(path, "rb") as file:
        size = os.fstat(file.fileno()).st_size
        if not size:
            raise LeakedListError(_("The leaked password list is empty."))
        samples = [_leaked_line_at(file, i * (size - 1) // (LEAKED_LIST_SAMPLES - 1), size)
                   for i in range(LEAKED_LIST_SAMPLES)]
        if not samples[0][2].startswith(b"00000") or not samples[-1][2].startswith(b"FFFFF"):
            raise LeakedListError(_("The leaked password list is incomplete."))
        unsorted = _("The leaked password list must be sorted by hash.")
        for left, right in zip(samples, samples[1:]):
            if left[0] != right[0] and left[2] >= right[2]:
                raise LeakedListError(unsorted)
        # Hashes spread evenly, so one far from its expected place means lines are missing.
        if any(abs(int(digest, 16) / 16**40 - start / size) > LEAKED_LIST_DRIFT
               for start, _end, digest in samples):
            raise LeakedListError(_("The leaked password list is incomplete."))

        found = set()
        for digest in hashes:
            if stop is not None and stop.is_set():
                break
            wanted = digest.encode("ascii")
            low, high = 0, size
            lower_hash, upper_hash = b"", b"G"
            while high - low > LEAKED_SEARCH_BLOCK:
                start, end, current = _leaked_line_at(file, (low + high) // 2, size)
                if not lower_hash < current < upper_hash:
                    raise LeakedListError(unsorted)
                if wanted == current:
                    found.add(digest)
                    break
                if wanted < current:
                    high, upper_hash = start, current
                else:
                    low, lower_hash = end, current
            else:
                file.seek(low)
                block = file.read(high - low)
                if len(block) != high - low:
                    raise LeakedListError(_("The leaked password list is incomplete."))
                for line in io.BytesIO(block):
                    current = _leaked_line_hash(line)
                    if not lower_hash < current < upper_hash:
                        raise LeakedListError(unsorted)
                    if current == wanted:
                        found.add(digest)
                    lower_hash = current
        return found


def _password_fields(
    vault: dict, also_visible: Collection[int] = (),
) -> Iterable[tuple[str, dict, dict, int]]:
    # Reuse is counted across entries, not fields, because the risk it names is one secret
    # protecting two different accounts. Two sensitive fields inside a single entry -- a password
    # and its backup password, say -- are one account, and flagging those is noise that teaches
    # the user to ignore the warning (ROLO-0066).
    entry_ids: dict[str, set[str]] = {}
    for eid, entry in vault["entries"].items():
        for f in entry["fields"]:
            if (f.get("sensitive") or id(f) in also_visible) and f.get("value"):
                entry_ids.setdefault(f["value"], set()).add(eid)

    for eid, entry in vault["entries"].items():
        for f in entry["fields"]:
            value = f.get("value", "")
            if ((not f.get("sensitive") and id(f) not in also_visible) or not value
                    or name_key(f.get("label", "")) in ISSUED_NUMBER_LABELS
                    or (field_category(f.get("label", "")) == "key"
                        and len(entry_ids[value]) < 2)
                    or parse_totp_field(f.get("label", ""), value) is not None):
                continue
            yield eid, entry, f, len(entry_ids[value])


def audit_passwords(vault: dict, leaked: Collection[str] = frozenset()) -> list[dict]:
    """Analyse non-empty sensitive fields, with leaked passwords first, then weakest first.

    Leaves out issued numbers, 2FA seeds and keys used in only one entry. Each finding has
    entry_id, entry_name, label, strength, strength_label, reused, reuse_count (distinct
    entries), and leaked (the field's SHA-1 hash is in the supplied collection).
    """
    findings = []
    for eid, entry, f, reuse_count in _password_fields(vault):
        value = f["value"]
        score = password_strength(value)
        findings.append({
            "entry_id": eid,
            "entry_name": entry["name"],
            "label": f.get("label", ""),
            "strength": score,
            "strength_label": STRENGTH_LABELS[score],
            "reused": reuse_count > 1,
            "reuse_count": reuse_count,
            "leaked": bool(leaked) and password_sha1(value) in leaked,
        })
    findings.sort(key=lambda x: (not x["leaked"], x["strength"], not x["reused"],
                                 x["entry_name"].lower(), x["label"].lower()))
    return findings


# An entry holding a password and not edited for this long is listed as stale (ROLO-0114).
STALE_AFTER_DAYS = 3 * 365


def seconds_with_sleep() -> float:
    """A steady clock that also counts the time the computer sleeps, unlike time.monotonic() on
    Linux and macOS. Windows has no clock_gettime, and its monotonic clock counts sleep."""
    if not hasattr(time, "clock_gettime"):
        return time.monotonic()
    return time.clock_gettime(getattr(time, "CLOCK_BOOTTIME", time.CLOCK_MONOTONIC))


def parse_stamp(stamp: Any) -> datetime | None:
    """A stored time stamp, or None when it does not parse. A naive one (vaults before
    ROLO-0048) is read as local time."""
    try:
        parsed = datetime.fromisoformat(stamp)
        return parsed if parsed.tzinfo is not None else parsed.astimezone()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _entry_age_days(entry: dict, now: datetime) -> float | None:
    """Days since *entry* was last modified, or None when its stamp does not parse."""
    stamp = parse_stamp(entry.get("modified"))
    return None if stamp is None else (now - stamp).total_seconds() / 86400


def visible_passwords(vault: dict) -> list[tuple[str, dict]]:
    """(entry id, field) for every filled-in field shown in the clear whose label is one of
    PASSWORD_WORDS, sorted by entry name, those of earlier versions included. Versions before ROLO-0154 did not know those words, so
    they stored such a field as visible (ROLO-0160)."""
    return [(eid, f) for eid, entry in list_entries(vault) for f in _visible_password_fields(entry)]


def _visible_password_fields(entry: dict) -> list[dict]:
    return [f for version in (entry, *entry["history"]) for f in version["fields"]
            if f.get("value") and not field_is_sensitive(f)
            and any(word in _label_text(f.get("label", "")) for word in PASSWORD_WORDS)]


def hide_visible_passwords(vault: dict) -> None:
    """Hide what visible_passwords lists, and the same in the recycle bin."""
    for entry in (*vault["entries"].values(), *vault["trash"].values()):
        for field in _visible_password_fields(entry):
            field["sensitive"] = True


def audit_entries(vault: dict, now: datetime | None = None) -> dict[str, list[dict]]:
    """Entry-level health checks beside audit_passwords' per-secret rating (ROLO-0114).

    Returns {"insecure_url", "stale", "no_2fa"}, each a list of {entry_id, entry_name, detail}
    sorted by name:
    - insecure_url: a field whose value is a plain http:// address (detail: the address).
    - stale: an entry with a password, not modified for STALE_AFTER_DAYS (detail: the stamp).
      `modified` moves on any edit, so this means the entry, not only its password.
    - no_2fa: a website login -- a password and an http(s) address -- with no 2FA code field.
      Whether the site offers 2FA is unknowable offline, so the UI words this as advice.
    Pure -- nothing leaves the process."""
    now = now or datetime.now().astimezone()
    found: dict[str, list[dict]] = {"insecure_url": [], "stale": [], "no_2fa": []}
    for eid, entry in vault["entries"].items():
        who = {"entry_id": eid, "entry_name": entry["name"]}
        fields = entry["fields"]
        has_password = any(f.get("sensitive") and f.get("value")
                           and field_category(f.get("label", "")) == "credential" for f in fields)
        addresses = []  # (value, field) for every http(s) value
        for f in fields:
            value = str(f.get("value") or "").strip()
            if value.lower().startswith(("http://", "https://")):
                addresses.append((value, f))
        for address, f in addresses:
            if address.lower().startswith("http://"):
                # A hidden field is named, never shown: its value may carry a token.
                shown = f.get("label", "") if field_is_sensitive(f) else address
                found["insecure_url"].append({**who, "detail": shown})
        if has_password:
            age = _entry_age_days(entry, now)
            if age is not None and age > STALE_AFTER_DAYS:
                found["stale"].append({**who, "detail": entry.get("modified", "")})
            if addresses and not any(parse_totp_field(f.get("label", ""), str(f.get("value") or ""))
                                     for f in fields):
                found["no_2fa"].append({**who, "detail": ""})
    for items in found.values():
        items.sort(key=lambda x: x["entry_name"].lower())
    return found


def now_iso() -> str:
    """The current time as an ISO-8601 string WITH its UTC offset (ROLO-0048).

    Naive local time let `modified` precede `created` across a DST fall-back or a timezone
    change. Vaults written before this hold naive values and are deliberately left as they
    are -- which zone they were recorded in is unknowable -- so every reader must accept both.
    """
    return datetime.now().astimezone().isoformat()


def add_entry(vault: dict, name: str, fields: list[dict], notes: str = "", category: str = "",
              expires: str = "", tags: Iterable[str] = ()) -> str:
    entry_id = str(uuid.uuid4())
    now = now_iso()
    vault["entries"][entry_id] = {
        "name": name,
        "category": category,
        "fields": fields,
        "notes": notes,
        "created": now,
        "modified": now,
        "pinned": False,
        "tags": normalize_tags(list(tags)),
        "expires": expires,
        "history": [],
        "attachments": [],
    }
    return entry_id


def today() -> date:
    """The date on the user's own clock."""
    return datetime.now().astimezone().date()


def parse_expiry(text: str) -> date | None:
    """The date *text* states as YYYY-MM-DD, or None."""
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        return None
    # fromisoformat also reads other ISO forms, such as 20300101 and 2030-W01-1.
    return parsed if parsed.isoformat() == text else None


def entry_expiry(entry: dict) -> date | None:
    return parse_expiry(entry["expires"])


def expiring_entries(vault: dict, on: date,
                     within_days: int = EXPIRY_WARN_DAYS) -> list[tuple[str, dict]]:
    """Live entries that expire on or before *on* + *within_days*, past ones included,
    soonest first (ROLO-0120)."""
    limit = on + timedelta(days=within_days)
    dated = [(expiry, eid, entry) for eid, entry in vault["entries"].items()
             if (expiry := entry_expiry(entry)) is not None and expiry <= limit]
    return [(eid, entry) for _expiry, eid, entry in sorted(dated, key=lambda d: d[0])]


class AttachmentTooLargeError(ValueError):
    """The file is over the limit for one file, or the vault has too little room left for it;
    *free* is that room in bytes, or None where the one-file limit is the reason."""

    def __init__(self, free: int | None = None) -> None:
        super().__init__(free)
        self.free = free


def _attached_bytes(entries: Iterable[dict]) -> int:
    return sum(a["size"] for entry in entries for a in entry["attachments"])


def attachments_total_bytes(vault: dict) -> int:
    """The size of every attached file, those in the recycle bin included (ROLO-0121)."""
    return _attached_bytes([*vault["entries"].values(), *vault["trash"].values()])


def _check_attachment_room(vault: dict, size: int) -> None:
    free = max(MAX_ATTACHMENTS_TOTAL_BYTES - attachments_total_bytes(vault), 0)
    if size > free:
        raise AttachmentTooLargeError(free)


def _attachment_name(name: str) -> str:
    """The last part of *name*, fit to show and to suggest as a file name."""
    base = os.path.basename(name).replace("/", "").replace("\\", "")
    # "replace": a file name on Linux need not be valid UTF-8, and GTK cannot show one that isn't.
    return base.encode("utf-8", "replace").decode("utf-8") or "attachment"


def _repair_attachments(attachments: list[dict]) -> None:
    """Give each attached file of one entry an id of its own, a safe name and a size that can be
    added up: a hand-edited vault can lack them, and removing goes by the id. The data is not
    read here; attachment_bytes reports a file whose size does not fit it."""
    seen = set()
    for attachment in attachments:
        if not isinstance(attachment.get("id"), str) or attachment["id"] in seen:
            attachment["id"] = str(uuid.uuid4())
        seen.add(attachment["id"])
        attachment["name"] = _attachment_name(str(attachment.get("name") or ""))
        size = attachment.get("size")
        if not isinstance(size, int) or not 0 <= size < 2 ** 63:
            attachment["size"] = 0


def add_attachment(vault: dict, entry_id: str, name: str, data: bytes) -> str:
    """Attach *data* to an entry under the last part of *name*, and return the attachment's id.
    Raises AttachmentTooLargeError, changing nothing, over either limit."""
    if len(data) > MAX_ATTACHMENT_BYTES:
        raise AttachmentTooLargeError
    _check_attachment_room(vault, len(data))
    entry = vault["entries"][entry_id]
    attachment_id = str(uuid.uuid4())
    now = now_iso()
    entry["attachments"].append({
        "id": attachment_id, "name": _attachment_name(name), "size": len(data), "added": now,
        "data": base64.b64encode(data).decode("ascii")})
    entry["modified"] = now
    return attachment_id


def attachment_bytes(attachment: dict) -> bytes:
    """The attached file as it was. Raises ValueError when it is damaged."""
    try:
        data = base64.b64decode(attachment["data"], validate=True)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(_("This attached file is damaged.")) from exc
    if len(data) != attachment.get("size"):
        raise ValueError(_("This attached file is damaged."))
    return data


def remove_attachment(vault: dict, entry_id: str, attachment_id: str) -> None:
    """Drop one attached file from an entry, for good: history keeps no attachments."""
    entry = vault["entries"][entry_id]
    entry["attachments"] = [a for a in entry["attachments"] if a.get("id") != attachment_id]
    entry["modified"] = now_iso()


def set_pinned(vault: dict, entry_id: str, pinned: bool) -> None:
    """Pin an entry to the top of the list, or unpin it (ROLO-0014). Not an edit of the entry,
    so `modified` stays."""
    vault["entries"][entry_id]["pinned"] = pinned


def duplicate_entry(vault: dict, entry_id: str) -> str:
    """Add a copy of an entry and return its id (ROLO-0133). The copy is a new entry: its own
    stamps, not pinned, and none of the original's earlier versions. Raises
    AttachmentTooLargeError, adding nothing, when its attached files do not fit twice."""
    entry = copy.deepcopy(vault["entries"][entry_id])
    _check_attachment_room(vault, _attached_bytes([entry]))
    # Translators: the name given to a copy of an entry.
    new_id = add_entry(vault, _("{name} (copy)").format(name=entry["name"]), entry["fields"],
                       entry["notes"], entry["category"])
    for part in ("tags", "expires", "attachments"):
        vault["entries"][new_id][part] = entry[part]
    return new_id


def update_entry(vault: dict, entry_id: str, name: str | None = None,
                 fields: list[dict] | None = None, notes: str | None = None,
                 category: str | None = None, expires: str | None = None,
                 tags: list[str] | None = None) -> None:
    """Change the given parts of an entry; None leaves a part alone. When the name, fields or
    notes would really change, the values they replace join the entry's history first, which
    keeps the newest HISTORY_KEEP versions (ROLO-0118)."""
    entry = vault["entries"][entry_id]
    if any(new is not None and new != entry[part]
           for part, new in (("name", name), ("fields", fields), ("notes", notes))):
        # Deep-copied, so a later in-place edit of the live fields cannot rewrite the past.
        # A legacy entry can lack a modified stamp; migrate_vault does not invent one.
        entry["history"].append(copy.deepcopy(
            {**{part: entry[part] for part in ("name", "fields", "notes")},
             "modified": entry.get("modified", "")}))
        del entry["history"][:-HISTORY_KEEP]
    if name is not None:
        entry["name"] = name
    if fields is not None:
        entry["fields"] = fields
    if notes is not None:
        entry["notes"] = notes
    if category is not None:
        entry["category"] = category
    if expires is not None:
        entry["expires"] = expires
    if tags is not None:
        entry["tags"] = normalize_tags(tags)
    entry["modified"] = now_iso()


def restore_version(vault: dict, entry_id: str, index: int) -> None:
    """Make version *index* of an entry's history current again. It goes through update_entry,
    so the values it replaces become the newest version and the restore can itself be undone."""
    version = copy.deepcopy(vault["entries"][entry_id]["history"][index])
    update_entry(vault, entry_id, name=version["name"], fields=version["fields"],
                 notes=version["notes"])


def clear_history(vault: dict, entry_id: str) -> None:
    """Forget every earlier version of an entry, for good."""
    vault["entries"][entry_id]["history"] = []


def trash_entries(vault: dict, entry_ids: list[str]) -> list[str]:
    """Move these entries to the recycle bin, stamping when (ROLO-0117); returns the ids moved.
    An id not among the live entries is skipped."""
    moved = []
    when = now_iso()
    for eid in entry_ids:
        if eid in vault["entries"]:
            entry = vault["entries"].pop(eid)
            entry["deleted"] = when
            vault["trash"][eid] = entry
            moved.append(eid)
    return moved


def restore_from_trash(vault: dict, entry_ids: list[str]) -> int:
    """Move these entries from the bin back to the live list, unchanged but for `deleted`;
    returns how many came back. An id already live is skipped and stays in the bin. An entry
    whose category has since been deleted comes back uncategorised rather than reviving it."""
    restored = 0
    for eid in entry_ids:
        if eid not in vault["trash"] or eid in vault["entries"]:
            continue
        entry = vault["trash"].pop(eid)
        entry.pop("deleted", None)
        if entry.get("category") and entry["category"] not in vault["categories"]:
            entry["category"] = ""
        vault["entries"][eid] = entry
        restored += 1
    return restored


def purge_trash(vault: dict, entry_ids: list[str] | None = None) -> int:
    """Delete these entries from the bin for good, or every entry when *entry_ids* is None;
    returns how many went. The only code that removes from the bin (ROLO-0116 INV-8)."""
    ids = list(vault["trash"]) if entry_ids is None else entry_ids
    return sum(vault["trash"].pop(eid, None) is not None for eid in ids)


def _fold(text: str) -> str:
    """*text* for a comparison that ignores case in every language: "Straße" matches "STRASSE",
    and the Turkish "İ" matches "i"."""
    return text.casefold().replace("\N{COMBINING DOT ABOVE}", "")


def _entry_search_texts(entry: dict, hidden: bool = True) -> list[str]:
    """Every searchable string of an entry, folded: name, category, tags, each field's label
    and value (sensitive ones only with *hidden*, search.md INV-3), and notes."""
    texts = [entry["name"], entry.get("category", ""), *entry.get("tags", [])]
    for field in entry["fields"]:
        texts.append(field.get("label", ""))
        if hidden or not field_is_sensitive(field):
            texts.append(field.get("value", ""))
    texts.append(entry.get("notes", ""))
    return [_fold(t) for t in texts if t]


def entry_category(vault: dict, entry: dict) -> str:
    """The category an entry is shown under: its own, or "" when it has none or names a
    category the vault no longer lists -- the rule entries_by_category applies."""
    cat = entry.get("category", "")
    return cat if cat in vault["categories"] else ""


def all_tags(vault: dict) -> list[str]:
    """Every tag on a live entry, one spelling per casefold(), sorted by it (ROLO-0119)."""
    found = {tag.casefold(): tag for entry in vault["entries"].values() for tag in entry["tags"]}
    return [found[key] for key in sorted(found)]


def search_entries(vault: dict, query: str, category: str | None = None,
                   tag: str | None = None, hidden: bool = True) -> list[tuple[str, dict]]:
    """Entries matching *query*, sorted by name (search.md).

    The query is split into words, and an entry matches when EVERY word appears somewhere in
    it -- not necessarily in the same field, and in any order -- so "gmail work" finds an entry
    named "Work Gmail" (ROLO-0009). A one-word query behaves exactly as the old substring
    search did. *category* narrows the result to one category ("" = uncategorised), and *tag*, a
    casefold() form, to the entries carrying that tag; None applies no such filter. Without
    *hidden*, hidden values are not looked at.
    """
    words = _fold(query).split()
    results = []
    for eid, entry in vault["entries"].items():
        if category is not None and entry_category(vault, entry) != category:
            continue
        if tag is not None and tag not in (t.casefold() for t in entry["tags"]):
            continue
        texts = _entry_search_texts(entry, hidden)
        if all(any(w in t for t in texts) for w in words):
            results.append((eid, entry))
    return sorted(results, key=lambda x: x[1]["name"].lower())


def list_entries(vault: dict) -> list[tuple[str, dict]]:
    return sorted(vault["entries"].items(), key=lambda x: x[1]["name"].lower())


def name_key(name: str) -> str:
    """The one definition of "same entry name": case-insensitive, whitespace-trimmed.

    The editor's duplicate warning and the import dedup used to spell this separately, and
    one of them forgot the strip (ROLO-0065).
    """
    return name.strip().lower()


def find_entry_by_name(vault: dict, name: str, exclude_id: str | None = None) -> str | None:
    """Return the id of an existing entry whose name matches `name` under name_key(), or
    None. `exclude_id` skips one entry so editing an entry doesn't flag itself as its own
    duplicate. Used to warn on duplicate names (ROLO-0023)."""
    target = name_key(name)
    for eid, entry in vault["entries"].items():
        if eid == exclude_id:
            continue
        if name_key(entry["name"]) == target:
            return eid
    return None


def move_item(items: list, item: Any, target: Any) -> list:
    """Return *items* with *item* moved into *target*'s slot, for drag and keyboard reordering.

    Moving DOWN lands after the target and moving up lands before it, so a move onto the
    next row down swaps the two. Inserting before the target in both directions made a
    one-row move down a no-op -- the bug categories once had, and fields still did until
    Ctrl+Down depended on it (ROLO-0053).
    """
    items = list(items)
    if item not in items or target not in items or item is target:
        return items
    old_idx, target_idx = items.index(item), items.index(target)
    items.pop(old_idx)
    new_idx = items.index(target) + (1 if old_idx < target_idx else 0)
    items.insert(new_idx, item)
    return items


# ---------------------------------------------------------------------------
# Category helpers
# ---------------------------------------------------------------------------


def add_category(vault: dict, name: str) -> bool:
    """Add a category. Returns False if it already exists."""
    if name in vault["categories"]:
        return False
    vault["categories"].append(name)
    return True


def rename_category(vault: dict, old_name: str, new_name: str) -> None:
    # Uniqueness is categories.md INV-1. The sole caller guards this today, so the check is
    # defence in depth -- but renaming onto an existing name would leave two identical entries
    # in the ordered list, which the sidebar renders twice and delete_category half-removes.
    if new_name != old_name and new_name in vault["categories"]:
        raise ValueError(f"A category named {new_name!r} already exists")
    idx = vault["categories"].index(old_name)
    vault["categories"][idx] = new_name
    # The bin too: an entry restored later must find its category under the new name.
    for entry in [*vault["entries"].values(), *vault.get("trash", {}).values()]:
        if entry.get("category") == old_name:
            entry["category"] = new_name


def delete_category(vault: dict, name: str) -> dict:
    """Remove the category and uncategorise its entries. Returns what restore_category needs
    to undo it (ROLO-0013): the name, its position and the ids of the entries it held."""
    index = vault["categories"].index(name)
    vault["categories"].remove(name)
    moved = []
    for eid, entry in vault["entries"].items():
        if entry.get("category") == name:
            entry["category"] = ""
            moved.append(eid)
    return {"name": name, "index": index, "entry_ids": moved}


def restore_category(vault: dict, record: dict) -> None:
    """Undo delete_category: the name goes back at its old position (or the end, if the list
    has since shrunk), and each of its entries that is still uncategorised returns to it. An
    entry moved elsewhere since keeps its new category."""
    name = record["name"]
    if name not in vault["categories"]:
        vault["categories"].insert(min(record["index"], len(vault["categories"])), name)
    for eid in record["entry_ids"]:
        entry = vault["entries"].get(eid)
        if entry is not None and not entry.get("category"):
            entry["category"] = name


def entries_by_category(vault: dict) -> dict[str, list[tuple[str, dict]]]:
    """Return {category_name: [(eid, entry), ...]} with entries sorted by name.
    Uncategorised entries are under key ''."""
    groups: dict[str, list] = {}
    for eid, entry in vault["entries"].items():
        groups.setdefault(entry_category(vault, entry), []).append((eid, entry))
    for lst in groups.values():
        lst.sort(key=lambda x: x[1]["name"].lower())
    return groups


# ---------------------------------------------------------------------------
# Import parser
# ---------------------------------------------------------------------------


def _text_field(line: str) -> tuple[str, str]:
    """The (label, value) in a line of a text import; ("", "") when it is a note. Notes are shown
    to anyone looking on, so a secret must not end up there for want of a space."""
    if line.strip().lower().startswith(("otpauth://", "otpauth-migration://")):
        return "TOTP", line.strip()
    match = re.match(r"^([^:：]+?)(?::\s+|：\s*)(.+)$", line)
    if match:
        return match.group(1).strip(), match.group(2).strip()
    label, _colon, value = (part.strip() for part in line.partition(":"))
    # "Reset key at http://..." and "Shopping hours 9:30" are not a label and its value.
    prose = (re.search(r"\b(https?|ftp)$", label, re.IGNORECASE)
             or re.search(r"\b\d{1,2}$", label) and re.match(r"\d{2}\b", value))
    if label and value and not prose and (
            is_sensitive_label(label) or field_is_sensitive({"label": label, "value": value})):
        return label, value
    return "", ""


def parse_text_file(filepath: str) -> list[dict]:
    # The whole file is read and re.split in memory, so a mis-picked multi-gigabyte file was an
    # out-of-memory kill rather than a message (ROLO-0050). Checked on the size the open file
    # reports, and enforced again on the read, so a file growing mid-read cannot slip past.
    with open(filepath, "r", encoding="utf-8-sig") as fp:  # -sig: drops a byte-order mark
        if os.fstat(fp.fileno()).st_size > MAX_IMPORT_BYTES:
            raise ValueError(_IMPORT_TOO_LARGE)
        content = fp.read(MAX_IMPORT_BYTES + 1)
        if len(content) > MAX_IMPORT_BYTES:
            raise ValueError(_IMPORT_TOO_LARGE)
    blocks = re.split(r"\n\s*\n", content.strip())
    entries = []
    for block in blocks:
        # str.split never returns [], so the old `if not lines` guard was dead code: an empty or
        # whitespace-only file produced one block of [""], hence one entry with an empty name.
        # That defeated the caller's `if not parsed` check, so "No entries found in file."
        # (INV-5) was unreachable and importing wrote a nameless entry the editor forbids.
        if not block.strip():
            continue
        lines = block.strip().split("\n")
        name = lines[0].rstrip(":").strip() or "Untitled"
        fields = []
        notes_lines = []
        for line in lines[1:]:
            label, value = _text_field(line)
            if label:
                fields.append({
                    "label": label,
                    "value": value,
                    "sensitive": is_sensitive_label(label) or field_is_sensitive(
                        {"label": label, "value": value}),
                })
            elif line.strip():
                notes_lines.append(line.strip())
        entries.append({"name": name, "fields": fields, "notes": "\n".join(notes_lines)})
    return entries


def duplicate_flags(vault: dict, parsed: list[dict]) -> list[bool]:
    """For each parsed entry, whether it duplicates a vault entry OR an earlier one in the file.

    The import preview draws from this, so what it marks as a duplicate is exactly what
    import_entries(skip_duplicates=True) would skip (ROLO-0047). The preview used to check the
    vault only, so two same-named entries in one file both rendered unmarked.
    """
    seen = {name_key(e["name"]) for e in vault["entries"].values()}
    flags = []
    for entry_data in parsed:
        key = name_key(entry_data["name"])
        flags.append(key in seen)
        seen.add(key)
    return flags


def import_entries(vault: dict, parsed: list[dict], skip_duplicates: bool = True,
                   category: str | None = "") -> tuple[int, int]:
    """Add parsed entries to the vault, returning (imported, skipped).

    skip_duplicates=False imports every entry given. The import preview passes that, because
    it hands over only what the user ticked -- a duplicate they ticked deliberately must land,
    not vanish behind a checkbox that did nothing (ROLO-0047). `category` files every imported
    entry under one existing category; "" leaves them uncategorised (ROLO-0067). None files
    each entry under its own "category" key, creating a missing one the first time an
    imported entry names it (ROLO-0012). A parsed "created" / "modified" replaces the fresh
    stamp, so a Rolodex CSV export re-imports with its history intact.
    """
    if category and category not in vault["categories"]:
        raise ValueError(f"No category named {category!r}")
    flags = duplicate_flags(vault, parsed) if skip_duplicates else [False] * len(parsed)
    imported = skipped = 0
    for entry_data, is_dup in zip(parsed, flags):
        if is_dup:
            skipped += 1
            continue
        target = entry_data.get("category", "") if category is None else category
        if target:
            add_category(vault, target)  # a no-op when the vault already has it
        eid = add_entry(vault, entry_data["name"], entry_data["fields"], entry_data["notes"],
                        target)
        for stamp in ("created", "modified"):
            if entry_data.get(stamp):
                vault["entries"][eid][stamp] = entry_data[stamp]
        imported += 1
    return imported, skipped


# ---------------------------------------------------------------------------
# CSV import and export (ROLO-0012, docs/specs/ROLO-0012-csv-import-export.md)
# ---------------------------------------------------------------------------

CSV_ROLODEX_BASE = ["name", "category", "notes", "created", "modified"]
CSV_FIELD_GROUP = ("label", "value", "hidden")

# Format id -> the columns its header must contain (compared stripped and casefolded). The
# rolodex format is recognised by structure instead, in _is_rolodex_header.
CSV_FORMATS: dict[str, frozenset[str]] = {
    "bitwarden": frozenset({"type", "name", "notes", "fields", "login_uri", "login_username",
                            "login_password", "login_totp"}),
    "keepassxc": frozenset({"group", "title", "username", "password", "url", "notes"}),
    "chromium": frozenset({"name", "url", "username", "password"}),
    "firefox": frozenset({"url", "username", "password", "httprealm", "formactionorigin",
                          "guid"}),
    "1password": frozenset({"title", "url", "username", "password", "otpauth", "notes"}),
}

# Format id -> {casefolded column: target}. A target is "name", "category", "notes", "drop",
# "field:<Label>", or a format's special rule ("bw_fields", "kp_group", "ff_url"). Columns not
# listed become a field labelled with the header text as typed (spec INV-5).
_CSV_COLUMN_MAPS: dict[str, dict[str, str]] = {
    "bitwarden": {
        "name": "name", "folder": "category", "collections": "bw_collections", "notes": "notes",
        "login_username": "field:Username", "login_password": "field:Password",
        "login_uri": "field:URL", "login_totp": "field:TOTP", "fields": "bw_fields",
        "type": "drop", "favorite": "drop", "reprompt": "drop", "archiveddate": "drop",
    },
    "keepassxc": {
        "title": "name", "group": "kp_group", "notes": "notes",
        "username": "field:Username", "password": "field:Password", "url": "field:URL",
        "totp": "field:TOTP", "icon": "drop", "last modified": "drop", "created": "drop",
    },
    "chromium": {
        "name": "name", "note": "notes",
        "username": "field:Username", "password": "field:Password", "url": "field:URL",
    },
    "firefox": {
        "url": "ff_url", "username": "field:Username", "password": "field:Password",
        "httprealm": "drop", "formactionorigin": "drop", "guid": "drop", "timecreated": "drop",
        "timelastused": "drop", "timepasswordchanged": "drop",
    },
    "1password": {
        "title": "name", "notes": "notes", "username": "field:Username",
        "password": "field:Password", "url": "field:URL", "otpauth": "field:TOTP",
        "tags": "field:Tags", "favorite": "drop", "archived": "drop",
    },
}


def read_csv_file(filepath: str) -> tuple[list[str], list[list[str]]]:
    """(header, rows). Raises ValueError on a malformed or oversized file.

    Rows are padded to the header's width; a row of only empty cells is dropped. A row LONGER
    than the header raises, because its extra cells have no column to go to.
    """
    # utf-8-sig strips the byte-order mark a spreadsheet re-save adds; newline="" keeps a
    # quoted multi-line cell one cell. The size check is parse_text_file's (ROLO-0050).
    with open(filepath, "r", encoding="utf-8-sig", newline="") as fp:
        if os.fstat(fp.fileno()).st_size > MAX_IMPORT_BYTES:
            raise ValueError(_IMPORT_TOO_LARGE)
        content = fp.read(MAX_IMPORT_BYTES + 1)
        if len(content) > MAX_IMPORT_BYTES:
            raise ValueError(_IMPORT_TOO_LARGE)
    # The default limit (131072 characters) would refuse a long note export_csv wrote.
    csv.field_size_limit(MAX_IMPORT_BYTES)
    # strict: otherwise an unclosed quote swallows every later row into one cell, in silence.
    records = []
    try:
        for record in csv.reader(io.StringIO(content, newline=""), strict=True):
            records.append(record)
    except csv.Error as e:
        raise ValueError(_("Row {row} of the CSV file is malformed: {error}").format(
            row=len(records) + 1, error=e)) from None
    if not records:
        return [], []
    header, rows = records[0], []
    for number, row in enumerate(records[1:], start=2):
        if not any(row):
            continue
        if len(row) > len(header):
            raise ValueError(_("Row {row} of the CSV file has more cells than the header.").format(
                row=number))
        rows.append(row + [""] * (len(header) - len(row)))
    return header, rows


def _csv_key(cell: str) -> str:
    return cell.strip().casefold()


def _is_rolodex_header(keys: list[str]) -> bool:
    if keys[:len(CSV_ROLODEX_BASE)] != CSV_ROLODEX_BASE:
        return False
    groups = keys[len(CSV_ROLODEX_BASE):]
    if len(groups) % len(CSV_FIELD_GROUP):
        return False
    expected = [f"field_{n}_{part}" for n in range(1, len(groups) // 3 + 1)
                for part in CSV_FIELD_GROUP]
    return groups == expected


def detect_csv_format(header: list[str]) -> str | None:
    """The one format whose header this is, or None when none or several match (spec § 4.2).
    There is deliberately no precedence order: an ambiguous header goes to the mapping step."""
    keys = [_csv_key(cell) for cell in header]
    matches = [fmt for fmt, required in CSV_FORMATS.items() if required <= set(keys)]
    if _is_rolodex_header(keys):
        matches.append("rolodex")
    return matches[0] if len(matches) == 1 else None


def _csv_field(label: str, value: str) -> dict:
    """A parsed field, sensitive by parse_text_file's rule -- or always, for a TOTP field, so
    a malformed seed is never shown in clear (spec INV-6)."""
    sensitive = (label.strip().casefold() == "totp" or is_sensitive_label(label)
                 or field_is_sensitive({"label": label, "value": value}))
    return {"label": label, "value": value, "sensitive": sensitive}


def _csv_entry(name: str, fields: list[dict], notes: str, category: str) -> dict:
    """A parsed entry, after the name fallback every format shares: an empty name takes the
    URL field's value, else "Untitled"."""
    if not name.strip():
        url = next((f["value"] for f in fields if f["label"].casefold() == "url"), "")
        name = url if url.strip() else "Untitled"
    return {"name": name, "fields": fields, "notes": notes, "category": category}


def _rolodex_row_to_entry(row: list[str]) -> dict:
    name, category, notes, created, modified = row[:len(CSV_ROLODEX_BASE)]
    fields = []
    groups = row[len(CSV_ROLODEX_BASE):]
    for i in range(0, len(groups), 3):
        label, value, hidden = groups[i:i + 3]
        if label or value:
            # Anything but an explicit "no" hides the field rather than exposing it.
            fields.append({"label": label, "value": value,
                           "sensitive": hidden.strip().casefold() != "no"})
    entry = _csv_entry(name, fields, notes, category)
    for key, stamp in (("created", created), ("modified", modified)):
        try:
            datetime.fromisoformat(stamp)
        except ValueError:
            continue
        entry[key] = stamp
    return entry


def _row_to_entry(targets: list[str], header: list[str], row: list[str]) -> dict:
    """One foreign row -> one parsed entry, each cell going where *targets* says."""
    name = notes = category = collections = ""
    fields: list[dict] = []
    extra_notes: list[str] = []
    for target, column, cell in zip(targets, header, row):
        if target == "drop" or cell == "":
            continue
        if target == "name":
            name = cell
        elif target == "notes":
            notes = cell
        elif target == "category":
            category = cell
        elif target == "bw_collections":
            collections = cell
        elif target == "kp_group":
            # The first segment is the root group, whose name is translated (not always "Root").
            category = "/".join(cell.split("/")[1:])
        elif target == "ff_url":
            try:
                name = urllib.parse.urlsplit(cell).hostname or ""
            except ValueError:  # such as http://[bad
                name = cell
            fields.append(_csv_field("URL", cell))
        elif target == "bw_fields":
            for line in cell.splitlines():
                label, sep, value = line.partition(": ")
                if sep and label.strip():
                    fields.append(_csv_field(label.strip(), value))
                elif line.strip():
                    extra_notes.append(line)
        else:
            label = target[len("field:"):] if target.startswith("field:") else column
            fields.append(_csv_field(label, cell))
    notes = "\n".join(filter(None, [notes, *extra_notes]))
    return _csv_entry(name, fields, notes, (category or collections).strip())


def csv_rows_to_entries(fmt: str, header: list[str], rows: list[list[str]]) -> list[dict]:
    """Rows of a recognised format -> parsed entries, the shape parse_text_file returns plus
    "category" (and, for the rolodex format, "created" / "modified")."""
    if fmt == "rolodex":
        return [_rolodex_row_to_entry(row) for row in rows]
    column_map = _CSV_COLUMN_MAPS[fmt]
    # Iterate the header, not the map, so an unnamed column becomes a field (spec INV-5).
    targets = [column_map.get(_csv_key(cell), "field") for cell in header]
    return [_row_to_entry(targets, header, row) for row in rows]


CSV_MAPPING_TARGETS = ("name", "category", "notes", "field", "skip")


def csv_mapping_defaults(header: list[str]) -> list[str]:
    """The mapping step's starting choice for each column (spec § 4.5)."""
    defaults = {"name": "name", "title": "name", "category": "category", "folder": "category",
                "group": "category", "notes": "notes", "note": "notes", "comments": "notes"}
    return [defaults.get(_csv_key(cell), "field") for cell in header]


def csv_mapping_problem(mapping: list[str]) -> str | None:
    """Why a mapping cannot continue, or None when it can: exactly one Name column, and at
    most one each of Category and Notes."""
    if mapping.count("name") != 1:
        return _("Choose exactly one column as the Name.")
    for target, problem in (("category", _("Choose at most one column as the Category.")),
                            ("notes", _("Choose at most one column as the Notes."))):
        if mapping.count(target) > 1:
            return problem
    return None


def entries_from_mapping(header: list[str], rows: list[list[str]],
                         mapping: list[str]) -> list[dict]:
    """Rows of an unrecognised file -> parsed entries, by the user's choice per column."""
    targets = ["drop" if t == "skip" else t for t in mapping]
    return [_row_to_entry(targets, header, row) for row in rows]


def emergency_sheet(vault_path: str, now: datetime) -> str:
    """A web page to print, saying where the vault is and how to open it (ROLO-0135). It holds
    nothing out of the vault, and the master password only as a line to write on by hand."""
    import platform

    download = f"https://github.com/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
    steps = [
        _("On this computer: start Tinbox and type the master password."),
        _("On another computer: copy the vault file, or the newest backup, onto it. Get Tinbox "
          "from {address}. When it first starts, choose “{button}” and pick the copied "
          "file.").format(address=download, button=_("Use an Existing Vault File…")),
        _("Capital letters, spaces and the keyboard language all count in the master password."),
    ]
    places = [(_("This computer"), platform.node()),
              (_("Vault file"), os.path.abspath(vault_path)),
              (_("Automatic copies"), _auto_backup_folder(vault_path)),
              (_("Your own backups"), "")]

    def cell(text: str) -> str:
        return f'<td dir="ltr">{html.escape(text)}</td>' if text else '<td class="write"></td>'

    # Isolated, or a right-to-left page shows the date back to front.
    made_on = f"\N{LEFT-TO-RIGHT ISOLATE}{now.date().isoformat()}\N{POP DIRECTIONAL ISOLATE}"
    title = html.escape(_("Tinbox Emergency Sheet"))
    language = _translations.info().get("language", "en").replace("_", "-")
    direction = "rtl" if catalog_is_rtl(_translations) else "ltr"
    paragraphs = [
        _("Tinbox keeps passwords in one encrypted file, the vault. This page tells you, or "
          "someone you trust, how to open it."),
        _("With the master password written on it, this page opens everything. Keep it locked "
          "away, not beside the computer."),
    ]
    return "\n".join([
        "<!DOCTYPE html>",
        f'<html lang="{html.escape(language)}" dir="{direction}"><head><meta charset="utf-8">',
        f"<title>{title}</title><style>",
        "body { font: 14pt/1.5 sans-serif; max-width: 42em; margin: 2em auto; padding: 0 1em; }",
        "table { border-collapse: collapse; width: 100%; }",
        "th { text-align: start; vertical-align: top; padding: .5em 1em .5em 0; }",
        "td { padding: .5em 0; overflow-wrap: anywhere; }",
        ".write { border-bottom: 1px solid; height: 2.5em; }",
        "</style></head><body>",
        f"<h1>{title}</h1>",
        *(f"<p>{html.escape(text)}</p>" for text in paragraphs),
        f"<h2>{html.escape(_('Master password'))}</h2>",
        f"<p>{html.escape(_('Write it here by hand. Tinbox never prints or saves it.'))}</p>",
        '<div class="write"></div>',
        f"<p>{html.escape(_('Nobody can recover a forgotten master password.'))}</p>",
        f"<h2>{html.escape(_('Where it is'))}</h2><table>",
        *(f"<tr><th>{html.escape(label)}</th>{cell(text)}</tr>" for label, text in places),
        f"</table><h2>{html.escape(_('How to open it'))}</h2><ol>",
        *(f"<li>{html.escape(text)}</li>" for text in steps),
        f"</ol><p>{html.escape(_('Made on {date}').format(date=made_on))}</p>",
        "</body></html>", ""])


def export_vault(vault: dict) -> dict:
    """What an export with its own password holds (ROLO-0122): every entry as it is now, without
    earlier versions or the bin, since the file may be meant for someone else. A copy, so a
    thread can write it while the vault is edited."""
    entries = copy.deepcopy(vault["entries"])
    for entry in entries.values():
        entry["history"] = []
    return {"version": VAULT_VERSION, "categories": list(vault["categories"]),
            "entries": entries, "trash": {}}


def export_csv(vault: dict) -> str:
    """The whole vault as Rolodex's own CSV layout: one row per entry, each field a
    label / value / hidden group. Read back by csv_rows_to_entries("rolodex", ...) into the
    entries it came from (spec INV-1). Values are written as they are -- no formula escaping,
    which would change the data (spec § 8)."""
    entries = list_entries(vault)
    width = max((len(e["fields"]) for _eid, e in entries), default=0)
    header = CSV_ROLODEX_BASE + [f"field_{n}_{part}" for n in range(1, width + 1)
                                 for part in CSV_FIELD_GROUP]
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\r\n")
    writer.writerow(header)
    for _eid, entry in entries:
        row = [entry["name"], entry_category(vault, entry), entry.get("notes", ""),
               entry.get("created", ""), entry.get("modified", "")]
        for field in entry["fields"]:
            row += [field["label"], field["value"], "yes" if field.get("sensitive") else "no"]
        writer.writerow(row + [""] * (len(header) - len(row)))
    return out.getvalue()


def csv_export_exceeds_import_limits(vault: dict) -> bool:
    """More than MAX_IMPORT_ENTRIES entries, or export_csv's UTF-8 bytes over MAX_IMPORT_BYTES."""
    if len(vault["entries"]) > MAX_IMPORT_ENTRIES:
        return True
    return len(export_csv(vault).encode("utf-8")) > MAX_IMPORT_BYTES


# ---------------------------------------------------------------------------
# Password generation
# ---------------------------------------------------------------------------


def generate_password(
    length: int = PW_GEN_LENGTH,
    lower: bool = True,
    upper: bool = True,
    digits: bool = True,
    symbols: bool = True,
) -> str:
    """Return a cryptographically-random password from the selected character classes.

    Uses the `secrets` module (never `random`). Every selected class is guaranteed to appear
    at least once when the length allows it.

    The guarantee is met by rejection sampling: draw every character uniformly from the
    combined pool and redraw the whole password while a class is missing. Seeding one character
    per class and filling the rest over-represented the smaller classes (ROLO-0069). Rejection
    keeps each accepted password uniform over the passwords that satisfy the guarantee.
    """
    pools = [
        PW_GEN_CLASSES[name]
        for name, wanted in (("lower", lower), ("upper", upper), ("digits", digits), ("symbols", symbols))
        if wanted
    ]
    if not pools:
        raise ValueError("at least one character class must be enabled")
    if length < 1:
        raise ValueError("length must be at least 1")

    combined = "".join(pools)
    # With fewer characters than classes the guarantee cannot hold, so require only as many
    # distinct classes as there are characters -- any of them, never a fixed subset.
    need = min(len(pools), length)
    while True:
        candidate = "".join(secrets.choice(combined) for _ in range(length))
        if sum(any(c in pool for c in candidate) for pool in pools) >= need:
            return candidate


_wordlist_cache: list[str] | None = None


def load_wordlist() -> list[str]:
    """The passphrase word list, read once. Raises OSError when the file is missing."""
    global _wordlist_cache
    if _wordlist_cache is None:
        with open(WORDLIST_PATH, encoding="utf-8") as fh:
            _wordlist_cache = [line.strip() for line in fh if line.strip()]
    return _wordlist_cache


def generate_passphrase(
    words: int = PASSPHRASE_WORDS,
    separator: str = "-",
    capitalize: bool = False,
    add_number: bool = False,
    wordlist: list[str] | None = None,
) -> str:
    """Return *words* words drawn at random (with `secrets`) and joined by *separator*.

    *add_number* puts one random digit after one random word, for sites that demand a digit.
    *wordlist* replaces the bundled list; tests pass a small one."""
    pool = load_wordlist() if wordlist is None else wordlist
    if words < 1:
        raise ValueError("words must be at least 1")
    if not pool:
        raise ValueError("the word list is empty")
    chosen = [secrets.choice(pool) for _ in range(words)]
    if capitalize:
        chosen = [w.capitalize() for w in chosen]
    if add_number:
        chosen[secrets.randbelow(words)] += str(secrets.randbelow(10))
    return separator.join(chosen)


# ---------------------------------------------------------------------------
# Clipboard
# ---------------------------------------------------------------------------


# Windows leaves a copy carrying these formats out of its Win+V history and off the user's other
# devices. The first needs any data and the others a DWORD of zero, so four zero bytes suit all.
WINDOWS_PRIVATE_FORMATS = (
    "ExcludeClipboardContentFromMonitorProcessing",
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
)


def _windows_clipboard(text: str | None = None) -> str | None:
    """Windows only. Put *text* on the clipboard, marked private; with None, read it instead.

    Writing "" just empties the clipboard. Reading returns "" when it holds no text. Raises
    OSError when Windows refuses. Called directly, not through clip.exe, which cannot set the
    private marks (ROLO-0143).
    """
    if sys.platform != "win32":  # also tells mypy that the rest is Windows-only
        raise OSError("the Windows clipboard needs Windows")
    import ctypes
    from ctypes import wintypes as w

    # Own handles to the libraries, so these signatures cannot clash with other ctypes users.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def api(dll: Any, name: str, result: Any, *args: Any) -> Any:
        fn = getattr(dll, name)
        fn.restype, fn.argtypes = result, args
        return fn

    create_window = api(user32, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                        w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
    destroy_window = api(user32, "DestroyWindow", w.BOOL, w.HWND)
    open_clipboard = api(user32, "OpenClipboard", w.BOOL, w.HWND)
    close_clipboard = api(user32, "CloseClipboard", w.BOOL)
    empty_clipboard = api(user32, "EmptyClipboard", w.BOOL)
    has_format = api(user32, "IsClipboardFormatAvailable", w.BOOL, w.UINT)
    get_data = api(user32, "GetClipboardData", w.HANDLE, w.UINT)
    set_data = api(user32, "SetClipboardData", w.HANDLE, w.UINT, w.HANDLE)
    register_format = api(user32, "RegisterClipboardFormatW", w.UINT, w.LPCWSTR)
    global_alloc = api(kernel32, "GlobalAlloc", w.HGLOBAL, w.UINT, ctypes.c_size_t)
    global_lock = api(kernel32, "GlobalLock", w.LPVOID, w.HGLOBAL)
    global_unlock = api(kernel32, "GlobalUnlock", w.BOOL, w.HGLOBAL)
    global_free = api(kernel32, "GlobalFree", w.HGLOBAL, w.HGLOBAL)
    cf_unicodetext, gmem_moveable, hwnd_message = 13, 0x0002, w.HWND(-3)

    def check(result: Any) -> Any:
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())
        return result

    def put(fmt: int, data: bytes) -> None:
        handle = check(global_alloc(gmem_moveable, len(data)))
        try:
            ctypes.memmove(check(global_lock(handle)), data, len(data))
            global_unlock(handle)
            check(set_data(fmt, handle))  # Windows owns the memory from here on
        except OSError:
            global_free(handle)
            raise

    # Emptying the clipboard makes the window that opened it the owner, and setting data fails
    # with no owner. A message-only window is never shown.
    window = check(create_window(0, "STATIC", None, 0, 0, 0, 0, 0, hwnd_message, None, None, None))
    try:
        # Another program may hold the clipboard for a moment, so try for about a second.
        for attempt in range(20):
            if open_clipboard(window):
                break
            if attempt == 19:
                raise ctypes.WinError(ctypes.get_last_error())
            time.sleep(0.05)
        try:
            if text is None:
                if not has_format(cf_unicodetext):
                    return ""
                handle = check(get_data(cf_unicodetext))
                try:
                    return ctypes.wstring_at(check(global_lock(handle)))
                finally:
                    global_unlock(handle)
            check(empty_clipboard())
            if text:
                # The marks go first: a copy that cannot be marked fails, rather than being kept.
                for name in WINDOWS_PRIVATE_FORMATS:
                    put(check(register_format(name)), bytes(4))
                put(cf_unicodetext, text.encode("utf-16-le", "surrogatepass") + b"\0\0")
            return None
        finally:
            close_clipboard()
    finally:
        destroy_window(window)


# On macOS, clipboard managers skip a copy that carries org.nspasteboard.ConcealedType
# (nspasteboard.org), and macOS 26's own history is reported to. pbcopy cannot add it, so this
# JavaScript for osascript does, writing the text and the mark in one step so that no manager
# sees one without the other. An error makes osascript exit non-zero, and pbcopy then runs.
MACOS_PRIVATE_COPY = """
ObjC.import("AppKit");
const data = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
const item = $.NSPasteboardItem.alloc.init;
if (!item.setDataForType(data, "public.utf8-plain-text")) throw new Error("text refused");
if (!item.setDataForType($.NSData.data, "org.nspasteboard.ConcealedType")) throw new Error("mark refused");
const board = $.NSPasteboard.generalPasteboard;
board.clearContents;
if (!board.writeObjects($([item]))) throw new Error("copy refused");
"""


def _clipboard_env(tool: str) -> dict[str, str] | None:
    """The environment for *tool*. pbcopy and pbpaste take their encoding from the locale, and an
    app opened from Finder has none, so an accented password would come back changed. A packaged
    build's own libraries are kept from every tool, as _open_url keeps them from the browser."""
    if tool in ("pbcopy", "pbpaste"):
        return {**os.environ, "LC_ALL": "en_US.UTF-8"}
    return _child_env()


def _child_env() -> dict[str, str] | None:
    """The environment for a program of the system: None, the same as ours, except in a packaged
    build, whose own libraries it must not load."""
    if not getattr(sys, "frozen", False):
        return None
    env = dict(os.environ)
    for var, value in env_without_bundle(os.environ, BUNDLE_DIR).items():
        if value is None:
            del env[var]
        else:
            env[var] = value
    return env


def read_clipboard() -> str | None:
    """Return the current clipboard text, or None if no reader tool is available / it fails.
    "" when it holds no text, such as a picture.

    Mirrors copy_to_clipboard's tool priority (Wayland first, then X11) so a read pairs with
    the writer used for the copy. Used by the auto-clear timer to only wipe the clipboard when
    its contents are still the secret we put there.
    """
    if sys.platform == "win32":
        try:
            return _windows_clipboard()
        except OSError:
            return None
    no_text = False
    for cmd in [
        ["pbpaste"],  # macOS
        ["wl-paste", "--no-newline"],
        ["xclip", "-selection", "clipboard", "-o"],
        ["xsel", "--clipboard", "--output"],
        ["powershell.exe", "-NoProfile", "-Command", "Get-Clipboard"],  # WSL
    ]:
        if shutil.which(cmd[0]):
            try:
                proc = subprocess.run(cmd, capture_output=True, timeout=5, check=False,
                                      env=_clipboard_env(cmd[0]))
                if proc.returncode == 0:
                    text = proc.stdout.decode("utf-8", "replace")
                    # PowerShell ends its output with a line break of its own. Left on, the text
                    # never equals what was copied, so it was never wiped (ROLO-0143).
                    return text.removesuffix("\r\n") if cmd[0] == "powershell.exe" else text
                # xclip's failure means no text when it made the copy. On Wayland, wl-copy
                # takes precedence if installed, and xclip may not see that clipboard.
                no_text = no_text or (cmd[0] == "xclip" and (
                    not os.environ.get("WAYLAND_DISPLAY") or not shutil.which("wl-copy")))
            except (subprocess.TimeoutExpired, OSError):
                continue
    return "" if no_text else None


def copy_to_clipboard(text: str) -> bool:
    """Put *text* on the clipboard with the first tool that works; False if none does."""
    if sys.platform == "win32":
        try:
            _windows_clipboard(text)
            return True
        except OSError:
            return False
    for cmd in [
        ["osascript", "-l", "JavaScript", "-e", MACOS_PRIVATE_COPY],  # macOS, marked private
        ["pbcopy"],  # macOS
        # --sensitive keeps the copy out of KDE's clipboard history (ROLO-0126). A wl-copy
        # without the option exits non-zero, and the plain form below then runs.
        ["wl-copy", "--sensitive", "--trim-newline"],
        ["wl-copy", "--trim-newline"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
        ["clip.exe"],  # WSL
    ]:
        if shutil.which(cmd[0]):
            try:
                # Never capture the output: wl-copy and xclip leave a process behind to serve the
                # clipboard, and it holds a captured stderr open. run() then waited for it, timed
                # out, and reported a copy that had worked as failed, so it was never wiped
                # (ROLO-0142).
                proc = subprocess.run(cmd, input=text.encode("utf-8"),
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                      timeout=5, check=False, env=_clipboard_env(cmd[0]))
                # Fall through to the next tool on a non-zero exit, exactly as read_clipboard
                # does. Returning here unconditionally meant that wl-clipboard merely being
                # INSTALLED under an X11 session -- which several distros arrange by default --
                # made every copy fail, because wl-copy exits non-zero with no Wayland display,
                # while a working xclip sat untried on the next line.
                if proc.returncode == 0:
                    return True
            except (subprocess.TimeoutExpired, OSError):
                continue
    return False


def clear_clipboard_if_unchanged(value: str) -> None:
    """Wipe the clipboard, but only if it still holds *value* (ROLO-0003).

    If a reader is available and the clipboard has moved on, the user's new copy is left
    alone. wl-copy --trim-newline stores a trailing-newline value trimmed, so the trimmed form
    counts as unchanged too -- otherwise such a value never matches and the secret stays on
    the clipboard for good. No reader available falls through to the wipe deliberately: for a
    credential manager, clearing a clipboard we cannot inspect is the safe direction.
    On Windows a reader always exists, so None means another program holds the clipboard; the
    whole check is then tried again, for about ten seconds, so the wipe is not lost (ROLO-0143).
    It can wait on other programs, so the GUI calls it off the main thread (ROLO-0046).
    """
    if not value:
        return  # nothing secret was copied, and "" would match a clipboard holding an image
    on_windows = sys.platform == "win32"
    for attempt in range(10 if on_windows else 1):
        if attempt:
            time.sleep(0.5)  # a read that fails at once would use up every try in a moment
        current = read_clipboard()
        if current is None and on_windows:
            continue
        if current is not None and current != value and current != value.rstrip("\n"):
            return
        if copy_to_clipboard(""):
            return


def replace_clipboard(value: str, previous: str | None) -> bool:
    """Copy *value*. If that fails, wipe *previous*, the secret copied before it: its own wipe was
    cancelled for this copy, and it would otherwise stay on the clipboard (ROLO-0143)."""
    copied = copy_to_clipboard(value)
    if not copied and previous:
        clear_clipboard_if_unchanged(previous)
    return copied


# ---------------------------------------------------------------------------
# Window geometry config
# ---------------------------------------------------------------------------


def load_config(path: str | None = None) -> dict:
    """Read .rolodex.conf, returning {} for anything that is not a JSON object.

    The isinstance check is load-bearing, not defensive padding: README documents this file as
    hand-editable, and valid non-object JSON (`null`, `[]`, `5`) satisfied json.load and then
    raised AttributeError out of MainWindow.__init__ -- so the app failed to open its window at
    all, with an unhandled traceback rather than a message.
    """
    try:
        with open(path or CONFIG_FILE, "r") as f:
            data = json.load(f)
    except (OSError, ValueError, RecursionError):  # ValueError covers bad JSON and bad UTF-8
        return {}
    return data if isinstance(data, dict) else {}


def config_int(conf: dict, key: str, default: int) -> int:
    """An int from a hand-editable config file, falling back rather than raising.

    `int("five")` inside MainWindow.__init__ raised from a GLib.idle_add callback after the
    unlock dialog had already disabled its button, leaving it stuck on "Unlocking..." forever
    with the vault decrypted in memory and nothing on screen to say why.

    A number GTK's 32-bit integers cannot hold falls back too: it raised the same way for the
    window size, and for the clipboard time it raised after a copy, so nothing was wiped.
    """
    try:
        value = int(conf.get(key, default))
    except (TypeError, ValueError, OverflowError):  # OverflowError: JSON's Infinity
        return default
    return value if -2**31 <= value < 2**31 else default


def duration_choices(offered: Collection[int], current: int) -> list[int]:
    """*offered* plus *current*, which a hand-edited config can set to any number, shortest
    first. 0 or less means "never" and comes last, as 0."""
    times = {max(0, s) for s in (*offered, current)}
    return sorted(times, key=lambda s: (s == 0, s))


def duration_label(seconds: int) -> str:
    """A time as Preferences shows it: "20 seconds", "5 minutes", or "Never" for 0 or less."""
    if seconds <= 0:
        return _("Never")
    if seconds % 60:
        return ngettext("{n} second", "{n} seconds", seconds).format(n=seconds)
    minutes = seconds // 60
    return ngettext("{n} minute", "{n} minutes", minutes).format(n=minutes)


def save_config(data: dict, path: str | None = None) -> bool:
    """Merge *data* into .rolodex.conf atomically. Returns False when the write failed.

    Failure is still swallowed rather than raised -- nothing here is worth interrupting the user
    over -- but it is REPORTED, so the one caller whose preference matters can say so
    (ROLO-0063): the update opt-in toasted success even when a read-only directory or a full
    disk had dropped it.
    """
    try:
        target = path or CONFIG_FILE
        existing = load_config(path)
        if not existing and os.path.exists(target):
            # Hand-edited and unreadable, most likely one typing mistake. Keep it to be mended,
            # as the lock times and the update opt-in in it are about to be replaced.
            with open(target, "rb") as f:
                broken = f.read()
            if broken.strip() not in (b"", b"{}"):
                write_private_file(f"{target}.unreadable", broken)
        existing.update(data)
        # Atomic: open(..., "w") truncates first, so a kill or ENOSPC between truncate and flush
        # left a partial file that the next load_config read as {} -- silently resetting the
        # window geometry, BOTH security timeouts, skipped_update_version and the
        # check_for_updates opt-in, so the app quietly stopped checking for the security
        # updates ROLO-0037 exists to deliver.
        tmp = f"{target}.tmp"
        with open(tmp, "w") as f:
            json.dump(existing, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    except OSError:
        # Best-effort: .rolodex.conf holds only non-secret prefs (window geometry,
        # timeouts). If it can't be written we drop the update rather than interrupt
        # the user; the return value lets a caller say so where it matters.
        return False
    return True


def config_choice(conf: dict, key: str, allowed: Collection[str], default: str) -> str:
    """A string setting from the hand-editable config, or *default* when it is not one of
    *allowed* -- the same fall-back-rather-than-raise contract as config_int."""
    value = conf.get(key, default)
    return value if isinstance(value, str) and value in allowed else default


# ---------------------------------------------------------------------------
# Themes and accent colours (ROLO-0015)
#
# A theme is a palette of named colours; CUSTOM_CSS refers only to those names (@rolo_*), so
# swapping the palette restyles everything. The field-category colours in each palette were
# chosen so every pair stays distinguishable under protanopia, deuteranopia and tritanopia
# simulations -- tests/test_themes.py checks that, and the text contrast, for every palette.
# ---------------------------------------------------------------------------

THEME_KEY = "theme"
ACCENT_KEY = "accent"
THEMES = {"auto": _("Automatic"), "dark": _("Dark"), "light": _("Light"),
          "high-contrast": _("High contrast")}
DEFAULT_THEME = "auto"
TEXT_SIZE_KEY = "text_size"
# Percent of the desktop's own text size (ROLO-0129).
TEXT_SIZES = (100, 110, 125, 150, 175, 200)
DEFAULT_TEXT_SIZE = 100
# libadwaita's own accent values, so a preset matches what the desktop would draw. Red and
# yellow are left out on purpose: red reads as "delete" here, and yellow text is unreadable on
# the Light theme (user decision 2026-09-25).
ACCENT_PRESETS = {"blue": "#3584e4", "teal": "#2190a4", "green": "#3a944a",
                  "orange": "#ed5b00", "pink": "#d56199", "purple": "#9141ac",
                  "slate": "#6f8396"}
# What the Preferences list shows for each preset; the keys above are what the config stores.
ACCENT_NAMES = {"blue": _("Blue"), "teal": _("Teal"), "green": _("Green"),
                "orange": _("Orange"), "pink": _("Pink"), "purple": _("Purple"),
                "slate": _("Slate")}
ACCENT_SYSTEM = "system"
DEFAULT_ACCENT = ACCENT_SYSTEM
FALLBACK_ACCENT = ACCENT_PRESETS["blue"]

PALETTES: dict[str, dict] = {
    # Today's glass look.
    "dark": {
        "dark": True,
        "glow": True,
        "surfaces": ("#0d1117", "#161b22", "#1b2027"),
        "colors": {
            "bg_1": "#0d1117", "bg_2": "#161b22", "bg_3": "#0f1923", "bg_dialog": "#131a24",
            "sidebar_1": "rgba(13,17,23,0.95)", "sidebar_2": "rgba(22,27,34,0.9)",
            "card_bg": "rgba(255,255,255,0.04)", "card_bg_strong": "rgba(255,255,255,0.06)",
            "card_border": "rgba(255,255,255,0.08)", "row_line": "rgba(255,255,255,0.04)",
            "hover": "rgba(255,255,255,0.04)", "hover_soft": "rgba(255,255,255,0.02)",
            "highlight": "rgba(255,255,255,0.05)", "shadow": "rgba(0,0,0,0.3)",
            "shadow_soft": "rgba(0,0,0,0.2)", "headerbar_bg": "rgba(13,17,23,0.85)",
            "headerbar_border": "rgba(255,255,255,0.06)", "notes": "#2aa1b3",
            "notes_bg": "rgba(255,255,255,0.03)", "pill_bg": "rgba(255,255,255,0.05)",
            "pill_border": "rgba(255,255,255,0.1)", "count_bg": "rgba(255,255,255,0.06)",
            "destructive_glow": "rgba(224,27,36,0.25)",
            "destructive_glow_strong": "rgba(224,27,36,0.35)",
            "reveal_hover_bg": "rgba(245,194,17,0.1)",
            "reveal_hover_border": "rgba(245,194,17,0.25)",
        },
        "text": {"dim": "#8b949e", "muted": "#8b949e", "masked": "#848d97",
                 "revealed": "#f5c211"},
        "fields": {"credential": "#f6d32d", "key": "#dc8add", "identity": "#1c71d8",
                   "url": "#57e389", "date": "#e66100", "other": "#77767b"},
        "extra_css": "",    },
    "light": {
        "dark": False,
        "glow": False,
        "surfaces": ("#ffffff", "#eef2f7", "#f7f9fc"),
        "colors": {
            "bg_1": "#f7f9fc", "bg_2": "#eef2f7", "bg_3": "#f3f6fa", "bg_dialog": "#f1f4f8",
            "sidebar_1": "rgba(255,255,255,0.75)", "sidebar_2": "rgba(240,244,249,0.85)",
            "card_bg": "rgba(255,255,255,0.7)", "card_bg_strong": "rgba(255,255,255,0.85)",
            "card_border": "rgba(20,30,50,0.1)", "row_line": "rgba(20,30,50,0.06)",
            "hover": "rgba(20,30,50,0.05)", "hover_soft": "rgba(20,30,50,0.03)",
            "highlight": "rgba(255,255,255,0.8)", "shadow": "rgba(30,45,70,0.12)",
            "shadow_soft": "rgba(30,45,70,0.08)", "headerbar_bg": "rgba(247,249,252,0.9)",
            "headerbar_border": "rgba(20,30,50,0.08)", "notes": "#1b7a8a",
            "notes_bg": "rgba(255,255,255,0.6)", "pill_bg": "rgba(255,255,255,0.8)",
            "pill_border": "rgba(20,30,50,0.12)", "count_bg": "rgba(20,30,50,0.07)",
            "destructive_glow": "rgba(192,28,40,0.18)",
            "destructive_glow_strong": "rgba(192,28,40,0.28)",
            "reveal_hover_bg": "rgba(156,110,3,0.08)",
            "reveal_hover_border": "rgba(156,110,3,0.25)",
        },
        "text": {"dim": "#57606a", "muted": "#57606a", "masked": "#636c76",
                 "revealed": "#845400"},
        "fields": {"credential": "#a77605", "key": "#813d9c", "identity": "#3387f8",
                   "url": "#1b7f4d", "date": "#b10025", "other": "#6e6e78"},
        "extra_css": "",    },
    # One look, white on black, whatever the desktop does (user decision 2026-09-25).
    "high-contrast": {
        "dark": True,
        "glow": False,
        "surfaces": ("#000000",),
        "colors": {
            "bg_1": "#000000", "bg_2": "#000000", "bg_3": "#000000", "bg_dialog": "#000000",
            "sidebar_1": "#000000", "sidebar_2": "#000000",
            "card_bg": "#000000", "card_bg_strong": "#000000",
            "card_border": "#ffffff", "row_line": "rgba(255,255,255,0.5)",
            "hover": "rgba(255,255,255,0.18)", "hover_soft": "rgba(255,255,255,0.12)",
            "highlight": "transparent", "shadow": "transparent", "shadow_soft": "transparent",
            "headerbar_bg": "#000000", "headerbar_border": "#ffffff", "notes": "#33e0ff",
            "notes_bg": "#000000", "pill_bg": "#000000", "pill_border": "#ffffff",
            "count_bg": "rgba(255,255,255,0.2)", "destructive_glow": "transparent",
            "destructive_glow_strong": "transparent",
            "reveal_hover_bg": "rgba(242,208,1,0.2)", "reveal_hover_border": "#f2d001",
        },
        "text": {"dim": "#d0d0d0", "muted": "#d0d0d0", "masked": "#c8c8c8",
                 "revealed": "#f2d001"},
        "fields": {"credential": "#f2d001", "key": "#d873b1", "identity": "#5694fe",
                   "url": "#31ff9a", "date": "#fa693d", "other": "#fefefe"},
        "extra_css": """
.boxed-list, .notes-frame, .reveal-btn, .edit-btn { border-width: 2px; }
.field-credential, .field-key, .field-identity, .field-url, .field-date, .field-other,
.notes-frame { border-left-width: 5px; }
.navigation-sidebar row:selected { background: @rolo_accent_bg; color: #ffffff; }
.notes-frame { border-color: @rolo_notes; }
.field-credential:dir(rtl), .field-key:dir(rtl), .field-identity:dir(rtl), .field-url:dir(rtl),
.field-date:dir(rtl), .field-other:dir(rtl) { border-right-width: 5px; }
.notes-frame:dir(rtl) { border-left-width: 2px; border-left-color: @rolo_notes;
                        border-right-width: 5px; }
""",
        # libadwaita's own surfaces, so its widgets are black and white too.
        "adw": {"window_bg_color": "#000000", "window_fg_color": "#ffffff",
                "view_bg_color": "#000000", "view_fg_color": "#ffffff",
                "headerbar_bg_color": "#000000", "headerbar_fg_color": "#ffffff",
                "card_bg_color": "#000000", "card_fg_color": "#ffffff",
                "dialog_bg_color": "#000000", "dialog_fg_color": "#ffffff",
                "popover_bg_color": "#000000", "popover_fg_color": "#ffffff",
                "sidebar_bg_color": "#000000", "sidebar_fg_color": "#ffffff"},
    },
}


def _hex_rgb(color: str) -> tuple[float, float, float]:
    h = color.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255)


def _rgb_hex(rgb: Iterable[float]) -> str:
    return "#" + "".join(f"{round(max(0.0, min(1.0, c)) * 255):02x}" for c in rgb)


def mix_hex(a: str, b: str, t: float) -> str:
    """*a* moved fraction *t* of the way to *b*, in sRGB."""
    ra, rb = _hex_rgb(a), _hex_rgb(b)
    return _rgb_hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def relative_luminance(color: str) -> float:
    """WCAG 2.x relative luminance of a #rrggbb colour."""
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in _hex_rgb(color))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(a: str, b: str) -> float:
    """WCAG contrast ratio between two #rrggbb colours (1.0 to 21.0)."""
    la, lb = sorted((relative_luminance(a), relative_luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def readable_against(color: str, surfaces: Iterable[str], toward: str,
                     target: float = 4.5) -> str:
    """*color*, mixed toward *toward* in small steps until it reaches *target* contrast
    against every one of *surfaces*. An accent is a hue first; this keeps its hue while
    making text drawn in it readable, whatever accent the desktop hands over."""
    for step in range(21):
        candidate = mix_hex(color, toward, step / 20)
        if all(contrast_ratio(candidate, s) >= target for s in surfaces):
            return candidate
    return toward


def resolve_palette(theme: str, system_dark: bool) -> str:
    """The palette a theme setting draws with. Only Automatic depends on the desktop."""
    if theme == "auto":
        return "dark" if system_dark else "light"
    return theme if theme in PALETTES else "dark"


def accent_tokens(accent: str, palette: dict) -> dict[str, str]:
    """The colours derived from one accent for one palette.

    accent_bg carries white text at 4.5:1 (buttons, selection); accent_text is readable on
    the palette's surfaces (titles, links, the live code)."""
    accent_bg = readable_against(accent, ("#ffffff",), "#000000")
    toward = "#ffffff" if palette["dark"] else "#000000"
    return {
        "accent": accent,
        "accent_bg": accent_bg,
        "accent_bg_dark": mix_hex(accent_bg, "#000000", 0.2),
        "accent_text": readable_against(accent, palette["surfaces"], toward),
        "glow": accent if palette["glow"] else "transparent",
    }


def theme_css(palette_name: str, accent: str, css_vars: bool = True) -> str:
    """The whole stylesheet for one palette and accent: its @define-color block, CUSTOM_CSS,
    then the palette's own extra rules -- last, so they win over CUSTOM_CSS at equal weight.

    *css_vars* also sets libadwaita's CSS custom properties, which it reads from 1.6 on; GTK
    before 4.16 cannot parse them, so the caller turns them off there.
    """
    palette = PALETTES[palette_name]
    tokens = dict(palette["colors"])
    tokens.update(palette["text"])
    tokens.update({f"field_{k}": v for k, v in palette["fields"].items()})
    derived = accent_tokens(accent, palette)
    tokens.update(derived)
    lines = [f"@define-color rolo_{name} {value};" for name, value in tokens.items()]
    adw = {"accent_bg_color": derived["accent_bg"], "accent_fg_color": "#ffffff",
           "accent_color": derived["accent_text"]}
    adw.update(palette.get("adw", {}))
    lines += [f"@define-color {name} {value};" for name, value in adw.items()]
    if css_vars:
        props = "".join(f"  --{name.replace('_color', '').replace('_', '-')}-color: {value};\n"
                        for name, value in adw.items())
        lines.append(":root {\n" + props + "}")
    return "\n".join(lines) + "\n" + CUSTOM_CSS + palette["extra_css"]


# ---------------------------------------------------------------------------
# Opt-in signed auto-update (ROLO-0037)
# Contract: docs/specs/ROLO-0037-auto-update.md
#
# OFF by default (INV-1) and the app's only network egress (INV-3). Nothing here reads the
# vault or the master password (INV-4). urllib.request is imported INSIDE the fetch helpers
# and never at module scope, so `import rolodex` does not load it (INV-12) -- note the
# module-scope `urllib.parse` near the top is for TOTP otpauth:// parsing and is expected.
# ---------------------------------------------------------------------------

# The release-signing public key, base64 of 32 raw Ed25519 bytes (D3/D4). Real since
# ROLO-0041 (2026-09-21); it superseded a 32-zero placeholder that made the feature fail
# closed -- able to offer an update and never install one.
#
# The private half exists only as the GitHub Actions secret ROLODEX_SIGNING_KEY and in the
# maintainer's own backup, never in this repository. Losing it is unrecoverable: every binary
# already shipped trusts this key and nothing else, so it would refuse every update that
# followed. Changing it has the same effect on installed builds, so it is not a routine
# rotation -- generate a pair only with scripts/gen-signing-key.py.
#
# INV-11 asserts this is not the placeholder, so a revert or a bad merge cannot quietly put
# the feature back to failing closed.
RELEASE_PUBLIC_KEY_B64 = "h+yKUqu8jdoVicBBMHbIjcZxRmjsW2VCg+QgAQw7khM="

GITHUB_OWNER = "milnet01"
GITHUB_REPO = "tinbox"

# The asset each build downloads, keyed by (sys.platform, platform.machine()) -- D2. The names
# are build.yml's matrix, not invented here. Matching is EQUALITY, never prefix or substring:
# under those the release's own required <asset>.sig2 is a second match, so the ambiguity guard
# would fire on every well-formed release and no update would ever be offered (INV-5).
#
# Windows is x64 only (ROLO-0042 S2). An x64 build emulated on ARM64 Windows reports AMD64
# and gets the x64 asset, which is what it is running; native ARM64 gets no row. Windows
# installs through a PowerShell helper after exit (_apply_update_windows), not os.replace.
PLATFORM_ASSETS = {
    ("linux", "x86_64"): "tinbox-linux-x86_64",
    ("darwin", "arm64"): "tinbox-macos-arm64",
    ("win32", "AMD64"): "tinbox-windows-x86_64.exe",
}

# Resource bounds (INV-9). The asset cap has headroom over what build.yml currently produces;
# re-derive with `gh release view <tag> --json assets -q '.assets[].size'` before lowering it,
# because a cap under the real artifact aborts every genuine update while a synthetic
# over-cap test still passes.
MAX_UPDATE_BYTES = 250 * 1024 * 1024
MAX_API_BYTES = 1024 * 1024
MAX_SIG_BYTES = 4096
UPDATE_TIMEOUT_S = 30
# ROLO-0058: wall-clock budget for one download. UPDATE_TIMEOUT_S bounds each socket
# operation only; this bounds the transfer. 15 minutes covers the asset cap at ~300 KB/s.
UPDATE_DOWNLOAD_BUDGET_S = 15 * 60
_DOWNLOAD_CHUNK = 64 * 1024

UPDATE_ENABLED_KEY = "check_for_updates"
UPDATE_SKIPPED_KEY = "skipped_update_version"


class UpdateError(Exception):
    """An update could not be fetched, staged or installed."""


class UpdateVerificationError(UpdateError):
    """A download's signature did not verify against the built-in public key (INV-8).

    Deliberately a subclass of UpdateError so a caller may catch the signature case on its own
    or catch everything with one clause.
    """


def parse_version(text: str) -> tuple[int, ...] | None:
    """Parse ``N(.N)*`` (optional leading v/V) to an int tuple, or None if unusable (D10).

    ``segment.isdigit()`` -- not ``int()`` -- is the guard. int() quietly accepts "1_0", " 1",
    "+1" and Unicode digits, every one of which must make the parse fail so the caller treats
    the version as unusable rather than comparing a number the tag never carried.
    """
    if not isinstance(text, str):
        return None
    if text[:1] in ("v", "V"):
        text = text[1:]
    if not text:
        return None
    out = []
    for segment in text.split("."):
        if not (segment.isascii() and segment.isdigit()):
            return None
        out.append(int(segment))
    return tuple(out)


def version_gt(latest: tuple[int, ...], current: tuple[int, ...]) -> bool:
    """True iff *latest* is strictly greater, zero-padding the shorter tuple so that
    (0, 1) and (0, 1, 0) compare EQUAL rather than one being newer (D10)."""
    width = max(len(latest), len(current))
    return latest + (0,) * (width - len(latest)) > current + (0,) * (width - len(current))


def version_string(tag: str) -> str:
    """A tag's bare version -- one leading v/V stripped. This is the form stored as the
    skipped version and shown to the user."""
    return tag[1:] if tag[:1] in ("v", "V") else tag


def platform_asset_name() -> str | None:
    """This build's release asset name, or None where self-update is unsupported (D2)."""
    import platform

    return PLATFORM_ASSETS.get((sys.platform, platform.machine()))


def detect_installer() -> str | None:
    """The path of the binary to replace, or None where self-update cannot run (INV-2).

    None off a frozen build (a source checkout or a distro package -- updating those is the
    packager's job), and None on any platform without an asset, such as ARM64 Windows.
    """
    if not getattr(sys, "frozen", False):
        return None
    if platform_asset_name() is None:
        return None
    return sys.executable


def is_update_supported() -> bool:
    """Whether self-update can run on this build (INV-2). The preference is shown but
    disabled, with a tooltip, when this is False."""
    return detect_installer() is not None


def update_check_enabled(path: str | None = None) -> bool:
    """Whether the user opted in. OFF unless the stored value is exactly boolean True --
    absent (a fresh install), false, or any malformed value all read as off (INV-1)."""
    return load_config(path).get(UPDATE_ENABLED_KEY) is True


def set_update_check_enabled(enabled: bool, path: str | None = None) -> bool:
    """Persist the opt-in. Returns False when it could not be written (ROLO-0063)."""
    return save_config({UPDATE_ENABLED_KEY: bool(enabled)}, path)


def update_skipped_version(path: str | None = None) -> str:
    value = load_config(path).get(UPDATE_SKIPPED_KEY)
    return value if isinstance(value, str) else ""


def skip_update_version(version: str, path: str | None = None) -> None:
    """Persist a skipped version (INV-7). save_config swallows OSError by design, so a skip
    that cannot be written is dropped silently and the version is offered again next launch.
    That is accepted rather than made fatal -- see the spec's INV-7."""
    save_config({UPDATE_SKIPPED_KEY: version}, path)


def select_update_assets(assets: list[dict], asset_name: str) -> tuple[str, str] | None:
    """From a release's assets[] return (asset_url, sig_url), or None (INV-5).

    EQUALITY, not endswith/startswith -- see PLATFORM_ASSETS. Requires exactly one asset named
    *asset_name* and exactly one named *asset_name* + ".sig2"; a duplicate of either fails safe,
    because ambiguity about which bytes to install is not something to guess at.
    """
    if not isinstance(assets, list):
        return None
    matches = [a for a in assets if isinstance(a, dict) and a.get("name") == asset_name]
    sigs = [a for a in assets if isinstance(a, dict) and a.get("name") == asset_name + ".sig2"]
    if len(matches) != 1 or len(sigs) != 1:
        return None
    asset_url = matches[0].get("browser_download_url")
    sig_url = sigs[0].get("browser_download_url")
    if not asset_url or not sig_url:
        return None
    return asset_url, sig_url


def release_public_key() -> "Ed25519PublicKey":
    """The built-in release-signing public key (INV-8/INV-11)."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    return Ed25519PublicKey.from_public_bytes(base64.b64decode(RELEASE_PUBLIC_KEY_B64))


def update_statement(asset_name: str, version: str, sha256: str) -> bytes:
    """The bytes a release's <asset>.sig2 signs (INV-18): file name, version and SHA-256.

    A signature over the file alone verifies under any name and version, so an old release's
    file could be offered as a newer one, or another system's file as this one's. build.yml
    signs the same text, and scripts/verify-release-sigs.py checks it; tests/test_update.py
    runs all three against each other. Changing it makes installed copies refuse updates.
    """
    return f"tinbox-update-1\n{asset_name}\n{version}\n{sha256}\n".encode()


def _require_https(url: str) -> None:
    """Refuse any non-https URL (INV-9). Defence in depth: even a tampered API response
    pointing an asset at http:// or file:// is never opened."""
    if not isinstance(url, str) or not url.startswith("https://"):
        raise UpdateError(_("refusing a non-https update URL"))


# ROLO-0058: the only hosts the updater talks to. A release's download links point at
# github.com and redirect to a *.githubusercontent.com asset host; the API is api.github.com.
_UPDATE_HOST_SUFFIXES = (".github.com", ".githubusercontent.com")


def _require_update_url(url: str) -> None:
    """Refuse any URL that is not https to a GitHub host (INV-9, ROLO-0058).

    asset_url and sig_url come straight from the release JSON, so a tampered or
    attacker-authored release record could point a 250 MB fetch at any TLS host and disclose the
    user's IP outside GitHub -- weaker than INV-3's "the app's only network egress". The
    Ed25519 check still guards the installed bytes; this keeps the connection itself on GitHub.
    Applied to the first URL and to every redirect hop.
    """
    _require_https(url)
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host != "github.com" and not host.endswith(_UPDATE_HOST_SUFFIXES):
        raise UpdateError(_("refusing an update URL outside GitHub ({host})").format(
            host=host or _("no host")))


def _read_capped(response: Any, max_bytes: int, deadline: float,
                 sink: IO[bytes] | None = None) -> bytes:
    """Read *response* in chunks, enforcing a byte cap AND a wall-clock deadline (INV-9).

    urlopen's timeout bounds each socket operation, not the transfer, so a server sending one
    byte every 29 s held the connection open indefinitely (ROLO-0058). The deadline is checked
    between chunks, so the worst case is the budget plus one socket timeout. With *sink* the
    chunks are written there and b"" is returned; without, they are returned joined.
    """
    received = 0
    parts = []
    headers = getattr(response, "headers", None) or {}
    expected = headers.get("Content-Length") or ""
    while True:
        if time.monotonic() > deadline:
            raise UpdateError(_("the update server is too slow; try again later"))
        # read1, not read: read waits for a whole chunk, so a trickle never got back here.
        chunk = response.read1(_DOWNLOAD_CHUNK)
        if not chunk:
            if expected.isdecimal() and received < int(expected):
                raise UpdateError(_("the download was cut short; try again later"))
            break
        received += len(chunk)
        if received > max_bytes:
            raise UpdateError(_("download exceeds the size cap"))
        if sink is None:
            parts.append(chunk)
        else:
            sink.write(chunk)
    return b"".join(parts)


_TLS_CONTEXT: "ssl.SSLContext | None" = None


def _tls_context() -> "ssl.SSLContext":
    """The updater's SSLContext, built once per process (ROLO-0080).

    CA trust is certifi when it is importable, else the system store (D7). The frozen binaries
    are built on one distro and run on any, and a host whose CA bundle sits somewhere the
    frozen OpenSSL does not look yields no CAs at all -- which INV-13 would then swallow as a
    silent "no update". A source checkout has no such problem and needs no extra dependency.
    """
    global _TLS_CONTEXT
    if _TLS_CONTEXT is None:
        import ssl

        try:
            import certifi

            _TLS_CONTEXT = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            _TLS_CONTEXT = ssl.create_default_context()
    return _TLS_CONTEXT


def _opener() -> "urllib.request.OpenerDirector":
    """A urllib opener that can speak https ONLY and re-checks every redirect hop (INV-9).

    Built from an empty OpenerDirector rather than build_opener, which always registers the
    plain HTTPHandler: then http:// stayed reachable at the urllib layer and only a check kept
    it out (ROLO-0080). Here there is no handler for any other scheme, so a non-https URL fails
    with "unknown url type" even if a future edit dropped the check. The redirect handler still
    refuses a hop off https or off GitHub before following it, because urllib's default would
    transparently follow a 3xx to http://.
    """
    import urllib.request

    class _HttpsOnlyRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req: "urllib.request.Request", fp: Any, code: int,
                             msg: str, headers: Any,
                             newurl: str) -> "urllib.request.Request | None":
            _require_update_url(newurl)  # raises before the redirect is followed
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    opener = urllib.request.OpenerDirector()
    proxies = {scheme: proxy for scheme, proxy in urllib.request.getproxies().items()
               if scheme == "https"}
    for handler in (
        urllib.request.ProxyHandler(proxies),  # a tunnel: GitHub's certificate is still checked
        urllib.request.HTTPSHandler(context=_tls_context()),
        _HttpsOnlyRedirect(),
        urllib.request.UnknownHandler(),  # any other scheme -> URLError("unknown url type")
        urllib.request.HTTPDefaultErrorHandler(),
        urllib.request.HTTPErrorProcessor(),
    ):
        opener.add_handler(handler)
    return opener


def fetch_latest_release(owner: str = GITHUB_OWNER, repo: str = GITHUB_REPO) -> dict:
    """GET /repos/{owner}/{repo}/releases/latest and return the parsed JSON.

    /releases/latest excludes prereleases, so an rc tag is never offered. The request carries a
    fixed User-Agent and nothing else -- no query string, no cookie, no identifier (INV-3).
    """
    import urllib.request

    url = f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
    _require_update_url(url)
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "rolodex-updater", "Accept": "application/vnd.github+json"},
    )
    deadline = time.monotonic() + UPDATE_TIMEOUT_S
    with _opener().open(request, timeout=UPDATE_TIMEOUT_S) as response:
        raw = _read_capped(response, MAX_API_BYTES, deadline)
    return json.loads(raw.decode("utf-8"))


def download_to(url: str, dest: str, max_bytes: int) -> None:
    """Stream *url* to *dest*, aborting once the running total exceeds *max_bytes* (INV-9).
    Any failure deletes the partial file, so a broken download never leaves bytes behind."""
    import urllib.request

    _require_update_url(url)
    request = urllib.request.Request(url, headers={"User-Agent": "rolodex-updater"})
    deadline = time.monotonic() + UPDATE_DOWNLOAD_BUDGET_S
    try:
        with _opener().open(request, timeout=UPDATE_TIMEOUT_S) as response, open(dest, "wb") as fh:
            _read_capped(response, max_bytes, deadline, sink=fh)
            fh.flush()
            os.fsync(fh.fileno())  # it is about to replace the running program
    except BaseException:
        try:
            os.unlink(dest)
        except OSError:
            pass
        raise


class UpdateInfo:
    """A newer, signed, non-skipped release the user may install (INV-5)."""

    def __init__(self, version: str, asset_url: str, sig_url: str, notes: str) -> None:
        self.version = version
        self.asset_url = asset_url
        self.sig_url = sig_url
        self.notes = notes


def check_for_update(*, force: bool = False, fetcher: Callable[[], dict] | None = None,
                     current_version: str | None = None,
                     config_path: str | None = None) -> "UpdateInfo | None":
    """Return an UpdateInfo to offer, or None. The whole opt-in gate lives here (INV-1/2).

    Order matters. The platform/frozen gate runs FIRST, so an unsupported build never reaches
    the network at all; then the opt-in gate, so a disabled app makes no request on the silent
    startup path. *force* is the manual "Check for updates" action -- an explicit click is its
    own consent, so it bypasses the opt-in gate and NOTHING else: the version compare, the skip
    and the asset predicate all still apply.

    Failures are swallowed to None on the silent path and RAISED under force (INV-13). None
    alone conflates "up to date" with "could not check", and a button the user pressed on
    purpose must not answer a DNS failure with "You're up to date".
    """
    if not is_update_supported():
        return None
    if not force and not update_check_enabled(config_path):
        return None
    fetch = fetcher or fetch_latest_release
    try:
        current = parse_version(current_version or __version__)
        if current is None:
            return None
        release = fetch()
        latest = parse_version(release.get("tag_name") or "")
        if latest is None:
            raise ValueError(f"unreadable version {release.get('tag_name')!r}")
        if not version_gt(latest, current):
            return None
        version = version_string(release.get("tag_name") or "")
        if version == update_skipped_version(config_path):
            return None
        asset_name = platform_asset_name()
        if asset_name is None:
            return None
        urls = select_update_assets(release.get("assets") or [], asset_name)
        if urls is None:
            return None
        return UpdateInfo(version, urls[0], urls[1], release.get("body") or "")
    except Exception as exc:
        if force:
            raise UpdateError(_("could not check for updates: {error}").format(error=exc)) from exc
        return None


class StagedUpdate(NamedTuple):
    """A verified download (ROLO-0042 INV-3). *sha256* is the hex digest of the very buffer
    the signature was checked for, so the Windows helper can refuse bytes changed since."""

    path: str
    sha256: str


def download_and_verify(info: UpdateInfo, *,
                        downloader: Callable[[str, str, int], None] | None = None,
                        target: str | None = None) -> StagedUpdate:
    """Download the asset and its .sig2, verify that the release key signed these exact bytes
    as this build's asset at the offered version (INV-8, INV-18), and stage them.

    Staged in the target binary's OWN directory so the eventual install is a same-filesystem
    os.replace (INV-10). On any failure every temp is removed and the running binary is left
    byte-for-byte intact. A bad signature raises UpdateVerificationError; everything else
    raises UpdateError (INV-8).
    """
    from cryptography.exceptions import InvalidSignature

    target = target or detect_installer()
    asset_name = platform_asset_name()
    if target is None or asset_name is None:
        raise UpdateError(_("self-update is not supported on this build"))
    fetch = downloader or download_to
    directory = os.path.dirname(os.path.abspath(target))
    asset_tmp = sig_tmp = None
    try:
        fd, asset_tmp = tempfile.mkstemp(dir=directory, prefix=".rolodex-update-")
        os.close(fd)
        fd, sig_tmp = tempfile.mkstemp(dir=directory, prefix=".rolodex-update-", suffix=".sig2")
        os.close(fd)
        fetch(info.asset_url, asset_tmp, MAX_UPDATE_BYTES)
        fetch(info.sig_url, sig_tmp, MAX_SIG_BYTES)
        with open(asset_tmp, "rb") as fh:
            data = fh.read()
        with open(sig_tmp, "rb") as fh:
            signature = fh.read()
        digest = hashlib.sha256(data).hexdigest()
        try:
            release_public_key().verify(
                signature, update_statement(asset_name, info.version, digest))
        except InvalidSignature as exc:
            raise UpdateVerificationError(_("the update's signature did not verify")) from exc
        os.unlink(sig_tmp)
        sig_tmp = None
        return StagedUpdate(asset_tmp, digest)
    except BaseException as exc:
        for tmp in (asset_tmp, sig_tmp):
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
        # INV-8/INV-13: the only caller catches UpdateError and UpdateVerificationError and
        # nothing else, so anything escaping as its own type would kill the worker thread with
        # a stderr traceback and leave the "Downloading..." toast simply ending. mkstemp raises
        # OSError on a read-only or full directory, and download_to re-raises URLError /
        # HTTPError / SSLError / TimeoutError verbatim. Convert them; let control-flow through.
        if isinstance(exc, (UpdateError, KeyboardInterrupt, SystemExit)):
            raise
        raise UpdateError(_("could not stage the update: {error}").format(error=exc)) from exc


def env_without_bundle(environ: Mapping[str, str], bundle: str) -> dict[str, str | None]:
    """What to change in *environ* before starting another program from a packaged build, so it
    does not load the libraries and data unpacked in *bundle*: each variable naming that folder,
    with the value it had before the build started, or None to unset it (ROLO-0131)."""
    changes: dict[str, str | None] = {}
    for var, value in environ.items():
        parts = value.split(os.pathsep)
        kept = [p for p in parts if p != bundle and not p.startswith(bundle + os.sep)]
        if len(kept) < len(parts):
            changes[var] = environ.get(f"{var}_ORIG") or os.pathsep.join(kept) or None
    return changes


def _relaunch_env() -> dict:
    """The environment for the relaunch waiter (D9).

    PYINSTALLER_RESET_ENVIRONMENT=1 is PyInstaller's supported restart signal: it makes the new
    one-file bootloader treat itself as a fresh top-level instance and re-extract, instead of
    assuming it is a worker subprocess of the old one and reusing an extraction dir that is
    being deleted.

    The loader vars matter just as much. A frozen app runs with LD_LIBRARY_PATH pointing at its
    private _MEI dir so it finds its bundled libraries; inherited by /bin/sh, the system shell
    then loads those bundled libraries and can die on a symbol lookup before it ever relaunches.
    PyInstaller preserves the pre-launch value in <VAR>_ORIG, so restore from that, or drop the
    variable where there was none.
    """
    env = dict(os.environ)
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    for var in ("LD_LIBRARY_PATH", "LD_PRELOAD", "DYLD_LIBRARY_PATH"):
        original = env.pop(f"{var}_ORIG", None)
        if original:
            env[var] = original
        else:
            env.pop(var, None)
    # Any other variable naming the old build's folder, which is about to be deleted.
    for var, value in env_without_bundle(env, BUNDLE_DIR).items():
        if value is None:
            del env[var]
        else:
            env[var] = value
    return env


def _relaunch_command(binary: str, pid: int) -> list:
    """A detached /bin/sh that waits for the OLD process to exit, then execs the new binary.

    Launching the replacement before the old process has torn down is a real bug rather than a
    theoretical one: the fresh bootloader collides with the old _MEI extraction dir and dies.
    The wait is hard-capped so a wedged old process cannot hang the relaunch forever. The path
    is shlex.quote-d, and it is our own sys.executable rather than user input.
    """
    import shlex

    quoted = shlex.quote(binary)
    return [
        "/bin/sh",
        "-c",
        f"i=0; while kill -0 {pid} 2>/dev/null; do "
        f'i=$((i+1)); [ "$i" -ge 600 ] && break; sleep 0.1; done; exec {quoted}',
    ]


def _windows_helper_env() -> dict:
    """The Windows helper's environment, which Start-Process passes on to the relaunched .exe
    (ROLO-0042 INV-8). The bootloader reset flag is added: the LD_* fix-ups in _relaunch_env are
    POSIX-only. PSModulePath goes: from PowerShell 7 it points Windows PowerShell at modules it
    cannot load, Get-FileHash's among them."""
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def _powershell_path() -> str:
    """powershell.exe by absolute path where it exists, so the spawn needs no PATH lookup."""
    system_root = os.environ.get("SystemRoot")
    if system_root:
        import ntpath

        candidate = ntpath.join(system_root, "System32", "WindowsPowerShell", "v1.0",
                                "powershell.exe")
        if os.path.isfile(candidate):
            return candidate
    return shutil.which("powershell") or "powershell.exe"


def _ps_quote(text: str) -> str:
    """A PowerShell single-quoted literal: inside one, the only escape is a doubled quote.
    PowerShell also ends it at any of the four curly single quotes, which a folder can hold."""
    return "'" + re.sub("(['\N{LEFT SINGLE QUOTATION MARK}-\N{SINGLE HIGH-REVERSED-9 QUOTATION MARK}])",
                        r"\1\1", text) + "'"


# The helper (ROLO-0042 section 4.3), one line per statement; joined with "; " below. It waits
# on the image PATH, not a PID: a one-file build is two processes and Windows reuses PIDs. Every
# move is a plain rename within one folder and never Move-Item -Force, which deletes the
# destination first (measured on Windows 10, 2026-11-11). So the original bytes are always at
# $exe or at $old. A leftover $old is deleted only while $exe exists, since after a failed
# restore it is the only copy. The wait is capped by the clock at 60 s: a count of polls was
# measured running past 75 s, because each Get-Process takes time of its own (helper probe
# leg H2, 2026-11-11). 5 x 500 ms rides out an antivirus scan holding a file. Get-FileHash prints upper-case hex; -ne ignores case.
_WINDOWS_HELPER_SCRIPT = (
    "function Busy { Get-Process -ErrorAction SilentlyContinue"
    " | Where-Object { $_.Path -eq $exe } }",
    "function Drop { Remove-Item -LiteralPath $new -Force -ErrorAction SilentlyContinue }",
    "function Try5($a, $b) { for ($j = 0; $j -lt 5; $j++) {"
    " try { Move-Item -LiteralPath $a -Destination $b -ErrorAction Stop; return $true }"
    " catch { Start-Sleep -Milliseconds 500 } }; return $false }",
    "$end = (Get-Date).AddSeconds(60)",
    "while ((Busy) -and ((Get-Date) -lt $end)) { Start-Sleep -Milliseconds 200 }",
    "if (Busy) { 'abort: image still running'; Drop; exit 1 }",
    "if ((Get-FileHash -LiteralPath $new -Algorithm SHA256).Hash -ne $want) {"
    " 'abort: staged bytes changed'; Drop; Start-Process -FilePath $exe; exit 1 }",
    "if (Test-Path -LiteralPath $exe) {"
    " Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue }",
    "if (-not (Try5 $exe $old)) {"
    " 'abort: old binary would not move'; Drop; Start-Process -FilePath $exe; exit 1 }",
    "if (Try5 $new $exe) {"
    " Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue; 'swapped' }"
    " elseif (Try5 $old $exe) { 'restored'; Drop }"
    " else { 'RESTORE FAILED: the old binary is at ' + $old }",
    "Start-Process -FilePath $exe",
)


def _windows_helper_command(exe: str, new_file: str, sha256: str) -> list:
    """The PowerShell command that installs *new_file* over *exe* after this process exits,
    then relaunches *exe* (ROLO-0042 section 4.3).

    -Command, not a .ps1 file: it is not subject to the execution policy and leaves no script
    for another process to edit during the wait. Paths are joined with ntpath so they come out
    in Windows form even when a Linux test builds the command. *sha256* must be the hex digest
    of the verified bytes; anything else is refused rather than spliced into the script.
    """
    import ntpath

    if not re.fullmatch(r"[0-9a-fA-F]{64}", sha256):
        raise ValueError("sha256 must be 64 hex digits")
    old = ntpath.join(ntpath.dirname(exe), ".rolodex-update-old")
    head = (f"$exe = {_ps_quote(exe)}; $new = {_ps_quote(new_file)}; "
            f"$old = {_ps_quote(old)}; $want = '{sha256}'")
    script = "; ".join((head, *_WINDOWS_HELPER_SCRIPT))
    return [_powershell_path(), "-NoProfile", "-NonInteractive", "-Command", script]


def _apply_update_windows(staged: "StagedUpdate", target: str,
                          on_before_exec: Callable[[], None] | None) -> NoReturn:
    """Hand the swap to a PowerShell helper, then exit so it can run (ROLO-0042 INV-4).

    Windows will not replace a running .exe, so nothing is moved in process. The spawn comes
    BEFORE the wipe: if PowerShell cannot start (antivirus, AppLocker), the error is shown in a
    window that still works. Never DETACHED_PROCESS -- PowerShell started with it dies before
    its first line (finbreak FIBR-0444). The flags are looked up by name so this imports on
    Linux, where they do not exist.
    """
    flags = (getattr(subprocess, "CREATE_NO_WINDOW", 0)
             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    log_path = os.path.join(os.path.dirname(os.path.abspath(target)),
                            ".rolodex-update-helper.log")
    log: IO[bytes] | int
    try:
        log = open(log_path, "wb")
    except OSError:
        log = subprocess.DEVNULL
    try:
        subprocess.Popen(
            _windows_helper_command(target, staged.path, staged.sha256),
            env=_windows_helper_env(),
            creationflags=flags,
            close_fds=True,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
        )
    except OSError as exc:
        try:
            os.unlink(staged.path)
        except OSError:
            pass
        raise UpdateError(_("could not install the update: {error}").format(error=exc)) from exc
    finally:
        if not isinstance(log, int):
            log.close()
    if on_before_exec is not None:
        on_before_exec()
    os._exit(0)


def apply_update(staged: "StagedUpdate", *, target: str | None = None,
                 on_before_exec: Callable[[], None] | None = None) -> NoReturn:
    """Swap the verified download into place and relaunch, replacing this process (INV-14).

    On Windows the swap happens after exit, in a helper (_apply_update_windows). Elsewhere:
    chmod then os.replace: any failure before the replace completes leaves the running binary
    byte-for-byte intact, so the temp is dropped and the error surfaced with nothing installed.
    Once the swap HAS committed we never return into a live window whose binary changed
    underneath it -- if the relaunch spawn fails we still exit, because the new binary is
    already in place and a manual restart gets the new version.
    """
    target = target or detect_installer()
    if target is None:
        raise UpdateError(_("self-update is not supported on this build"))
    if sys.platform == "win32":
        return _apply_update_windows(staged, str(target), on_before_exec)
    new_file = staged.path
    try:
        os.chmod(new_file, 0o755)
        os.replace(new_file, target)
    except OSError as exc:
        try:
            os.unlink(new_file)
        except OSError:
            pass
        raise UpdateError(_("could not install the update: {error}").format(error=exc)) from exc
    if on_before_exec is not None:
        on_before_exec()
    try:
        subprocess.Popen(
            _relaunch_command(str(target), os.getpid()),
            env=_relaunch_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    except OSError:
        pass  # swap already committed; exit anyway so a manual restart gets the new version
    os._exit(0)


def sweep_stale_update_temps(target: str | None = None) -> int:
    """Delete orphaned update temps left by a download the process did not outlive (INV-15).

    download_and_verify stages into the target binary's own directory and unlinks on its way
    out, but the worker is a daemon thread: quitting mid-download freezes it at interpreter
    finalisation, so that cleanup never runs and a partial asset of up to MAX_UPDATE_BYTES is
    left behind. Nothing else ever removes one, so sweep at startup. Only files older than a
    day are touched, so a download running in another instance is never pulled out from under
    it. Returns the number removed; never raises -- a failure here must not block startup.
    """
    target = target or detect_installer()
    if target is None:
        return 0
    directory = os.path.dirname(os.path.abspath(str(target)))
    cutoff = time.time() - 86400
    removed = 0
    try:
        names = os.listdir(directory)
    except OSError:
        return 0
    for name in names:
        if not name.startswith(".rolodex-update-"):
            continue
        path = os.path.join(directory, name)
        try:
            if os.path.getmtime(path) < cutoff:
                os.unlink(path)
                removed += 1
        except OSError:
            continue
    return removed


# ---------------------------------------------------------------------------
# QR codes (ROLO-0138)
# ---------------------------------------------------------------------------

# Our own, as a package would see the secrets and need adding to every build. ISO/IEC 18004: byte
# mode, error correction level M, versions 1 to 20, which a phone still reads from a screen.
# Per version: (error correction bytes in a block, number of blocks).
QR_BLOCKS = ((10, 1), (16, 1), (26, 1), (18, 2), (24, 2), (16, 4), (18, 4), (22, 4), (22, 5), (26, 5),
             (30, 5), (22, 8), (22, 9), (24, 9), (24, 10), (28, 10), (28, 11), (26, 13), (26, 14),
             (26, 16))
QR_MASKS: tuple[Callable[[int, int], bool], ...] = (  # (row, column) -> flip this square
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: r * c % 2 + r * c % 3 == 0,
    lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0,
)
QrGrid = list[list[bool]]


def _qr_multiply(a: int, b: int) -> int:
    """a times b in the field of 256 elements that the error correction uses."""
    product = 0
    while b:
        if b & 1:
            product ^= a
        a = a << 1 ^ (0x11D if a & 0x80 else 0)
        b >>= 1
    return product


def _qr_error_correction(data: list[int], length: int) -> list[int]:
    """The *length* Reed-Solomon bytes for one block."""
    generator, root = [0] * (length - 1) + [1], 1
    for _i in range(length):
        generator = [_qr_multiply(g, root) ^ after
                     for g, after in zip(generator, [*generator[1:], 0])]
        root = _qr_multiply(root, 2)
    rest = [0] * length
    for byte in data:
        factor = byte ^ rest[0]
        rest = [r ^ _qr_multiply(g, factor) for r, g in zip([*rest[1:], 0], generator)]
    return rest


def _qr_frame(version: int) -> dict[tuple[int, int], bool]:
    """The squares that do not depend on the data, as {(row, column): black}. The format squares
    are taken, and filled in by _qr_format."""
    size = 17 + 4 * version
    frame = {}
    for i in range(size):  # the dotted lines
        frame[6, i] = frame[i, 6] = i % 2 == 0
    for row, col in ((3, 3), (3, size - 4), (size - 4, 3)):  # the three corners
        for r in range(max(row - 4, 0), min(row + 5, size)):
            for c in range(max(col - 4, 0), min(col + 5, size)):
                frame[r, c] = max(abs(r - row), abs(c - col)) not in (2, 4)
    if version > 1:  # the small squares
        n = version // 7 + 2
        step = (version * 4 + n * 2 + 1) // (n * 2 - 2) * 2
        places = [6] + [size - 7 - i * step for i in range(n - 1)]
        for row in places:
            for col in places:
                if (row, col) not in ((6, 6), (6, size - 7), (size - 7, 6)):
                    for r in range(row - 2, row + 3):
                        for c in range(col - 2, col + 3):
                            frame[r, c] = max(abs(r - row), abs(c - col)) != 1
    if version >= 7:
        rest = version
        for _i in range(12):
            rest = rest << 1 ^ (rest >> 11) * 0x1F25
        for i in range(18):
            black = bool((version << 12 | rest) >> i & 1)
            frame[i // 3, size - 11 + i % 3] = frame[size - 11 + i % 3, i // 3] = black
    frame.update(_qr_format(size, 0))
    return frame


def _qr_format(size: int, mask: int) -> dict[tuple[int, int], bool]:
    """The squares that tell a reader the error correction level (M) and the mask, twice over."""
    rest = mask  # level M is 00, so this is the whole of the data
    for _i in range(10):
        rest = rest << 1 ^ (rest >> 9) * 0x537
    bits = (mask << 10 | rest) ^ 0x5412
    first = [(i, 8) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(8, c) for c in (7, 5, 4, 3, 2, 1, 0)]
    second = [(8, size - 1 - i) for i in range(8)] + [(size - 7 + i, 8) for i in range(7)]
    squares = {place: bool(bits >> i & 1) for places in (first, second)
               for i, place in enumerate(places)}
    squares[size - 8, 8] = True
    return squares


def _qr_penalty(grid: QrGrid) -> int:
    """How hard *grid* is to read: long runs of one colour, and 2 by 2 blocks of it."""
    score = 0
    for line in (*grid, *zip(*grid)):
        run = 1
        for before, square in zip(line, [*line[1:], None]):
            if square == before:
                run += 1
            else:
                score += run - 2 if run >= 5 else 0
                run = 1
    for upper, lower in zip(grid, grid[1:]):
        for i in range(len(upper) - 1):
            score += 3 * (upper[i] == upper[i + 1] == lower[i] == lower[i + 1])
    return score


def qr_code(text: str) -> QrGrid | None:
    """The squares of a QR code holding *text*, True for black, by rows and without the white
    border it needs. None when the text is too long."""
    data = text.encode("utf-8")
    for version, (ecc, blocks) in enumerate(QR_BLOCKS, 1):
        frame = _qr_frame(version)
        size = 17 + 4 * version
        total = (size * size - len(frame)) // 8
        room = (total - ecc * blocks) * 8
        count_bits = 8 if version < 10 else 16
        if 4 + count_bits + 8 * len(data) <= room:
            break
    else:
        return None
    bits = f"{4:04b}{len(data):0{count_bits}b}" + "".join(f"{byte:08b}" for byte in data)
    bits += "0" * min(4, room - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += ([0xEC, 0x11] * room)[:room // 8 - len(words)]

    parts, start = [], 0
    for i in range(blocks):  # the last ones hold one byte more
        end = start + (total // blocks - ecc) + (i >= blocks - total % blocks)
        parts.append(words[start:end])
        start = end
    checks = [_qr_error_correction(part, ecc) for part in parts]
    stream = [part[i] for i in range(len(parts[-1])) for part in parts if i < len(part)]
    stream += [check[i] for i in range(ecc) for check in checks]

    # The data runs in columns two wide, up and down in turn, from the right.
    order = []
    for turn, right in enumerate(range(size - 1, 0, -2)):
        right -= right <= 6  # the dotted line is skipped
        rows = range(size) if turn % 2 else range(size - 1, -1, -1)
        order += [(r, c) for r in rows for c in (right, right - 1) if (r, c) not in frame]
    filled = {place: i < len(stream) * 8 and bool(stream[i // 8] >> (7 - i % 8) & 1)
              for i, place in enumerate(order)}

    def masked(number: int) -> QrGrid:
        squares = {**frame, **_qr_format(size, number)}
        flip = QR_MASKS[number]
        squares.update({(r, c): black != flip(r, c) for (r, c), black in filled.items()})
        return [[squares[r, c] for c in range(size)] for r in range(size)]
    return min((masked(number) for number in range(8)), key=_qr_penalty)


QR_MAX_BYTES = 666  # what qr_code can hold


def _qr_fits(text: str) -> bool:
    return 0 < len(text.encode("utf-8")) <= QR_MAX_BYTES


def qr_payload(entry: dict, field: dict) -> tuple[str, str]:
    """(what a QR code for *field* holds, what to do with it). A 2FA seed becomes the address that
    authenticator apps scan, and the first hidden value beside a field named SSID, or Network name
    as in the Wi-Fi template, the text that joins a phone to that network."""
    label, value = field.get("label", ""), field.get("value", "")
    totp = parse_totp_field(label, value)
    if totp is not None:
        if not value.strip().lower().startswith("otpauth://"):
            secret = base64.b32encode(totp["secret"]).decode("ascii").rstrip("=")
            value = f"otpauth://totp/{urllib.parse.quote(entry['name'], safe='')}?secret={secret}"
        return value.strip(), _("Scan this with an authenticator app to get the same codes there.")
    network = next((f["value"] for f in entry["fields"]
                    if re.search(r"\bssid\b|^network name$", f.get("label", "").strip().lower())
                    and f.get("value")), "")
    first_hidden = next((f for f in entry["fields"] if f.get("value") and field_is_sensitive(f)
                         and parse_totp_field(f.get("label", ""), f["value"]) is None), None)
    if network and field is first_hidden:
        name, password = (re.sub(r'([\\;,:"])', r"\\\1", text) for text in (network, value))
        return (f"WIFI:T:WPA;S:{name};P:{password};;",
                _("Scan this with a phone to join the Wi-Fi network “{name}”.").format(name=network))
    return value, _("Scan this with a phone to get the text there.")


# ===========================================================================
# GTK4 / Adwaita GUI
# ===========================================================================

# Breeze (KDE's icon theme) has no list-drag-handle-symbolic, so the handle drew as a red
# "missing icon"; GTK shows the first name the current theme has.
DRAG_HANDLE_ICON = Gio.ThemedIcon.new_from_names(["list-drag-handle-symbolic", "drag-handle-symbolic"])


# How long a toast offering Undo stays up (ROLO-0013); the plain toasts stay two seconds.
UNDO_TOAST_SECONDS = 8

# ROLO-0127: the desktop signals that lock the vault, as (bus, service, interface, signal). Each
# carries one boolean: True on going to sleep or locking the screen, False on coming back.
LOCK_SIGNALS = (
    (Gio.BusType.SYSTEM, "org.freedesktop.login1", "org.freedesktop.login1.Manager",
     "PrepareForSleep"),
    (Gio.BusType.SESSION, "org.freedesktop.ScreenSaver", "org.freedesktop.ScreenSaver",
     "ActiveChanged"),
    (Gio.BusType.SESSION, "org.gnome.ScreenSaver", "org.gnome.ScreenSaver", "ActiveChanged"),
)


# ROLO-0144: how often to ask the system about sleep and the screen, where no signal tells.
LOCK_WATCH_SECONDS = 3


def slept_seconds() -> float:
    """How long the computer has slept since it started: a clock that counts sleep less one that
    does not. Only the change between two calls means anything."""
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetTickCount64.restype = ctypes.c_ulonglong
        awake = ctypes.c_ulonglong()  # in units of 100 ns
        if not kernel32.QueryUnbiasedInterruptTime(ctypes.byref(awake)):
            return 0.0
        return kernel32.GetTickCount64() / 1e3 - awake.value / 1e7
    if sys.platform == "darwin":
        return (time.clock_gettime(time.CLOCK_MONOTONIC_RAW)
                - time.clock_gettime(time.CLOCK_UPTIME_RAW))
    return seconds_with_sleep() - time.monotonic()


def screen_is_locked() -> bool:
    """Whether the screen is locked, on Windows and macOS. False where the system does not say,
    and on Linux, whose desktops send a signal instead (LOCK_SIGNALS)."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes as w
        wts = ctypes.WinDLL("wtsapi32")
        query = wts.WTSQuerySessionInformationW
        query.restype = w.BOOL
        query.argtypes = (w.HANDLE, w.DWORD, ctypes.c_int, ctypes.POINTER(w.LPVOID),
                          ctypes.POINTER(w.DWORD))
        wts.WTSFreeMemory.argtypes = (w.LPVOID,)
        wts.WTSFreeMemory.restype = None
        info, size = w.LPVOID(), w.DWORD()
        this_session, session_info_ex = 0xFFFFFFFF, 25
        if not query(None, this_session, session_info_ex, ctypes.byref(info), ctypes.byref(size)):
            return False
        try:
            # WTSINFOEXW: the level, 4 bytes of padding, session id, state, then the flags:
            # 0 locked, 1 unlocked, -1 unknown.
            if size.value < 20:
                return False
            return bool(struct.unpack_from("<i", ctypes.string_at(info, 20), 16)[0] == 0)
        finally:
            wts.WTSFreeMemory(info)
    if sys.platform == "darwin":
        import ctypes
        frameworks = "/System/Library/Frameworks/"
        graphics = ctypes.CDLL(frameworks + "CoreGraphics.framework/CoreGraphics")
        core = ctypes.CDLL(frameworks + "CoreFoundation.framework/CoreFoundation")
        graphics.CGSessionCopyCurrentDictionary.restype = ctypes.c_void_p
        graphics.CGSessionCopyCurrentDictionary.argtypes = ()
        core.CFStringCreateWithCString.restype = ctypes.c_void_p
        core.CFStringCreateWithCString.argtypes = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32)
        core.CFDictionaryGetValue.restype = ctypes.c_void_p
        core.CFDictionaryGetValue.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        core.CFRelease.restype = None
        core.CFRelease.argtypes = (ctypes.c_void_p,)
        session = graphics.CGSessionCopyCurrentDictionary()
        if not session:  # not in a desktop session
            return False
        utf8 = 0x08000100
        key = core.CFStringCreateWithCString(None, b"CGSSessionScreenIsLocked", utf8)
        try:
            value = core.CFDictionaryGetValue(session, key)  # there only while it is locked
            return bool(value) and value != ctypes.c_void_p.in_dll(core, "kCFBooleanFalse").value
        finally:
            core.CFRelease(key)
            core.CFRelease(session)
    return False


def show_undo_toast(overlay, message: str, on_undo):
    """Show *message* with an Undo button on *overlay*; clicking it calls on_undo(). The
    message is escaped, since Adw.Toast reads its title as markup. Returns the toast."""
    toast = Adw.Toast(title=GLib.markup_escape_text(message), button_label=_("Undo"),
                      timeout=UNDO_TOAST_SECONDS)
    toast.connect("button-clicked", lambda _toast: on_undo())
    overlay.add_toast(toast)
    return toast


def a11y_label(widget, text: str):
    """Give a widget with no visible name one a screen reader can speak (ROLO-0053). A tooltip
    is not one: it is exposed as a description, so the button itself was announced as nameless.
    Nor is an entry's placeholder, which is gone once the box holds text (ROLO-0017)."""
    widget.update_property([Gtk.AccessibleProperty.LABEL], [text])
    return widget


def keep_digit_order(widget):
    """Lay out a stored value left to right (ROLO-0101). In a mirrored window GTK reverses
    digit groups split by spaces, so a 2FA code "123 456" read "456 123". A value that starts
    with a Hebrew or Arabic letter still runs right to left: its first letter decides. An entry
    draws through its inner Gtk.Text, which ignores the entry's own direction."""
    delegate = widget.get_delegate() if isinstance(widget, Gtk.Editable) else None
    (delegate or widget).set_direction(Gtk.TextDirection.LTR)
    return widget


def stored_value_label(value: str) -> Gtk.Label:
    """A selectable label for a stored value. A long one wraps, so it never pushes the buttons
    after it off a narrow window; NaturalWrapMode.NONE keeps one that fits on one line."""
    return keep_digit_order(Gtk.Label(
        label=value, selectable=True, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR,
        natural_wrap_mode=Gtk.NaturalWrapMode.NONE, xalign=1))


class WrapLayout(Gtk.LayoutManager):
    """Children side by side at their natural width, going on to more lines where they do not fit.

    In place of Gtk.FlowBox, which on GTK 4.14 asks for its smallest width, one child to a line,
    unless it fills its parent, and then has the height of a single line (ROLO-0159)."""

    def __init__(self, spacing):
        super().__init__()
        self._spacing = spacing

    def do_get_request_mode(self, _widget):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def _lines(self, widget, width):
        """Each line's height and its (child, x, width); width -1 is one endless line."""
        lines: list[tuple[int, list]] = []
        x = 0
        child = widget.get_first_child()
        while child is not None:
            if child.should_layout():
                least, wide = child.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]
                if width >= 0:
                    wide = max(least, min(wide, width))
                if not lines or (width >= 0 and x + wide > width):
                    lines.append((0, []))
                    x = 0
                tallest, parts = lines[-1]
                parts.append((child, x, wide))
                tall = child.measure(Gtk.Orientation.VERTICAL, wide)[1]
                lines[-1] = (max(tallest, tall), parts)
                x += wide + self._spacing
            child = child.get_next_sibling()
        return lines

    def do_measure(self, widget, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            least = [child.measure(orientation, -1)[0]
                     for _tall, parts in self._lines(widget, -1) for child, _x, _wide in parts]
            whole = [x + wide for _tall, parts in self._lines(widget, -1) for _c, x, wide in parts]
            return max(least, default=0), max(whole, default=0), -1, -1
        lines = self._lines(widget, for_size)
        height = sum(tall for tall, _parts in lines) + self._spacing * max(len(lines) - 1, 0)
        return height, height, -1, -1

    def do_allocate(self, widget, width, _height, _baseline):
        mirrored = widget.get_direction() == Gtk.TextDirection.RTL
        y = 0
        for tall, parts in self._lines(widget, width):
            for child, x, wide in parts:
                place = Gdk.Rectangle()
                place.x = width - x - wide if mirrored else x
                place.y, place.width, place.height = y, wide, tall
                child.size_allocate(place, -1)
            y += tall + self._spacing


def wrapping_line(*widgets, spacing=8, **props) -> Gtk.Box:
    """*widgets* side by side, going on to more lines where they do not fit (ROLO-0129)."""
    line = Gtk.Box(accessible_role=Gtk.AccessibleRole.GROUP, **props)
    line.set_layout_manager(WrapLayout(spacing))
    for widget in widgets:
        line.append(widget)
    return line


def attach_reorder_keys(row, reorder, refocus) -> None:
    """Ctrl+Up / Ctrl+Down on *row* call reorder(row, neighbour), mirroring drag-and-drop.

    *refocus* runs once the move has settled and puts the focus back on the moved item: both
    reorders rebuild their list, which drops the focus.

    The drag handle is an image, which cannot take focus, so without this a keyboard-only user
    could not reorder fields or categories at all (ROLO-0053). Capture phase, because the row's
    entries would otherwise see the keys first.
    """
    def on_key(_ctrl, keyval, _code, state):
        if not state & Gdk.ModifierType.CONTROL_MASK:
            return False
        if keyval == Gdk.KEY_Up:
            neighbour = row.get_prev_sibling()
        elif keyval == Gdk.KEY_Down:
            neighbour = row.get_next_sibling()
        else:
            return False
        if neighbour is not None:
            reorder(row, neighbour)
            GLib.idle_add(lambda: refocus() and False)
        return True

    ctrl = Gtk.EventControllerKey()
    ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    ctrl.connect("key-pressed", on_key)
    row.add_controller(ctrl)


def clear_container(container) -> None:
    """Remove every child from a GTK container (ListBox rows, Box children, ...) (ROLO-0019)."""
    child = container.get_first_child()
    while child:
        nxt = child.get_next_sibling()
        container.remove(child)
        child = nxt


def make_file_dialog(title, filter_name, *, pattern=None, mime_type=None):
    """A Gtk.FileDialog offering one named filter (a glob *pattern* or a *mime_type*), then
    "All files" so a misnamed file can still be picked."""
    chooser = Gtk.FileDialog()
    chooser.set_title(title)
    filters = Gio.ListStore.new(Gtk.FileFilter)
    for name, glob, mime in ((filter_name, pattern, mime_type), (_("All files"), "*", None)):
        file_filter = Gtk.FileFilter()
        file_filter.set_name(name)
        if glob:
            file_filter.add_pattern(glob)
        if mime:
            file_filter.add_mime_type(mime)
        filters.append(file_filter)
    chooser.set_filters(filters)
    return chooser


def make_dialog_scaffold(dialog, title, *, width=None, height=None,
                         clamp_max=500, margin=16, on_narrow=None,
                         cancel=False):
    """Build the common Adw.Dialog shell: ToolbarView + HeaderBar + scroll + Clamp.

    Returns (header, clamp). The caller packs its own buttons into `header` and sets the body
    via clamp.set_child(...). Centralises the wiring every Adw.Dialog otherwise repeats (ROLO-0019).

    *width* and *height* are for normal-size text and grow with it (ROLO-0129), as the clamp
    already does. A height of -1 fits the content.

    *on_narrow*, a (width, function) pair, calls the function with whether the dialog is at most
    that wide, each time that changes. *cancel* adds a Cancel button that closes the dialog.
    """
    dialog.set_title(title)

    def grown(size):
        return round(Adw.LengthUnit.to_px(Adw.LengthUnit.SP, size, None)) if size > 0 else size
    if width is not None:
        dialog.set_content_width(grown(width))
    if height is not None:
        dialog.set_content_height(grown(height))

    toolbar = Adw.ToolbarView()
    header = Adw.HeaderBar()
    toolbar.add_top_bar(header)

    clamp = Adw.Clamp(maximum_size=clamp_max)
    clamp.set_margin_top(margin)
    clamp.set_margin_bottom(margin)
    clamp.set_margin_start(margin)
    clamp.set_margin_end(margin)

    scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
    scroll.set_child(clamp)
    toolbar.set_content(scroll)
    dialog.set_child(toolbar)

    if height == -1:
        # As tall as the content, and scrolling only once that is taller than the window.
        def fit(*_args):
            wide = scroll.get_width() or dialog.get_content_width()
            dialog.set_content_height(header.measure(Gtk.Orientation.VERTICAL, -1)[1]
                                      + clamp.measure(Gtk.Orientation.VERTICAL, wide)[1])
            return False

        def fit_later(*_args):  # GTK is laying the dialog out, so not now
            GLib.idle_add(fit)
        dialog.connect("map", fit)
        # The content's height changed, such as when an error line appears.
        scroll.get_vadjustment().connect("changed", fit_later)

    # Breakpoints need the smallest size stated; the main window is never narrower than this.
    dialog.set_size_request(320, 150)
    # Only the last breakpoint that matches applies, so the narrower one is added last.
    if on_narrow is not None:
        limit, notify = on_narrow
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse(f"max-width: {limit}sp"))
        dialog.add_breakpoint(narrow)
    # Too narrow for the whole header, which would draw its parts over each other. The close
    # button does what Cancel does.
    tight = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 300sp"))
    tight.add_setter(header, "show-title", False)
    if cancel:
        cancel_btn = Gtk.Button(label=_("Cancel"))
        cancel_btn.connect("clicked", lambda _b: dialog.close())
        header.pack_start(cancel_btn)
        tight.add_setter(cancel_btn, "visible", False)
    dialog.add_breakpoint(tight)
    if on_narrow is not None:
        # The breakpoints' own signals: libadwaita 1.5 never notifies current-breakpoint.
        applied: set[Adw.Breakpoint] = set()

        def changed(point, on):
            (applied.add if on else applied.discard)(point)
            notify(bool(applied))
        for point in (narrow, tight):
            point.connect("apply", changed, True)
            point.connect("unapply", changed, False)
    return header, clamp


class UnlockDialog(Gtk.Window):
    """Initial password dialog - unlock existing vault or create new one."""

    def __init__(self, app, vault_path, is_new, notice=""):
        super().__init__(title="Tinbox", application=app)
        self.app = app
        self.vault_path = vault_path
        self.is_new = is_new
        # ROLO-0044: taken when the user commits to unlocking or creating, handed to MainWindow
        # on success, released on every failure path.
        self.lock = VaultLock(vault_path)
        self.set_default_size(380, -1)
        self.set_resizable(False)

        # The window's own title bar, not part of the content: GTK adds a second one above a
        # header in the content where it draws the window frame itself, as on Windows (ROLO-0163).
        self.set_titlebar(Adw.HeaderBar())

        clamp = Adw.Clamp(maximum_size=340)
        clamp.set_margin_top(24)
        clamp.set_margin_bottom(24)
        clamp.set_margin_start(24)
        clamp.set_margin_end(24)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        # Icon / title
        title = Gtk.Label(label="Tinbox")
        title.add_css_class("unlock-title")
        vbox.append(title)

        if is_new:
            sub = Gtk.Label(label=_("Create a master password to encrypt your vault."))
            sub.set_wrap(True)
            sub.add_css_class("dim-label")
            vbox.append(sub)

        if notice:
            note = Gtk.Label(label=notice, xalign=0)
            note.set_wrap(True)
            vbox.append(note)

        # Password field(s) using Adw.PasswordEntryRow
        pw_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        pw_list.add_css_class("boxed-list")

        self.pw_entry = Adw.PasswordEntryRow(title=_("Master password"))
        pw_list.append(self.pw_entry)

        if is_new:
            self.pw_confirm = Adw.PasswordEntryRow(title=_("Confirm password"))
            pw_list.append(self.pw_confirm)

        vbox.append(pw_list)

        # Enter key support — capture phase so we see it before the entry row
        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        key_ctrl.connect("key-pressed", self._on_key_pressed)
        self.add_controller(key_ctrl)

        # Status label
        self.status = Gtk.Label(wrap=True)
        self.status.add_css_class("error")
        self.status.set_visible(False)
        vbox.append(self.status)

        # Unlock / Create button
        btn_label = _("Create Vault") if is_new else _("Unlock")
        self.btn = Gtk.Button(label=btn_label)
        self.btn.add_css_class("suggested-action")
        self.btn.add_css_class("pill")
        self.btn.connect("clicked", self._on_activate)
        vbox.append(self.btn)

        # ROLO-0045: routes out of a vault that will not open. Hidden until a load fails for a
        # reason other than the password -- a wrong password must never offer to replace the
        # vault. In create mode the restore button doubles as "use an existing vault", which is
        # how a user moving from a source run to the packaged build finds their vault
        # (ROLO-0078).
        self.recover_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        restore_btn = Gtk.Button(
            label=_("Use an Existing Vault File…") if is_new else _("Restore from Backup…"))
        restore_btn.add_css_class("flat")
        restore_btn.connect("clicked", self._on_restore_backup)
        self.recover_box.append(restore_btn)
        if not is_new:
            new_btn = Gtk.Button(label=_("Start a New Vault…"))
            new_btn.add_css_class("flat")
            new_btn.connect("clicked", self._on_start_new)
            self.recover_box.append(new_btn)
        self.recover_box.set_visible(is_new)
        # Off while a password is tried: these replace the vault that is being opened.
        self.btn.connect("notify::sensitive", lambda btn, _pspec: self.recover_box.set_sensitive(
            btn.get_sensitive()))
        vbox.append(self.recover_box)

        clamp.set_child(vbox)
        self.set_child(clamp)

    def _on_key_pressed(self, controller, keyval, keycode, state):
        if (keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter)
                and not isinstance(self.get_focus(), Gtk.Button)):
            self._on_activate()
            return True
        return False

    def _show_error(self, msg):
        self.status.set_text(msg)
        self.status.set_visible(True)

    def _take_lock(self) -> bool:
        """Take the vault lock (ROLO-0044). False, with the reason shown, if another copy of
        Rolodex has this vault open. A lock file that cannot be created at all -- a read-only
        directory -- does not block unlocking: the lock guards writes, and the change check in
        MainWindow._write_vault still runs."""
        try:
            self.lock.acquire()
        except VaultBusyError as exc:
            self._show_error(str(exc))
            return False
        except OSError:
            pass
        return True

    def _on_activate(self, *_args):
        pw = self.pw_entry.get_text()
        if not pw:
            self._show_error(_("Please enter a password."))
            return
        if not self.btn.get_sensitive():
            return  # an unlock is already running

        if self.is_new:
            if len(pw) < MIN_PASSWORD_LENGTH:
                self._show_error(ngettext("Password must be at least {n} character.",
                                          "Password must be at least {n} characters.",
                                          MIN_PASSWORD_LENGTH).format(n=MIN_PASSWORD_LENGTH))
                return
            pw2 = self.pw_confirm.get_text()
            if pw != pw2:
                self._show_error(_("Passwords do not match."))
                return
            if not self._take_lock():
                return
            # The KDF runs off the main thread here too, as it does for unlock (INV-6). On the
            # main thread the window froze for the whole derivation with the button still live
            # and nothing saying why (ROLO-0070).
            self.btn.set_sensitive(False)
            self.btn.set_label(_("Creating..."))
            threading.Thread(target=self._try_create, args=(pw,), daemon=True).start()
        else:
            if not self._take_lock():
                return
            self.btn.set_sensitive(False)
            self.btn.set_label(_("Unlocking..."))
            # Run decryption in a thread so the UI doesn't freeze
            threading.Thread(target=self._try_unlock, args=(pw,), daemon=True).start()

    def _try_unlock(self, pw):
        try:
            # unlock_vault, not load_vault_with_key: the live vault is upgraded to the current
            # format here, while this thread holds the lock, and the fingerprint MainWindow
            # starts from is the one taken at the read (INV-25, ROLO-0098).
            vault, salt, key, fingerprint = unlock_vault(pw, self.vault_path)
            GLib.idle_add(self._unlock_ok, vault, salt, pw, key, fingerprint)
        except InvalidToken:
            GLib.idle_add(self._unlock_fail, _("Wrong password."))
        except VaultTooNewError as e:
            # Not a damaged file, so no restore or start-fresh offer (INV-21).
            GLib.idle_add(self._unlock_fail, str(e))
        except ValueError as e:
            # Bad magic, a truncated salt, or ciphertext that decrypted to something that is not
            # a vault: the FILE is the problem, not the password (ROLO-0045).
            GLib.idle_add(self._unlock_fail, str(e), True)
        except Exception as e:  # noqa: BLE001 - a thread's escape would strand "Unlocking..."
            GLib.idle_add(self._unlock_fail, str(e))

    def _unlock_ok(self, vault, salt, pw, key, fingerprint=None):
        # Everything after a SUCCESSFUL decrypt needs its own handler. This runs from a
        # GLib.idle_add callback with the unlock button already disabled, so an exception here
        # (a malformed vault reaching migrate_vault, a bad value in .rolodex.conf reaching
        # MainWindow.__init__) froze the dialog on "Unlocking..." forever, with the vault
        # decrypted in memory and nothing on screen explaining why.
        try:
            read_version = layout_version(vault)
            try:
                migrate_vault(vault)
            except ValueError as exc:
                # A newer Tinbox can still read a newer layout; anything else needs a way out.
                self._unlock_fail(
                    _("The vault opened but could not be loaded: {error}").format(error=exc),
                    unreadable=read_version <= VAULT_VERSION)
                return
            self.app.open_main(vault, salt, pw, self.vault_path, key, lock=self.lock,
                               fingerprint=fingerprint, read_version=read_version)
        except Exception as exc:  # noqa: BLE001 - last resort; the alternative is a frozen dialog
            self._drop_half_built_window()
            self._unlock_fail(
                _("The vault opened but could not be loaded: {error}").format(error=exc))
            return
        self._wipe_password_entries()
        self.close()

    def _try_create(self, pw):
        try:
            vault, salt, key = create_vault_with_key(pw, self.vault_path)
            GLib.idle_add(self._create_ok, vault, salt, pw, key)
        except Exception as e:  # noqa: BLE001 - a thread's escape would strand "Creating..."
            GLib.idle_add(self._create_fail, str(e))

    def _drop_half_built_window(self):
        """Remove a main window whose set-up failed part way: the app would keep it, with the
        decrypted vault and nothing to lock it."""
        for window in self.app.get_windows():
            if isinstance(window, MainWindow):
                window.vault = window.password = window.salt = window._key = None
                if hasattr(window, "_silent_check_id"):
                    window._cancel_pending_update()
                window.destroy()

    def _create_ok(self, vault, salt, pw, key):
        # Guarded for the same reason as _unlock_ok: an exception here, in an idle callback with
        # the button disabled, would leave the screen stuck on "Creating...".
        try:
            self.app.open_main(vault, salt, pw, self.vault_path, key, lock=self.lock)
        except Exception as exc:  # noqa: BLE001 - last resort; the alternative is a frozen dialog
            self._drop_half_built_window()
            return self._create_fail(
                _("The vault was created but could not be opened: {error}").format(error=exc))
        self._wipe_password_entries()
        self.close()
        return False

    def _create_fail(self, msg):
        self.lock.release()
        self.btn.set_sensitive(True)
        self.btn.set_label(_("Create Vault"))
        self._show_error(msg)
        return False

    def _wipe_password_entries(self):
        """Drop the master password from the entry buffers once it has been handed over
        (ROLO-0059). Success paths only: INV-7 refocuses this field after a wrong password,
        so clearing it there would hand the user an empty box to correct. This cannot unmake
        the Python str already read out of the buffer -- see the roadmap item."""
        self.pw_entry.set_text("")
        if self.is_new:
            self.pw_confirm.set_text("")

    def _unlock_fail(self, msg, unreadable=False):
        self.lock.release()
        self.btn.set_sensitive(True)
        self.btn.set_label(_("Unlock"))
        self._show_error(msg)
        if unreadable:
            self.recover_box.set_visible(True)
        self.pw_entry.grab_focus()
        return False

    # --- ROLO-0045: getting out of a vault that will not open ---------------------------

    def _reopen(self, is_new, notice):
        """Replace this screen with a fresh one in the given mode."""
        self.lock.release()
        UnlockDialog(self.app, self.vault_path, is_new, notice).present()
        self.close()

    def _on_restore_backup(self, *_args):
        chooser = make_file_dialog(_("Choose a Tinbox vault or backup"), _("Tinbox vaults"),
                                   pattern="*.vault")
        folder = os.path.dirname(os.path.abspath(self.vault_path))
        start = next((path for path in (os.path.join(folder, AUTO_BACKUP_DIR),
                                        os.path.join(folder, "Backups"))
                      if os.path.isdir(path)), GLib.get_home_dir())
        if start:
            chooser.set_initial_folder(Gio.File.new_for_path(start))
        chooser.open(self, None, self._on_restore_backup_chosen)

    def _on_restore_backup_chosen(self, chooser, result):
        try:
            gfile = chooser.open_finish(result)
        except GLib.Error:
            return
        source = gfile.get_path()
        if not source:
            self._show_error(_(
                "Tinbox can only use a folder on this computer. Nothing was read or written."))
            return
        self._adopt(source)

    def _adopt(self, source):
        """Install *source* as the vault, then switch to unlocking it."""
        if not self._take_lock():
            return
        try:
            aside = adopt_vault_file(source, self.vault_path)
        except (OSError, ValueError) as exc:
            self.lock.release()
            self._show_error(str(exc))
            return
        notice = _("Vault file installed. Enter its master password to unlock it.")
        if aside:
            # Translators: appended, after a space, to "Vault file installed. Enter its master
            # password to unlock it."
            notice += " " + _("The unreadable vault was kept as {filename}.").format(
                filename=os.path.basename(aside))
        self._reopen(False, notice)

    def _on_start_new(self, *_args):
        dialog = Adw.AlertDialog(
            heading=_("Start a New Vault?"),
            body=(
                _("The vault that will not open is kept, renamed beside the original with "
                "“.unreadable-” and the date added, so it can still be recovered. A new, "
                "empty vault is then created with a new master password.")
            ),
        )
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("new", _("Start New Vault"))
        dialog.set_response_appearance("new", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_start_new_response)
        dialog.present(self)

    def _on_start_new_response(self, _dialog, response):
        if response != "new":
            return
        if not self._take_lock():
            return
        try:
            aside = set_aside_vault(self.vault_path)
        except OSError as exc:
            self.lock.release()
            self._show_error(_("Could not move the unreadable vault aside: {error}").format(error=exc))
            return
        notice = _("The unreadable vault was kept as {filename}.").format(
            filename=os.path.basename(aside)) if aside else ""
        self._reopen(True, notice)


# --------------------------------------------------------------------------
# Entry row widget for the sidebar list
# --------------------------------------------------------------------------


class FilterDropDown(Gtk.DropDown):
    """A sidebar filter: one of some options, None being "all". *choice* is the option picked,
    and *on_change()* runs when the user picks another."""

    def __init__(self, name: str, on_change):
        super().__init__(margin_start=8, margin_end=8, margin_bottom=4)
        a11y_label(self, name)
        self.choice: str | None = None
        self._options: list[str | None] = []
        self._labels: list[str] = []
        self._on_change = on_change
        self._syncing = False  # offer() is changing the selection, not the user
        self.connect("notify::selected", self._on_selected)

    def offer(self, options: list[str | None], labels: list[str], visible: bool) -> None:
        """Set what can be picked, keeping the choice where it still exists and falling back to
        "all" where it does not."""
        self.set_visible(visible)
        if self.choice not in options:
            self.choice = None
        self._syncing = True
        if (options, labels) != (self._options, self._labels):  # a label's case alone can change
            self._options, self._labels = options, labels
            self.set_model(Gtk.StringList.new(labels))
        self.set_selected(options.index(self.choice))
        self._syncing = False

    def _on_selected(self, _self, _pspec):
        position = self.get_selected()
        if not self._syncing and position < len(self._options):
            self.choice = self._options[position]
            self._on_change()


class EntryRow(Gtk.ListBoxRow):
    def __init__(self, entry_id: str, name: str, pinned: bool = False):
        super().__init__()
        self.entry_id = entry_id
        label = Gtk.Label(label=name, xalign=0, hexpand=True)
        label.set_ellipsize(3)  # Pango.EllipsizeMode.END
        label.set_margin_top(8)
        label.set_margin_bottom(8)
        label.set_margin_start(8)
        label.set_margin_end(8)
        self.label = label
        box = Gtk.Box()
        box.append(label)
        if pinned:
            box.append(a11y_label(Gtk.Image(icon_name="bookmark-new-symbolic", margin_end=8,
                                            tooltip_text=_("Pinned")), _("Pinned")))
        self.set_child(box)

        # Drag source for drag-and-drop between categories
        drag_src = Gtk.DragSource()
        drag_src.set_actions(Gdk.DragAction.MOVE)
        drag_src.connect("prepare", self._on_drag_prepare)
        drag_src.connect("drag-begin", self._on_drag_begin)
        self.add_controller(drag_src)

    def _on_drag_prepare(self, source, x, y):
        return Gdk.ContentProvider.new_for_value(self)

    def _on_drag_begin(self, source, drag):
        icon = Gtk.DragIcon.get_for_drag(drag)
        lbl = Gtk.Label(label=self.label.get_text() or _("Entry"))
        lbl.add_css_class("caption")
        lbl.set_margin_top(6)
        lbl.set_margin_bottom(6)
        lbl.set_margin_start(12)
        lbl.set_margin_end(12)
        icon.set_child(lbl)


# --------------------------------------------------------------------------
# Category header row for sidebar
# --------------------------------------------------------------------------


class CategoryHeaderRow(Gtk.ListBoxRow):
    """Non-selectable header row with disclosure arrow, category name, count badge."""

    def __init__(self, category_name: str, count: int, collapsed: bool):
        super().__init__()
        self.category_name = category_name
        self.set_selectable(False)
        self.set_activatable(True)
        self.add_css_class("category-header-row")

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(8)
        box.set_margin_end(8)

        # Disclosure arrow. A picture of the row's EXPANDED state, so a screen reader is told
        # the state itself and skips the picture (ROLO-0017).
        arrow_icon = "pan-end-symbolic" if collapsed else "pan-down-symbolic"
        self.arrow = Gtk.Image(icon_name=arrow_icon,
                               accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.arrow.add_css_class("dim-label")
        box.append(self.arrow)

        # Category name
        display_name = category_name if category_name else _("Uncategorised")
        name_label = Gtk.Label(label=display_name.upper(), xalign=0, hexpand=True,
                               ellipsize=Pango.EllipsizeMode.END, tooltip_text=display_name)
        name_label.add_css_class("category-header-label")
        box.append(name_label)

        # Count badge
        count_label = Gtk.Label(label=str(count))
        count_label.add_css_class("category-count")
        box.append(count_label)

        self.set_child(box)
        # Translators: what a screen reader says for a category heading, e.g. "Games, 3 entries".
        a11y_label(self, ngettext("{category}, {n} entry", "{category}, {n} entries",
                                  count).format(category=display_name, n=count))
        # An int, not a bool: GTK reads this state as an int, and a Python bool arrives as a
        # GValue it cannot read, so the state is dropped with only a console warning.
        self.update_state([Gtk.AccessibleState.EXPANDED], [int(not collapsed)])

        # Drop target for dragging entries onto this category
        drop = Gtk.DropTarget(actions=Gdk.DragAction.MOVE)
        drop.set_gtypes([EntryRow])
        drop.connect("enter", self._on_drop_enter)
        drop.connect("leave", self._on_drop_leave)
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)

    def _on_drop_enter(self, target, x, y):
        self.add_css_class("category-drop-hover")
        return Gdk.DragAction.MOVE

    def _on_drop_leave(self, target):
        self.remove_css_class("category-drop-hover")

    def _on_drop(self, target, dragged_row, x, y):
        self.remove_css_class("category-drop-hover")
        if not isinstance(dragged_row, EntryRow):
            return False
        # Find the MainWindow ancestor. Report the real outcome: returning True unconditionally
        # told GTK the drop succeeded even when the row had been rebuilt out from under the drag
        # and get_root() no longer resolved, so the entry silently did not move.
        widget = self.get_root()
        if not isinstance(widget, MainWindow):
            return False
        # Deferred: the move rebuilds the sidebar, which destroys THIS row -- and the DropTarget
        # whose ::drop handler is still executing. Letting the drop finish first keeps GTK from
        # running a handler on a finalised widget (ROLO-0070).
        GLib.idle_add(widget._move_entry_to_category_idle, dragged_row.entry_id,
                      self.category_name)
        return True


# --------------------------------------------------------------------------
# Main window
# --------------------------------------------------------------------------


class MainWindow(Adw.ApplicationWindow):
    # Export threads, shared by every window: one may outlive the lock of the window it began in.
    _exports: ClassVar[list[threading.Thread]] = []

    def __init__(self, app, vault, salt, password, vault_path, key=None, lock=None,
                 fingerprint=None, read_version=None):
        super().__init__(application=app, title="Tinbox")
        self.app_ref = app
        # ROLO-0044: the lock the unlock screen took, held until this window closes, and what
        # this session last saw of the vault file. _write_vault compares against the
        # fingerprint before every write, so a vault something else rewrote is never
        # silently overwritten. Unlock passes the fingerprint it took when it read the file;
        # taking one here instead adopts a change made since then as the baseline (ROLO-0098).
        self._vault_lock = lock
        self._disk_fingerprint = (fingerprint if fingerprint is not None
                                  else vault_fingerprint(vault_path))
        # time.monotonic() of this session's last automatic backup; None until the first save.
        self._last_auto_backup: float | None = None
        # The layout version of the file on disk, as read before migrate_vault. While it is
        # below VAULT_VERSION, _write_vault keeps the pre-v3 copy before writing (ROLO-0116
        # § 4.8). Unlock migrates before this window exists, so it passes the version it read;
        # with none passed, the vault given here is the one read.
        self._disk_version = (read_version if read_version is not None
                              else layout_version(vault))
        self.vault = vault
        self.salt = salt
        self.password = password
        # The derived key for (password, salt), held for the session so that saving does not
        # re-run the KDF on the UI thread (ROLO-0043). Unlock and create already derived it and
        # pass it in; it is derived here only if they did not. It is the master password in
        # another form, so it is cleared everywhere self.password is, and re-derived only where
        # the salt rotates -- _finish_change_password and _finish_restore.
        self._key = key if key is not None else derive_key(password, salt)
        self.vault_path = vault_path
        self._revealed = False
        # TOTP live-code tick (ROLO-0006): one 1s timer refreshes every code row on screen.
        self._totp_tick_id = None
        self._totp_widgets = []
        # ROLO-0068: whether the system clock is synchronised, checked once per unlock off the
        # main thread. None until known, and None where it cannot be known -- only an explicit
        # False puts a warning on the code rows.
        self._clock_synced = None

        threading.Thread(target=self._check_clock, daemon=True).start()

        # Restore saved window size or use defaults
        conf = load_config()
        w = config_int(conf, "window_width", 820)
        h = config_int(conf, "window_height", 580)
        self.set_default_size(w, h)
        if conf.get("window_maximized"):
            self.maximize()

        # Security timeouts (0 disables either). Read at unlock; Preferences changes them (ROLO-0130).
        self.clipboard_clear_seconds = config_int(
            conf, "clipboard_clear_seconds", DEFAULT_CLIPBOARD_CLEAR_SECONDS
        )
        self.idle_lock_seconds = config_int(conf, "idle_lock_seconds", DEFAULT_IDLE_LOCK_SECONDS)
        self.ask_again = conf.get(ASK_AGAIN_KEY) is True
        self._password_typed_at = seconds_with_sleep()  # the unlock just now
        self._idle_source_id = None
        self._last_activity = 0
        self._locking = False

        self.connect("close-request", self._on_close_request)

        # --- Header bar with actions ---
        header = Adw.HeaderBar()

        # Left side: Add button
        add_btn = a11y_label(
            Gtk.Button(icon_name="list-add-symbolic", tooltip_text=_("Add entry (Ctrl+N)")), _("Add entry"))
        add_btn.connect("clicked", self._on_add)
        header.pack_start(add_btn)

        # Right side: menu
        menu = Gio.Menu()
        menu.append(_("Preferences..."), "win.preferences")
        menu.append(_("Password health..."), "win.health")
        menu.append(_("Manage categories..."), "win.manage-categories")
        menu.append(_("Recycle bin..."), "win.recycle-bin")
        menu.append(_("Import from text file..."), "win.import")
        menu.append(_("Import from CSV file..."), "win.import-csv")
        menu.append(_("Backup vault..."), "win.backup")
        menu.append(_("Check a backup..."), "win.check-backup")
        menu.append(_("Restore vault from backup..."), "win.restore")
        menu.append(_("Emergency sheet..."), "win.emergency-sheet")
        menu.append(_("Export with its own password..."), "win.export-vault")
        menu.append(_("Export (decrypted plaintext)..."), "win.export")
        menu.append(_("Export as CSV (decrypted)..."), "win.export-csv")
        menu.append(_("Change master password..."), "win.chpass")
        menu.append(_("Check for updates..."), "win.check-updates")
        menu.append(_("Check for updates automatically"), "win.auto-updates")
        menu_btn = a11y_label(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=menu),
                              _("Main menu"))
        header.pack_end(menu_btn)

        # Manual Lock button (ROLO-0002), also on Ctrl+L.
        lock_btn = a11y_label(Gtk.Button(icon_name="changes-prevent-symbolic",
                                         tooltip_text=_("Lock vault (Ctrl+L)")), _("Lock vault"))
        lock_btn.connect("clicked", self._lock)
        header.pack_end(lock_btn)

        # Actions
        for name, callback in [
            ("health", self._on_password_health),
            ("manage-categories", self._on_manage_categories),
            ("recycle-bin", self._on_recycle_bin),
            ("import", self._on_import),
            ("import-csv", self._on_import_csv),
            ("backup", self._on_backup),
            ("check-backup", self._choose_backup),
            ("restore", self._on_restore),
            ("emergency-sheet", self._on_emergency_sheet),
            ("export-vault", self._on_export_vault),
            ("export", self._on_export),
            ("export-csv", self._on_export_csv),
            ("chpass", self._on_change_password),
            ("check-updates", self._on_check_updates),
        ]:
            action = Gio.SimpleAction(name=name)
            action.connect("activate", callback)
            self.add_action(action)

        # Automatic-update-check toggle (ROLO-0037). A STATEFUL action, so the menu renders it
        # as a checkbox — this is the only in-app way to set `check_for_updates`, and without
        # it the preference could be changed only by hand-editing .rolodex.conf.
        auto_update_action = Gio.SimpleAction.new_stateful(
            "auto-updates", None, GLib.Variant.new_boolean(update_check_enabled())
        )
        auto_update_action.connect("change-state", self._on_toggle_auto_updates)
        auto_update_action.set_enabled(is_update_supported())
        self.add_action(auto_update_action)

        # Lock action + Ctrl+L accelerator (ROLO-0002).
        lock_action = Gio.SimpleAction(name="lock")
        lock_action.connect("activate", self._lock)
        self.add_action(lock_action)
        app.set_accels_for_action("win.lock", ["<Control>l"])

        # Keyboard shortcuts for common actions (ROLO-0007). Ctrl+Shift+C copies the
        # selected entry's secret while plain Ctrl+C stays free for copying selected text.
        for name, callback, accels in [
            ("focus-search", self._focus_search, ["<Control>f"]),
            ("add", self._on_add, ["<Control>n"]),
            ("copy-secret", self._copy_secret, ["<Control><Shift>c"]),
            ("copy-username", self._copy_username, ["<Control>b"]),
            ("copy-code", self._copy_code, ["<Control>t"]),
            ("copy-url", self._copy_url, ["<Control>u"]),
            ("open-url", self._open_first_url, ["<Control>o"]),
            ("edit", self._edit_current, ["<Control>e"]),
            ("duplicate", self._duplicate_current, ["<Control>d"]),
            ("pin", self._pin_current, ["<Control>p"]),
            ("shortcuts", self._show_shortcuts, ["<Control>question"]),
            ("preferences", self._on_preferences, ["<Control>comma"]),
        ]:
            action = Gio.SimpleAction(name=name)
            action.connect("activate", callback)
            self.add_action(action)
            app.set_accels_for_action(f"win.{name}", accels)

        # ---- Left sidebar ----
        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        left_box.add_css_class("sidebar-box")

        # Search
        self.search_entry = a11y_label(Gtk.SearchEntry(placeholder_text=_("Search entries...")),
                                       _("Search entries"))
        self.search_entry.set_margin_top(8)
        self.search_entry.set_margin_start(8)
        self.search_entry.set_margin_end(8)
        self.search_entry.set_margin_bottom(4)
        self.search_entry.connect("search-changed", self._on_search_changed)
        # Escape clears the search box (ROLO-0007); scoped to the entry so it never
        # shadows the dialog/popover Escape handling elsewhere.
        self.search_entry.connect("stop-search", lambda e: e.set_text(""))
        left_box.append(self.search_entry)

        # Category filter (ROLO-0009). Shown only while the vault has categories; its options
        # are rebuilt whenever the category list changes.
        self.category_filter = FilterDropDown(_("Show category"), self._on_filter_changed)
        left_box.append(self.category_filter)
        # Tag filter (ROLO-0119), shown only while an entry has a tag.
        self.tag_filter = FilterDropDown(_("Show tag"), self._on_filter_changed)
        left_box.append(self.tag_filter)

        # Expiry notice (ROLO-0120): stays for as long as something is running out, and opens
        # Password Health, which lists it.
        self.expiry_label = Gtk.Label(xalign=0, wrap=True)
        self.expiry_btn = Gtk.Button(child=self.expiry_label, margin_start=8, margin_end=8,
                                     margin_bottom=4)
        self.expiry_btn.add_css_class("warning")
        self.expiry_btn.connect("clicked", self._on_password_health)
        left_box.append(self.expiry_btn)

        # Count label
        self.count_label = Gtk.Label(xalign=0)
        self.count_label.add_css_class("count-label")
        self.count_label.add_css_class("caption")
        self.count_label.set_margin_start(12)
        self.count_label.set_margin_bottom(4)
        left_box.append(self.count_label)

        # List box in a scrolled window
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.listbox = Gtk.ListBox()
        # MULTIPLE (ROLO-0025): a plain click still selects one entry; Ctrl-click, Shift-click
        # and Ctrl+A select several, for the bulk bar below.
        self.listbox.set_selection_mode(Gtk.SelectionMode.MULTIPLE)
        self.listbox.add_css_class("navigation-sidebar")
        self.listbox.connect("selected-rows-changed", self._on_selected_rows_changed)
        self.listbox.connect("row-activated", self._on_row_activated)
        # GTK's single-click activation only ever ADDS the clicked row in MULTIPLE mode and
        # ignores Ctrl and Shift, so _apply_click_selection redoes the selection the click
        # meant. CAPTURE, so the modifiers are noted before the list's own gesture acts.
        self._pending_click = None
        self._select_anchor = None  # entry id a Shift-click extends from
        click = Gtk.GestureClick(button=Gdk.BUTTON_PRIMARY)
        click.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        click.connect("pressed", self._on_list_pressed)
        # A press dragged past the threshold stops the gesture before its release, and the
        # row never activates; forget the note, or a later Enter reads its modifiers
        # (ROLO-0099). A normal click stops only after the activation has used the note.
        click.connect("stopped", self._forget_click)
        self.listbox.add_controller(click)
        scroll.set_child(self.listbox)
        left_box.append(scroll)

        # Bulk actions (ROLO-0025), shown while two or more entries are selected. Text buttons,
        # not icons: the frozen build bundles no icon theme (see FIELD_CATEGORY_CUES).
        # Two rows -- the count and Clear, then the actions -- so the bar fits the narrowest
        # sidebar; on one row it was wider than the sidebar's minimum width.
        self.bulk_bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, margin_start=8,
                                margin_end=8, margin_top=4, margin_bottom=8, visible=False)
        bulk_top = Gtk.Box(spacing=6)
        self.bulk_label = Gtk.Label(xalign=0, hexpand=True)
        bulk_top.append(self.bulk_label)
        bulk_clear_btn = Gtk.Button(label=_("Clear"))
        a11y_label(bulk_clear_btn, _("Clear selection"))
        bulk_clear_btn.connect("clicked", lambda _b: self.listbox.unselect_all())
        bulk_top.append(bulk_clear_btn)
        self.bulk_bar.append(bulk_top)
        bulk_actions = Gtk.Box(spacing=6)
        self.bulk_move_btn = Gtk.Button(label=_("Move to\u2026"))
        self.bulk_move_btn.connect("clicked", self._on_bulk_move)
        bulk_actions.append(self.bulk_move_btn)
        bulk_delete_btn = Gtk.Button(label=_("Delete"))
        bulk_delete_btn.add_css_class("destructive-action")
        bulk_delete_btn.connect("clicked", self._on_bulk_delete)
        bulk_actions.append(bulk_delete_btn)
        self.bulk_bar.append(bulk_actions)
        left_box.append(self.bulk_bar)

        # ---- Right detail pane ----
        self.detail_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)
        self.detail_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.detail_scroll.set_child(self.detail_box)

        # Placeholder when nothing selected
        self.placeholder = Adw.StatusPage(icon_name="contact-new-symbolic")
        self.placeholder.set_vexpand(True)
        self._sync_bulk_bar(0)  # also sets the placeholder's text

        # Stack: placeholder vs detail
        self.detail_stack = Gtk.Stack()
        self.detail_stack.add_named(self.placeholder, "empty")
        self.detail_stack.add_named(self.detail_scroll, "detail")
        self.detail_stack.set_visible_child_name("empty")

        # --- Split view: sidebar | detail (ROLO-0024) ---
        # Each page carries its own header bar, so a narrow window can show one page at a
        # time and the detail page gets a back button. The app's buttons sit over the list.
        sidebar_view = Adw.ToolbarView()
        sidebar_view.add_top_bar(header)
        sidebar_view.set_content(left_box)
        detail_view = Adw.ToolbarView()
        detail_header = Adw.HeaderBar()
        detail_header.set_show_title(False)  # the entry's name is the page's own heading
        detail_view.add_top_bar(detail_header)
        detail_view.set_content(self.detail_stack)

        self.split_view = Adw.NavigationSplitView()
        self.split_view.add_css_class("main-split")
        self.split_view.set_min_sidebar_width(240)
        self.split_view.set_max_sidebar_width(320)
        self.split_view.set_sidebar_width_fraction(0.3)
        self.split_view.set_sidebar(Adw.NavigationPage(title="Tinbox", child=sidebar_view))
        self.split_view.set_content(Adw.NavigationPage(title=_("Entry"), child=detail_view))
        # Collapsed, a blank detail page is a dead end: whatever blanked it (a delete, a
        # filter, a lock) also returns to the list. Wide, show-content changes nothing.
        self.detail_stack.connect("notify::visible-child-name", self._on_detail_page_changed)

        # Below this width the two panes become two pages. The signals rather than a property
        # setter, so a test can apply the breakpoint without resizing a real window.
        self.set_size_request(360, 400)
        self._narrow_breakpoint = Adw.Breakpoint.new(
            Adw.BreakpointCondition.parse("max-width: 560sp"))
        self._narrow_breakpoint.connect("apply", lambda _b: self.split_view.set_collapsed(True))
        self._narrow_breakpoint.connect("unapply",
                                        lambda _b: self.split_view.set_collapsed(False))
        self.add_breakpoint(self._narrow_breakpoint)

        # --- Assemble with toast overlay ---
        self._toast_overlay = Adw.ToastOverlay()
        self._toast_overlay.set_child(self.split_view)
        self.set_content(self._toast_overlay)

        # The SILENT startup check (ROLO-0037, INV-1). This is the path the
        # `check_for_updates` preference actually gates -- without it the preference would be
        # inert and the feature would only ever check when explicitly clicked. Deferred a few
        # seconds so it never competes with showing the window, and it stays silent: a failure
        # yields None and no dialog (INV-13).
        #
        # INV-15 teardown state. _update_cancelled is set by _lock and _on_close_request; both
        # _update_worker and _install_update check it, so a download completing after the vault
        # is locked deletes its temp instead of swapping the binary out from under the unlock
        # screen. _silent_check_id is tracked so the deferred check cannot fire against a window
        # that closed inside the three seconds.
        self._update_cancelled = False
        self._silent_check_id = 0
        self._staged_update = None  # a checked download that waits for an open dialog
        self._staged_update_id = 0
        self._file_work = 0  # open file windows, which an update waits for
        # ROLO-0051: one update flow at a time -- a check, its offer dialog, and any download
        # it leads to. Repeated menu clicks used to start N checks and N offers, and two
        # accepted offers raced two downloads onto the same os.replace.
        self._update_busy = False
        self._clipboard_timer_id = 0
        self._clipboard_pending_value = None
        import concurrent.futures

        self._clip_pool = concurrent.futures.ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="rolodex-clipboard")
        self._rebuilding = False
        if update_check_enabled() and is_update_supported():
            self._silent_check_id = GLib.timeout_add_seconds(3, self._start_silent_update_check)

        self._current_entry_id = None
        self._collapsed_categories: set[str] = set()
        self._search_debounce_id = 0  # pending GLib timeout for debounced search (ROLO-0018)
        migrate_vault(self.vault)
        # ROLO-0026: reopen on the entry that was open last time. Only its random id is kept in
        # .rolodex.conf -- no name or field -- and an id this vault does not hold is ignored.
        last = conf.get(LAST_ENTRY_KEY)
        self._refresh_list(select_id=last if isinstance(last, str) else None)

        # Auto-lock on idle (ROLO-0002): any pointer motion or key press resets the activity
        # clock; a periodic check locks the vault once the idle timeout is exceeded.
        self._last_activity = GLib.get_monotonic_time()
        motion = Gtk.EventControllerMotion()
        self._pointer: tuple[float, float] | None = None
        motion.connect("motion", self._on_pointer_motion)
        self.add_controller(motion)
        keyctl = Gtk.EventControllerKey()
        # CAPTURE, matching UnlockDialog: in the default BUBBLE phase a key consumed by the
        # focused GtkText (the search box, every dialog entry, the notes view) never reaches
        # this handler, so typing did not reset the activity clock and only mouse motion did.
        # A user composing a long note was then locked out mid-edit, losing the open dialog.
        keyctl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keyctl.connect("key-pressed", self._bump_activity)
        self.add_controller(keyctl)
        self._start_idle_timer()
        self._watch_lock_signals()

    # ------------------------------------------------------------------
    # Vault persistence
    # ------------------------------------------------------------------

    def _save(self) -> bool:
        """Re-encrypt and write the whole vault, surfacing a write failure. True on success.

        A failed write used to escape into the GTK signal handler: PyGObject printed a traceback
        and carried on, so the UI reported success while the in-memory vault silently diverged
        from disk -- and _lock's "nothing unsaved to lose" comment relied on that being
        impossible. Callers that must roll back on failure (the password change, the restore)
        call _write_vault directly instead, so they can order the write before the assignment.
        """
        try:
            self._write_vault(self.vault, self._key, self.salt)
            return True
        except VaultChangedError:
            self._confirm_overwrite_changed_vault()
            return False
        except OSError as exc:
            self._show_message(_("Could Not Save"),
                               _("The vault was not written to disk: {error}").format(error=exc))
            return False

    def _write_vault(self, vault, key, salt, backup_first=False):
        """The one place this window writes the vault file (ROLO-0044).

        Raises VaultChangedError, writing nothing, when the file on disk is not the one this
        session last read or wrote. Every write path -- a save, the password change, a restore --
        comes through here, so none of them can overwrite a change made elsewhere.

        Before the write, the file on disk is copied into auto-backups/ (ROLO-0115): on the
        session's first write, once a day after that, and always when *backup_first* is set.
        A backup that fails is reported and does not stop the write.
        """
        if vault_fingerprint(self.vault_path) != self._disk_fingerprint:
            raise VaultChangedError(self.vault_path)
        if self._disk_version < VAULT_VERSION:
            try:
                keep_pre_v3_copy(self.vault_path)
            except OSError as exc:
                raise OSError(_("a copy of the vault in its old layout could not be kept "
                                "({error})").format(error=exc)) from exc
        if (backup_first or self._last_auto_backup is None
                or time.monotonic() - self._last_auto_backup > AUTO_BACKUP_INTERVAL_SECONDS):
            try:
                auto_backup(self.vault_path)
            except OSError as exc:
                self._toast(_("Automatic backup failed: {error}").format(error=exc))
            self._last_auto_backup = time.monotonic()
        # Again: the copies above can take seconds on a synced or network folder.
        if vault_fingerprint(self.vault_path) != self._disk_fingerprint:
            raise VaultChangedError(self.vault_path)
        save_vault_with_key(vault, key, salt, self.vault_path)
        try:
            self._disk_fingerprint = vault_fingerprint(self.vault_path)
        except OSError:  # written, then the drive went: matches no file, so the next save asks
            self._disk_fingerprint = (0, 0, 0)
        self._disk_version = VAULT_VERSION

    def _confirm_overwrite_changed_vault(self):
        """Something else rewrote the vault since this session read it. Let the user choose
        which copy survives; the default keeps the file on disk."""
        dialog = Adw.AlertDialog(
            heading=_("Vault Changed Elsewhere"),
            body=(
                _("The vault file was changed by something else since you unlocked it — another "
                "copy of Tinbox, a sync tool, or a file copied over it. Your latest change was "
                "NOT saved.\n\n"
                "Reload locks Tinbox so you can unlock the version on disk; your unsaved change "
                "is discarded. Overwrite replaces the version on disk with everything open here, "
                "which discards the other change instead.")
            ),
        )
        dialog.add_response("reload", _("Reload From Disk"))
        dialog.add_response("overwrite", _("Overwrite"))
        dialog.set_response_appearance("overwrite", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("reload")
        dialog.set_close_response("reload")
        dialog.connect("response", self._on_changed_vault_response)
        dialog.present(self)

    def _on_changed_vault_response(self, _dialog, response):
        if self.vault is None:
            return  # locked while the dialog was open
        if response == "overwrite":
            try:
                self._disk_fingerprint = vault_fingerprint(self.vault_path)
            except OSError as exc:
                self._show_message(_("Could Not Save"), _(
                    "The vault was not written to disk: {error}").format(error=exc))
                return
            # The file about to be replaced is someone else's change: always copy it first.
            self._last_auto_backup = None
            if self._save():
                self._toast(_("Saved over the changed vault"))
        else:
            self._lock()

    def _on_close_request(self, *_args):
        self._cancel_search_debounce()
        self._cancel_totp_tick()  # covers _lock too, which routes through close()
        self._stop_lock_signals()  # likewise
        self._cancel_pending_update()
        if self._vault_lock is not None:
            self._vault_lock.release()  # covers _lock too, which routes through close()
        # Quitting must not leave a copied secret behind any more than locking may (ROLO-0034).
        # A no-op after _lock, which already queued the wipe.
        self._clear_clipboard_on_lock()
        self._clip_pool.shutdown(wait=False)  # queued wipes still run; see _clear_clipboard_on_lock
        if self._idle_source_id is not None:
            GLib.source_remove(self._idle_source_id)
            self._idle_source_id = None
        if self.vault is not None:  # _lock has already recorded it and cleared the vault
            save_config({LAST_ENTRY_KEY: self._current_entry_id})
        # An export can keep the app running after its last window (ROLO-0161).
        self.vault = self.salt = self.password = self._key = None
        save_config({
            "window_width": self.get_width(),
            "window_height": self.get_height(),
            "window_maximized": self.is_maximized(),
        })
        return False  # allow the window to close

    # ------------------------------------------------------------------
    # Sidebar list
    # ------------------------------------------------------------------

    def _on_filter_changed(self):
        if self.vault is not None:
            self._refresh_list()

    def _clear_rows(self):
        old = list(self.listbox)
        clear_container(self.listbox)
        # A row and the gestures on it hold on to each other, and Python cannot see that ring,
        # so without this no row was ever freed. Later, as one of them may be what called here.
        # Normal priority: an animation can keep the idle one waiting for as long as it runs.
        GLib.idle_add(self._free_rows, old, priority=GLib.PRIORITY_DEFAULT)

    @staticmethod
    def _free_rows(rows):
        for row in rows:
            for controller in list(row.observe_controllers()):
                row.remove_controller(controller)
        rows.clear()
        return False

    def _refresh_list(self, select_id=None):
        query = self.search_entry.get_text().strip()
        categories = self.vault.get("categories", [])
        # "" is the uncategorised entries.
        self.category_filter.offer(
            [None, *categories, ""], [_("All categories"), *categories, _("Uncategorised")],
            bool(categories))
        cat_filter = self.category_filter.choice if categories else None
        tags = all_tags(self.vault)
        self.tag_filter.offer([None, *(t.casefold() for t in tags)], [_("All tags"), *tags], bool(tags))
        tag_filter = self.tag_filter.choice

        # Clear list. gtk_list_box_remove emits ::row-selected(NULL) for the selected row, so
        # _on_row_selected would otherwise wipe _current_entry_id on every rebuild -- before the
        # re-selection pass below ever gets to look for it (search.md INV-7).
        self._rebuilding = True
        self._clear_rows()

        self._update_expiry_notice()
        rows: dict[str, EntryRow] = {}  # entry id -> its row, for the re-selection below
        total = len(self.vault["entries"])
        pinned = [e for e in list_entries(self.vault) if e[1]["pinned"]]

        if query or cat_filter is not None or tag_filter is not None:
            # Search or a filter active: flat list, no grouping
            entries = search_entries(self.vault, query, category=cat_filter, tag=tag_filter,
                                     hidden=not self.ask_again)
            self._append_entry_rows(entries, rows)
            # Translators: the count under the entry list while a search or filter is active.
            self.count_label.set_text(ngettext("{shown} of {n} entry", "{shown} of {n} entries",
                                               total).format(shown=len(entries), n=total))

        elif categories:
            # Grouped view, the pinned entries above every category
            self._append_entry_rows(pinned, rows)
            groups = {cat: [e for e in found if not e[1]["pinned"]]
                      for cat, found in entries_by_category(self.vault).items()}
            # Uncategorised last, and only when it has entries
            sections = [*categories, ""] if groups.get("") else categories
            for cat_name in sections:
                cat_entries = groups.get(cat_name, [])
                collapsed = cat_name in self._collapsed_categories
                self.listbox.append(CategoryHeaderRow(cat_name, len(cat_entries), collapsed))
                if not collapsed:
                    self._append_entry_rows(cat_entries, rows)

            self.count_label.set_text(
                ngettext("{n} entry", "{n} entries", total).format(n=total))

        else:
            # No categories: flat list (backward-compatible)
            self._append_entry_rows(pinned, rows)
            self._append_entry_rows(
                [e for e in list_entries(self.vault) if not e[1]["pinned"]], rows)
            self.count_label.set_text(
                ngettext("{n} entry", "{n} entries", total).format(n=total))

        # Rebuild finished: from here the select_row() calls below are deliberate, so the
        # handler must see them. The rebuild dropped any multi-selection, so drop its bar too.
        self._rebuilding = False
        self._sync_bulk_bar(0)
        select_row = rows.get(select_id or "") or rows.get(self._current_entry_id or "")
        if select_row:
            self.listbox.select_row(select_row)
        elif self._current_entry_id:
            # Entry filtered out or inside a collapsed category. Blank the detail pane but KEEP
            # _current_entry_id, so clearing the search or expanding the category re-selects it
            # (search.md INV-7). Clearing it here is what broke that: typing until the selected
            # entry dropped out of the results discarded the selection permanently.
            self.detail_stack.set_visible_child_name("empty")

    def _append_entry_rows(self, entries, rows):
        """Append one EntryRow per (id, entry) to the sidebar, recording each in *rows*."""
        for eid, entry in entries:
            row = EntryRow(eid, entry["name"], entry["pinned"])
            self._attach_entry_context_menu(row)
            self.listbox.append(row)
            rows[eid] = row

    def _on_search_changed(self, entry):
        # Debounce (ROLO-0018): restart a short timer on each keystroke so the (relatively
        # expensive) full rebuild runs once the user pauses, not per character.
        self._cancel_search_debounce()
        self._search_debounce_id = GLib.timeout_add(SEARCH_DEBOUNCE_MS, self._apply_search)

    def _cancel_search_debounce(self):
        if self._search_debounce_id:
            GLib.source_remove(self._search_debounce_id)
            self._search_debounce_id = 0

    def _apply_search(self):
        self._search_debounce_id = 0
        if self.vault is not None:  # guard against a timer firing after lock/close
            self._refresh_list()
        return GLib.SOURCE_REMOVE

    def _selected_entry_ids(self):
        return [r.entry_id for r in self.listbox.get_selected_rows() if isinstance(r, EntryRow)]

    def _on_selected_rows_changed(self, listbox):
        if self._rebuilding:
            return  # a teardown/rebuild artefact, not a user action
        if self.vault is None:
            return  # locked: the window is closing
        ids = self._selected_entry_ids()
        self._sync_bulk_bar(len(ids))
        if len(ids) == 1:
            self._current_entry_id = ids[0]
            self._revealed = False
            self._show_detail(ids[0])
        else:
            # None selected, or several: no single entry to show.
            self._current_entry_id = None
            self.detail_stack.set_visible_child_name("empty")

    def _sync_bulk_bar(self, n):
        """Show the bulk bar for two or more selected entries, and say so in the empty pane."""
        multi = n >= 2
        self.bulk_bar.set_visible(multi)
        self.bulk_label.set_text(
            # Translators: how many entries are selected in the list, shown in the bulk-action bar.
            ngettext("{n} selected", "{n} selected", n).format(n=n) if multi else "")
        self.bulk_move_btn.set_visible(bool(self.vault.get("categories")))
        if multi:
            self.placeholder.set_title(
                ngettext("{n} entry selected", "{n} entries selected", n).format(n=n))
            self.placeholder.set_description(_("Move or delete them with the buttons below the list."))
        else:
            self.placeholder.set_title(_("Select an entry"))
            self.placeholder.set_description(_("Choose an entry from the list, or add a new one."))

    def _clear_focused_label_selection(self):
        focus = self.get_focus()
        if isinstance(focus, Gtk.Label):
            focus.select_region(0, 0)
        return GLib.SOURCE_REMOVE

    def _on_detail_page_changed(self, stack, _pspec):
        if stack.get_visible_child_name() == "empty":
            self.split_view.set_show_content(False)

    def _on_list_pressed(self, gesture, _n_press, _x, y):
        self._note_click(self.listbox.get_row_at_y(int(y)), gesture.get_current_event_state())

    def _note_click(self, row, state):
        """Record a primary click on *row*: its modifiers, and whether the row was selected
        before the list's own handling of the click changed that."""
        self._pending_click = (row, state, row is not None and row.is_selected())

    def _forget_click(self, _gesture):
        self._pending_click = None

    def _apply_click_selection(self, row):
        """Make the selection what the activating click or Enter meant (ROLO-0025).

        GtkListBox's single-click path calls select_and_activate, which in MULTIPLE mode only
        adds the row: a plain click on a second entry left both selected, and with two selected
        the detail pane goes blank. Plain selects just this row, Ctrl toggles it, Shift selects
        the range from the last plain or Ctrl click. Activation without a noted click (Enter)
        counts as plain. Returns True for a plain activation, the only kind that opens the entry.
        """
        click, self._pending_click = self._pending_click, None
        state, was_selected = Gdk.ModifierType(0), False
        if click is not None and click[0] is row:
            state, was_selected = click[1], click[2]
        entry_rows = [r for r in self.listbox if isinstance(r, EntryRow)]
        anchor = next((r for r in entry_rows if r.entry_id == self._select_anchor), None)
        if state & Gdk.ModifierType.SHIFT_MASK and anchor is not None:
            lo, hi = sorted((entry_rows.index(anchor), entry_rows.index(row)))
            keep = entry_rows[lo:hi + 1]
        elif state & Gdk.ModifierType.CONTROL_MASK:
            self._select_anchor = row.entry_id
            if was_selected:
                self.listbox.unselect_row(row)
            return False
        else:
            self._select_anchor = row.entry_id
            keep = [row]
        for r in self.listbox.get_selected_rows():
            if r not in keep:
                self.listbox.unselect_row(r)
        for r in keep:
            if not r.is_selected():
                self.listbox.select_row(r)
        return len(keep) == 1 and keep[0] is row

    def _on_row_activated(self, listbox, row):
        # Ctrl- and Shift-click activate as well as select; changing a selection must not open
        # one entry's page on a narrow window (ROLO-0025).
        if isinstance(row, EntryRow) and self._apply_click_selection(row):
            # Activation (a click or Enter), not selection: the list re-selects the current
            # entry after every rebuild, and arrow keys select, and neither should leave the
            # list on a narrow window.
            self.split_view.set_show_content(True)
            # Opening the page focuses its first focusable widget, the selectable name, and a
            # label selects all its text on focus. Keep the focus, drop the highlight.
            GLib.idle_add(self._clear_focused_label_selection)
        elif isinstance(row, CategoryHeaderRow):
            cat = row.category_name
            if cat in self._collapsed_categories:
                self._collapsed_categories.discard(cat)
            else:
                self._collapsed_categories.add(cat)
            self._refresh_list()
            for new_row in self.listbox:  # the rebuild destroyed the row that had the focus
                if isinstance(new_row, CategoryHeaderRow) and new_row.category_name == cat:
                    new_row.grab_focus()
                    break

    # ------------------------------------------------------------------
    # Detail pane
    # ------------------------------------------------------------------

    def _show_detail(self, entry_id):
        self._cancel_totp_tick()  # stop any prior entry's live-code timer before rebuilding
        if entry_id not in self.vault["entries"]:
            self.detail_stack.set_visible_child_name("empty")
            return
        entry = self.vault["entries"][entry_id]
        self.detail_stack.set_visible_child_name("detail")

        # Clear old contents
        clear_container(self.detail_box)

        clamp = Adw.Clamp(maximum_size=560)
        clamp.set_margin_top(20)
        clamp.set_margin_bottom(20)
        clamp.set_margin_start(16)
        clamp.set_margin_end(16)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # Entry name header
        name_label = Gtk.Label(label=entry["name"], xalign=0)
        name_label.add_css_class("title-2")
        name_label.add_css_class("entry-title")
        name_label.set_selectable(True)
        name_label.set_wrap(True)
        name_label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        vbox.append(name_label)

        # Separator
        vbox.append(Gtk.Separator())

        # Fields in an Adw.PreferencesGroup style
        fields_group = Gtk.ListBox()
        fields_group.set_selection_mode(Gtk.SelectionMode.NONE)
        fields_group.add_css_class("boxed-list")

        for i, field in enumerate(entry["fields"]):
            row = Adw.ActionRow()
            row.set_title(GLib.markup_escape_text(field["label"]))
            category = field_category(field["label"])
            row.add_css_class(f"field-{category}")

            # The colour bar above is one cue; this icon is the same fact in a form that
            # survives greyscale and colourblindness (ROLO-0016).
            cue_icon, cue_name = FIELD_CATEGORY_CUES[category]
            row.add_prefix(a11y_label(Gtk.Image(icon_name=cue_icon, valign=Gtk.Align.CENTER,
                                                tooltip_text=cue_name), cue_name))

            # Value display. A recognised 2FA seed is always sensitive, so parse it once here and
            # let field_is_sensitive's own TOTP parse run only for fields that are not seeds.
            totp_cfg = parse_totp_field(field["label"], field["value"])
            is_sensitive = totp_cfg is not None or field_is_sensitive(field)
            if is_sensitive and not self._revealed:
                display = MASK
            else:
                display = field["value"]

            val_label = stored_value_label(display)
            if is_sensitive and not self._revealed:
                val_label.add_css_class("field-masked")
                # GTK leaves the mask's letter spacing out of its width, so it would wrap.
                val_label.set_wrap(False)
                # Otherwise a screen reader spells out eight bullet characters (ROLO-0017).
                a11y_label(val_label, _("Hidden value"))
            elif is_sensitive and self._revealed:
                val_label.add_css_class("field-revealed-sensitive")
            row.add_suffix(val_label)

            url = web_url_of_field(field)
            if url:
                name = _("Open {label} in the browser").format(label=field["label"])
                open_btn = a11y_label(Gtk.Button(icon_name="adw-external-link-symbolic", tooltip_text=name,
                                                 valign=Gtk.Align.CENTER), name)
                open_btn.add_css_class("flat")
                open_btn.connect("clicked", lambda _b, u=url: self._open_url(u))
                row.add_suffix(open_btn)

            if 0 < len(field["value"]) <= LARGE_TYPE_MAX or totp_cfg:
                qr = qr_payload(entry, field)
                if len(field["value"]) <= LARGE_TYPE_MAX or _qr_fits(qr[0]):
                    row.add_suffix(self._large_type_button(field["label"], field["value"],
                                                           hidden=is_sensitive, qr=qr))

            # Copy button
            copy_btn = Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER,
                                  tooltip_text=_("Copy {label}").format(label=field["label"]))
            a11y_label(copy_btn, _("Copy {label}").format(label=field["label"]))
            copy_btn.add_css_class("flat")
            copy_btn.add_css_class("copy-btn")
            copy_btn.connect("clicked", self._make_copy_handler(
                field["value"], field["label"], is_sensitive))
            row.add_suffix(copy_btn)

            fields_group.append(row)

            # ROLO-0006: a 2FA seed gets a live-code row right beneath it.
            if totp_cfg:
                fields_group.append(self._build_totp_row(totp_cfg))

        vbox.append(fields_group)

        # Notes
        if entry.get("notes"):
            notes_label_header = Gtk.Label(label=_("Notes"), xalign=0)
            notes_label_header.add_css_class("heading")
            notes_label_header.set_margin_top(8)
            vbox.append(notes_label_header)

            notes_frame = Gtk.Frame()
            notes_frame.add_css_class("notes-frame")
            notes_text = Gtk.Label(label=entry["notes"], xalign=0, selectable=True, wrap=True,
                                   wrap_mode=Pango.WrapMode.WORD_CHAR)
            notes_text.set_margin_top(8)
            notes_text.set_margin_bottom(8)
            notes_text.set_margin_start(12)
            notes_text.set_margin_end(12)
            notes_frame.set_child(notes_text)
            vbox.append(notes_frame)

        if entry["attachments"]:
            vbox.append(self._attachments_box(entry_id, entry["attachments"]))

        if entry["tags"]:
            tags_label = Gtk.Label(label=_("Tags: {tags}").format(tags=", ".join(entry["tags"])),
                                   xalign=0, wrap=True, wrap_mode=Pango.WrapMode.WORD_CHAR)
            vbox.append(tags_label)

        expiry = entry_expiry(entry)
        if expiry is not None:
            now = today()
            text = (_("Expired on {date}") if expiry < now else _("Expires on {date}")).format(
                date=expiry.isoformat())
            expiry_label = Gtk.Label(label=text, xalign=0, wrap=True)
            if expiry <= now + timedelta(days=EXPIRY_WARN_DAYS):
                expiry_label.add_css_class("warning")
                expiry_label.add_css_class("heading")
            vbox.append(expiry_label)

        # Action buttons row
        toggle_text = _("Hide sensitive") if self._revealed else _("Reveal sensitive")
        reveal_btn = Gtk.Button(label=toggle_text, can_shrink=True)
        reveal_btn.add_css_class("reveal-btn")
        reveal_btn.connect("clicked", self._on_toggle_reveal, entry_id)
        self._reveal_btn = reveal_btn

        edit_btn = Gtk.Button(label=_("Edit"))
        edit_btn.add_css_class("edit-btn")
        edit_btn.connect("clicked", self._on_edit, entry_id)

        delete_btn = Gtk.Button(label=_("Delete"))
        delete_btn.add_css_class("destructive-action")
        delete_btn.connect("clicked", self._on_delete, entry_id)

        attach_btn = Gtk.Button(label=_("Attach file"))
        attach_btn.connect("clicked", self._on_attach, entry_id)

        vbox.append(wrapping_line(reveal_btn, edit_btn, attach_btn, delete_btn, margin_top=12,
                                  halign=Gtk.Align.START))

        # Timestamps
        ts_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=16)
        created = str(entry.get("created") or "")[:19].replace("T", " ")
        modified = str(entry.get("modified") or "")[:19].replace("T", " ")
        ts_created = Gtk.Label(label=_("Created: {date}").format(date=created), xalign=0, wrap=True)
        ts_created.add_css_class("timestamp")
        ts_modified = Gtk.Label(label=_("Modified: {date}").format(date=modified), xalign=0, wrap=True)
        ts_modified.add_css_class("timestamp")
        ts_box.append(ts_created)
        ts_box.append(ts_modified)
        vbox.append(ts_box)

        if entry["history"]:
            n = len(entry["history"])
            history_btn = Gtk.Button(
                label=ngettext("{n} earlier version", "{n} earlier versions", n).format(n=n),
                halign=Gtk.Align.START)
            history_btn.connect("clicked", self._on_history, entry_id)
            vbox.append(history_btn)

        clamp.set_child(vbox)
        self.detail_box.append(clamp)

        # Start the shared 1s ticker only if this entry actually shows a code. The first tick
        # runs now so codes appear immediately rather than after a blank second.
        if self._totp_widgets:
            self._totp_tick()
            self._totp_tick_id = GLib.timeout_add_seconds(1, self._totp_tick)

    def _cancel_totp_tick(self):
        """Stop the live-code timer and drop the tracked rows (called on every rebuild/close)."""
        if self._totp_tick_id is not None:
            GLib.source_remove(self._totp_tick_id)
            self._totp_tick_id = None
        self._totp_widgets = []

    def _check_clock(self):
        GLib.idle_add(self._set_clock_synced, clock_synchronized())

    def _set_clock_synced(self, synced):
        self._clock_synced = synced
        if synced is False and self._totp_widgets and self._current_entry_id:
            self._show_detail(self._current_entry_id)  # add the warning to rows already drawn
        return False

    # ------------------------------------------------------------------
    # Attached files (ROLO-0121)
    # ------------------------------------------------------------------

    def _attachments_box(self, entry_id, attachments):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        heading = Gtk.Label(label=_("Attached files"), xalign=0)
        heading.add_css_class("heading")
        box.append(heading)
        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")
        for attachment in attachments:
            name = attachment["name"]
            row = Adw.ActionRow(title=GLib.markup_escape_text(name),
                                subtitle=self._size_text(attachment["size"]))
            for icon, text, act in (
                    ("document-save-symbolic", _("Save a copy of {name}"), self._on_save_attachment),
                    ("user-trash-symbolic", _("Remove {name}"), self._on_remove_attachment)):
                tip = text.format(name=name)
                btn = a11y_label(Gtk.Button(icon_name=icon, tooltip_text=tip,
                                            valign=Gtk.Align.CENTER), tip)
                btn.add_css_class("flat")
                btn.connect("clicked", act, entry_id, attachment["id"])
                row.add_suffix(btn)
            listbox.append(row)
        box.append(listbox)
        return box

    @staticmethod
    def _size_text(size):
        """*size* as 2.0 MiB: the plain format counts in thousands and calls the limit 2.1 MB."""
        return GLib.format_size_full(size, GLib.FormatSizeFlags.IEC_UNITS)

    def _no_room_text(self, exc):
        """Why an AttachmentTooLargeError was raised, for the user."""
        if exc.free is None:
            return _("An attached file can be at most {limit}.").format(
                limit=self._size_text(MAX_ATTACHMENT_BYTES))
        return _("A vault holds at most {limit} of attached files, the recycle bin included. "
                 "There is {free} left.").format(
            limit=self._size_text(MAX_ATTACHMENTS_TOTAL_BYTES), free=self._size_text(exc.free))

    def _attachment(self, entry_id, attachment_id):
        """The attached file, or None once it is gone or the vault is locked. A file window or a
        question keeps the ids and not the file, which a lock must let go of."""
        entry = self.vault["entries"].get(entry_id) if self.vault is not None else None
        return next((a for a in entry["attachments"] if a["id"] == attachment_id), None) if entry else None

    def _on_attach(self, _btn, entry_id):
        chooser = Gtk.FileDialog(title=_("Attach file"))
        self._pick_file(chooser.open, self._on_attach_file_chosen, entry_id)

    def _on_attach_file_chosen(self, chooser, result, entry_id):
        try:
            gfile = chooser.open_finish(result)
        except GLib.Error:
            return
        # The idle lock can fire while the file window is open.
        if self.vault is None or entry_id not in self.vault["entries"]:
            return
        path = self._local_path(gfile)
        if not path:
            return
        try:
            with open(path, "rb") as fp:
                data = fp.read(MAX_ATTACHMENT_BYTES + 1)  # one over is enough to refuse it
            add_attachment(self.vault, entry_id, path, data)
        except (OSError, AttachmentTooLargeError) as exc:
            why = self._no_room_text(exc) if isinstance(exc, AttachmentTooLargeError) else str(exc)
            self._show_message(_("The File Was Not Attached"), why)
            return
        saved = self._save()
        self._show_detail(entry_id)
        if saved:
            self._toast(_("File attached. The original is still where it was."))

    def _on_save_attachment(self, _btn, entry_id, attachment_id):
        name = self._attachment(entry_id, attachment_id)["name"]
        self._with_password(lambda: self._confirm_destructive(
            _("Save a copy?"),
            _('The copy of "{name}" will not be encrypted. Anyone who can open it can read it.')
            .format(name=name) + "\n\n" + _("Delete the file once you no longer need it."),
            "save", _("Save"), self._on_save_attachment_response, name, entry_id, attachment_id))

    def _on_save_attachment_response(self, _dialog, response, name, entry_id, attachment_id):
        if response == "save":
            dialog = Gtk.FileDialog(title=_("Save a copy"), initial_name=name)
            self._pick_file(dialog.save, self._on_attachment_path_chosen, entry_id, attachment_id)

    def _on_attachment_path_chosen(self, chooser, result, entry_id, attachment_id):
        path = self._export_path(chooser, result)
        attachment = self._attachment(entry_id, attachment_id)
        if not path or attachment is None:
            return
        try:
            write_private_file(path, attachment_bytes(attachment))
        except (OSError, ValueError) as exc:
            self._show_message(_("The File Was Not Saved"), str(exc))
            return
        self._toast(_("Copy saved. It is not encrypted."))

    def _on_remove_attachment(self, _btn, entry_id, attachment_id):
        self._confirm_destructive(
            _("Remove the attached file?"),
            _('"{name}" will be removed from this entry. This cannot be undone.').format(
                name=self._attachment(entry_id, attachment_id)["name"]),
            "remove", _("Remove"), self._on_remove_attachment_response, entry_id, attachment_id)

    def _on_remove_attachment_response(self, _dialog, response, entry_id, attachment_id):
        if response != "remove" or self._attachment(entry_id, attachment_id) is None:
            return
        remove_attachment(self.vault, entry_id, attachment_id)
        self._save()
        self._show_detail(entry_id)

    def _large_type_button(self, label, value="", totp_cfg=None, hidden=False, qr=("", "")):
        name = (f"{_('Show a QR code')}: {label}" if totp_cfg is None and len(value) > LARGE_TYPE_MAX
                else _("Show {label} in large type").format(label=label))
        btn = a11y_label(Gtk.Button(icon_name="zoom-in-symbolic", tooltip_text=name,
                                    valign=Gtk.Align.CENTER), name)
        btn.add_css_class("flat")
        btn.connect("clicked", lambda _b: self._with_password(
            lambda: LargeTypeDialog(label, value, totp_cfg, qr).present(self), hidden))
        return btn

    def _build_totp_row(self, cfg):
        """A 'Code' row: grouped live digits, a depleting ring, seconds left, and copy."""
        state = {"code": "", "fraction": 1.0}
        row = Adw.ActionRow()
        row.set_title(_("Code"))
        row.add_css_class("totp-row")
        # Decorative, and hidden from screen readers on purpose: the row's own "Code" title
        # already says what this is. It exists so the row keeps its left edge with the field
        # rows around it, which carry a type icon since ROLO-0016.
        row.add_prefix(Gtk.Image(icon_name=FIELD_CATEGORY_CUES["credential"][0],
                                 valign=Gtk.Align.CENTER,
                                 accessible_role=Gtk.AccessibleRole.PRESENTATION))
        if self._clock_synced is False:
            # RFC 6238 needs both sides to agree on the time. A drifted clock makes every code
            # wrong, and it looks like "the site rejected my code" (ROLO-0068).
            row.set_subtitle(_("Your computer's clock is not synchronised, so this code may be "
                             "rejected. Turn on automatic time in your system settings."))

        code_label = keep_digit_order(Gtk.Label(valign=Gtk.Align.CENTER, selectable=True))
        code_label.add_css_class("totp-code")

        ring = Gtk.DrawingArea(valign=Gtk.Align.CENTER)
        ring.add_css_class("totp-ring")
        ring.set_content_width(18)
        ring.set_content_height(18)
        ring.set_draw_func(self._draw_totp_ring, state)

        rem_label = Gtk.Label(valign=Gtk.Align.CENTER)
        rem_label.add_css_class("totp-remaining")

        countdown = Gtk.Box(spacing=6)
        countdown.append(ring)
        countdown.append(rem_label)
        row.add_suffix(wrapping_line(
            code_label, countdown, self._large_type_button(_("2FA code"), totp_cfg=cfg),
            spacing=6, valign=Gtk.Align.CENTER))
        copy_btn = a11y_label(Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER,
                                         tooltip_text=_("Copy 2FA code")), _("Copy 2FA code"))
        copy_btn.add_css_class("flat")
        copy_btn.add_css_class("copy-btn")
        copy_btn.connect("clicked", lambda _b: self._copy_value(state["code"], _("2FA code")))
        row.add_suffix(copy_btn)

        self._totp_widgets.append({
            "cfg": cfg, "state": state, "code_label": code_label,
            "ring": ring, "rem_label": rem_label,
        })
        return row

    def _totp_tick(self):
        """Recompute the code + remaining window for every visible code row, once per second."""
        now = time.time()
        for w in self._totp_widgets:
            cfg = w["cfg"]
            code = totp_code(cfg["secret"], now, cfg["digits"], cfg["period"], cfg["algorithm"])
            rem = totp_remaining(now, cfg["period"])
            w["state"]["code"] = code
            w["state"]["fraction"] = rem / cfg["period"]
            mid = len(code) // 2  # group as two halves for readability (492 831 / 4920 8317)
            w["code_label"].set_text(f"{code[:mid]} {code[mid:]}")
            # Translators: seconds left before a 2FA code changes; "s" abbreviates "seconds".
            w["rem_label"].set_text(_("{seconds}s").format(seconds=rem))
            w["ring"].queue_draw()
        return True  # repeat; cancelled explicitly via _cancel_totp_tick

    def _draw_totp_ring(self, area, cr, width, height, state):
        """Draw a ring that empties clockwise from the top as the code's window elapses.

        Both strokes use the ring's CSS colour (.totp-ring), so it follows the theme's accent."""
        frac = state.get("fraction", 1.0)
        cx, cy = width / 2, height / 2
        radius = min(width, height) / 2 - 2
        color = area.get_color()
        cr.set_line_width(2.5)
        cr.set_source_rgba(color.red, color.green, color.blue, 0.2)  # faint full-circle track
        cr.arc(cx, cy, radius, 0, 2 * math.pi)
        cr.stroke()
        cr.set_source_rgba(color.red, color.green, color.blue, 0.95)  # remaining arc
        start = -math.pi / 2
        cr.arc(cx, cy, radius, start, start + frac * 2 * math.pi)
        cr.stroke()

    def _clipboard_submit(self, fn, *args, then=None):
        """Run a clipboard helper on this window's single clipboard worker (ROLO-0046).

        The helpers can wait for seconds on a hung wl-paste, or on a program holding the Windows
        clipboard, and on the GTK main thread that froze the window. ONE worker, not a thread per call, so
        a copy and the clear that follows it can never run out of order. *then* receives the
        result back on the main thread.
        """
        future = self._clip_pool.submit(fn, *args)
        if then is not None:
            future.add_done_callback(lambda f: GLib.idle_add(then, f.result()))
        return future

    def _copy_value(self, value, label, toast=None):
        """Copy a secret to the clipboard with the auto-clear timer + toast (ROLO-0003). A
        dialog passes its own *toast*, since this window's would show underneath it."""
        # Remember what was copied whatever the delay: with clipboard_clear_seconds = 0 there is
        # no timer at all, and a lock still has to be able to wipe it (ROLO-0003). Set before
        # the copy runs, so a lock that lands mid-copy still queues the wipe behind it.
        self._cancel_clipboard_timer()
        previous, self._clipboard_pending_value = self._clipboard_pending_value, value
        self._clipboard_submit(replace_clipboard, value, previous,
                               then=lambda ok: self._after_copy(ok, value, label, toast))

    def _after_copy(self, ok, value, label, toast=None):
        toast = toast or self._toast
        if self.vault is None:
            return False  # locked while the copy ran; the lock already queued the wipe
        if not ok:
            if self._clipboard_pending_value == value:
                self._clipboard_pending_value = None
            toast(_("Clipboard not available"))
            return False
        if self._clipboard_pending_value != value:
            return False  # a later copy superseded this one
        delay = self.clipboard_clear_seconds
        if delay > 0:
            # Translators: {label} is a field's name, e.g. "Password"; "s" abbreviates "seconds".
            toast(_("Copied {label} — clipboard clears in {seconds}s").format(
                label=label, seconds=delay))
            self._cancel_clipboard_timer()  # the same value copied twice arms this twice
            self._clipboard_timer_id = GLib.timeout_add_seconds(
                delay, self._clear_clipboard_if_unchanged, value
            )
        else:
            # Translators: {label} is a field's name, e.g. "Password".
            toast(_("Copied {label}").format(label=label))
        return False

    def _make_copy_handler(self, value, label, hidden=False):
        return lambda _btn: self._with_password(lambda: self._copy_value(value, label), hidden)

    def _with_password(self, action, hidden=True):
        """Run *action*, which shows or hands out something *hidden*. Where the user wants to be
        asked (ROLO-0123), only after the master password, unless it was typed just now."""
        recent = seconds_with_sleep() - self._password_typed_at < ASK_AGAIN_AFTER_SECONDS
        if not hidden or not self.ask_again or recent:
            action()
        else:
            AskAgainDialog(self, action).present(self)

    def _clear_clipboard_if_unchanged(self, value):
        """The auto-clear timer: queue the wipe on the clipboard worker (ROLO-0003, ROLO-0046)."""
        self._clipboard_timer_id = 0  # this source removes itself via the False return below
        self._clipboard_pending_value = None
        self._clipboard_submit(clear_clipboard_if_unchanged, value)
        return False  # one-shot timeout

    def _cancel_clipboard_timer(self):
        if self._clipboard_timer_id:
            GLib.source_remove(self._clipboard_timer_id)
            self._clipboard_timer_id = 0

    def _clear_clipboard_on_lock(self):
        """A lock must not leave a copied secret on the clipboard.

        The auto-clear timer alone cannot cover this: it may still be pending, and with
        clipboard_clear_seconds = 0 -- a documented setting -- there is no timer at all, so
        without this the secret would sit there indefinitely.
        """
        pending = self._clipboard_pending_value
        self._cancel_clipboard_timer()
        if pending is not None:
            self._clear_clipboard_if_unchanged(pending)
        # The worker's thread is not a daemon, so the interpreter joins it on exit and a wipe
        # queued here still runs when this lock is really the app quitting.

    def _cancel_pending_update(self):
        """INV-15: tear down anything the update path has in flight.

        The worker thread cannot be killed, so it is told to abandon its result instead: it and
        _install_update both read _update_cancelled, and whichever reaches the staged file first
        unlinks it.
        """
        self._update_cancelled = True
        if self._silent_check_id:
            GLib.source_remove(self._silent_check_id)
            self._silent_check_id = 0
        if self._staged_update is not None:
            GLib.source_remove(self._staged_update_id)
            self._install_update(self._staged_update)  # cancelled above, so this deletes it

    # --- Opt-in signed auto-update (ROLO-0037) --------------------------------------------

    def _set_update_busy(self, busy):
        """Claim or release the single update flow (ROLO-0051), greying the menu item while it
        runs. Returns False so it can be scheduled with GLib.idle_add from a worker."""
        self._update_busy = busy
        action = self.lookup_action("check-updates")
        if action is not None:
            action.set_enabled(not busy)
        return False

    def _on_toggle_auto_updates(self, action, value):
        """Turn the automatic check on or off (INV-1). The only in-app writer of the preference."""
        enabled = bool(value.get_boolean())
        if not set_update_check_enabled(enabled):
            # ROLO-0063: the write was swallowed, so the setting did not change. Say so and
            # leave the checkbox where it was, rather than toasting a preference that the
            # next launch will not have.
            self._toast(_("Couldn't save that setting — the settings file is not writable"))
            return
        action.set_state(value)
        self._toast(
            _("Tinbox will check for updates on startup")
            if enabled
            else _("Automatic update checks turned off")
        )

    def _start_silent_update_check(self):
        """Kick off the startup check on a background thread. Returns False so the GLib
        timeout does not repeat."""

        self._silent_check_id = 0  # this source removes itself via the False return below
        if self._update_busy:
            return False
        self._set_update_busy(True)
        threading.Thread(target=self._silent_update_worker, daemon=True).start()
        return False

    def _silent_update_worker(self):
        """The unforced check. Every failure yields None and is never surfaced (INV-13) --
        this path runs without the user asking, so it must never interrupt them."""
        info = check_for_update()
        if info is not None:
            GLib.idle_add(self._offer_update, info)
        else:
            GLib.idle_add(self._set_update_busy, False)

    def _offer_update(self, info):
        """Present the offer. The update flow stays claimed until the user answers it."""
        if self._update_cancelled:
            return self._set_update_busy(False)
        UpdateDialog(self, info).present(self)
        return False

    def _on_check_updates(self, *_args):
        """The manual "Check for updates..." action (INV-6).

        An explicit click is its own consent, so this runs with force=True even when the
        preference is off. Off an unsupported build it says so rather than silently doing
        nothing (INV-2). The check runs on a background thread so a slow or hanging network
        never freezes the UI -- the same pattern the unlock path uses (INV-15).
        """
        if not is_update_supported():
            self._show_message(
                _("Updates not available"),
                _("In-app updates work only in the packaged Tinbox build. Running from source "
                "or from a distribution package, updating is handled outside the app."),
            )
            return
        if self._update_busy:
            return  # a check, an offer or a download is already running (ROLO-0051)

        self._set_update_busy(True)
        self._toast(_("Checking for updates..."))
        threading.Thread(target=self._check_updates_worker, daemon=True).start()

    def _check_updates_worker(self):
        """Background half of the manual check. Never touches GTK directly."""
        try:
            info = check_for_update(force=True)
        except UpdateError as exc:
            # INV-13: a forced failure must not read as "you're up to date".
            GLib.idle_add(self._toast,
                          _("Couldn't check for updates: {error}").format(error=exc))
            GLib.idle_add(self._set_update_busy, False)
            return
        GLib.idle_add(self._finish_check_updates, info)

    def _finish_check_updates(self, info):
        if info is None:
            self._set_update_busy(False)
            self._toast(_("Tinbox {version} is up to date").format(version=__version__))
            return
        self._offer_update(info)

    def _start_update_download(self, info):
        """Download and verify on a background thread, then install (INV-8/INV-15)."""

        self._toast(_("Downloading Tinbox {version}...").format(version=info.version))
        threading.Thread(target=self._update_worker, args=(info,), daemon=True).start()

    def _update_worker(self, info):
        try:
            staged = download_and_verify(info)
        except UpdateVerificationError:
            GLib.idle_add(
                self._show_message,
                _("Update rejected"),
                _("The signature of the downloaded update did not match, so the update was "
                "discarded and nothing was installed. Your current version is untouched."),
            )
            GLib.idle_add(self._set_update_busy, False)
            return
        except UpdateError as exc:
            GLib.idle_add(self._show_message, _("Update failed"), str(exc))
            GLib.idle_add(self._set_update_busy, False)
            return
        # INV-15: the window may have been locked or closed while this ran. Drop the download
        # rather than installing something the user is no longer consenting to.
        if self._update_cancelled:
            try:
                os.unlink(staged.path)
            except OSError:
                pass
            GLib.idle_add(self._set_update_busy, False)
            return
        GLib.idle_add(self._install_update, staged)

    def _pick_file(self, show, on_chosen, *data):
        """Open a file window with *show*, a Gtk.FileDialog's open or save. An update waits until
        it is answered: get_visible_dialog() does not see these windows."""
        self._file_work += 1

        def chosen(chooser, result, *rest):
            self._file_work -= 1
            on_chosen(chooser, result, *rest)
        show(self, None, chosen, *data)

    def _install_update(self, staged):
        """Swap and relaunch. apply_update does not return -- it replaces this process.

        Re-checks the cancel flag (INV-15): this runs from an idle callback, so the vault can
        have been locked between _update_worker's own check and this call. Installing then would
        swap the binary and relaunch underneath the unlock screen.
        """
        self._staged_update = None
        if self._update_cancelled:
            try:
                os.unlink(staged.path)
            except OSError:
                pass
            self._set_update_busy(False)
            return
        if (self.get_visible_dialog() is not None or self._file_work
                or any(export.is_alive() for export in self._exports)):
            # An editor may hold unsaved typing, which the restart would lose (ROLO-0149), and an
            # export may still be on its way to the disk.
            self._staged_update = staged
            self._staged_update_id = GLib.timeout_add_seconds(1, self._install_update, staged)
            return
        try:
            apply_update(staged, on_before_exec=self._wipe_secrets_for_update)
        except UpdateError as exc:
            self._show_message(_("Update failed"), str(exc))
            self._set_update_busy(False)

    def _wipe_secrets_for_update(self):
        """Drop the in-memory password and vault before the process is replaced.

        The relaunch exits via os._exit, so no GTK teardown or destructor runs -- anything
        that must be cleared has to be cleared here.
        """
        self._clear_clipboard_on_lock()
        self._clip_pool.shutdown(wait=True)  # each clipboard tool has its own time limit
        self.password = None
        self.vault = None
        self.salt = None
        self._key = None

    def _toast(self, msg):
        # AdwToast:use-markup defaults to TRUE, so this is a Pango markup sink and callers
        # interpolate raw field labels into it. A label of "AT&T" or "<work>" produced a parse
        # failure and a toast that rendered wrong or not at all. security-standards.md requires
        # escaping at every markup sink.
        self._toast_overlay.add_toast(
            Adw.Toast(title=GLib.markup_escape_text(str(msg)), timeout=2)
        )

    # ------------------------------------------------------------------
    # Keyboard shortcuts (ROLO-0007)
    # ------------------------------------------------------------------

    def _focus_search(self, *_args):
        self.split_view.set_show_content(False)  # on a narrow window the box is on the list
        self.search_entry.grab_focus()

    def _copy_secret(self, *_args):
        """Copy the selected entry's first sensitive field (Ctrl+Shift+C)."""
        entry = self._shortcut_entry()
        if entry is None:
            return
        field = next((f for f in entry["fields"] if f["value"] and field_is_sensitive(f)), None)
        if field is None:
            self._toast(_("No sensitive field to copy"))
            return
        self._with_password(lambda: self._copy_value(field["value"], field["label"]))

    def _shortcut_entry(self) -> dict | None:
        """The entry on show, for a shortcut that acts on it. None, after saying so, when there is
        none; None in silence under a dialog, which hides the entry and any message here."""
        if self.get_visible_dialog() is not None:
            return None
        # A search can hide the entry and still keep it as the current one.
        on_show = self.detail_stack.get_visible_child_name() == "detail"
        entry = self.vault["entries"].get(self._current_entry_id) if on_show else None
        if entry is None:
            self._toast(_("Select an entry first"))
        return entry

    def _copy_username(self, *_args):
        entry = self._shortcut_entry()
        if entry is None:
            return
        field = username_field(entry["fields"])
        if field is None:
            self._toast(_("No username to copy"))
            return
        self._with_password(lambda: self._copy_value(field["value"], field["label"]),
                            field_is_sensitive(field))

    def _copy_code(self, *_args):
        entry = self._shortcut_entry()
        if entry is None:
            return
        cfg = next(filter(None, (parse_totp_field(f["label"], f["value"])
                                 for f in entry["fields"])), None)
        if cfg is None:
            self._toast(_("No 2FA code to copy"))
            return
        code = totp_code(cfg["secret"], time.time(), cfg["digits"], cfg["period"],
                         cfg["algorithm"])
        self._copy_value(code, _("2FA code"))

    def _copy_url(self, *_args):
        entry = self._shortcut_entry()
        if entry is None:
            return
        # An address typed without https:// cannot be opened, but can still be copied.
        field = (next((f for f in entry["fields"] if web_url_of_field(f)), None)
                 or first_field_of(entry["fields"], "url"))
        if field is None:
            self._toast(_("No web address to copy"))
            return
        self._with_password(lambda: self._copy_value(field["value"], field["label"]),
                            field_is_sensitive(field))

    def _open_first_url(self, *_args):
        entry = self._shortcut_entry()
        if entry is None:
            return
        url = next(filter(None, map(web_url_of_field, entry["fields"])), None)
        if url is None:
            self._toast(_("No web address starting with http:// or https://"))
            return
        self._open_url(url)

    def _edit_current(self, *_args):
        if self._shortcut_entry() is not None:
            self._on_edit(None, self._current_entry_id)

    def _duplicate_current(self, *_args):
        if self._shortcut_entry() is not None:
            self._duplicate(self._current_entry_id)

    def _pin_current(self, *_args):
        if self._shortcut_entry() is not None:
            self._toggle_pin(self._current_entry_id)

    def _toggle_pin(self, entry_id):
        entry = self.vault["entries"][entry_id]
        set_pinned(self.vault, entry_id, not entry["pinned"])
        saved = self._save()
        self._refresh_list()
        text = _('Pinned "{name}" to the top') if entry["pinned"] else _('Unpinned "{name}"')
        if saved:
            self._toast(text.format(name=entry["name"]))

    def _duplicate(self, entry_id):
        try:
            new_id = duplicate_entry(self.vault, entry_id)
        except AttachmentTooLargeError as exc:
            self._show_message(_("The Entry Was Not Duplicated"), self._no_room_text(exc))
            return
        saved = self._save()
        self._refresh_list(select_id=new_id)
        if saved:
            self._toast(_('Added "{name}"').format(name=self.vault["entries"][new_id]["name"]))

    def _open_url(self, url, failed=_("Could not open the web address")):
        """Hand *url* to the desktop's browser (ROLO-0131), saying *failed* if that fails. One
        from an entry must have passed web_url()."""
        context = self.get_display().get_app_launch_context()
        if getattr(sys, "frozen", False):
            for var, value in env_without_bundle(os.environ, BUNDLE_DIR).items():
                if value is None:
                    context.unsetenv(var)
                else:
                    context.setenv(var, value)

        def launched(_source, result):
            try:
                Gio.AppInfo.launch_default_for_uri_finish(result)
            except GLib.Error:
                self._toast(failed)
        Gio.AppInfo.launch_default_for_uri_async(url, context, None, launched)

    def _show_shortcuts(self, *_args):
        ShortcutsDialog().present(self)

    def _update_expiry_notice(self):
        n = len(expiring_entries(self.vault, today()))
        self.expiry_label.set_text(ngettext("{n} entry has expired or soon will",
                                            "{n} entries have expired or soon will", n).format(n=n))
        self.expiry_btn.set_visible(n > 0)

    def _on_password_health(self, *_args):
        # It shows no value, but "Reused" would confirm one guessed in a new entry.
        self._with_password(lambda: PasswordHealthDialog(self).present(self))

    def _on_preferences(self, *_args):
        themes = getattr(self.get_application(), "themes", None)
        # Ctrl+comma works behind a dialog too, and a second copy would leave the first one stale.
        if themes is not None and self.get_visible_dialog() is None:
            PreferencesDialog(themes, self).present(self)

    def set_idle_lock_seconds(self, seconds: int) -> bool:
        """Change the auto-lock time now and remember it (ROLO-0130). 0 turns off the idle timer
        and the lock on sleep and screen lock. False when the config write failed."""
        self.idle_lock_seconds = seconds
        # Choosing a time is activity: the list opens in a popover, a surface of its own, so this
        # window's controllers may not have seen it, and a short time could lock straight away.
        self._bump_activity()
        self._start_idle_timer()
        self._stop_lock_signals()
        self._watch_lock_signals()
        return save_config({"idle_lock_seconds": seconds})

    def set_clipboard_clear_seconds(self, seconds: int) -> bool:
        """Change how soon a copied value is wiped, from the next copy on, and remember it
        (ROLO-0130). False when the config write failed."""
        self.clipboard_clear_seconds = seconds
        return save_config({"clipboard_clear_seconds": seconds})

    def set_ask_again(self, wanted: bool) -> bool:
        """Turn asking for the master password again on or off and remember it (ROLO-0123).
        False when the config write failed."""
        self.ask_again = wanted
        return save_config({ASK_AGAIN_KEY: wanted})

    # ------------------------------------------------------------------
    # Auto-lock (ROLO-0002)
    # ------------------------------------------------------------------

    def _on_pointer_motion(self, _controller, x, y):
        # GTK can report motion at an unchanged place when the content under a still pointer
        # is laid out again, as a 2FA countdown is every second. That is not the user.
        if (x, y) != self._pointer:
            self._pointer = (x, y)
            self._bump_activity()

    def _bump_activity(self, *_args):
        self._last_activity = GLib.get_monotonic_time()
        return False  # never swallow the event

    def _start_idle_timer(self):
        if self._idle_source_id is not None:
            GLib.source_remove(self._idle_source_id)
            self._idle_source_id = None
        if self.idle_lock_seconds <= 0:
            return
        # Check a handful of times within the window; no need to poll every second.
        interval = max(5, min(30, self.idle_lock_seconds))
        self._idle_source_id = GLib.timeout_add_seconds(interval, self._idle_check)

    def _idle_check(self):
        if self.idle_lock_seconds <= 0 or self.vault is None:
            self._idle_source_id = None
            return False
        idle_us = GLib.get_monotonic_time() - self._last_activity
        if idle_us >= self.idle_lock_seconds * 1_000_000:
            self._idle_source_id = None  # this source is removed by the False return below
            self._lock()
            return False
        return True

    # Lock on sleep and on screen lock (ROLO-0127, ROLO-0144). The idle clock cannot cover sleep:
    # it stops while a Linux computer is suspended, and a short sleep is under its limit anyway.

    def _watch_lock_signals(self):
        """Lock when the computer sleeps or its screen locks: on the desktop's signal on Linux,
        and by asking the system every few seconds everywhere."""
        self._lock_signal_cancel = Gio.Cancellable()
        self._lock_signal_subs = []
        self._lock_watch_id = 0
        if self.idle_lock_seconds <= 0:
            return
        self._slept = slept_seconds()
        self._lock_watch_id = GLib.timeout_add_seconds(LOCK_WATCH_SECONDS, self._lock_watch)
        # The signals are Linux's. Elsewhere, asking for a bus could try to start one.
        if sys.platform != "linux":
            return
        for bus in (Gio.BusType.SYSTEM, Gio.BusType.SESSION):
            Gio.bus_get(bus, self._lock_signal_cancel, self._on_bus_ready, bus)

    def _lock_watch(self):
        before, self._slept = self._slept, slept_seconds()
        if self.vault is not None and (self._slept - before > 1 or screen_is_locked()):
            self._lock_watch_id = 0  # this source is removed by the False return below
            self._lock()
            return False
        return True

    def _on_bus_ready(self, _source, result, bus):
        try:
            conn = Gio.bus_get_finish(result)
        except GLib.Error:
            return  # no such bus (the Flatpak sandbox has no system bus), or cancelled
        if self._lock_signal_cancel.is_cancelled():
            return
        conn.set_exit_on_close(False)  # GLib's default ends the app when the bus goes away
        for signal_bus, service, interface, signal in LOCK_SIGNALS:
            if signal_bus == bus:
                self._lock_signal_subs.append((conn, conn.signal_subscribe(
                    service, interface, signal, None, None, Gio.DBusSignalFlags.NONE,
                    self._on_lock_signal)))

    def _on_lock_signal(self, _conn, _sender, _path, _interface, _signal, params):
        if params.get_type_string() == "(b)" and params.unpack()[0] and self.vault is not None:
            self._lock()

    def _stop_lock_signals(self):
        self._lock_signal_cancel.cancel()
        for conn, sub in self._lock_signal_subs:
            conn.signal_unsubscribe(sub)
        self._lock_signal_subs = []
        if self._lock_watch_id:
            GLib.source_remove(self._lock_watch_id)
            self._lock_watch_id = 0

    def _lock(self, *_args):
        """Discard the decrypted vault + master password and return to the unlock screen."""
        # Closing the "vault changed elsewhere" question below answers it "reload", which locks.
        if self._locking:
            return
        self._locking = True
        if self._idle_source_id is not None:
            GLib.source_remove(self._idle_source_id)
            self._idle_source_id = None
        self._cancel_search_debounce()
        self._cancel_pending_update()
        self._clear_clipboard_on_lock()
        # With an AdwDialog open, Gtk.Window.close() closes the DIALOG and leaves the window up
        # (measured on libadwaita 1.9). So an idle lock that fired while an editor was open left
        # the entry list on screen behind the unlock dialog, and never released the vault lock.
        # force_close skips an editor's unsaved-changes prompt, which is right for a lock.
        while (dialog := self.get_visible_dialog()) is not None:
            dialog.force_close()
            if self.get_visible_dialog() is dialog:
                break
        # libadwaita 1.5 ignores force_close on a dialog it has not drawn yet (one just opened, or
        # in a hidden window), so asking again here would never end. Run its own wipe instead.
        stuck = list(self.get_dialogs())
        for dialog in stuck:
            dialog.emit("closed")
        # Drop the rendered entry as well: detail_box holds the last-viewed values as label text
        # and one copy closure per field, so clearing self.vault alone leaves them reachable.
        save_config({LAST_ENTRY_KEY: self._current_entry_id})  # ROLO-0026
        clear_container(self.detail_box)
        self._rebuilding = True  # losing the selected row is not the user choosing none
        self._clear_rows()  # the entry names
        self.detail_stack.set_visible_child_name("empty")
        self._current_entry_id = None
        self._drop_undo()
        # Wipe secrets from memory before showing the lock screen. Every mutation saves via
        # _save(), which now surfaces a write failure rather than letting it escape -- so
        # anything still unsaved at this point has already been reported to the user.
        self.vault = None
        self.salt = None
        self.password = None
        self._key = None
        if self._vault_lock is not None:
            self._vault_lock.release()  # before the unlock screen can try to take it again
        app, path = self.app_ref, self.vault_path
        if stuck:  # close() would only ask the dialog again
            self._on_close_request()
            self.destroy()
        else:
            self.close()
        UnlockDialog(app, path, is_new=False).present()

    def _on_toggle_reveal(self, btn, entry_id):
        def toggle():
            self._revealed = not self._revealed
            self._show_detail(entry_id)
            # The rebuild took the focused button with it; without this, focus falls to the
            # entry's selectable name and selects its text.
            self._reveal_btn.grab_focus()
        self._with_password(toggle, not self._revealed)

    # ------------------------------------------------------------------
    # Delete
    # ------------------------------------------------------------------

    def _on_delete(self, btn, entry_id):
        entry = self.vault["entries"][entry_id]
        self._confirm_destructive(_("Delete entry?"),
                                  _('"{name}" will move to the recycle bin.').format(
                                      name=entry["name"]),
                                  "delete", _("Delete"), self._on_delete_response, entry_id)

    def _confirm_destructive(self, heading, body, action, action_label, on_response, *payload):
        """Ask before an action that cannot be undone. *on_response* gets (dialog, response,
        *payload), where response is "cancel" or *action*, an untranslated id: *action_label*
        is translated, so it cannot be the id. Cancel is the default and the close response,
        so Escape or Enter never goes ahead."""
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response(action, action_label)
        dialog.set_response_appearance(action, Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", on_response, *payload)
        dialog.present(self)

    def _on_bulk_delete(self, _btn):
        ids = self._selected_entry_ids()
        if len(ids) < 2:
            return
        # Translators: one entry's name inside a list of names, quoted.
        names = [_('"{name}"').format(name=self.vault["entries"][eid]["name"]) for eid in ids]
        # Translators: the separator between names in a list, e.g. '"A", "B", "C"'.
        shown = _(", ").join(names[:3])
        if len(names) > 3:
            # Translators: {names} is three quoted entry names; {n} is how many more there are.
            shown = ngettext("{names} and {n} more", "{names} and {n} more",
                             len(names) - 3).format(names=shown, n=len(names) - 3)
        self._confirm_destructive(
            ngettext("Delete {n} entry?", "Delete {n} entries?", len(ids)).format(n=len(ids)),
            # Translators: {names} is a list of quoted entry names.
            _("{names} will move to the recycle bin.").format(names=shown),
            "delete", _("Delete"), self._on_bulk_delete_response, ids)

    def _on_bulk_delete_response(self, dialog, response, entry_ids):
        if response != "delete" or self.vault is None:
            return
        moved = trash_entries(self.vault, entry_ids)
        saved = self._save()
        self._current_entry_id = None
        self.detail_stack.set_visible_child_name("empty")
        self._refresh_list()
        if saved:
            self._toast_undo(ngettext("{n} entry deleted", "{n} entries deleted",
                                      len(moved)).format(n=len(moved)), self.vault, moved)

    def _on_bulk_move(self, btn):
        ids = self._selected_entry_ids()
        if len(ids) < 2:
            return
        self._category_menu(btn, None, lambda cat: self._bulk_move_to(ids, cat)).popup()

    def _bulk_move_to(self, entry_ids, category):
        n = self._move_entries_to_category(entry_ids, category)
        if n:
            self._say_moved(n, category)

    def _say_moved(self, n, category):
        self._toast(ngettext("Moved {n} entry to {category}", "Moved {n} entries to {category}",
                             n).format(n=n, category=category or _("Uncategorised")))

    def _on_delete_response(self, dialog, response, entry_id):
        if response == "delete":
            moved = trash_entries(self.vault, [entry_id])
            saved = self._save()
            self._current_entry_id = None
            self.detail_stack.set_visible_child_name("empty")
            self._refresh_list()
            if saved:
                self._toast_undo(_("Entry deleted"), self.vault, moved)

    def _drop_undo(self):
        """Dismiss a pending Undo toast and drop it: its closure holds the vault, which a lock
        or a restore must not leave reachable (ROLO-0013). Every pending one: a second delete
        inside the toast's lifetime queues a second toast behind the first."""
        for toast in list(getattr(self, "_undo_toasts", [])):   # dismissing edits the list
            toast.dismiss()
        self._undo_toasts = []
        self._last_undo_toast = None

    def _toast_undo(self, message, vault, entry_ids):
        """Report a delete with an Undo button that takes *entry_ids* back out of *vault*'s bin."""
        toast = show_undo_toast(
            self._toast_overlay, message, lambda: self._undo_delete(vault, entry_ids))
        self._undo_toasts = [*getattr(self, "_undo_toasts", []), toast]
        toast.connect("dismissed", lambda t: self._undo_toasts.remove(t)
                      if t in self._undo_toasts else None)
        self._last_undo_toast = toast

    def _undo_delete(self, vault, entry_ids):
        """Undo only into the vault the entries left: after a lock or a restore, self.vault is
        another object (or None), and restoring there would act on the wrong vault (ROLO-0013)."""
        if self.vault is not vault:
            return
        n = restore_from_trash(vault, entry_ids)
        if not n:   # the bin window already restored or purged them
            return
        saved = self._save()
        self._refresh_list()
        if saved:
            self._toast(ngettext("{n} entry restored", "{n} entries restored", n).format(n=n))

    # ------------------------------------------------------------------
    # Add entry dialog
    # ------------------------------------------------------------------

    def _on_add(self, *_args):
        dialog = AddEditDialog(self, _("Add Entry"))
        dialog.present(self)

    def _finish_add(self, name, fields, notes, category="", expires="", tags=()):
        eid = add_entry(self.vault, name, fields, notes, category=category, expires=expires,
                        tags=tags)
        saved = self._save()
        self._refresh_list(select_id=eid)
        if saved:
            self._toast(_('Added "{name}"').format(name=name))

    # ------------------------------------------------------------------
    # Edit entry dialog
    # ------------------------------------------------------------------

    def _on_edit(self, btn, entry_id):
        entry = self.vault["entries"][entry_id]
        # The editor can show every hidden value.
        self._with_password(lambda: AddEditDialog(
            self, _("Edit Entry"), entry_id=entry_id, entry=entry).present(self))

    def _finish_edit(self, entry_id, name, fields, notes, category="", expires="", tags=()):
        update_entry(self.vault, entry_id, name=name, fields=fields, notes=notes,
                     category=category, expires=expires, tags=list(tags))
        saved = self._save()
        self._refresh_list(select_id=entry_id)
        self._show_detail(entry_id)
        if saved:
            self._toast(_("Entry updated"))

    def _on_history(self, _btn, entry_id):
        self._with_password(lambda: HistoryDialog(self, entry_id).present(self))

    # ------------------------------------------------------------------
    # Import
    # ------------------------------------------------------------------

    def _on_import(self, *_args):
        chooser = make_file_dialog(_("Import from text file"), _("Text files"), mime_type="text/plain")

        # Start the picker in the user's home directory
        home = GLib.get_home_dir()
        if home:
            chooser.set_initial_folder(Gio.File.new_for_path(home))

        self._pick_file(chooser.open, self._on_import_file_chosen)

    def _on_import_file_chosen(self, chooser, result):
        try:
            gfile = chooser.open_finish(result)
        except GLib.Error:
            return
        filepath = gfile.get_path()
        if not filepath:
            return

        if self.vault is None:
            return  # the idle lock fired while the file dialog held the input grab

        try:
            self._note_import_source(filepath)
            parsed = parse_text_file(filepath)
        except (OSError, UnicodeDecodeError, ValueError) as e:
            self._show_message(_("Import Error"), str(e))
            return

        if self._import_count_refused(len(parsed)):
            return

        # Show preview dialog
        dialog = ImportPreviewDialog(self, parsed, filepath)
        dialog.present(self)

    def _import_count_refused(self, count):
        """Say so and return True when a file holds no entries, or more than the preview builds
        in one go. Runs before any dialog is built, for the text and the CSV import alike."""
        if not count:
            self._show_message(_("Import"), _("No entries found in file."))
            return True
        if count > MAX_IMPORT_ENTRIES:
            # The preview builds one row per entry up front, so an enormous file froze the UI in
            # its constructor (ROLO-0070).
            self._show_message(
                _("Import"),
                _("That file holds {count} entries. Import at most {limit} at a time — split "
                  "the file and import each part.").format(count=count, limit=MAX_IMPORT_ENTRIES),
            )
            return True
        return False

    def _on_import_csv(self, *_args):
        chooser = make_file_dialog(_("Import from CSV file"), _("CSV files"), pattern="*.csv")
        home = GLib.get_home_dir()
        if home:
            chooser.set_initial_folder(Gio.File.new_for_path(home))
        self._pick_file(chooser.open, self._on_import_csv_file_chosen)

    def _on_import_csv_file_chosen(self, chooser, result):
        try:
            gfile = chooser.open_finish(result)
        except GLib.Error:
            return
        filepath = gfile.get_path()
        if not filepath or self.vault is None:
            return  # no local path, or the idle lock fired while the dialog was open

        try:
            self._note_import_source(filepath)
            header, rows = read_csv_file(filepath)
        except (OSError, UnicodeDecodeError, ValueError) as e:
            self._show_message(_("Import Error"), str(e))
            return
        if self._import_count_refused(len(rows)):  # one row is one entry
            return

        fmt = detect_csv_format(header)
        if fmt is None:
            CsvMappingDialog(self, header, rows, filepath).present(self)
            return
        ImportPreviewDialog(self, csv_rows_to_entries(fmt, header, rows), filepath).present(self)

    def _finish_import(self, parsed, category=""):
        """Add the entries; whether they were saved."""
        if self.vault is None:
            return False  # locked while the preview dialog was open
        if category and category not in self.vault["categories"]:
            category = ""  # deleted while the preview was open; None (from the file) passes
        # The preview hands over exactly the rows the user ticked, duplicates included, so
        # nothing is skipped here: a ticked row that did not import was ROLO-0047.
        imported, _skipped = import_entries(self.vault, parsed, skip_duplicates=False,
                                            category=category)
        saved = self._save()
        self._refresh_list()
        if saved:
            self._toast(ngettext("Imported {n} entry.", "Imported {n} entries.",
                                 imported).format(n=imported))
        return saved

    def _note_import_source(self, path):
        """Remember which file, in which state, is about to be read: only that may be deleted."""
        real = os.path.realpath(path)  # the file itself, not a link to it
        self._import_source = (real, vault_fingerprint(real))

    def _offer_to_delete(self, left_out, skipped_columns):
        """After an import, offer to delete its file: it holds every password in plain text
        (ROLO-0137). *left_out* is how many of its entries the user did not tick, and
        *skipped_columns* how many of a CSV's columns they chose not to import."""
        path, seen = self._import_source
        body = _("“{filename}” is not protected: anyone who can open it can read the passwords in "
                 "it. To check your imported entries first, choose Cancel and delete the file "
                 "yourself later.").format(filename=GLib.filename_display_basename(path))
        if left_out:
            body += "\n\n" + ngettext("{n} entry in it was not imported.",
                                      "{n} entries in it were not imported.",
                                      left_out).format(n=left_out)
        if skipped_columns:
            body += "\n\n" + ngettext("{n} column in it was not imported.",
                                      "{n} columns in it were not imported.",
                                      skipped_columns).format(n=skipped_columns)
        body += "\n\n" + _("Copies can remain in your backups, and traces on the drive.")
        self._confirm_destructive(_("Delete the Imported File?"), body, "delete",
                                  _("Delete File"), self._on_delete_imported, path, seen)

    def _on_delete_imported(self, _dialog, response, path, seen):
        if response != "delete":
            return
        problem = None
        try:
            if vault_fingerprint(path) == seen:
                os.remove(path)
            else:
                problem = (_("It has changed since it was imported.") if os.path.exists(path)
                           else _("It is no longer there."))
        except OSError as exc:
            problem = exc.strerror or str(exc)
        if problem:
            self._show_message(_("The File Was Not Deleted"), problem)
        else:
            self._toast(_("Imported file deleted"))

    # ------------------------------------------------------------------
    # Backup (encrypted copy)
    # ------------------------------------------------------------------

    def _on_backup(self, *_args):
        # Save latest state first. A failed save has already said why; backing up the older
        # file on disk would then quietly miss the change the user just made.
        if not self._save():
            return

        save_dialog = Gtk.FileDialog()
        save_dialog.set_title(_("Backup vault to..."))
        default_name = f"contacts_backup_{datetime.now().astimezone().strftime('%Y%m%d_%H%M%S')}.vault"
        save_dialog.set_initial_name(default_name)
        self._pick_file(save_dialog.save, self._on_backup_file_chosen)

    def _on_backup_file_chosen(self, chooser, result):
        try:
            gfile = chooser.save_finish(result)
        except GLib.Error:
            return
        filepath = self._path_to_write(gfile)
        if not filepath:
            return
        # write_private_file rather than copy2 + chmod: copyfile creates the destination through
        # open(dst, 'wb'), i.e. 0644 under the usual umask, and writes the whole ciphertext
        # before chmod narrows it -- a real window for a local reader, against
        # security-standards.md's "created 0600". It also truncates the destination first, so an
        # interrupted backup over a previous good one destroyed it; write_private_file stages a
        # temp and os.replace()s, so the old backup survives a failure intact.
        try:
            with open(self.vault_path, "rb") as fp:
                blob = fp.read()
            write_private_file(filepath, blob)
            self._toast(_("Vault backed up"))
        except OSError as e:
            self._show_message(_("Backup Error"), str(e))

    # ------------------------------------------------------------------
    # Restore (from encrypted backup)
    # ------------------------------------------------------------------

    def _on_restore(self, *_args):
        self._confirm_destructive(
            _("Restore from backup"),
            _("This will replace all current entries with the backup contents. You will need to "
            "enter the backup's master password."),
            "restore", _("Restore"), self._on_restore_confirmed,
        )

    def _on_restore_confirmed(self, dialog, response):
        if response == "restore":
            self._choose_backup(dialog_class=RestorePasswordDialog)

    def _choose_backup(self, *_args, dialog_class=None):
        """Pick a backup file, then ask for its password: to check that it opens (ROLO-0136),
        or in the *dialog_class* given."""
        chooser = make_file_dialog(_("Select vault backup"), _("Vault files"), pattern="*.vault")
        auto = os.path.join(os.path.dirname(os.path.abspath(self.vault_path)), AUTO_BACKUP_DIR)
        if os.path.isdir(auto):
            chooser.set_initial_folder(Gio.File.new_for_path(auto))
        self._pick_file(chooser.open, self._on_backup_chosen, dialog_class or CheckBackupDialog)

    def _on_backup_chosen(self, chooser, result, dialog_class):
        try:
            gfile = chooser.open_finish(result)
        except GLib.Error:
            return
        filepath = self._local_path(gfile)
        if not filepath:
            return
        if self.vault is None:
            return  # the idle lock fired while the file dialog held the input grab
        # Prompt for the backup's master password
        self._restore_path = filepath
        dialog_class(self).present(self)

    def _finish_restore(self, vault, salt, password, key):
        if self.vault is None:
            return  # the vault was locked while the file dialog was open
        # Write first, adopt second -- the same ordering as the password change and for the same
        # reason: a failed write would leave the session holding the backup's credentials while
        # contacts.vault still held the original, and the next edit's save would then overwrite
        # the original with a restore the user had been told did not happen.
        try:
            self._write_vault(vault, key, salt, backup_first=True)
        except (OSError, VaultChangedError) as err:
            exc = (
                _("the vault file was changed elsewhere since you unlocked it")
                if isinstance(err, VaultChangedError) else err
            )
            self._show_message(
                _("Restore Failed"),
                _("The backup could not be written to the vault, so nothing changed: "
                  "{error}").format(error=exc),
            )
            return
        self.vault = vault
        self.salt = salt
        self.password = password
        self._key = key
        self._drop_undo()
        self._current_entry_id = None
        self._cancel_totp_tick()
        clear_container(self.detail_box)  # it still holds the replaced vault's values
        self.detail_stack.set_visible_child_name("empty")
        self._refresh_list()
        count = len(self.vault["entries"])
        self._toast(ngettext("Restored {n} entry from backup", "Restored {n} entries from backup",
                             count).format(n=count))

    # ------------------------------------------------------------------
    # Export (decrypted plaintext)
    # ------------------------------------------------------------------

    def _on_export(self, *_args):
        self._with_password(lambda: self._confirm_destructive(
            _("Export decrypted backup"),
            _("This will export all entries in plaintext. Continue?")
            + "\n\n" + _PLAIN_EXPORT_LEAVES_OUT
            + "\n\n" + _("Delete the file once you no longer need it."),
            "export", _("Export"), self._on_export_confirmed, "txt", self._on_export_file_chosen))

    def _on_export_vault(self, *_args):
        self._with_password(lambda: ExportPasswordDialog(self).present(self))

    def _choose_export_vault_file(self, password):
        stamp = datetime.now().astimezone().strftime('%Y%m%d_%H%M%S')
        save_dialog = Gtk.FileDialog(title=_("Export to file"),
                                     initial_name=f"tinbox_export_{stamp}.vault")
        self._pick_file(save_dialog.save, self._on_export_vault_file_chosen, password)

    def _on_export_vault_file_chosen(self, chooser, result, password):
        filepath = self._export_path(chooser, result)
        if filepath:
            # Off the main thread: deriving the key takes about a second.
            # Not a daemon: quitting now waits for the file instead of dropping it.
            export = threading.Thread(target=self._write_export_vault,
                                      args=(export_vault(self.vault), password, filepath))
            self.app_ref.hold()
            try:
                export.start()
            except RuntimeError:
                self.app_ref.release()
                raise
            MainWindow._exports = [e for e in self._exports if e.is_alive()] + [export]

    def _write_export_vault(self, content, password, filepath):
        try:
            save_vault(content, password, os.urandom(16), filepath)
        except Exception as exc:  # noqa: BLE001 - a thread's escape would leave no word at all
            GLib.idle_add(self._export_vault_done, str(exc))
            return
        GLib.idle_add(self._export_vault_done, "")

    def _export_vault_done(self, problem):
        deferred = False
        try:
            open_here = self.vault is not None  # locking and closing both clear it
            if problem:
                parent = self if open_here else None
                if parent is None and (app := Gio.Application.get_default()) is not None:
                    parent = app.get_active_window()
                if parent is None:
                    self._show_message(_("Export Error"), problem,
                                       on_closed=lambda _dialog: self.app_ref.release())
                    deferred = True
                else:
                    self._show_message(_("Export Error"), problem, parent)
            elif open_here:
                self._toast(_("Exported. Open the file with “Restore vault from backup”."))
        finally:
            if not deferred:
                self.app_ref.release()

    def _on_emergency_sheet(self, *_args):
        save_dialog = Gtk.FileDialog(title=_("Save the emergency sheet, then print it"),
                                     initial_name="tinbox-emergency-sheet.html")
        self._pick_file(save_dialog.save, self._on_emergency_sheet_file_chosen)

    def _on_emergency_sheet_file_chosen(self, chooser, result):
        filepath = self._export_path(chooser, result)
        if not filepath:
            return
        page = emergency_sheet(self.vault_path, datetime.now().astimezone())
        try:
            # "replace": a folder name on Linux need not be valid UTF-8.
            write_private_file(filepath, page.encode("utf-8", "replace"))
        except OSError as exc:
            self._show_message(_("The Sheet Was Not Saved"), str(exc))
            return
        self._toast(_("Print the sheet from the browser that opens"))
        self._open_url(GLib.filename_to_uri(os.path.abspath(filepath)),
                       _("The sheet is saved, but it could not be opened"))

    def _on_export_csv(self, *_args):
        if csv_export_exceeds_import_limits(self.vault):
            body = _("This will export all entries to an unencrypted CSV file. Anyone who can "
                     "read the file can read every password. The file will be too large for "
                     "Tinbox to import in one go (the limits are {limit} entries and 10 MB). "
                     "Continue?").format(limit=MAX_IMPORT_ENTRIES)
        else:
            body = _("This will export all entries to an unencrypted CSV file. Anyone who can "
                     "read the file can read every password. Continue?")
        body += "\n\n" + _PLAIN_EXPORT_LEAVES_OUT
        body += "\n\n" + _("Delete the file once you no longer need it.")
        self._with_password(lambda: self._confirm_destructive(
            _("Export as CSV"), body, "export", _("Export"),
            self._on_export_confirmed, "csv", self._on_export_csv_file_chosen))

    def _on_export_confirmed(self, dialog, response, extension, on_chosen):
        if response != "export":
            return

        save_dialog = Gtk.FileDialog()
        save_dialog.set_title(_("Export to file"))
        stamp = datetime.now().astimezone().strftime('%Y%m%d_%H%M%S')
        save_dialog.set_initial_name(f"rolodex_export_{stamp}.{extension}")
        self._pick_file(save_dialog.save, on_chosen)

    def _export_path(self, chooser, result):
        """The path the save dialog chose, or None when it was cancelled, had no local path
        (the user is told), or the idle lock fired while the file dialog held the input grab."""
        try:
            gfile = chooser.save_finish(result)
        except GLib.Error:
            return None
        return self._path_to_write(gfile) if self.vault is not None else None

    def _local_path(self, gfile) -> str | None:
        """The file's path, or None after saying that Tinbox cannot reach it: a phone or a
        server opened in the file manager may have none."""
        path = gfile.get_path()
        if not path:
            self._show_message(_("Choose Another Folder"), _(
                "Tinbox can only use a folder on this computer. Nothing was read or written."))
        return path

    def _path_to_write(self, gfile) -> str | None:
        """_local_path, or None after refusing the vault in use: an export would replace it
        with plain text."""
        path = self._local_path(gfile)
        if path and os.path.realpath(path) == os.path.realpath(self.vault_path):
            self._show_message(_("Choose Another File"),
                               _("That file is the vault you have open. Nothing was written."))
            return None
        return path

    def _write_export(self, filepath, content, count):
        try:
            write_private_file(filepath, content.encode("utf-8"))
        except OSError as e:
            # Uncaught, this escaped into the GTK callback: no file and no message.
            self._show_message(_("Export Error"), str(e))
            return
        self._toast(ngettext("Exported {n} entry", "Exported {n} entries", count).format(n=count))

    def _on_export_csv_file_chosen(self, chooser, result):
        filepath = self._export_path(chooser, result)
        if filepath:
            self._write_export(filepath, export_csv(self.vault), len(self.vault["entries"]))

    def _on_export_file_chosen(self, chooser, result):
        filepath = self._export_path(chooser, result)
        if not filepath:
            return

        entries = list_entries(self.vault)
        lines = []
        for eid, entry in entries:
            lines.append(entry["name"])
            if entry.get("category"):
                lines.append(f"  {_('Category')}: {entry['category']}")
            max_label = max((len(f["label"]) for f in entry["fields"]), default=0)
            for field in entry["fields"]:
                label = field["label"].ljust(max_label)
                lines.append(f"  {label}  {field['value']}")
            if entry.get("notes"):
                lines.append(f"  {_('Notes')}: {entry['notes']}")
            lines.append("")

        self._write_export(filepath, "\n".join(lines), len(entries))

    # ------------------------------------------------------------------
    # Change password
    # ------------------------------------------------------------------

    def _on_change_password(self, *_args):
        dialog = ChangePasswordDialog(self)
        dialog.present(self)

    def _finish_change_password(self, new_pw):
        """Rotate the salt and re-encrypt under the new password (INV-11).

        The write comes FIRST and the session state is adopted only once it has landed. The
        other order rotated self.password and self.salt unconditionally, so a failed write left
        the session holding credentials the on-disk vault did not use: the change looked like it
        had not taken, and the next successful save from any edit then silently re-encrypted the
        vault under a password the user may never have written down. There is no recovery path.
        """
        new_salt = os.urandom(16)
        new_key = derive_key(new_pw, new_salt)
        try:
            self._write_vault(self.vault, new_key, new_salt, backup_first=True)
        except (OSError, VaultChangedError) as err:
            exc = (
                _("the vault file was changed elsewhere since you unlocked it")
                if isinstance(err, VaultChangedError) else err
            )
            self._show_message(
                _("Password Not Changed"),
                _("The vault could not be written, so your master password is unchanged: "
                  "{error}").format(error=exc),
            )
            return
        self.password = new_pw
        self.salt = new_salt
        self._key = new_key
        folder = os.path.join(os.path.dirname(os.path.abspath(self.vault_path)), AUTO_BACKUP_DIR)
        try:
            has_copies = bool(os.listdir(folder))
        except FileNotFoundError:
            has_copies = False
        except OSError:
            has_copies = True  # cannot tell, so warn
        if has_copies:
            # A user changing a leaked password must know these still open with it (ROLO-0115).
            self._show_message(_("Master Password Changed"), _(
                "Automatic backups made before the change still open with the old password. "
                "To remove them, delete the auto-backups folder beside your vault."))
        else:
            self._toast(_("Master password changed"))

    # ------------------------------------------------------------------
    # Category management
    # ------------------------------------------------------------------

    def _on_manage_categories(self, *_args):
        dialog = ManageCategoriesDialog(self)
        dialog.present(self)

    def _on_recycle_bin(self, *_args):
        RecycleBinDialog(self).present(self)

    def _move_entry_to_category(self, entry_id, category):
        """Move an entry to a category ('' = Uncategorised). Saves vault."""
        if self._move_entries_to_category([entry_id], category) and (
                self.vault["entries"][entry_id]["pinned"]):
            self._say_moved(1, category)  # a pinned row stays at the top, so nothing shows it

    def _move_entries_to_category(self, entry_ids, category):
        """Move entries to a category with one save, returning how many moved and were saved
        (ROLO-0025). One already there is left alone: a move sets its edited time."""
        moved = [eid for eid in entry_ids if eid in self.vault["entries"]
                 and self.vault["entries"][eid]["category"] != category]
        if not moved:
            return 0
        stamp = now_iso()
        for eid in moved:
            self.vault["entries"][eid]["category"] = category
            self.vault["entries"][eid]["modified"] = stamp
        saved = self._save()
        self._refresh_list()
        if self._current_entry_id in moved:
            self._show_detail(self._current_entry_id)
        return len(moved) if saved else 0

    def _move_entry_to_category_idle(self, entry_id, category):
        if self.vault is not None:  # locked between the drop and this callback
            self._move_entry_to_category(entry_id, category)
        return False

    def _attach_entry_context_menu(self, entry_row):
        """Attach a right-click menu, Duplicate and "Move to...", to an EntryRow."""
        gesture = Gtk.GestureClick(button=3)
        gesture.connect("pressed", self._on_entry_right_click, entry_row)
        entry_row.add_controller(gesture)

    def _on_entry_right_click(self, gesture, n_press, x, y, entry_row):
        entry = self.vault["entries"].get(entry_row.entry_id)
        if not entry:
            return
        popover = self._category_menu(
            entry_row, entry_category(self.vault, entry),
            lambda cat: self._move_entry_to_category(entry_row.entry_id, cat),
            actions=[(_("Unpin") if entry["pinned"] else _("Pin to top"), self._toggle_pin),
                     (_("Duplicate"), self._duplicate)])
        rect = Gdk.Rectangle()
        rect.x = int(x)
        rect.y = int(y)
        rect.width = 1
        rect.height = 1
        popover.set_pointing_to(rect)
        popover.set_has_arrow(False)
        # Also unparent if the row is disposed first: _refresh_list() can rebuild the sidebar
        # from another source (the idle lock, the search debounce) while this menu is open,
        # destroying the parent row out from under a live popover child.
        entry_row.connect("destroy", lambda _r, p=popover: p.unparent() if p.get_parent() else None)
        popover.popup()

    def _category_menu(self, parent, current_cat, on_pick, actions=()):
        """A "Move to..." popover on *parent* listing Uncategorised and every category except
        *current_cat* (None lists them all). Picking one closes it and calls on_pick(category).
        *actions*, (label, function of the row's entry id) pairs, come first, and are all a vault
        with no categories gets. With them, *parent* is an EntryRow."""
        popover = Gtk.Popover()
        popover.set_parent(parent)

        def closed(_popover):
            popover.unparent()
            # Its buttons hold it and the row: another ring Python cannot see (_clear_rows).
            GLib.idle_add(popover.set_child, None)
        popover.connect("closed", closed)
        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        popover.set_child(vbox)

        def act(_btn, action):
            popover.popdown()
            action(parent.entry_id)
        for label, action in actions:
            btn = Gtk.Button(label=label)
            btn.add_css_class("flat")
            btn.connect("clicked", act, action)
            vbox.append(btn)
        if actions:
            if not self.vault["categories"]:
                return popover
            vbox.append(Gtk.Separator())
        header = Gtk.Label(label=_("Move to..."), xalign=0)
        header.add_css_class("heading")
        header.set_margin_top(6)
        header.set_margin_bottom(4)
        header.set_margin_start(8)
        header.set_margin_end(8)
        vbox.append(header)
        vbox.append(Gtk.Separator())

        def make_handler(cat):
            def handler(_btn):
                popover.popdown()
                on_pick(cat)
            return handler

        places = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        vbox.append(Gtk.ScrolledWindow(child=places, hscrollbar_policy=Gtk.PolicyType.NEVER,
                                       propagate_natural_height=True, max_content_height=400))
        for cat, label in [("", _("Uncategorised"))] + [(c, c) for c in self.vault["categories"]]:
            if cat != current_cat:
                btn = Gtk.Button(label=label)
                btn.add_css_class("flat")
                btn.connect("clicked", make_handler(cat))
                places.append(btn)
        return popover

    # ------------------------------------------------------------------
    # Utility
    # ------------------------------------------------------------------

    def _show_message(self, title, body, parent=None, *, on_closed=None):
        d = Adw.AlertDialog(heading=title, body=body)
        d.add_response("ok", _("OK"))
        d.present(parent if on_closed is not None else parent or self)
        if on_closed is not None:
            d.connect("closed", on_closed)


# --------------------------------------------------------------------------
# Add/Edit entry dialog
# --------------------------------------------------------------------------


class FieldRow(Gtk.ListBoxRow):
    """A single draggable field row inside the Add/Edit dialog."""

    def __init__(self, dialog, label="", value="", sensitive=None):
        super().__init__()
        self.dialog = dialog

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(4)
        box.set_margin_end(4)

        # Drag handle
        handle = Gtk.Image(gicon=DRAG_HANDLE_ICON)
        handle.add_css_class("dim-label")
        handle.set_tooltip_text(_("Drag to reorder, or Ctrl+Up / Ctrl+Down"))
        box.append(handle)

        # A placeholder is not a name: once the box has text a screen reader has nothing to
        # say what the box is for (ROLO-0017).
        self.label_entry = a11y_label(
            Gtk.Entry(placeholder_text=_("Label"), text=label, hexpand=True), _("Field label"))
        self.label_entry.set_size_request(110, -1)
        # The two boxes and the controls: one line, or three in a narrow dialog (set_narrow).
        self._parts = Gtk.Box(spacing=6, hexpand=True)
        self._controls = controls = Gtk.Box(spacing=6)
        self._parts.append(self.label_entry)

        self.value_entry = keep_digit_order(a11y_label(
            Gtk.Entry(placeholder_text=_("Value"), text=value, hexpand=True), _("Field value")))
        self.value_entry.set_size_request(160, -1)
        # A Gtk.Entry keeps 65,534 characters at most. The rest must survive an edit of the
        # entry, so a longer value is shown cut, cannot be typed in, and is saved as it was.
        self._stored = value
        self._loaded = self.value_entry.get_text()
        if self._loaded != value:
            self.value_entry.set_editable(False)
            self.value_entry.set_tooltip_text(_("Too long to edit here. It is kept as it is."))
        self._parts.append(self.value_entry)
        self._parts.append(controls)
        box.append(self._parts)

        # Peek toggle (ROLO-0021): a real button beside the value box, not an entry icon,
        # which GTK gives no accessible name or keyboard focus (ROLO-0091).
        self.peek_btn = Gtk.Button()
        self.peek_btn.add_css_class("flat")
        self.peek_btn.connect("clicked", self._on_peek_clicked)
        controls.append(self.peek_btn)

        # Latches once the user toggles "Hide" by hand, after which the label no longer drives
        # sensitivity (see on_label_changed). A stored choice the label does not imply was made
        # by hand too.
        self._sens_user_set = sensitive is not None and sensitive != is_sensitive_label(label)

        if sensitive is None:
            sensitive = is_sensitive_label(label)

        # Password generator (ROLO-0004): only offered on sensitive fields, since generating a
        # strong secret only makes sense for passwords/keys.
        self.gen_btn = a11y_label(Gtk.MenuButton(icon_name="view-refresh-symbolic",
                                                 tooltip_text=_("Generate a strong password")),
                                  _("Generate a strong password"))
        self.gen_btn.add_css_class("flat")
        self.gen_btn.set_popover(self._build_generator_popover())
        self.gen_btn.set_visible(sensitive)
        controls.append(self.gen_btn)

        self.sens_check = Gtk.CheckButton(label=_("Hide"), active=sensitive)
        controls.append(self.sens_check)

        # Strength meter (ROLO-0113), under the row: a bar and the rating's name, so the rating
        # never rests on colour alone. Shown only for a secret with a value to rate.
        self.strength_bar = a11y_label(Gtk.LevelBar(min_value=0, max_value=4,
                                                    mode=Gtk.LevelBarMode.DISCRETE),
                                       _("Password strength"))
        for name in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, Gtk.LEVEL_BAR_OFFSET_FULL):
            self.strength_bar.remove_offset_value(name)
        # A block takes the class of the first offset at or above the value: Weak is "low",
        # Fair and Good "high", Strong "full".
        self.strength_bar.add_offset_value(Gtk.LEVEL_BAR_OFFSET_LOW, 1)
        self.strength_bar.add_offset_value(Gtk.LEVEL_BAR_OFFSET_HIGH, 3)
        self.strength_bar.add_offset_value(Gtk.LEVEL_BAR_OFFSET_FULL, 4)
        self.strength_bar.set_size_request(120, -1)
        self.strength_bar.set_valign(Gtk.Align.CENTER)
        self.strength_label = Gtk.Label(xalign=0)
        self.strength_label.add_css_class("caption")
        self.strength_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.strength_box.set_margin_start(28)
        self.strength_box.set_margin_bottom(6)
        self.strength_box.append(self.strength_bar)
        self.strength_box.append(self.strength_label)
        self.value_entry.connect("changed", self._update_strength)
        self.label_entry.connect("changed", self._update_strength)

        # Sensitive values render masked; the peek button reveals/hides them while editing.
        # The peek is view-only — it never changes the "Hide" flag that decides how the field
        # is stored.
        self._peek = False
        self._update_value_visibility()

        # The "Hide" checkbox decides whether the value is a secret. Toggling it resets any
        # peek and shows/hides the generator button (generating only makes sense for secrets).
        def on_sens_toggled(check):
            # The user has now decided this field's sensitivity by hand; stop re-deriving it
            # from the label (see on_label_changed).
            self._sens_user_set = True
            self._peek = False
            self.gen_btn.set_visible(check.get_active())
            self._update_value_visibility()
            self._update_strength()
        self.sens_check.connect("toggled", on_sens_toggled)

        # Auto-check "Hide" when the label gains a sensitive keyword (one-way; the user can
        # un-check manually). Removing the keyword leaves the checkbox as-is.
        def on_label_changed(entry):
            # Auto-detect only until the user overrides it. This fires on every KEYSTROKE, not
            # on a keyword transition, so without the latch: un-tick "Hide" on a field labelled
            # "Password", then fix a typo anywhere in that label, and it silently re-ticked.
            # INV-10 promises the override works in both directions.
            if self._sens_user_set:
                return
            if is_sensitive_label(entry.get_text()):
                self.sens_check.set_active(True)
        self.label_entry.connect("changed", on_label_changed)

        remove_btn = a11y_label(
            Gtk.Button(icon_name="edit-delete-symbolic", tooltip_text=_("Remove field")), _("Remove field"))
        remove_btn.add_css_class("flat")
        remove_btn.add_css_class("error")
        remove_btn.connect("clicked", lambda b: self.dialog._remove_field_row(self))
        controls.append(remove_btn)

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.append(box)
        outer.append(self.strength_box)
        self._update_strength()
        self.set_child(outer)
        self.set_narrow(dialog.narrow)
        attach_reorder_keys(self, self.dialog._reorder_field, self.label_entry.grab_focus)

        # --- Drag source (on the handle) ---
        drag_src = Gtk.DragSource()
        drag_src.set_actions(Gdk.DragAction.MOVE)
        drag_src.connect("prepare", self._on_drag_prepare)
        drag_src.connect("drag-begin", self._on_drag_begin)
        handle.add_controller(drag_src)

        # --- Drop target (on the whole row) ---
        drop = Gtk.DropTarget(actions=Gdk.DragAction.MOVE)
        drop.set_gtypes([FieldRow])
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)

    def set_narrow(self, narrow: bool) -> None:
        self._controls.set_spacing(0 if narrow else 6)
        self._parts.set_orientation(
            Gtk.Orientation.VERTICAL if narrow else Gtk.Orientation.HORIZONTAL)

    def value(self) -> str:
        """The field's value, whole even where the box holds only its start."""
        text = self.value_entry.get_text()
        return self._stored if text == self._loaded else text

    def wipe(self) -> None:
        self._stored = self._loaded = ""
        self.value_entry.set_text("")

    def _update_strength(self, *_args):
        """Rate the value while it is a hidden credential with something in it; hide the meter
        otherwise. A key or 2FA seed is issued rather than chosen, so it gets no rating."""
        value = self.value_entry.get_text()
        shown = (self.sens_check.get_active() and bool(value)
                 and field_category(self.label_entry.get_text()) == "credential"
                 and name_key(self.label_entry.get_text()) not in ISSUED_NUMBER_LABELS)
        self.strength_box.set_visible(shown)
        if shown:
            score = password_strength(value)
            self.strength_bar.set_value(score)
            self.strength_label.set_text(STRENGTH_LABELS[score])

    def _update_value_visibility(self):
        """Mask/reveal the value and drive the peek button. A sensitive field is masked unless
        the user is peeking; the button appears only on sensitive fields and reflects state."""
        sensitive = self.sens_check.get_active()
        self.value_entry.set_visibility(not sensitive or self._peek)
        # Tell the platform this is a secret. Without these an input method may keep it in
        # candidate/history state that outlives the process, and spellcheck and the emoji picker
        # stay live over a vault password -- none of which set_visibility(False) prevents.
        if sensitive:
            self.value_entry.set_input_purpose(Gtk.InputPurpose.PASSWORD)
            self.value_entry.set_input_hints(
                Gtk.InputHints.PRIVATE | Gtk.InputHints.NO_SPELLCHECK | Gtk.InputHints.NO_EMOJI
            )
        else:
            self.value_entry.set_input_purpose(Gtk.InputPurpose.FREE_FORM)
            self.value_entry.set_input_hints(Gtk.InputHints.NONE)
        self.peek_btn.set_visible(sensitive)
        name = _("Hide value") if self._peek else _("Show value")
        self.peek_btn.set_icon_name(
            "view-conceal-symbolic" if self._peek else "view-reveal-symbolic")
        self.peek_btn.set_tooltip_text(name)
        a11y_label(self.peek_btn, name)

    def _on_peek_clicked(self, _btn):
        self._peek = not self._peek
        self._update_value_visibility()

    def _build_generator_popover(self) -> Gtk.Popover:
        """A small popover that makes a random password, either from characters or from words
        (ROLO-0112), with a Generate button."""
        pop = Gtk.Popover()
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(12)

        stack = Gtk.Stack(vhomogeneous=False)
        self._gen_stack = stack
        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, homogeneous=True)
        mode_row.add_css_class("linked")
        chars_mode = Gtk.ToggleButton(label=_("Characters"), active=True)
        words_mode = Gtk.ToggleButton(label=_("Words"), group=chars_mode)
        self._gen_words_mode = words_mode
        mode_row.append(chars_mode)
        mode_row.append(words_mode)
        chars_mode.connect("toggled", lambda b: b.get_active() and stack.set_visible_child_name("chars"))
        words_mode.connect("toggled", lambda b: b.get_active() and stack.set_visible_child_name("words"))
        box.append(mode_row)

        chars_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        len_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        len_row.append(Gtk.Label(label=_("Length"), xalign=0, hexpand=True))
        adj = Gtk.Adjustment(value=PW_GEN_LENGTH, lower=MIN_PASSWORD_LENGTH, upper=128,
                             step_increment=1, page_increment=4)
        length_spin = Gtk.SpinButton(adjustment=adj, numeric=True)
        a11y_label(length_spin, _("Length"))
        len_row.append(length_spin)
        chars_page.append(len_row)

        checks = {}
        for key, lbl in (("lower", _("Lowercase (a–z)")), ("upper", _("Uppercase (A–Z)")),
                         ("digits", _("Digits (0–9)")), ("symbols", _("Symbols (!@#…)"))):
            check = Gtk.CheckButton(label=lbl, active=True)
            checks[key] = check
            chars_page.append(check)
        stack.add_named(chars_page, "chars")

        words_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        count_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        count_row.append(Gtk.Label(label=_("Number of words"), xalign=0, hexpand=True))
        words_spin = Gtk.SpinButton(adjustment=Gtk.Adjustment(
            value=PASSPHRASE_WORDS, lower=PASSPHRASE_MIN_WORDS, upper=PASSPHRASE_MAX_WORDS,
            step_increment=1, page_increment=2), numeric=True)
        a11y_label(words_spin, _("Number of words"))
        count_row.append(words_spin)
        words_page.append(count_row)
        separators = (("-", _("Hyphen (-)")), (" ", _("Space")), (".", _("Dot (.)")),
                      ("_", _("Underscore (_)")))
        sep_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sep_row.append(Gtk.Label(label=_("Separator"), xalign=0, hexpand=True))
        sep_drop = Gtk.DropDown.new_from_strings([lbl for _sep, lbl in separators])
        a11y_label(sep_drop, _("Separator"))
        sep_row.append(sep_drop)
        words_page.append(sep_row)
        caps_check = Gtk.CheckButton(label=_("Capitalise words"))
        number_check = Gtk.CheckButton(label=_("Add a number"))
        words_page.append(caps_check)
        words_page.append(number_check)
        stack.add_named(words_page, "words")
        try:
            usable = bool(load_wordlist())
        except (OSError, ValueError):  # missing, or not UTF-8 (UnicodeDecodeError)
            usable = False
        if not usable:
            words_mode.set_sensitive(False)
            words_mode.set_tooltip_text(_("The word list is missing from this installation."))
        box.append(stack)

        gen = Gtk.Button(label=_("Generate"))
        gen.add_css_class("suggested-action")
        self._gen_button = gen
        box.append(gen)

        def do_generate(_btn):
            if stack.get_visible_child_name() == "words":
                pw = generate_passphrase(
                    words=int(words_spin.get_value()),
                    separator=separators[sep_drop.get_selected()][0],
                    capitalize=caps_check.get_active(), add_number=number_check.get_active())
            else:
                opts = {k: c.get_active() for k, c in checks.items()}
                pw = generate_password(length=int(length_spin.get_value()), **opts)
            self.value_entry.set_text(pw)
            self.sens_check.set_active(True)  # a generated value is a secret — save it masked
            # The generator button is only visible when "Hide" is already on, so set_active(True)
            # is a no-op and the toggled handler never runs -- which left _peek set, so a
            # password generated while peeking stayed on screen in cleartext. Reset it here.
            self._peek = False
            self._update_value_visibility()
            pop.popdown()
        gen.connect("clicked", do_generate)

        # Can't generate characters with no class selected — disable the button instead.
        def sync_gen_sensitive(*_a):
            gen.set_sensitive(stack.get_visible_child_name() == "words"
                              or any(c.get_active() for c in checks.values()))
        for c in checks.values():
            c.connect("toggled", sync_gen_sensitive)
        stack.connect("notify::visible-child-name", sync_gen_sensitive)

        pop.set_child(box)
        return pop

    def _on_drag_prepare(self, source, x, y):
        return Gdk.ContentProvider.new_for_value(self)

    def _on_drag_begin(self, source, drag):
        icon = Gtk.DragIcon.get_for_drag(drag)
        lbl = Gtk.Label(label=self.label_entry.get_text() or _("Field"))
        lbl.add_css_class("caption")
        lbl.set_margin_top(6)
        lbl.set_margin_bottom(6)
        lbl.set_margin_start(12)
        lbl.set_margin_end(12)
        icon.set_child(lbl)

    def _on_drop(self, target, dragged_row, x, y):
        if dragged_row is self:
            return False
        self.dialog._reorder_field(dragged_row, self)
        return True


class EntryTemplate(NamedTuple):
    """Starting fields for a new entry (ROLO-0134): (label, hidden) pairs. The labels stay in
    English like every stored label, because FIELD_CATEGORIES and SENSITIVE_KEYWORDS match
    English words."""
    name: str
    fields: tuple[tuple[str, bool], ...]


ENTRY_TEMPLATES = (  # the first is the default
    EntryTemplate(_("Login"), (("Username", False), ("Password", True))),
    EntryTemplate(_("Payment card"), (("Cardholder", False), ("Card number", True),
                                      ("Security code", True), ("PIN", True))),
    EntryTemplate(_("Wi-Fi"), (("Network name", False), ("Password", True))),
    EntryTemplate(_("Bank account"), (("Account holder", False), ("Account number", False),
                                      ("IBAN", False), ("BIC", False))),
    EntryTemplate(_("ID document"), (("Full name", False), ("Document number", True),
                                     ("Issue date", False))),
)


class AddEditDialog(Adw.Dialog):
    def __init__(self, main_win, title, entry_id=None, entry=None):
        super().__init__()
        self.main_win = main_win
        self.entry_id = entry_id
        self._stored_expiry = entry["expires"].strip() if entry else ""

        header, clamp = make_dialog_scaffold(
            self, title, width=620, height=560, clamp_max=588, margin=12,
            cancel=True,
            # Below this a field's boxes and buttons do not fit side by side in every language.
            on_narrow=(600, self._set_narrow))
        self.narrow = False

        save_btn = Gtk.Button(label=_("Save"), can_shrink=True)
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._on_save)
        header.pack_end(save_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)

        # Name
        name_group = Adw.PreferencesGroup(title=_("Name"))
        self.name_entry = Adw.EntryRow(title=_("System / service name"))
        if entry:
            self.name_entry.set_text(entry["name"])
        self.name_entry.connect("changed", lambda e: e.remove_css_class("error"))
        name_group.add(self.name_entry)
        self.template_row = None
        if entry is None:
            self.template_row = Adw.ComboRow(
                title=_("Template"), model=Gtk.StringList.new([t.name for t in ENTRY_TEMPLATES]))
            show_whole_value(self.template_row)
            self.template_row.connect("notify::selected", self._on_template)
            name_group.add(self.template_row)
        vbox.append(name_group)

        # Category dropdown
        categories = main_win.vault.get("categories", [])
        if categories:
            cat_group = Adw.PreferencesGroup(title=_("Category"))
            cat_items = [_("(None)")] + categories
            string_list = Gtk.StringList.new(cat_items)
            self.category_row = Adw.ComboRow(title=_("Category"), model=string_list)
            show_whole_value(self.category_row, Pango.WrapMode.WORD_CHAR)
            # Pre-select current category
            if entry and entry.get("category"):
                try:
                    # Not in cat_items: a category may be named like "(None)", at its start.
                    self.category_row.set_selected(categories.index(entry["category"]) + 1)
                except ValueError:
                    self.category_row.set_selected(0)
            else:
                self.category_row.set_selected(0)
            cat_group.add(self.category_row)
            vbox.append(cat_group)
        else:
            self.category_row = None

        # Fields header
        fields_header = Gtk.Label(label=_("Fields"), xalign=0)
        fields_header.add_css_class("heading")
        fields_header.set_margin_start(4)
        vbox.append(fields_header)

        hint = Gtk.Label(label=_("Drag the handle to reorder"), xalign=0, wrap=True)
        hint.add_css_class("dim-label")
        hint.add_css_class("caption")
        hint.set_margin_start(4)
        vbox.append(hint)

        # Reorderable field list
        self.fields_listbox = Gtk.ListBox()
        self.fields_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.fields_listbox.add_css_class("boxed-list")
        self.fields_listbox.add_css_class("field-editor-list")

        if entry:
            for field in entry["fields"]:
                row = FieldRow(self, field["label"], field["value"], field_is_sensitive(field))
                self.fields_listbox.append(row)
        else:
            self._template = ENTRY_TEMPLATES[0]
            self._add_template_fields()

        vbox.append(self.fields_listbox)

        add_field_btn = Gtk.Button(label=_("Add Field"), halign=Gtk.Align.START)
        add_field_btn.add_css_class("flat")
        add_field_btn.connect("clicked", self._on_add_field)
        vbox.append(add_field_btn)

        # Tags (ROLO-0119), and an expiry date (ROLO-0120) typed or picked from the calendar
        expiry_group = Adw.PreferencesGroup()
        self.tags_entry = Adw.EntryRow(title=_("Tags, separated by commas"))
        self.tags_entry.set_text(", ".join(entry.get("tags", [])) if entry else "")
        expiry_group.add(self.tags_entry)
        self.expiry_entry = Adw.EntryRow(title=_("Expires on (YYYY-MM-DD)"))
        self.expiry_entry.set_text(entry["expires"] if entry else "")
        self.expiry_entry.connect("changed", lambda e: e.remove_css_class("error"))
        self.expiry_entry.add_suffix(self._calendar_button())
        expiry_group.add(self.expiry_entry)
        vbox.append(expiry_group)

        # Notes
        notes_group = Adw.PreferencesGroup(title=_("Notes"))
        self.notes_view = a11y_label(Gtk.TextView(), _("Notes"))
        self.notes_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self.notes_view.set_top_margin(8)
        self.notes_view.set_bottom_margin(8)
        self.notes_view.set_left_margin(8)
        self.notes_view.set_right_margin(8)
        if entry and entry.get("notes"):
            self.notes_view.get_buffer().set_text(entry["notes"])
        notes_frame = Gtk.Frame()
        notes_frame.set_child(self.notes_view)
        notes_frame.set_size_request(-1, 80)
        notes_group.add(notes_frame)
        vbox.append(notes_group)

        clamp.set_child(vbox)

        # Unsaved-changes guard (ROLO-0022): take over the close request so an accidental
        # Esc / close-button / Cancel with edits in flight prompts before discarding. A
        # successful Save bypasses this via force_close(). Snapshot taken last, once every
        # widget is populated, so it reflects the dialog's initial state.
        self.set_can_close(False)
        self.connect("close-attempt", self._on_close_attempt)
        self.connect("closed", self._wipe)  # a lock closes without asking _close_wiped
        self._initial_snapshot: tuple | None = self._snapshot()

    def _calendar_button(self) -> Gtk.MenuButton:
        """A button whose calendar opens on the date in the box. A button in it, not a click on
        a day, sets the date, so looking through the months changes nothing."""
        calendar = Gtk.Calendar()
        use_btn = Gtk.Button(label=_("Use This Date"))
        use_btn.add_css_class("suggested-action")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.append(calendar)
        box.append(use_btn)
        popover = Gtk.Popover(child=box)
        btn = a11y_label(
            Gtk.MenuButton(icon_name="emoji-recent-symbolic", valign=Gtk.Align.CENTER,
                           tooltip_text=_("Choose a date"), popover=popover), _("Choose a date"))
        btn.add_css_class("flat")

        def use(_btn):
            self.expiry_entry.set_text(calendar.get_date().format("%Y-%m-%d"))
            popover.popdown()
        popover.connect("map", lambda _p: self._show_in_calendar(calendar))
        use_btn.connect("clicked", use)
        return btn

    def _show_in_calendar(self, calendar: Gtk.Calendar) -> None:
        """Turn *calendar* to the date in the box, if it holds one."""
        current = parse_expiry(self.expiry_entry.get_text().strip())
        if current is not None:
            calendar.set_property("day", 1)  # first, as not every month has a 31st
            calendar.set_property("year", current.year)
            calendar.set_property("month", current.month - 1)  # GTK counts months from 0
            calendar.set_property("day", current.day)

    def _set_narrow(self, narrow: bool) -> None:
        self.narrow = narrow
        for row in self._get_field_rows():
            row.set_narrow(narrow)

    def _add_template_fields(self) -> None:
        """Add the template's fields, except one whose label is already there."""
        present = {name_key(r.label_entry.get_text()) for r in self._get_field_rows()}
        for label, hidden in self._template.fields:
            if name_key(label) not in present:
                self.fields_listbox.append(FieldRow(self, label, "", sensitive=hidden))

    def _on_template(self, row, _pspec):
        """Swap the old template's fields for the chosen one's. A field the user gave a value, or
        changed or added, stays."""
        clean = not self._is_dirty()
        for field_row in self._get_field_rows():
            as_placed = (field_row.label_entry.get_text(), field_row.sens_check.get_active())
            if as_placed in self._template.fields and not field_row.value_entry.get_text():
                self.fields_listbox.remove(field_row)
        self._template = ENTRY_TEMPLATES[row.get_selected()]
        self._add_template_fields()
        if clean:  # choosing a template is not an edit worth a "Discard changes?"
            self._initial_snapshot = self._snapshot()

    def _snapshot(self) -> tuple:
        """A comparable signature of the whole form — name, category, notes, and every field
        row. Two snapshots differ iff the user changed something (drives the dirty check)."""
        buf = self.notes_view.get_buffer()
        notes = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        category = self.category_row.get_selected() if self.category_row is not None else -1
        fields = tuple(
            (r.label_entry.get_text(), r.value(), r.sens_check.get_active())
            for r in self._get_field_rows()
        )
        return (self.name_entry.get_text(), category, notes, fields, self.expiry_entry.get_text(),
                self.tags_entry.get_text())

    def _is_dirty(self) -> bool:
        return self._snapshot() != self._initial_snapshot

    def _on_close_attempt(self, _dialog):
        if not self._is_dirty():
            self._close_wiped()
            return
        self._confirm(
            _("Discard changes?"),
            _("This entry has unsaved changes. Discard them?"),
            _("Discard"), Adw.ResponseAppearance.DESTRUCTIVE, self._close_wiped,
        )

    def _close_wiped(self):
        """Close, clearing the secrets the dialog still holds (ROLO-0059). _on_save has already
        read every value into its own list before _commit runs, so the wipe cannot reach what
        is being saved."""
        self._wipe()
        self.force_close()

    def _wipe(self, *_args):
        for row in self._get_field_rows():
            row.wipe()
        self.notes_view.get_buffer().set_text("")
        self._initial_snapshot = None

    def _confirm(self, heading, body, action_label, appearance, on_confirm):
        """Present a modal Cancel / <action> confirmation over this dialog, invoking
        on_confirm only when the user picks the action. Shared by the discard and
        duplicate-name prompts."""
        dlg = Adw.AlertDialog(heading=heading, body=body)
        dlg.add_response("cancel", _("Cancel"))
        dlg.add_response("ok", action_label)
        dlg.set_response_appearance("ok", appearance)
        dlg.set_default_response("cancel")
        dlg.set_close_response("cancel")
        dlg.connect("response", lambda _d, r: on_confirm() if r == "ok" else None)
        dlg.present(self)

    def _on_add_field(self, btn):
        row = FieldRow(self, "", "")
        self.fields_listbox.append(row)
        row.label_entry.grab_focus()

    def _remove_field_row(self, row):
        row.wipe()
        self.fields_listbox.remove(row)

    def _reorder_field(self, dragged_row, target_row):
        """Move dragged_row to the position of target_row (see move_item)."""
        current = self._get_field_rows()
        if dragged_row not in current or target_row not in current:
            return
        rows = move_item(current, dragged_row, target_row)

        # Rebuild listbox in new order
        for r in current:
            self.fields_listbox.remove(r)
        for r in rows:
            self.fields_listbox.append(r)

    def _get_field_rows(self) -> list:
        """Return all FieldRow children in current order."""
        return list(self.fields_listbox)

    def _on_save(self, btn):
        name = self.name_entry.get_text().strip()
        if not name:
            # INV-6 forbids a nameless entry; say so rather than leave Save looking dead
            # (ROLO-0070). The highlight clears as soon as the name is edited.
            self.name_entry.add_css_class("error")
            self.name_entry.grab_focus()
            return
        expires = self.expiry_entry.get_text().strip()
        # An unreadable date already in the vault may stay; a new one would never warn.
        if expires and expires != self._stored_expiry and parse_expiry(expires) is None:
            self.expiry_entry.add_css_class("error")
            self.expiry_entry.grab_focus()
            return

        fields = []
        for row in self._get_field_rows():
            label = row.label_entry.get_text().strip()
            # The value is stored VERBATIM. Stripping it silently altered any secret with a
            # meaningful leading or trailing space, with no warning and no way to express one --
            # and _snapshot() compares the unstripped text, so the dirty check and the commit
            # disagreed about what the form held. Only the emptiness test trims.
            value = row.value()
            if label or value.strip():
                fields.append({
                    "label": label or "Unlabeled",
                    "value": value,
                    # A recognised TOTP seed, or a seed phrase, is stored sensitive whatever the
                    # checkbox says -- see field_is_sensitive() and ALWAYS_HIDDEN_KEYWORDS.
                    "sensitive": field_is_sensitive({"label": label, "value": value,
                                                     "sensitive": row.sens_check.get_active()}),
                })

        buf = self.notes_view.get_buffer()
        notes = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        if not notes.strip():
            notes = ""

        # Extract category selection
        category = ""
        if self.category_row is not None:
            sel = self.category_row.get_selected()
            if sel > 0:  # 0 = "(None)"
                item = self.category_row.get_model().get_string(sel)
                if item:
                    category = item

        # Warn on a name that collides with another entry (ROLO-0023). exclude_id skips the
        # entry being edited so it isn't flagged as a duplicate of itself.
        dup = find_entry_by_name(self.main_win.vault, name, exclude_id=self.entry_id)
        if dup is not None:
            self._confirm(
                _("Duplicate name"),
                _('Another entry is already named "{name}". Save anyway?').format(name=name),
                _("Save Anyway"), Adw.ResponseAppearance.DEFAULT,
                lambda: self._commit(name, fields, notes, category, expires),
            )
            return

        self._commit(name, fields, notes, category, expires)

    def _commit(self, name, fields, notes, category, expires):
        # The comma of each script Tinbox is translated into, as its keyboard types it.
        tags = re.split("[,\N{ARABIC COMMA}\N{IDEOGRAPHIC COMMA}\N{FULLWIDTH COMMA}]",
                        self.tags_entry.get_text())
        if self.entry_id:
            self.main_win._finish_edit(self.entry_id, name, fields, notes, category, expires, tags)
        else:
            self.main_win._finish_add(name, fields, notes, category, expires, tags)
        self._close_wiped()  # bypass the unsaved-changes guard — this is a deliberate save


# --------------------------------------------------------------------------
# Import preview dialog
# --------------------------------------------------------------------------


class ImportPreviewDialog(Adw.Dialog):
    def __init__(self, main_win, parsed, filepath, skipped_columns=0):
        super().__init__()
        self.skipped_columns = skipped_columns
        self.main_win = main_win
        self.parsed = parsed
        self.filepath = filepath
        self.checks = []

        header, clamp = make_dialog_scaffold(
            self, _("Import Preview"), width=500, height=480, clamp_max=460, margin=12,
            cancel=True)

        import_btn = Gtk.Button(label=_("Import Selected"), can_shrink=True)
        import_btn.add_css_class("suggested-action")
        import_btn.connect("clicked", self._on_import)
        header.pack_end(import_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)

        info = Gtk.Label(label=ngettext("Found {n} entry in file.", "Found {n} entries in file.",
                                        len(parsed)).format(n=len(parsed)), xalign=0, wrap=True)
        info.add_css_class("heading")
        vbox.append(info)
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.add_css_class("error")
        self.status.set_visible(False)
        vbox.append(self.status)

        # Select all / none
        sel_all = Gtk.Button(label=_("Select All"))
        sel_all.add_css_class("flat")
        sel_all.connect("clicked", lambda b: self._set_all(True))
        sel_none = Gtk.Button(label=_("Select None"))
        sel_none.add_css_class("flat")
        sel_none.connect("clicked", lambda b: self._set_all(False))
        vbox.append(wrapping_line(sel_all, sel_none, halign=Gtk.Align.START))

        # ROLO-0067: one target category for the whole import, "No category" by default.
        # ROLO-0012: a file whose entries carry their own categories (a CSV) offers, and
        # defaults to, filing each under its own -- the None choice import_entries reads.
        self.categories = list(main_win.vault["categories"])
        self.choices: list[str | None] = ["", *self.categories]
        labels = [_("No category"), *self.categories]
        if any(entry.get("category") for entry in parsed):
            self.choices.insert(0, None)
            labels.insert(0, _("Categories from file"))
        cat_row = Adw.ComboRow(title=_("Add to category"))
        cat_row.set_model(Gtk.StringList.new(labels))
        show_whole_value(cat_row, Pango.WrapMode.WORD_CHAR)
        cat_group = Gtk.ListBox()
        cat_group.set_selection_mode(Gtk.SelectionMode.NONE)
        cat_group.add_css_class("boxed-list")
        cat_group.append(cat_row)
        self.cat_row = cat_row
        vbox.append(cat_group)

        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")

        # Same rule the importer would skip by, covering duplicates WITHIN the file too. A
        # duplicate starts unticked; ticking it imports it as a second entry (ROLO-0047).
        dup_flags = duplicate_flags(main_win.vault, parsed)

        for i, entry in enumerate(parsed):
            is_dup = dup_flags[i]
            row = Adw.ActionRow()
            row.set_title(GLib.markup_escape_text(entry["name"]))
            field_count = len(entry["fields"])
            if entry.get("notes"):
                # Translators: an import preview row's summary: how many fields, and "+notes"
                # when the entry carries notes.
                subtitle = ngettext("{n} field +notes", "{n} fields +notes", field_count)
            else:
                subtitle = ngettext("{n} field", "{n} fields", field_count)
            subtitle = subtitle.format(n=field_count)
            if is_dup:
                # Translators: {summary} is the field count, e.g. "3 fields +notes".
                subtitle = _("{summary}  (duplicate name — tick to import it anyway)").format(
                    summary=subtitle)
            row.set_subtitle(subtitle)

            check = Gtk.CheckButton(active=not is_dup)
            row.add_prefix(check)
            row.set_activatable_widget(check)
            self.checks.append((check, i))

            listbox.append(row)

        vbox.append(listbox)
        clamp.set_child(vbox)

    def _set_all(self, state):
        for check, _entry in self.checks:
            check.set_active(state)

    def _on_import(self, btn):
        selected = [self.parsed[i] for check, i in self.checks if check.get_active()]
        if not selected:
            self.status.set_text(_("Tick at least one entry to import."))  # ROLO-0070
            self.status.set_visible(True)
            return
        saved = self.main_win._finish_import(selected, self.choices[self.cat_row.get_selected()])
        self.close()
        if saved:
            self.main_win._offer_to_delete(len(self.parsed) - len(selected), self.skipped_columns)


class CsvMappingDialog(Adw.Dialog):
    """Which column is which, for a CSV whose header matches no single known format
    (ROLO-0012 spec § 4.5). Continue builds the entries and opens the import preview."""

    TITLES: ClassVar[dict[str, str]] = {"name": _("Name"), "category": _("Category"), "notes": _("Notes"), "field": _("Field"),
                                        "skip": _("Skip")}

    def __init__(self, main_win, header, rows, filepath):
        super().__init__()
        self.main_win = main_win
        self.header = header
        self.rows = rows
        self.filepath = filepath

        header_bar, clamp = make_dialog_scaffold(
            self, _("Match CSV Columns"), width=500, height=520, clamp_max=460, margin=12, cancel=True)

        self.continue_btn = Gtk.Button(label=_("Continue"), can_shrink=True)
        self.continue_btn.add_css_class("suggested-action")
        self.continue_btn.connect("clicked", self._on_continue)
        header_bar.pack_end(self.continue_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        info = Gtk.Label(label=_("Tinbox does not recognise this file's columns. Say what each "
                               "one holds."), xalign=0, wrap=True)
        vbox.append(info)
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.add_css_class("error")
        vbox.append(self.status)

        listbox = Gtk.ListBox()
        listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")
        choice_labels = [self.TITLES[t] for t in CSV_MAPPING_TARGETS]
        self.combos = []
        for i, (column, default) in enumerate(zip(header, csv_mapping_defaults(header))):
            sample = next((row[i] for row in rows if row[i]), "")
            if sample and _csv_field(column, sample)["sensitive"]:
                sample = MASK  # import's own secrecy rule; never shown in clear (INV-14)
            # Both strings come from an untrusted file and the row renders markup (INV-11).
            row = Adw.ComboRow(title=GLib.markup_escape_text(
                column or _("Column {number}").format(number=i + 1)),
                               subtitle=GLib.markup_escape_text(sample))
            row.set_model(Gtk.StringList.new(choice_labels))
            row.set_selected(CSV_MAPPING_TARGETS.index(default))
            row.connect("notify::selected", lambda *_a: self._update_continue())
            show_whole_value(row)
            self.combos.append(row)
            listbox.append(row)
        vbox.append(listbox)
        clamp.set_child(vbox)
        self._update_continue()

    def mapping(self):
        return [CSV_MAPPING_TARGETS[row.get_selected()] for row in self.combos]

    def _update_continue(self):
        problem = csv_mapping_problem(self.mapping())
        self.continue_btn.set_sensitive(problem is None)
        self.status.set_text(problem or "")
        self.status.set_visible(problem is not None)

    def _on_continue(self, _btn):
        if csv_mapping_problem(self.mapping()) is not None or self.main_win.vault is None:
            return
        entries = entries_from_mapping(self.header, self.rows, self.mapping())
        self.close()
        ImportPreviewDialog(self.main_win, entries, self.filepath,
                            self.mapping().count("skip")).present(self.main_win)


# --------------------------------------------------------------------------
# Change password dialog
# --------------------------------------------------------------------------


class ExportPasswordDialog(Adw.Dialog):
    """Choose the password of an exported file (ROLO-0122)."""

    def __init__(self, main_win):
        super().__init__()
        self.main_win = main_win
        header, clamp = make_dialog_scaffold(
            self, _("Export With Its Own Password"), width=460, height=-1, clamp_max=340,
            margin=24, cancel=True)
        ok_btn = Gtk.Button(label=_("Continue"), can_shrink=True)
        ok_btn.add_css_class("suggested-action")
        ok_btn.connect("clicked", self._on_continue)
        header.pack_end(ok_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        info = Gtk.Label(wrap=True, xalign=0, label=_(
            "The file can be opened only with the password you choose here. It holds every entry, "
            "but not their earlier versions or the recycle bin."))
        info.add_css_class("dim-label")
        vbox.append(info)
        pw_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        pw_list.add_css_class("boxed-list")
        self.pw_entry = Adw.PasswordEntryRow(title=_("Password for the file"))
        self.confirm_entry = Adw.PasswordEntryRow(title=_("Confirm password"))
        for row in (self.pw_entry, self.confirm_entry):
            row.connect("entry-activated", self._on_continue)
            pw_list.append(row)
        vbox.append(pw_list)
        self.status = Gtk.Label(wrap=True, visible=False)
        self.status.add_css_class("error")
        vbox.append(self.status)
        clamp.set_child(vbox)
        self.connect("closed", self._wipe)

    def _wipe(self, *_args):
        for row in (self.pw_entry, self.confirm_entry):
            row.set_text("")

    def _on_continue(self, *_args):
        password = self.pw_entry.get_text()
        problem = None
        if len(password) < MIN_PASSWORD_LENGTH:
            problem = ngettext("Password must be at least {n} character.",
                               "Password must be at least {n} characters.",
                               MIN_PASSWORD_LENGTH).format(n=MIN_PASSWORD_LENGTH)
        elif password != self.confirm_entry.get_text():
            problem = _("Passwords do not match.")
        if problem:
            self.status.set_text(problem)
            self.status.set_visible(True)
            return
        self._wipe()  # a second Enter now stops at the length check
        self.close()
        if self.main_win.vault is not None:
            self.main_win._choose_export_vault_file(password)


class AskAgainDialog(Adw.Dialog):
    """Ask for the master password, then run *action* (ROLO-0123)."""

    def __init__(self, main_win, action):
        super().__init__()
        self.main_win = main_win
        self._action = action
        header, clamp = make_dialog_scaffold(
            self, _("Enter Your Master Password"), width=460, height=-1, clamp_max=340, margin=24,
            cancel=True)
        ok_btn = Gtk.Button(label=_("Continue"), can_shrink=True)
        ok_btn.add_css_class("suggested-action")
        ok_btn.connect("clicked", self._on_continue)
        header.pack_end(ok_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        pw_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        pw_list.add_css_class("boxed-list")
        self.pw_entry = Adw.PasswordEntryRow(title=_("Master password"))
        self.pw_entry.connect("entry-activated", self._on_continue)
        pw_list.append(self.pw_entry)
        vbox.append(pw_list)
        self.status = Gtk.Label(wrap=True, visible=False)
        self.status.add_css_class("error")
        vbox.append(self.status)
        clamp.set_child(vbox)
        self.set_focus(self.pw_entry)
        self.connect("closed", self._on_closed)

    def _on_closed(self, *_args):
        self.pw_entry.set_text("")
        self._action = None  # it holds the value it was to hand out

    def _on_continue(self, *_args):
        if self.main_win.password is None:
            self.close()  # locked meanwhile
            return
        if self.pw_entry.get_text() != self.main_win.password:
            self.pw_entry.set_text("")
            self.status.set_text(_("Wrong password."))
            self.status.set_visible(True)
            return
        self.main_win._password_typed_at = seconds_with_sleep()
        action, self._action = self._action, None  # a second Enter must not run it twice
        self.close()
        if action is not None:
            action()


class ChangePasswordDialog(Adw.Dialog):
    def __init__(self, main_win):
        super().__init__()
        self.main_win = main_win
        self.connect("closed", self._wipe)

        header, clamp = make_dialog_scaffold(
            self, _("Change Master Password"), width=460, height=-1, clamp_max=340, margin=24,
            cancel=True)

        save_btn = Gtk.Button(label=_("Change"), can_shrink=True)
        save_btn.add_css_class("suggested-action")
        save_btn.connect("clicked", self._on_save)
        header.pack_end(save_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        pw_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        pw_list.add_css_class("boxed-list")

        self.current_pw = Adw.PasswordEntryRow(title=_("Current password"))
        pw_list.append(self.current_pw)

        vbox.append(pw_list)
        vbox.append(Gtk.Separator())

        new_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        new_list.add_css_class("boxed-list")

        self.new_pw = Adw.PasswordEntryRow(title=_("New password"))
        new_list.append(self.new_pw)

        self.confirm_pw = Adw.PasswordEntryRow(title=_("Confirm new password"))
        new_list.append(self.confirm_pw)

        # Enter submits, as it does in the unlock and restore dialogs (ROLO-0070).
        for row in (self.current_pw, self.new_pw, self.confirm_pw):
            row.connect("entry-activated", self._on_save)

        vbox.append(new_list)

        self.status = Gtk.Label(wrap=True)
        self.status.add_css_class("error")
        self.status.set_visible(False)
        vbox.append(self.status)

        clamp.set_child(vbox)

    def _on_save(self, btn):
        current = self.current_pw.get_text()
        if current != self.main_win.password:
            self.status.set_text(_("Incorrect current password."))
            self.status.set_visible(True)
            return

        new = self.new_pw.get_text()
        if len(new) < MIN_PASSWORD_LENGTH:
            self.status.set_text(ngettext("Password must be at least {n} character.",
                                          "Password must be at least {n} characters.",
                                          MIN_PASSWORD_LENGTH).format(n=MIN_PASSWORD_LENGTH))
            self.status.set_visible(True)
            return

        confirm = self.confirm_pw.get_text()
        if new != confirm:
            self.status.set_text(_("Passwords do not match."))
            self.status.set_visible(True)
            return

        self._wipe()
        self.main_win._finish_change_password(new)
        self.close()

    def _wipe(self, *_args):
        for row in (self.current_pw, self.new_pw, self.confirm_pw):
            row.set_text("")


# --------------------------------------------------------------------------
# Restore password prompt dialog
# --------------------------------------------------------------------------


class RestorePasswordDialog(Adw.Dialog):
    TITLE = _("Restore from Backup")
    ACTION = _("Restore")
    FAILED = _("Could not restore that backup file.")

    def __init__(self, main_win):
        super().__init__()
        self.main_win = main_win
        self._closed = False
        self.connect("closed", self._on_closed)

        header, clamp = make_dialog_scaffold(
            self, self.TITLE, width=460, height=-1, clamp_max=340, margin=24, cancel=True)

        unlock_btn = Gtk.Button(label=self.ACTION, can_shrink=True)
        unlock_btn.add_css_class("suggested-action")
        unlock_btn.connect("clicked", self._on_unlock)
        self._unlock_btn = unlock_btn
        header.pack_end(unlock_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        info = Gtk.Label(
            label=_("Enter the master password for the backup vault."),
            wrap=True, xalign=0,
        )
        info.add_css_class("dim-label")
        vbox.append(info)

        pw_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        pw_list.add_css_class("boxed-list")
        self.pw_entry = Adw.PasswordEntryRow(title=_("Backup password"))
        self.pw_entry.connect("entry-activated", self._on_unlock)
        pw_list.append(self.pw_entry)
        vbox.append(pw_list)

        self.status = Gtk.Label(wrap=True)
        self.status.add_css_class("error")
        self.status.set_visible(False)
        vbox.append(self.status)

        clamp.set_child(vbox)

    def _on_unlock(self, *_args):
        if not self._unlock_btn.get_sensitive():
            return  # Enter again while the first try still runs
        pw = self.pw_entry.get_text()
        if not pw:
            self.status.set_text(_("Please enter the backup password."))
            self.status.set_visible(True)
            return

        self._unlock_btn.set_sensitive(False)
        self._unlock_btn.set_label(_("Decrypting..."))

        threading.Thread(
            target=self._try_unlock, args=(pw,), daemon=True
        ).start()

    def _try_unlock(self, pw):
        try:
            vault, salt, key = load_vault_with_key(pw, self.main_win._restore_path)
            GLib.idle_add(self._unlock_ok, vault, salt, pw, key)
        except InvalidToken:
            GLib.idle_add(self._unlock_fail, _("Wrong password for this backup."))
        except ValueError as e:
            # Our own messages ("Not a valid vault file", "truncated or corrupt") carry no path.
            GLib.idle_add(self._unlock_fail, str(e))
        except OSError:
            # An OSError's text carries the full path of the file, and this dialog is not the
            # place to print it (ROLO-0072).
            GLib.idle_add(self._unlock_fail, _("Could not read that backup file."))
        except Exception:  # noqa: BLE001 - anything else would leave the dialog on "Decrypting..."
            GLib.idle_add(self._unlock_fail, self.FAILED)

    def _on_closed(self, *_args):
        self._closed = True
        self.pw_entry.set_text("")

    def _unlock_ok(self, vault, salt, pw, key):
        # The KDF runs on a background thread and Cancel/Esc only closes this dialog -- it does
        # not cancel or disown the thread. Without this check a cancelled restore still landed
        # and overwrote the live vault, which is the one operation here that cannot be undone.
        if self._closed:
            return
        try:
            migrate_vault(vault)  # INV-13: migrate before the backup becomes live
        except ValueError as exc:  # a newer layout, or contents that are not a vault
            self._unlock_fail(str(exc))
            return
        self.main_win._finish_restore(vault, salt, pw, key)
        self.pw_entry.set_text("")  # ROLO-0059: the backup password is handed over by now
        self.close()

    def _unlock_fail(self, msg):
        self._unlock_btn.set_sensitive(True)
        self._unlock_btn.set_label(self.ACTION)
        self.status.set_text(msg)
        self.status.set_visible(True)


class CheckBackupDialog(RestorePasswordDialog):
    """Say whether a backup opens and what it holds, changing neither it nor the live vault
    (ROLO-0136)."""

    TITLE = _("Check a Backup")
    ACTION = _("Check")
    FAILED = _("Could not read that backup file.")

    def _unlock_ok(self, vault, _salt, _pw, _key):
        self.pw_entry.set_text("")
        try:
            migrate_vault(vault)  # a restore does this too, so a backup it refuses fails here
        except ValueError as exc:
            self._unlock_fail(str(exc))
            return
        n = len(vault["entries"])
        text = ngettext("This backup opens. It holds {n} entry.",
                        "This backup opens. It holds {n} entries.", n).format(n=n)
        stamps = [parse_stamp(e.get("modified")) for e in vault["entries"].values()]
        newest = max((s for s in stamps if s is not None), default=None)
        if newest is not None:
            text += "\n" + _("An entry in it was last edited on {date}.").format(
                date=newest.date().isoformat())
        self._unlock_btn.set_label(self.ACTION)  # the check is done, so this stays insensitive
        self.pw_entry.set_sensitive(False)
        self.status.remove_css_class("error")
        self.status.set_text(text)
        self.status.set_visible(True)
        self.status.set_focusable(True)  # so a screen reader says it
        self.status.grab_focus()


# --------------------------------------------------------------------------
# Category row for Manage Categories dialog
# --------------------------------------------------------------------------


class CategoryRow(Gtk.ListBoxRow):
    """A single category row with drag handle, name, count, rename, delete."""

    def __init__(self, dialog, name: str, count: int):
        super().__init__()
        self.dialog = dialog
        self.cat_name = name

        box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        box.set_margin_top(6)
        box.set_margin_bottom(6)
        box.set_margin_start(4)
        box.set_margin_end(4)

        # Drag handle
        handle = Gtk.Image(gicon=DRAG_HANDLE_ICON)
        handle.add_css_class("dim-label")
        handle.set_tooltip_text(_("Drag to reorder, or Ctrl+Up / Ctrl+Down"))
        box.append(handle)

        # Category name label
        self.name_label = Gtk.Label(label=name, xalign=0, hexpand=True)
        self.name_label.set_ellipsize(3)
        box.append(self.name_label)

        # Count badge
        count_lbl = a11y_label(Gtk.Label(label=str(count)),
                               ngettext("{n} entry", "{n} entries", count).format(n=count))
        count_lbl.add_css_class("category-count")
        box.append(count_lbl)

        # Rename button
        rename_btn = a11y_label(Gtk.Button(icon_name="document-edit-symbolic", tooltip_text=_("Rename")),
                                _("Rename category {name}").format(name=name))
        rename_btn.add_css_class("flat")
        rename_btn.connect("clicked", lambda b: self.dialog._rename_category(self))
        box.append(rename_btn)

        # Delete button
        del_btn = a11y_label(Gtk.Button(icon_name="edit-delete-symbolic", tooltip_text=_("Delete")),
                             _("Delete category {name}").format(name=name))
        del_btn.add_css_class("flat")
        del_btn.add_css_class("error")
        del_btn.connect("clicked", lambda b: self.dialog._delete_category(self))
        box.append(del_btn)

        self.set_child(box)
        # _reorder_category rebuilds the list, so this row is gone by the time focus returns.
        attach_reorder_keys(self, self.dialog._reorder_category,
                            lambda: self.dialog._focus_category(name))

        # Drag source on handle
        drag_src = Gtk.DragSource()
        drag_src.set_actions(Gdk.DragAction.MOVE)
        drag_src.connect("prepare", self._on_drag_prepare)
        drag_src.connect("drag-begin", self._on_drag_begin)
        handle.add_controller(drag_src)

        # Drop target on whole row
        drop = Gtk.DropTarget(actions=Gdk.DragAction.MOVE)
        drop.set_gtypes([CategoryRow])
        drop.connect("drop", self._on_drop)
        self.add_controller(drop)

    def _on_drag_prepare(self, source, x, y):
        return Gdk.ContentProvider.new_for_value(self)

    def _on_drag_begin(self, source, drag):
        icon = Gtk.DragIcon.get_for_drag(drag)
        lbl = Gtk.Label(label=self.cat_name)
        lbl.add_css_class("caption")
        lbl.set_margin_top(6)
        lbl.set_margin_bottom(6)
        lbl.set_margin_start(12)
        lbl.set_margin_end(12)
        icon.set_child(lbl)

    def _on_drop(self, target, dragged_row, x, y):
        if dragged_row is self:
            return False
        self.dialog._reorder_category(dragged_row, self)
        return True


# --------------------------------------------------------------------------
# Manage Categories dialog
# --------------------------------------------------------------------------


class ManageCategoriesDialog(Adw.Dialog):
    def __init__(self, main_win):
        super().__init__()
        self.main_win = main_win

        header, clamp = make_dialog_scaffold(
            self, _("Manage Categories"), width=420, height=460, clamp_max=400, margin=12)
        self._undo_toasts: list[Adw.Toast] = []
        self.connect("closed", self._on_closed)
        # Its own toast overlay: the main window's sits under this dialog, so an Undo shown there
        # would be hidden until the dialog closed (ROLO-0013).
        toolbar = self.get_child()
        self.set_child(None)
        self._toast_overlay = Adw.ToastOverlay(child=toolbar)
        self.set_child(self._toast_overlay)

        done_btn = Gtk.Button(label=_("Done"), can_shrink=True)
        done_btn.add_css_class("suggested-action")
        done_btn.connect("clicked", lambda b: self.close())
        header.pack_end(done_btn)

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)

        # Add new category row
        add_box = Gtk.Box(spacing=8)
        self.new_cat_entry = a11y_label(
            Gtk.Entry(placeholder_text=_("New category name..."), hexpand=True), _("New category name"))
        self.new_cat_entry.connect("activate", lambda e: self._add_category())
        add_box.append(self.new_cat_entry)
        add_btn = Gtk.Button(label=_("Add"))
        add_btn.add_css_class("suggested-action")
        add_btn.connect("clicked", lambda b: self._add_category())
        add_box.append(add_btn)
        vbox.append(add_box)

        # ROLO-0070: why an add or a rename did nothing, instead of silence.
        self.status = Gtk.Label(xalign=0, wrap=True)
        self.status.add_css_class("error")
        self.status.set_visible(False)
        vbox.append(self.status)

        # Category list
        self.cat_listbox = Gtk.ListBox()
        self.cat_listbox.set_selection_mode(Gtk.SelectionMode.NONE)
        self.cat_listbox.add_css_class("boxed-list")
        vbox.append(self.cat_listbox)

        self._rebuild_list()

        clamp.set_child(vbox)

    def _rebuild_list(self):
        clear_container(self.cat_listbox)

        groups = entries_by_category(self.main_win.vault)
        for cat_name in self.main_win.vault["categories"]:
            count = len(groups.get(cat_name, []))
            row = CategoryRow(self, cat_name, count)
            self.cat_listbox.append(row)

    def _focus_category(self, name):
        for row in self.cat_listbox:
            if isinstance(row, CategoryRow) and row.cat_name == name:
                row.grab_focus()
                return

    def _show_status(self, msg):
        self.status.set_text(msg)
        self.status.set_visible(bool(msg))

    def _add_category(self):
        name = self.new_cat_entry.get_text().strip()
        if not name:
            self._show_status(_("Type a name for the new category."))
            return
        if not add_category(self.main_win.vault, name):
            self._show_status(_("A category named “{name}” already exists.").format(name=name))
            return
        self._show_status("")
        self.main_win._save()
        self.new_cat_entry.set_text("")
        self._rebuild_list()
        self.main_win._refresh_list()

    def _rename_category(self, row):
        dialog = Adw.AlertDialog(heading=_("Rename category"), body=_('Enter a new name for "{name}":').format(name=row.cat_name))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("rename", _("Rename"))
        dialog.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("rename")
        dialog.set_close_response("cancel")

        entry = Gtk.Entry(text=row.cat_name, activates_default=True)
        entry.set_margin_start(24)
        entry.set_margin_end(24)
        dialog.set_extra_child(entry)

        def on_response(d, response):
            if response == "rename":
                new_name = entry.get_text().strip()
                if not new_name:
                    self._show_status(_("A category name cannot be empty."))
                elif new_name != row.cat_name and new_name in self.main_win.vault["categories"]:
                    self._show_status(
                        _("A category named “{name}” already exists. Categories cannot be "
                          "merged by renaming — move the entries, then delete the empty "
                          "one.").format(name=new_name))
                elif new_name != row.cat_name:
                    self._show_status("")
                    old_name = row.cat_name
                    rename_category(self.main_win.vault, old_name, new_name)
                    # Update collapsed set
                    if old_name in self.main_win._collapsed_categories:
                        self.main_win._collapsed_categories.discard(old_name)
                        self.main_win._collapsed_categories.add(new_name)
                    self.main_win._save()
                    self._rebuild_list()
                    self.main_win._refresh_list()

        dialog.connect("response", on_response)
        dialog.present(self)

    def _delete_category(self, row):
        groups = entries_by_category(self.main_win.vault)
        count = len(groups.get(row.cat_name, []))
        body = _('Delete category "{name}"?').format(name=row.cat_name)
        if count:
            body += "\n" + ngettext("{n} entry will be moved to Uncategorised.",
                                    "{n} entries will be moved to Uncategorised.",
                                    count).format(n=count)

        dialog = Adw.AlertDialog(heading=_("Delete category"), body=body)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("delete", _("Delete"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")

        def on_response(d, response):
            if response == "delete":
                self._finish_delete_category(row.cat_name)

        dialog.connect("response", on_response)
        dialog.present(self)

    def _finish_delete_category(self, name):
        main = self.main_win
        vault = main.vault
        main._collapsed_categories.discard(name)
        record = delete_category(vault, name)
        saved = main._save()
        self._rebuild_list()
        main._refresh_list()
        if not saved:
            return

        def undo():
            if main.vault is not vault:  # locked or restored since: not this vault any more
                return
            restore_category(vault, record)
            main._save()
            self._rebuild_list()
            main._refresh_list()
        toast = show_undo_toast(
            self._toast_overlay, _('Category "{name}" deleted').format(name=name), undo)
        # undo() holds the vault, which a lock must not leave reachable (as _drop_undo).
        self._undo_toasts.append(toast)
        self._last_undo_toast = toast

    def _on_closed(self, *_args):
        for toast in self._undo_toasts:
            toast.dismiss()
        self._undo_toasts = []
        self._last_undo_toast = None

    def _reorder_category(self, dragged_row, target_row):
        cats = self.main_win.vault["categories"]
        if dragged_row.cat_name not in cats or target_row.cat_name not in cats:
            return  # stale row reference (matches _reorder_field's guard)
        cats[:] = move_item(cats, dragged_row.cat_name, target_row.cat_name)
        self.main_win._save()
        self._rebuild_list()
        self.main_win._refresh_list()


# --------------------------------------------------------------------------
# Update prompt (ROLO-0037)
# --------------------------------------------------------------------------


class UpdateDialog(Adw.AlertDialog):
    """Offers an update, which is verified once downloaded: Later / Skip this version / Update now (INV-7).

    Deliberately not auto-installing. A password manager replacing its own binary unattended
    is a lot of trust for a little convenience, and it removes the user's chance to read what
    changed.
    """

    def __init__(self, main_win, info):
        # info.notes is the GitHub release body: fetched over TLS but NOT covered by the Ed25519
        # signature, which covers the asset's bytes, name and version (INV-18). So this is unauthenticated
        # remote text rendering inside a native-looking dialog in a password manager. Strip the
        # control and bidi-override characters that would let it disguise itself as app UI --
        # markup is already off, since AdwAlertDialog:body-use-markup defaults FALSE.
        # str.isprintable() is False for every Cf format character, which is the whole
        # bidi-override family (U+202A-U+202E, U+200E/F, U+2066-U+2069) as well as the C0/C1
        # controls -- so it covers the attack on its own. An explicit range here would have to
        # spell those codepoints out, and writing them as literals puts real bidi overrides into
        # this source file: the Trojan Source hazard, introduced by the guard against it.
        notes = "".join(
            ch for ch in (info.notes or "") if ch in "\n\t" or ch.isprintable()
        ).strip()
        if len(notes) > 1500:
            notes = notes[:1500].rstrip() + "\n\n(...)"
        super().__init__(
            heading=_("Tinbox {version} is available").format(version=info.version),
            body=(_("You have {version}.").format(version=__version__)
                  + (f"\n\n{notes}" if notes else "")),
        )
        self.main_win = main_win
        self.info = info
        self.add_response("later", _("Later"))
        self.add_response("skip", _("Skip This Version"))
        self.add_response("update", _("Update Now"))
        self.set_response_appearance("update", Adw.ResponseAppearance.SUGGESTED)
        self.set_default_response("later")
        self.set_close_response("later")
        self.connect("response", self._on_response)

    def _on_response(self, _dialog, response):
        # "Later" persists nothing, by design (INV-7).
        if response == "update":
            self.main_win._start_update_download(self.info)  # keeps the flow claimed
            return
        if response == "skip":
            skip_update_version(self.info.version)
            self.main_win._toast(_("Skipping Tinbox {version}").format(version=self.info.version))
        self.main_win._set_update_busy(False)


# ===========================================================================
# Application
# ===========================================================================


CUSTOM_CSS = """
/* Every colour here is a palette name (@rolo_*) defined by theme_css() (ROLO-0015). */

/* ══════════════════════════════════════════════
   Gradient backgrounds
   ══════════════════════════════════════════════ */

.main-split {
    background-image: linear-gradient(160deg, @rolo_bg_1 0%, @rolo_bg_2 35%, @rolo_bg_3 65%, @rolo_bg_1 100%);
}

.sidebar-box {
    background-image: linear-gradient(180deg, @rolo_sidebar_1 0%, @rolo_sidebar_2 100%);
    border-right: 1px solid alpha(@rolo_accent, 0.08);
}

/* Right to left (ROLO-0101): GTK's CSS has no border-inline-start, so every one-sided border
   has a :dir(rtl) twin moving it to the other side. tests/test_themes.py checks each has one. */
.sidebar-box:dir(rtl) {
    border-right: none;
    border-left: 1px solid alpha(@rolo_accent, 0.08);
}

/* Unlock window */
window.background {
    background-image: linear-gradient(160deg, @rolo_bg_1 0%, @rolo_bg_dialog 50%, @rolo_bg_1 100%);
}

/* ══════════════════════════════════════════════
   Glass effect for cards & panels
   ══════════════════════════════════════════════ */

/* Boxed lists (field cards, import list, password rows) */
.boxed-list {
    background: @rolo_card_bg;
    border: 1px solid @rolo_card_border;
    border-radius: 12px;
    box-shadow:
        0 4px 16px @rolo_shadow,
        inset 0 1px 0 @rolo_highlight;
}

.boxed-list row {
    background: transparent;
    border-bottom: 1px solid @rolo_row_line;
}

.boxed-list row:last-child {
    border-bottom: none;
}

/* ── Field category left-border colours (checked against colourblindness simulations) ── */
.field-credential { border-left: 3px solid @rolo_field_credential; }
.field-key        { border-left: 3px solid @rolo_field_key; }
.field-identity   { border-left: 3px solid @rolo_field_identity; }
.field-url        { border-left: 3px solid @rolo_field_url; }
.field-date       { border-left: 3px solid @rolo_field_date; }
.field-other      { border-left: 3px solid @rolo_field_other; }
.field-credential:dir(rtl) { border-left: none; border-right: 3px solid @rolo_field_credential; }
.field-key:dir(rtl)        { border-left: none; border-right: 3px solid @rolo_field_key; }
.field-identity:dir(rtl)   { border-left: none; border-right: 3px solid @rolo_field_identity; }
.field-url:dir(rtl)        { border-left: none; border-right: 3px solid @rolo_field_url; }
.field-date:dir(rtl)       { border-left: none; border-right: 3px solid @rolo_field_date; }
.field-other:dir(rtl)      { border-left: none; border-right: 3px solid @rolo_field_other; }

/* Notes frame: glass card, in its own colour apart from the field categories */
.notes-frame {
    background: @rolo_notes_bg;
    border: 1px solid alpha(@rolo_notes, 0.25);
    border-left: 3px solid @rolo_notes;
    border-radius: 10px;
    padding: 4px 8px;
    box-shadow:
        0 2px 12px @rolo_shadow_soft,
        inset 0 1px 0 @rolo_highlight;
}

.notes-frame:dir(rtl) {
    border-left: 1px solid alpha(@rolo_notes, 0.25);
    border-right: 3px solid @rolo_notes;
}

/* Navigation sidebar rows: glass on hover/select */
.navigation-sidebar {
    background: transparent;
}

.navigation-sidebar row {
    border-radius: 8px;
    margin: 2px 6px;
    padding: 2px;
    transition: background 150ms ease;
}

.navigation-sidebar row:hover {
    background: @rolo_hover;
}

.navigation-sidebar row:selected {
    background: alpha(@rolo_accent, 0.15);
    border-left: 3px solid @rolo_accent;
    box-shadow: inset 0 1px 0 @rolo_highlight;
}

.navigation-sidebar row:selected:dir(rtl) {
    border-left: none;
    border-right: 3px solid @rolo_accent;
}

/* Action buttons: glass pill style */
.reveal-btn, .edit-btn {
    background: @rolo_pill_bg;
    border: 1px solid @rolo_pill_border;
    border-radius: 8px;
    box-shadow: 0 2px 8px @rolo_shadow_soft;
    padding: 6px 14px;
    transition: background 150ms ease, border-color 150ms ease;
}

.reveal-btn:hover {
    background: @rolo_reveal_hover_bg;
    border-color: @rolo_reveal_hover_border;
}

.edit-btn:hover {
    background: alpha(@rolo_accent, 0.1);
    border-color: alpha(@rolo_accent, 0.3);
}

/* Search entry: glass style */
.sidebar-box searchentry {
    background: @rolo_card_bg;
    border: 1px solid @rolo_card_border;
    border-radius: 8px;
    box-shadow: inset 0 1px 0 @rolo_highlight;
}

.sidebar-box searchentry:focus-within {
    background: @rolo_card_bg_strong;
    border-color: alpha(@rolo_accent, 0.5);
    box-shadow:
        inset 0 1px 0 @rolo_highlight,
        0 0 0 2px alpha(@rolo_accent, 0.2);
}

/* ══════════════════════════════════════════════
   Text & colour accents
   ══════════════════════════════════════════════ */

/* Entry name in detail view */
.entry-title {
    color: @rolo_accent_text;
    text-shadow: 0 0 20px alpha(@rolo_glow, 0.3);
}

/* Sensitive field mask */
.field-masked {
    color: @rolo_masked;
    font-style: italic;
    letter-spacing: 2px;
}

/* Large type (ROLO-0128): the line under a character says digit or symbol without colour */
.large-char {
    font-family: monospace;
    font-size: 2.6em;
    font-weight: 700;
    padding: 0 8px;
    border-bottom: 4px solid transparent;
}

.large-digit {
    color: @rolo_accent_text;
    border-bottom: 4px solid @rolo_accent;
}

.large-symbol {
    color: @rolo_revealed;
    border-bottom: 4px dashed @rolo_revealed;
}

/* Revealed sensitive value */
.field-revealed-sensitive {
    color: @rolo_revealed;
    text-shadow: 0 0 12px alpha(@rolo_glow, 0.15);
}

/* TOTP live code row (ROLO-0006) */
.totp-row {
    opacity: 0.92;
}
.totp-code {
    font-family: monospace;
    font-size: 1.25em;
    font-weight: bold;
    letter-spacing: 2px;
    color: @rolo_accent_text;
}
.totp-remaining {
    font-size: 0.85em;
    color: @rolo_muted;
    min-width: 26px;
}
/* The countdown ring draws in its CSS colour (_draw_totp_ring). */
.totp-ring {
    color: @rolo_accent_text;
}

/* Copy button */
.copy-btn {
    border-radius: 6px;
    transition: color 150ms ease, background 150ms ease;
}

.copy-btn:hover {
    color: @rolo_accent_text;
    background: alpha(@rolo_accent, 0.1);
}

/* Timestamp styling */
.timestamp {
    color: @rolo_dim;
    font-size: 0.85em;
}

/* Reveal button */
.reveal-btn {
    color: @rolo_revealed;
}

/* Edit button */
.edit-btn {
    color: @rolo_accent_text;
}

/* Count label */
.count-label {
    color: @rolo_accent_text;
    font-weight: bold;
    text-shadow: 0 0 16px alpha(@rolo_glow, 0.2);
}

/* Unlock dialog title */
.unlock-title {
    color: @rolo_accent_text;
    font-size: 1.6em;
    font-weight: 800;
    text-shadow: 0 0 24px alpha(@rolo_glow, 0.35);
}

/* Separator gets a subtle glow */
separator {
    background: linear-gradient(90deg,
        transparent 0%,
        alpha(@rolo_accent, 0.3) 50%,
        transparent 100%);
    min-height: 1px;
}

/* Header bar: blend with gradient */
headerbar {
    background: @rolo_headerbar_bg;
    border-bottom: 1px solid @rolo_headerbar_border;
    box-shadow: 0 1px 4px @rolo_shadow_soft;
}

/* Suggested-action buttons (Create Vault, Unlock, Save, Import) */
button.suggested-action {
    background: linear-gradient(135deg, @rolo_accent_bg_dark 0%, @rolo_accent_bg 100%);
    color: #ffffff;
    border: 1px solid alpha(@rolo_accent, 0.3);
    box-shadow:
        0 2px 8px alpha(@rolo_glow, 0.3),
        inset 0 1px 0 alpha(#ffffff, 0.1);
}

button.suggested-action:hover {
    background: linear-gradient(135deg, @rolo_accent_bg 0%, @rolo_accent_bg 100%);
    box-shadow:
        0 4px 16px alpha(@rolo_glow, 0.4),
        inset 0 1px 0 alpha(#ffffff, 0.12);
}

/* Destructive button glow */
button.destructive-action {
    box-shadow: 0 2px 8px @rolo_destructive_glow;
}

button.destructive-action:hover {
    box-shadow: 0 4px 16px @rolo_destructive_glow_strong;
}

/* Password entry rows: blend with glass */
row.entry {
    background: transparent;
}

/* ── Field editor (Add/Edit dialog) ── */
.field-editor-list {
    background: @rolo_notes_bg;
}

.field-editor-list row {
    background: transparent;
    border-bottom: 1px solid @rolo_row_line;
    transition: background 150ms ease;
}

.field-editor-list row:hover {
    background: @rolo_hover_soft;
}

/* ── Category header rows in sidebar ── */
.category-header-row {
    background: transparent;
}

.category-header-row:hover {
    background: @rolo_hover_soft;
}

.navigation-sidebar .category-header-row:selected {
    background: transparent;
    border-left: none;
    box-shadow: none;
}

.navigation-sidebar .category-header-row:selected:dir(rtl) {
    border-right: none;
}

.category-header-label {
    color: @rolo_muted;
    font-size: 0.75em;
    font-weight: 800;
    letter-spacing: 1.5px;
}

.category-count {
    background: @rolo_count_bg;
    border-radius: 10px;
    color: @rolo_muted;
    font-size: 0.75em;
    font-weight: 600;
    min-width: 20px;
    padding: 1px 6px;
}

.category-drop-hover {
    background: alpha(@rolo_accent, 0.15);
    border-radius: 8px;
    box-shadow: 0 0 8px alpha(@rolo_accent, 0.3);
}
"""


class RecycleBinDialog(Adw.Dialog):
    """The deleted entries, newest first, each with Restore and Delete Forever, plus Empty Bin
    (ROLO-0117). The bin itself is vault["trash"]; this only lists and acts on it."""

    def __init__(self, main_win):
        super().__init__()
        self.main_win = main_win
        header, clamp = make_dialog_scaffold(
            self, _("Recycle Bin"), width=460, height=520, clamp_max=440, margin=16)
        # Its own toast overlay, as ManageCategoriesDialog has: the main window's sits under
        # this dialog, so its toasts would stay hidden until the dialog closed.
        toolbar = self.get_child()
        self.set_child(None)
        self._toast_overlay = Adw.ToastOverlay(child=toolbar)
        self.set_child(self._toast_overlay)
        self.empty_btn = Gtk.Button(label=_("Empty Bin"), can_shrink=True)
        self.empty_btn.add_css_class("destructive-action")
        self.empty_btn.connect("clicked", lambda _b: self._confirm_purge(None))
        header.pack_end(self.empty_btn)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        clamp.set_child(self.box)
        self._rebuild()

    _toast = MainWindow._toast   # reads only self._toast_overlay, which this dialog has

    def _rebuild(self):
        clear_container(self.box)
        trash = self.main_win.vault["trash"]
        self.empty_btn.set_sensitive(bool(trash))
        if not trash:
            self.box.append(Adw.StatusPage(
                icon_name="user-trash-symbolic", title=_("The bin is empty"),
                description=_("Deleted entries wait here until you empty the bin.")))
            return
        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")

        def when_deleted(item):
            stamp = parse_stamp(item[1].get("deleted"))
            return stamp.timestamp() if stamp is not None else 0.0

        newest_first = sorted(trash.items(), key=when_deleted, reverse=True)
        for eid, entry in newest_first:
            # str(): a hand-edited vault can hold anything here, and one bad entry must not stop
            # the bin opening, which would strand every other entry in it.
            when = str(entry.get("deleted") or "")[:16].replace("T", " ")
            # Row titles are Pango markup, so a name like "AT&T" must be escaped.
            name = str(entry.get("name", ""))
            row = Adw.ActionRow(title=GLib.markup_escape_text(name),
                                subtitle=GLib.markup_escape_text(
                                    _("Deleted: {date}").format(date=when)))
            restore_btn = a11y_label(
                Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER,
                           tooltip_text=_("Restore")),
                _('Restore "{name}"').format(name=name))
            restore_btn.add_css_class("flat")
            restore_btn.connect("clicked", lambda _b, e=eid: self._restore(e))
            purge_btn = a11y_label(
                Gtk.Button(icon_name="edit-delete-symbolic", valign=Gtk.Align.CENTER,
                           tooltip_text=_("Delete Forever")),
                _('Delete "{name}" forever').format(name=name))
            purge_btn.add_css_class("flat")
            purge_btn.connect("clicked", lambda _b, e=eid: self._confirm_purge([e]))
            row.add_suffix(restore_btn)
            row.add_suffix(purge_btn)
            listbox.append(row)
        self.box.append(listbox)

    def _restore(self, entry_id):
        win = self.main_win
        name = win.vault["trash"][entry_id]["name"]
        if restore_from_trash(win.vault, [entry_id]):
            saved = win._save()   # a failed save reports itself
            win._refresh_list(select_id=entry_id)
            if saved:
                self._toast(_('Restored "{name}"').format(name=name))
        else:
            # The only way restore skips: a live entry already has this id.
            self._toast(_('"{name}" is already in your entries').format(name=name))
        self._rebuild()

    def _confirm_purge(self, entry_ids):
        """Ask before deleting for good; None means everything in the bin."""
        trash = self.main_win.vault["trash"]
        if entry_ids is None:
            n = len(trash)
            heading = _("Empty the bin?")
            body = ngettext("{n} entry will be deleted forever. This cannot be undone.",
                            "{n} entries will be deleted forever. This cannot be undone.",
                            n).format(n=n)
        else:
            heading = _("Delete forever?")
            body = _('"{name}" will be deleted forever. This cannot be undone.').format(
                name=trash[entry_ids[0]]["name"])
        dialog = Adw.AlertDialog(heading=heading, body=body)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("purge", _("Delete Forever"))
        dialog.set_response_appearance("purge", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.set_close_response("cancel")
        dialog.connect("response", self._on_purge_response, entry_ids)
        dialog.present(self)

    def _on_purge_response(self, _dialog, response, entry_ids):
        win = self.main_win
        if response != "purge" or win.vault is None:
            return
        n = purge_trash(win.vault, entry_ids)
        if win._save():   # a failed save reports itself
            self._toast(ngettext("{n} entry deleted forever", "{n} entries deleted forever",
                                 n).format(n=n))
        self._rebuild()


LARGE_TYPE_MAX = 128  # characters; each is a widget, and a longer value is no longer read off


def qr_texture(grid):
    """A picture of a qr_code() result: black on white in every theme, as readers expect, with the
    white border of four squares they need."""
    dot, border = 8, 4
    side = len(grid) + 2 * border
    white = [False] * side
    pixels = b"".join(b"".join((b"\x00" if black else b"\xff") * (3 * dot) for black in row) * dot
                      for row in ([white] * border + [[False] * border + row + [False] * border
                                                      for row in grid] + [white] * border))
    side *= dot
    return Gdk.MemoryTexture.new(side, side, Gdk.MemoryFormat.R8G8B8, GLib.Bytes.new(pixels), side * 3)


class LargeTypeDialog(Adw.Dialog):
    """One value in large, numbered characters, to read or type elsewhere (ROLO-0128). With
    *totp_cfg* it shows that 2FA seed's live code instead of *value*. A digit has a solid line
    under it and a symbol a dashed one, so neither is told apart by colour alone. *qr* is what
    qr_payload gave, shown as a QR code when asked for or when the value is too long to spell out."""

    def __init__(self, label, value="", totp_cfg=None, qr=("", "")):
        super().__init__()
        self._qr = qr
        self._cfg = totp_cfg
        self._shown = None
        self._tick_id = None
        _header, clamp = make_dialog_scaffold(
            self, label, width=560, height=-1, clamp_max=540, margin=16)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        qr_only = totp_cfg is None and len(value) > LARGE_TYPE_MAX
        # A FlowBox for its arrow keys; it must fill the width (see WrapLayout).
        self.cells = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=8,
                                 row_spacing=8, accessible_role=Gtk.AccessibleRole.GROUP,
                                 max_children_per_line=16, visible=not qr_only)
        self.cells.set_direction(Gtk.TextDirection.LTR)  # position 1 is on the left, always
        body.append(self.cells)
        if not qr_only:
            legend = wrapping_line(self._cell("0", _("Digit")), self._cell("#", _("Symbol")), spacing=16)
            body.append(legend)
        self.remaining = Gtk.Label(xalign=0, visible=totp_cfg is not None)
        body.append(self.remaining)
        self.qr_button = Gtk.Button(label=_("Show a QR code"), halign=Gtk.Align.CENTER,
                                    visible=_qr_fits(qr[0]))
        self.qr_button.connect("clicked", self._show_qr)
        body.append(self.qr_button)
        self.qr_picture = Gtk.Picture(visible=False, height_request=280, halign=Gtk.Align.CENTER,
                                      alternative_text=_("QR code"))
        body.append(self.qr_picture)
        self.qr_hint = Gtk.Label(visible=False, wrap=True, justify=Gtk.Justification.CENTER)
        body.append(self.qr_hint)
        clamp.set_child(body)
        self.connect("closed", self._on_closed)
        if qr_only:
            self._show_qr(self.qr_button)
        elif totp_cfg is None:
            self._show(value)
        else:
            self._tick()
            self._tick_id = GLib.timeout_add_seconds(1, self._tick)

    @staticmethod
    def _cell(char, caption):
        cell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        big = keep_digit_order(Gtk.Label(label=char))  # a mirrored window flips "(" to ")"
        if char == " ":
            big.set_label("\N{OPEN BOX}")
            a11y_label(big, _("Space"))
        elif not char.isprintable():  # a tab or another character that draws nothing
            big.set_label(f"U+{ord(char):04X}")
        big.add_css_class("large-char")
        if char.isdigit():
            big.add_css_class("large-digit")
        elif not char.isalpha():
            big.add_css_class("large-symbol")
        cell.append(big)
        small = Gtk.Label(label=caption)
        small.add_css_class("caption")
        cell.append(small)
        return cell

    def _show(self, value):
        if value == self._shown:
            return
        self._shown = value
        self.cells.remove_all()
        for i, char in enumerate(value, 1):
            # Focusable, so the arrow keys step through a long value and scroll it, and a screen
            # reader says one character at a time.
            self.cells.append(a11y_label(Gtk.FlowBoxChild(child=self._cell(char, str(i))),
                                         f"{i}: {_('Space') if char == ' ' else char}"))

    def _show_qr(self, _button):
        text, hint = self._qr
        self.qr_picture.set_paintable(qr_texture(qr_code(text)))
        self.qr_picture.set_visible(True)
        self.qr_hint.set_text(hint)
        self.qr_hint.set_visible(True)
        self.qr_button.set_visible(False)

    def _tick(self):
        now, cfg = time.time(), self._cfg
        self._show(totp_code(cfg["secret"], now, cfg["digits"], cfg["period"], cfg["algorithm"]))
        n = totp_remaining(now, cfg["period"])
        self.remaining.set_text(ngettext("Changes in {n} second", "Changes in {n} seconds", n).format(n=n))
        return True  # repeat until _on_closed

    def _on_closed(self, *_args):
        """Stop the clock and drop the value, a lock included."""
        if self._tick_id is not None:
            GLib.source_remove(self._tick_id)
            self._tick_id = None
        self._cfg = self._shown = None
        self._qr = ("", "")
        self.qr_picture.set_paintable(None)
        self.qr_hint.set_text("")
        self.cells.remove_all()


class HistoryDialog(Adw.Dialog):
    """An entry's earlier versions, newest first, each with its fields and Restore, plus Clear
    History (ROLO-0118). The detail pane offers it only while the entry has a version."""

    def __init__(self, main_win, entry_id):
        super().__init__()
        self.main_win = main_win
        self.entry_id = entry_id
        self._revealed = False
        self._secrets = []   # (label widget, value) of each sensitive field shown
        header, clamp = make_dialog_scaffold(
            self, _("Earlier Versions"), width=460, height=520, clamp_max=440, margin=16)
        # Its own toast overlay, for the reason RecycleBinDialog gives.
        toolbar = self.get_child()
        self.set_child(None)
        self._toast_overlay = Adw.ToastOverlay(child=toolbar)
        self.set_child(self._toast_overlay)
        clear_btn = Gtk.Button(label=_("Clear History"), can_shrink=True)
        clear_btn.add_css_class("destructive-action")
        clear_btn.connect("clicked", self._on_clear)
        header.pack_end(clear_btn)
        self.reveal_btn = Gtk.Button(halign=Gtk.Align.START, can_shrink=True)
        self.reveal_btn.add_css_class("reveal-btn")
        self.reveal_btn.connect("clicked", self._on_toggle_reveal)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        body.append(self.reveal_btn)
        body.append(self.box)
        clamp.set_child(body)
        self.connect("closed", self._on_closed)
        self._rebuild()

    _toast = MainWindow._toast   # these two use only what this dialog has too
    _confirm_destructive = MainWindow._confirm_destructive

    @staticmethod
    def _when(version):
        # str(): a hand-edited vault can hold anything here. To the second, as the detail pane
        # shows it: two edits inside one minute must not read alike.
        return str(version["modified"])[:19].replace("T", " ")

    def _rebuild(self):
        clear_container(self.box)
        self._secrets = []
        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")
        history = self.main_win.vault["entries"][self.entry_id]["history"]
        for index in reversed(range(len(history))):
            listbox.append(self._version_row(index, history[index]))
        self.box.append(listbox)
        self._apply_reveal()

    def _version_row(self, index, version):
        """One version, folded: its name and date. Unfolding shows its fields and notes."""
        when = self._when(version)
        # Row titles and subtitles are Pango markup, so a name like "AT&T" must be escaped.
        row = Adw.ExpanderRow(
            title=GLib.markup_escape_text(str(version["name"])),
            subtitle=GLib.markup_escape_text(_("Modified: {date}").format(date=when)))
        restore_btn = a11y_label(
            Gtk.Button(icon_name="edit-undo-symbolic", valign=Gtk.Align.CENTER,
                       tooltip_text=_("Restore")),
            _("Restore the version from {date}").format(date=when) if when else _("Restore"))
        restore_btn.add_css_class("flat")
        restore_btn.connect("clicked", lambda _b: self._restore(index))
        row.add_suffix(restore_btn)
        for field in version["fields"]:
            row.add_row(self._field_row(field))
        if version["notes"]:
            row.add_row(Adw.ActionRow(title=_("Notes"),
                                      subtitle=GLib.markup_escape_text(str(version["notes"]))))
        return row

    def _field_row(self, field):
        label, value = str(field["label"]), str(field["value"])
        row = Adw.ActionRow(title=GLib.markup_escape_text(label))
        val_label = stored_value_label(value)
        row.add_suffix(val_label)
        if field_is_sensitive(field):
            self._secrets.append((val_label, value))
        copy_btn = a11y_label(
            Gtk.Button(icon_name="edit-copy-symbolic", valign=Gtk.Align.CENTER,
                       tooltip_text=_("Copy {label}").format(label=label)),
            _("Copy {label}").format(label=label))
        copy_btn.add_css_class("flat")
        copy_btn.connect("clicked",
                         lambda _b: self.main_win._copy_value(value, label, self._toast))
        row.add_suffix(copy_btn)
        return row

    def _apply_reveal(self):
        """Mask or show the sensitive values where they stand: a rebuild would fold the row the
        user has open."""
        self.reveal_btn.set_label(_("Hide sensitive") if self._revealed else _("Reveal sensitive"))
        self.reveal_btn.set_visible(bool(self._secrets))
        for val_label, value in self._secrets:
            val_label.set_text(value if self._revealed else MASK)
            # Otherwise a screen reader spells out eight bullet characters (ROLO-0017).
            a11y_label(val_label, value if self._revealed else _("Hidden value"))

    def _on_toggle_reveal(self, _btn):
        self._revealed = not self._revealed
        self._apply_reveal()

    def _restore(self, index):
        win = self.main_win
        version = win.vault["entries"][self.entry_id]["history"][index]
        when, name = self._when(version), str(version["name"])
        restore_version(win.vault, self.entry_id, index)
        saved = win._save()   # a failed save reports itself
        self._refresh_window()
        self._rebuild()
        if saved:
            self._toast(_("Restored the version from {date}").format(date=when) if when
                        else _('Restored "{name}"').format(name=name))

    def _refresh_window(self):
        self.main_win._refresh_list(select_id=self.entry_id)
        self.main_win._show_detail(self.entry_id)

    def _on_clear(self, _btn):
        name = self.main_win.vault["entries"][self.entry_id]["name"]
        self._confirm_destructive(
            _("Clear the history?"),
            _('The earlier versions of "{name}" will be deleted forever. This cannot be '
              'undone.').format(name=name),
            "clear", _("Clear History"), self._on_clear_response)

    def _on_clear_response(self, _dialog, response):
        win = self.main_win
        if response != "clear" or win.vault is None:
            return
        clear_history(win.vault, self.entry_id)
        saved = win._save()   # a failed save reports itself
        self._refresh_window()
        self.close()   # nothing left to list
        if saved:
            win._toast(_("History cleared"))

    def _on_closed(self, *_args):
        """Drop the old values: the labels and copy closures hold them as plain text."""
        clear_container(self.box)
        self._secrets = []


class PasswordHealthDialog(Adw.Dialog):
    """Show password and entry health, with an optional offline check on a worker thread.

    The dialog can hide visible passwords and save the user's choice of leaked password list.
    """

    def __init__(self, main_win):
        super().__init__()
        _header, clamp = make_dialog_scaffold(
            self, _("Password Health"), width=460, height=520, clamp_max=440, margin=16)
        self.main_win = main_win
        self._clamp = clamp
        self._closed = False
        self._leaked_stop: threading.Event | None = None
        self._leaked_hashes: set[str] = set()
        self._leaked_error = ""
        self._leaked_save_failed = False
        self._leaked_remember = False  # a newly chosen list, saved once it proves usable
        self.connect("closed", self._on_closed)
        path = load_config().get(LEAKED_LIST_KEY)
        self._use_leaked_list(path if isinstance(path, str) and path else None)

    def _on_closed(self, *_args):
        self._closed = True
        if self._leaked_stop is not None:
            self._leaked_stop.set()

    def _use_leaked_list(self, path, *, remember=False):
        if self._leaked_stop is not None:
            self._leaked_stop.set()
        self._leaked_path = path
        self._leaked_hashes.clear()
        self._leaked_error = ""
        self._leaked_remember = remember
        self._leaked_save_failed = False
        stop = self._leaked_stop = threading.Event() if path else None
        self._fill()
        if stop is not None:
            vault = self.main_win.vault
            # "Hide them" can add findings without starting a second search.
            visible = {id(field) for _eid, field in visible_passwords(vault)}
            hashes = {password_sha1(field["value"])
                      for _eid, _entry, field, _count in _password_fields(vault, visible)}
            try:
                threading.Thread(target=self._check_leaked_worker, daemon=True,
                                 args=(path, hashes, stop)).start()
            except RuntimeError:
                self._finish_leaked_check(stop, set(),
                                          _("Could not start the leaked password check."))

    def _check_leaked_worker(self, path, hashes, stop):
        found = set()
        error = ""
        try:
            found = find_leaked_hashes(path, hashes, stop)
        except LeakedListError as exc:
            error = str(exc)
        except OSError as exc:
            error = _("Could not read the leaked password list.")
            if exc.strerror:
                error = _("Could not read the leaked password list ({reason}).").format(
                    reason=exc.strerror)
        except Exception:  # noqa: BLE001 - a worker failure must leave the checking state
            error = _("The leaked password check failed unexpectedly.")
        GLib.idle_add(self._finish_leaked_check, stop, found, error)

    def _finish_leaked_check(self, stop, found, error):
        if stop is not self._leaked_stop:
            return
        # Also once the window is closed, so closing it early does not lose the choice.
        if self._leaked_remember and not error:
            self._leaked_save_failed = not save_config({LEAKED_LIST_KEY: self._leaked_path})
        if self._closed or self.main_win.vault is None:
            return
        self._leaked_stop = None
        self._leaked_hashes = found
        self._leaked_error = error
        self._fill()

    def _choose_leaked_list(self, _btn):
        chooser = make_file_dialog(_("Choose a leaked password list"), _("Text files"),
                                   pattern="*.txt")
        self.main_win._pick_file(chooser.open, self._leaked_list_chosen)

    def _leaked_list_chosen(self, chooser, result):
        if self._closed or self.main_win.vault is None:
            return
        try:
            gfile = chooser.open_finish(result)
        except GLib.Error:
            return
        path = self.main_win._local_path(gfile)
        if path and not self._closed and self.main_win.vault is not None:
            self._use_leaked_list(path, remember=True)

    def _stop_using_leaked_list(self, _btn):
        self._use_leaked_list(None)
        if not save_config({LEAKED_LIST_KEY: None}):
            self._leaked_save_failed = True
            self._fill()

    def _hide_passwords(self, _btn):
        hide_visible_passwords(self.main_win.vault)
        self.main_win._save()
        if self.main_win._current_entry_id:
            self.main_win._show_detail(self.main_win._current_entry_id)
        self._fill()

    def _fill(self):
        main_win = self.main_win
        findings = audit_passwords(main_win.vault, self._leaked_hashes)
        weak = [f for f in findings if f["strength"] <= 2]
        reused = [f for f in findings if f["reused"]]

        vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        visible_fields = visible_passwords(main_win.vault)
        found = dict.fromkeys((eid, f["label"]) for eid, f in visible_fields)
        checked_visible = []
        if (visible_fields and self._leaked_path and self._leaked_stop is None
                and not self._leaked_error):
            visible_ids = {id(f) for _eid, f in visible_fields}
            checked_visible = [(eid, f) for eid, _entry, f, _count
                               in _password_fields(main_win.vault, visible_ids)
                               if id(f) in visible_ids]
        leaked_visible = [(eid, f["label"]) for eid, f in checked_visible
                          if password_sha1(f["value"]) in self._leaked_hashes]
        leaked = sum(f["leaked"] for f in findings) + len(leaked_visible)
        leaked_rows = set(leaked_visible)
        visible = [{"entry_name": main_win.vault["entries"][eid]["name"], "detail": label,
                    "leaked": (eid, label) in leaked_rows}
                   for eid, label in found]
        self._append_entry_checks(vbox, {"visible": visible})
        if visible:
            hide_btn = Gtk.Button(label=_("Hide them"), halign=Gtk.Align.START)
            hide_btn.connect("clicked", self._hide_passwords)
            vbox.append(hide_btn)
        self._append_entry_checks(vbox, {"expiring": [
            {"entry_name": entry["name"], "detail": entry["expires"]}
            for _eid, entry in expiring_entries(main_win.vault, today())]})

        if not findings and not leaked:
            summary = _("No passwords stored yet.")
        elif not leaked and not weak and not reused:
            summary = ngettext("The {n} password looks strong.", "All {n} passwords look strong.",
                               len(findings)).format(n=len(findings))
        else:
            parts = []
            if leaked:
                parts.append(ngettext("{n} leaked", "{n} leaked", leaked).format(n=leaked))
            if weak:
                parts.append(ngettext("{n} weak or fair", "{n} weak or fair",
                                      len(weak)).format(n=len(weak)))
            if reused:
                parts.append(ngettext("{n} reused", "{n} reused", len(reused)).format(n=len(reused)))
            summary = "   ·   ".join(parts)
        summary_lbl = Gtk.Label(label=summary, xalign=0, wrap=True)
        summary_lbl.add_css_class("title-4")
        vbox.append(summary_lbl)
        self._append_leaked_section(vbox, leaked, bool(findings or checked_visible))

        if findings:
            listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            listbox.add_css_class("boxed-list")
            for f in findings:
                # Row titles are Pango markup, so a name like "AT&T" must be escaped or the
                # row renders blank -- as the detail pane and import preview already do.
                row = Adw.ActionRow(title=GLib.markup_escape_text(f["entry_name"]),
                                    subtitle=GLib.markup_escape_text(f["label"]))
                strength_chip = Gtk.Label(label=f["strength_label"])
                strength_chip.add_css_class("caption")
                strength_chip.add_css_class(
                    "error" if f["strength"] <= 1 else
                    "warning" if f["strength"] == 2 else "success")
                chips = [strength_chip]
                if f["reused"]:
                    reuse_chip = Gtk.Label(label=_("Reused"))
                    reuse_chip.add_css_class("caption")
                    reuse_chip.add_css_class("warning")
                    chips.append(reuse_chip)
                if f["leaked"]:
                    chips.append(self._leaked_chip())
                row.add_suffix(wrapping_line(*chips, spacing=6, valign=Gtk.Align.CENTER))
                listbox.append(row)
            vbox.append(listbox)

        self._append_entry_checks(vbox, audit_entries(main_win.vault))
        self._clamp.set_child(vbox)

    @staticmethod
    def _leaked_chip():
        chip = Gtk.Label(label=_("Leaked"), valign=Gtk.Align.CENTER)
        chip.add_css_class("caption")
        chip.add_css_class("error")
        return chip

    def _append_leaked_section(self, vbox, leaked, has_passwords):
        heading = Gtk.Label(label=_("Leaked passwords"), xalign=0, wrap=True, margin_top=12)
        heading.add_css_class("heading")
        vbox.append(heading)
        if self._leaked_error:
            status = _("{reason} Your passwords were not checked.").format(reason=self._leaked_error)
        elif self._leaked_stop is not None:
            status = _("Checking your passwords against the list…")
        elif not self._leaked_path:
            status = _("Tinbox can compare your passwords with a list of known leaked ones. "
                       "This happens on your computer, and nothing is sent anywhere.")
        elif leaked:
            status = ngettext("{n} password is on the list. Change it everywhere you use it.",
                              "{n} passwords are on the list. Change them everywhere you use them.",
                              leaked).format(n=leaked)
        elif has_passwords:
            status = _("None of the passwords checked is on this list.")
        else:
            status = _("No passwords to check.")
        hint = Gtk.Label(label=status, xalign=0, wrap=True)
        hint.add_css_class("dim-label")
        vbox.append(hint)
        if self._leaked_save_failed:
            warning = Gtk.Label(label=_("Could not save the leaked password list setting."),
                                xalign=0, wrap=True)
            warning.add_css_class("error")
            vbox.append(warning)

        choose = Gtk.Button(label=(_("Choose another list…") if self._leaked_path
                                   else _("Choose the list…")))
        choose.connect("clicked", self._choose_leaked_list)
        if self._leaked_path:
            stop = Gtk.Button(label=_("Stop using the list"))
            stop.connect("clicked", self._stop_using_leaked_list)
            vbox.append(wrapping_line(choose, stop, spacing=6))
        else:
            help_btn = Gtk.Button(label=_("How to get the list"))
            vbox.append(wrapping_line(help_btn, choose, spacing=6))
            instructions = Gtk.Label(label=_(
                "The list is free from Have I Been Pwned and takes tens of gigabytes.\n"
                "1. Install Microsoft's .NET SDK.\n"
                "2. Run {install_command}\n"
                "3. Run {download_command}\n"
                "4. Choose the file {filename} here.").format(
                    install_command="dotnet tool install --global haveibeenpwned-downloader",
                    download_command="haveibeenpwned-downloader pwnedpasswords --single",
                    filename="pwnedpasswords.txt"), xalign=0, wrap=True, selectable=True,
                visible=False)
            instructions.add_css_class("dim-label")
            help_btn.connect("clicked", lambda _btn: instructions.set_visible(
                not instructions.get_visible()))
            vbox.append(instructions)

    @staticmethod
    def _append_entry_checks(vbox, checks):
        """One section per entry check that found something (ROLO-0114): a heading, a line on
        what to do, and the entries. A check that found nothing adds nothing."""
        years = STALE_AFTER_DAYS // 365
        sections = (
            ("visible", _("Passwords shown in the clear"),
             _("Tinbox did not know these were passwords when they were saved, or “Hide” was "
               "turned off for them. Anyone looking at your screen can read them.")),
            ("expiring", _("Expired or expiring soon"),
             ngettext("These run out within {n} day, or already have.",
                      "These run out within {n} days, or already have.",
                      EXPIRY_WARN_DAYS).format(n=EXPIRY_WARN_DAYS)),
            ("insecure_url", _("Insecure web addresses"),
             _("These start with http://, so what you send them is not encrypted. "
               "Use https:// where the site offers it.")),
            ("stale", ngettext("Not updated in over {n} year", "Not updated in over {n} years",
                               years).format(n=years),
             _("Consider changing these passwords.")),
            ("no_2fa", _("No two-step login code saved"),
             _("If the site offers two-step login, turning it on protects the account even if "
               "the password leaks.")),
        )
        for kind, title, advice in sections:
            items = checks.get(kind)
            if not items:
                continue
            heading = Gtk.Label(label=title, xalign=0, wrap=True, margin_top=12)
            heading.add_css_class("heading")
            vbox.append(heading)
            hint = Gtk.Label(label=advice, xalign=0, wrap=True)
            hint.add_css_class("dim-label")
            vbox.append(hint)
            listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
            listbox.add_css_class("boxed-list")
            for item in items:
                detail = item["detail"][:10] if kind == "stale" else item["detail"]
                row = Adw.ActionRow(title=GLib.markup_escape_text(item["entry_name"]),
                                    subtitle=GLib.markup_escape_text(detail))
                if item.get("leaked"):
                    row.add_suffix(PasswordHealthDialog._leaked_chip())
                listbox.append(row)
            vbox.append(listbox)


class ShortcutsDialog(Adw.Dialog):
    """Keyboard-shortcut reference (Ctrl+?). Hand-built because Gtk.ShortcutsWindow is
    deprecated as of GTK 4.18 (this ships against 4.22)."""

    SHORTCUTS: ClassVar[list[tuple[str, str]]] = [
        ("<Control>f", _("Focus search")),
        ("<Control>n", _("Add entry")),
        ("<Control><Shift>c", _("Copy password / secret")),
        ("<Control>b", _("Copy username")),
        ("<Control>t", _("Copy 2FA code")),
        ("<Control>u", _("Copy web address")),
        ("<Control>o", _("Open web address")),
        ("<Control>e", _("Edit entry")),
        ("<Control>d", _("Duplicate entry")),
        ("<Control>p", _("Pin entry to the top, or unpin it")),
        ("<Control>l", _("Lock vault")),
        ("Escape", _("Clear search")),
        ("<Control>a", _("Select every entry in the list")),
        ("<Control>question", _("Keyboard shortcuts")),
        ("<Control>comma", _("Preferences")),
    ]

    def __init__(self):
        super().__init__()
        _header, clamp = make_dialog_scaffold(
            self, _("Keyboard Shortcuts"), width=380, height=-1, clamp_max=340, margin=24)

        listbox = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE)
        listbox.add_css_class("boxed-list")
        for accel, desc in self.SHORTCUTS:
            row = Adw.ActionRow(title=desc)
            row.add_suffix(Gtk.ShortcutLabel(accelerator=accel, valign=Gtk.Align.CENTER))
            listbox.append(row)

        clamp.set_child(listbox)


class ThemeManager:
    """Owns the app's one stylesheet and redraws it when the theme, the accent or the desktop's
    light/dark setting changes (ROLO-0015). Automatic follows the desktop live; Dark, Light and
    High contrast force libadwaita's own widgets to match."""

    def __init__(self, display):
        self.provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_display(
            display, self.provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.style = Adw.StyleManager.get_default()
        conf = load_config()
        self.theme = config_choice(conf, THEME_KEY, THEMES, DEFAULT_THEME)
        self.accent = config_choice(conf, ACCENT_KEY, (ACCENT_SYSTEM, *ACCENT_PRESETS),
                                    DEFAULT_ACCENT)
        size = config_int(conf, TEXT_SIZE_KEY, DEFAULT_TEXT_SIZE)
        self.text_size = size if size in TEXT_SIZES else DEFAULT_TEXT_SIZE
        self._apply_text_size()
        self.palette = ""
        # Kept so a test can detach from the process-wide StyleManager again.
        self.handlers = [self.style.connect("notify::dark", lambda *_: self._restyle())]
        if self.follows_system_accent_supported():
            self.handlers.append(
                self.style.connect("notify::accent-color-rgba", lambda *_: self._restyle()))
        self.apply()

    def follows_system_accent_supported(self) -> bool:
        """Whether the desktop hands over an accent colour at all. libadwaita before 1.6 has no
        accent API, and a desktop without the portal setting reports no support."""
        return (hasattr(self.style, "get_system_supports_accent_colors")
                and self.style.get_system_supports_accent_colors())

    def accent_hex(self) -> str:
        if self.accent in ACCENT_PRESETS:
            return ACCENT_PRESETS[self.accent]
        if self.follows_system_accent_supported():
            rgba = self.style.get_accent_color_rgba()
            return _rgb_hex((rgba.red, rgba.green, rgba.blue))
        return FALLBACK_ACCENT

    def apply(self) -> None:
        scheme = {"auto": Adw.ColorScheme.DEFAULT,
                  "light": Adw.ColorScheme.FORCE_LIGHT}.get(self.theme, Adw.ColorScheme.FORCE_DARK)
        if self.style.get_color_scheme() != scheme:
            self.style.set_color_scheme(scheme)  # fires notify::dark when the result changes
        self._restyle()

    def _restyle(self) -> None:
        self.palette = resolve_palette(self.theme, self.style.get_dark())
        css_vars = (Gtk.get_major_version(), Gtk.get_minor_version()) >= (4, 16)
        self.provider.load_from_string(
            theme_css(self.palette, self.accent_hex(), css_vars))

    def set_theme(self, theme: str) -> bool:
        """Switch theme now and remember it. False when the config write failed."""
        self.theme = theme
        self.apply()
        return save_config({THEME_KEY: theme})

    def set_accent(self, accent: str) -> bool:
        self.accent = accent
        self._restyle()
        return save_config({ACCENT_KEY: accent})

    def _apply_text_size(self) -> None:
        """Scale this app's text through GTK's font resolution, which also scales the `sp` unit
        the narrow layout switches on. The reset comes first: it brings back the desktop's own
        value, so sizes never multiply up and 100% goes on following the desktop. At any other
        size a change to the desktop's text size counts from the next start."""
        settings = Gtk.Settings.get_default()
        settings.reset_property("gtk-xft-dpi")
        if self.text_size != DEFAULT_TEXT_SIZE:
            dpi = settings.get_property("gtk-xft-dpi")
            if dpi <= 0:  # GTK's "not set"
                dpi = 96 * 1024
            settings.set_property("gtk-xft-dpi", round(dpi * self.text_size / 100))

    def set_text_size(self, percent: int) -> bool:
        self.text_size = percent
        self._apply_text_size()
        return save_config({TEXT_SIZE_KEY: percent})


def show_whole_value(row: Adw.ComboRow, wrap_mode=Pango.WrapMode.WORD) -> None:
    """Let the row's chosen value wrap. libadwaita cuts it short ("Auto…") when a long subtitle
    takes the width, as in a narrow window or at a large text size (ROLO-0129). Pass WORD_CHAR
    for values the user typed, which can be one long word."""
    factory = Gtk.SignalListItemFactory()
    factory.connect("setup", lambda _f, item: item.set_child(
        Gtk.Label(wrap=True, wrap_mode=wrap_mode, xalign=1, justify=Gtk.Justification.RIGHT)))
    factory.connect("bind", lambda _f, item: item.get_child().set_label(
        item.get_item().get_string()))
    row.set_list_factory(row.get_factory())  # the open list keeps libadwaita's tick
    row.set_factory(factory)


class PreferencesDialog(Adw.PreferencesDialog):
    """The theme and accent colour (ROLO-0015), the text size (ROLO-0129), and the auto-lock and
    clipboard times (ROLO-0130). Each change applies at once and is saved to .rolodex.conf."""

    ACCENT_CHOICES: ClassVar[list[tuple[str, str]]] = (
        [(ACCENT_SYSTEM, _("Follow desktop"))]
        + [(k, ACCENT_NAMES.get(k, k.capitalize())) for k in ACCENT_PRESETS])

    def __init__(self, themes: ThemeManager, win: MainWindow):
        super().__init__(title=_("Preferences"))
        self._themes = themes
        page = Adw.PreferencesPage(title=_("Preferences"), icon_name="preferences-desktop-symbolic")
        group = Adw.PreferencesGroup(title=_("Appearance"))

        theme_keys = list(THEMES)
        self.theme_row = Adw.ComboRow(
            title=_("Theme"), subtitle=_("Automatic follows your desktop's light or dark setting"),
            model=Gtk.StringList.new(list(THEMES.values())))
        self.theme_row.set_selected(theme_keys.index(themes.theme))
        self.theme_row.connect(
            "notify::selected",
            lambda row, _p: self._saved(themes.set_theme(theme_keys[row.get_selected()])))
        group.add(self.theme_row)

        accent_keys = [k for k, _ in self.ACCENT_CHOICES]
        subtitle = ("" if themes.follows_system_accent_supported() else
                    _("Your desktop does not share an accent colour, so Follow desktop uses blue"))
        self.accent_row = Adw.ComboRow(
            title=_("Accent colour"), subtitle=subtitle,
            model=Gtk.StringList.new([label for _, label in self.ACCENT_CHOICES]))
        self.accent_row.set_selected(accent_keys.index(themes.accent))
        self.accent_row.connect(
            "notify::selected",
            lambda row, _p: self._saved(themes.set_accent(accent_keys[row.get_selected()])))
        group.add(self.accent_row)

        self.text_size_row = Adw.ComboRow(
            title=_("Text size"), subtitle=_("Compared with the text size your desktop uses"),
            # Translators: a text size, such as 125%.
            model=Gtk.StringList.new([_("{n}%").format(n=size) for size in TEXT_SIZES]))
        self.text_size_row.set_selected(TEXT_SIZES.index(themes.text_size))
        self.text_size_row.connect(
            "notify::selected",
            lambda row, _p: self._saved(themes.set_text_size(TEXT_SIZES[row.get_selected()])))
        group.add(self.text_size_row)

        page.add(group)

        security = Adw.PreferencesGroup(title=_("Security"))
        self.idle_row = self._duration_row(
            _("Lock automatically after"),
            _('"Never" also stops Tinbox locking when the computer sleeps. '
              'This Flatpak version does not notice when the screen locks.')
            if os.environ.get("FLATPAK_ID") else
            _('"Never" also stops Tinbox locking when the computer sleeps or its screen locks'),
            IDLE_LOCK_CHOICES, win.idle_lock_seconds, win.set_idle_lock_seconds)
        security.add(self.idle_row)
        self.clipboard_row = self._duration_row(
            _("Clear the clipboard after"),
            _("Locking or closing Tinbox also clears anything copied with a copy button"),
            CLIPBOARD_CLEAR_CHOICES, win.clipboard_clear_seconds, win.set_clipboard_clear_seconds)
        security.add(self.clipboard_row)
        self.ask_row = Adw.SwitchRow(
            title=_("Ask for the master password again"), active=win.ask_again,
            subtitle=_("Before showing, copying, editing or exporting what is hidden. Once typed, "
                       "it counts for two minutes."))
        self.ask_row.connect("notify::active", self._on_ask_again, win)
        security.add(self.ask_row)
        page.add(security)
        self.add(page)
        for row in (self.theme_row, self.accent_row, self.text_size_row, self.idle_row,
                    self.clipboard_row):
            show_whole_value(row)

    def _on_ask_again(self, row, _pspec, win) -> None:
        if row.get_active() == win.ask_again:
            return

        def turn_off():
            saved = win.set_ask_again(False)
            row.set_active(False)
            self._saved(saved, _("Could not save this setting. It applies until Tinbox locks."))
        if row.get_active():
            self._saved(win.set_ask_again(True),
                        _("Could not save this setting. It applies until Tinbox locks."))
        else:
            row.set_active(True)  # until the password is typed
            win._with_password(turn_off)

    def _duration_row(self, title, subtitle, offered, current, apply) -> Adw.ComboRow:
        """A row choosing a time. *apply* takes the chosen seconds and returns whether they
        were saved."""
        choices = duration_choices(offered, current)
        row = Adw.ComboRow(title=title, subtitle=subtitle,
                           model=Gtk.StringList.new([duration_label(s) for s in choices]))
        row.set_selected(choices.index(max(0, current)))
        row.connect(
            "notify::selected",
            # The next unlock reads the file again, so an unsaved time ends at the next lock.
            lambda r, _p: self._saved(
                apply(choices[r.get_selected()]),
                _("Could not save this setting. It applies until Tinbox locks.")))
        return row

    def _saved(self, ok: bool, failure: str = "") -> None:
        if not ok:
            self.add_toast(Adw.Toast(title=failure or _(
                "Could not save this setting. It applies until Tinbox closes.")))


class RolodexApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
        self.vault_path = VAULT_FILE
        self.themes = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        # After GTK's init, which sets the direction from GTK's own reading of the locale.
        Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL if catalog_is_rtl(_translations)
                                         else Gtk.TextDirection.LTR)
        # INV-15: remove update temps orphaned by a download whose process did not outlive it.
        sweep_stale_update_temps()
        display = Gdk.Display.get_default()
        if display is None:
            # No display to style. Passing None on raised a TypeError that said nothing about
            # the cause (ROLO-0073); GTK itself reports the missing display when a window opens.
            print("Tinbox: no display available", file=sys.stderr)
            return
        self.themes = ThemeManager(display)

    def do_activate(self):
        # Single-instance app (FLAGS_NONE): a second launch delivers activate() to the running
        # process rather than starting a new one. Without this guard that built a fresh
        # UnlockDialog over the live window, and unlocking it created a SECOND MainWindow --
        # two owners of persistence, each saving the whole vault, so edits made in one were
        # silently destroyed by the next save from the other.
        existing = self.props.active_window
        if existing is not None:
            existing.present()
            return
        is_new = not os.path.exists(self.vault_path)
        win = UnlockDialog(self, self.vault_path, is_new)
        win.present()

    def open_main(self, vault, salt, password, vault_path, key=None, lock=None,
                  fingerprint=None, read_version=None):
        win = MainWindow(self, vault, salt, password, vault_path, key, lock, fingerprint,
                         read_version)
        win.present()


# ROLO-0049: the oldest toolkit this code runs on, each set by an API it calls.
# libadwaita 1.5: Adw.Dialog, Adw.AlertDialog, force_close, get_visible_dialog.
# GTK 4.12: Gtk.CssProvider.load_from_string.
MIN_ADW = (1, 5)
# ROLO-0088: typelibs a frozen build must carry itself (checked by --selftest).
BUNDLED_TYPELIBS = ("Gtk-4.0.typelib", "Gdk-4.0.typelib", "Gsk-4.0.typelib", "Adw-1.typelib")
MIN_GTK = (4, 12)


def toolkit_too_old() -> str | None:
    """A message naming what is too old, or None. Below these the app died with an
    AttributeError at the first missing call -- before any window, with nothing saying why."""
    adw = (Adw.get_major_version(), Adw.get_minor_version())
    gtk = (Gtk.get_major_version(), Gtk.get_minor_version())
    problems = []
    if gtk < MIN_GTK:
        problems.append(f"GTK {'.'.join(map(str, MIN_GTK))} (found {gtk[0]}.{gtk[1]})")
    if adw < MIN_ADW:
        problems.append(f"libadwaita {'.'.join(map(str, MIN_ADW))} (found {adw[0]}.{adw[1]})")
    if not problems:
        return None
    return "Tinbox needs " + " and ".join(problems) + " or newer."


def main():
    too_old = toolkit_too_old()
    if too_old:
        print(too_old, file=sys.stderr)
        sys.exit(1)
    if "--selftest" in sys.argv[1:]:
        # Packaging smoke test. Reaching this line means every module-level import — including
        # `from gi.repository import Adw, Gdk, Gio, GLib, Gtk` (which loads the GTK/libadwaita
        # typelibs + shared libraries) and `cryptography` — succeeded, so the bundled runtime is
        # intact on this OS. CI runs the built binary with --selftest to fail any build whose
        # GTK stack didn't bundle correctly. Exits without starting the GUI (no display needed).
        # A frozen build must carry its OWN GTK 4 typelibs. The import above can succeed on
        # the build machine by finding the host's, which is how binaries that bundled GTK 3.0
        # and no GTK 4 passed this test on the Ubuntu runner and crashed on openSUSE
        # (ROLO-0088). Checking the bundle is what makes this test mean "portable".
        if getattr(sys, "frozen", False):
            bundled = os.path.join(getattr(sys, "_MEIPASS", ""), "gi_typelibs")
            missing = [t for t in BUNDLED_TYPELIBS
                       if not os.path.exists(os.path.join(bundled, t))]
            if missing:
                print(f"rolodex selftest: FAIL — not bundled: {', '.join(missing)}")
                sys.exit(1)
            try:
                import certifi  # noqa: F401 - without it _tls_context falls back in silence
            except ImportError:
                print("rolodex selftest: FAIL — not bundled: certifi")
                sys.exit(1)
            # ROLO-0042 INV-2: a frozen build with no PLATFORM_ASSETS row can never be offered
            # an update, so CI fails here rather than shipping one. Nobody had checked what
            # MSYS2's Python reports for platform.machine(); this makes every CI build prove it.
            if platform_asset_name() is None:
                import platform

                print("rolodex selftest: FAIL — no update asset for "
                      f"({sys.platform!r}, {platform.machine()!r})")
                sys.exit(1)
        # ROLO-0144: calls into each system that no test on Linux can make.
        slept_seconds()
        screen_is_locked()
        print("rolodex selftest: OK (GTK/Adw/cryptography loaded)")
        return
    # Before any window maps: on Wayland the compositor keys the window (taskbar icon, saved size)
    # by this name, and without it every Python app shares "python3.13" (ROLO-0106).
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Tinbox")
    app = RolodexApp()
    # Propagate the exit status: discarding it meant a GApplication startup failure still exited
    # 0, so a wrapper script or a CI step could not tell that the app never started.
    sys.exit(app.run(sys.argv))


if __name__ == "__main__":
    main()
