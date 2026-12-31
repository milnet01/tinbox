"""Regression tests for a batch of pure-layer fixes.

Each test locks one fix that has already landed and names the failure mode it closes off, in
its own docstring or a leading comment. These are GTK-free, like the rest of the pure layer;
none of them opens a window or a GTK main loop. Run with: pytest tests/
"""

import base64
import json
import os
import subprocess
import sys
import time

import pytest

import rolodex


PW = "correct horse battery staple"


# --- load_vault: a truncated salt must fail as "corrupt", not "wrong password" ------------


def test_load_vault_rejects_truncated_salt(tmp_path):
    """A short salt used to be silently accepted by derive_key, so a truncated vault -- a
    partial copy, an interrupted sync -- failed decryption with InvalidToken, which the unlock
    dialog renders as "Wrong password." That invites deleting a file a backup could still have
    salvaged. This must raise ValueError, not InvalidToken.
    """
    path = tmp_path / "trunc.vault"
    path.write_bytes(rolodex.MAGIC_VLT1 + b"\x00" * 5)  # salt must be exactly 16 bytes
    with pytest.raises(ValueError, match="truncated"):
        rolodex.load_vault(PW, str(path))


# --- migrate_vault: refuse a future version and non-vault shapes, stay idempotent ----------


def test_migrate_vault_rejects_future_version():
    vault = {"version": rolodex.VAULT_VERSION + 1, "entries": {}}
    with pytest.raises(ValueError, match="newer version"):
        rolodex.migrate_vault(vault)


def test_migrate_vault_rejects_non_dict_and_missing_entries():
    with pytest.raises(ValueError):
        rolodex.migrate_vault(["not", "a", "dict"])
    with pytest.raises(ValueError):
        rolodex.migrate_vault({"version": 2})  # no "entries" key at all
    with pytest.raises(ValueError):
        rolodex.migrate_vault({"version": 2, "entries": "not a dict"})


def test_migrate_vault_still_idempotent_on_well_formed_v1_and_v2():
    # The version/shape guard must not have broken the case it was added around.
    v1 = {"entries": {"a": {"name": "X", "fields": [], "notes": ""}}}
    once = rolodex.migrate_vault(dict(v1, entries=dict(v1["entries"])))
    assert once["version"] == rolodex.VAULT_VERSION
    twice = rolodex.migrate_vault(once)
    assert twice == once

    v2 = {"version": 2, "categories": ["Work"], "entries": {}}
    assert rolodex.migrate_vault(dict(v2)) == dict(v2, version=rolodex.VAULT_VERSION, trash={})


# --- load_config: {} for anything that parses but isn't a JSON object ----------------------


@pytest.mark.parametrize("payload", ["null", "[]", "5", '"hello"'])
def test_load_config_returns_empty_dict_for_non_object_json(tmp_path, payload):
    """Valid non-object JSON used to satisfy json.load and then raise AttributeError out of
    MainWindow.__init__ -- the app failed to open its window at all, with an unhandled
    traceback rather than a message. The README documents this file as hand-editable.
    """
    path = tmp_path / ".conf"
    path.write_text(payload)
    assert rolodex.load_config(str(path)) == {}


def test_load_config_returns_the_dict_for_a_real_object(tmp_path):
    path = tmp_path / ".conf"
    path.write_text('{"a": 1}')
    assert rolodex.load_config(str(path)) == {"a": 1}


# --- config_int: fall back rather than raise ------------------------------------------------


def test_config_int_falls_back_on_bad_or_missing_values():
    """int("five") used to raise from inside a GLib.idle_add callback after the unlock dialog
    had already disabled its button -- stuck on "Unlocking..." forever with the vault already
    decrypted in memory and nothing on screen to say why.
    """
    assert rolodex.config_int({"x": "five"}, "x", 42) == 42
    assert rolodex.config_int({"x": None}, "x", 42) == 42
    assert rolodex.config_int({}, "x", 42) == 42
    # And the good paths still work.
    assert rolodex.config_int({"x": "7"}, "x", 42) == 7
    assert rolodex.config_int({"x": 9}, "x", 42) == 9


@pytest.mark.parametrize("raw", ["Infinity", "1e999", "4294967296", "2147483648", "-2147483649"])
def test_ROLO0145_a_number_too_big_for_gtk_falls_back(raw):
    """Infinity raised from int(), and anything past 32 bits from GTK or from the wipe timer:
    the window never opened, or a copied password was never wiped."""
    assert rolodex.config_int(json.loads(f'{{"x": {raw}}}'), "x", 42) == 42


def test_ROLO0145_the_largest_number_gtk_takes_is_kept():
    assert rolodex.config_int({"x": 2147483647}, "x", 42) == 2147483647


# --- save_config: atomic write, no lost keys, no leftover temp -----------------------------


def test_save_config_is_atomic_and_preserves_other_keys(tmp_path):
    """A plain truncate-then-write left a partial file on a kill or ENOSPC between truncate
    and flush, which the next load_config read as {} -- silently resetting window geometry,
    both security timeouts, skipped_update_version and the check_for_updates opt-in.
    """
    path = str(tmp_path / ".conf")
    rolodex.save_config({"a": 1, "b": 2}, path)
    rolodex.save_config({"b": 3}, path)

    with open(path) as f:
        assert json.load(f) == {"a": 1, "b": 3}
    # No ".tmp" sibling left behind by the atomic rename.
    leftovers = [p for p in os.listdir(tmp_path) if p != os.path.basename(path)]
    assert leftovers == []


# --- parse_text_file: an empty or blank-only file yields no entries ------------------------


def test_parse_text_file_returns_empty_list_for_empty_and_blank_files(tmp_path):
    """str.split never returns [], so an empty or whitespace-only file used to produce one
    block of [""] -- one entry with an empty name -- which defeated the caller's `if not
    parsed` check, so "No entries found in file." was unreachable and importing silently wrote
    a nameless entry the editor forbids.
    """
    empty = tmp_path / "empty.txt"
    empty.write_text("")
    assert rolodex.parse_text_file(str(empty)) == []

    blank = tmp_path / "blank.txt"
    blank.write_text("\n\n   \n\t\n")
    assert rolodex.parse_text_file(str(blank)) == []

    # The guard must not have eaten real blocks.
    normal = tmp_path / "normal.txt"
    normal.write_text("A\nUser: x\n\nB\nUser: y\n")
    entries = rolodex.parse_text_file(str(normal))
    assert [e["name"] for e in entries] == ["A", "B"]


# --- copy_to_clipboard: fall through past a present-but-failing tool ------------------------


def test_copy_to_clipboard_falls_through_to_the_next_available_tool(monkeypatch):
    """wl-clipboard merely being INSTALLED under an X11 session -- which several distros
    arrange by default -- made every copy fail, because wl-copy exits non-zero with no
    Wayland display while a working xclip sat untried on the next line. Only "available"
    (shutil.which) tools should be tried at all.
    """
    invoked = []

    def fake_which(cmd):
        return f"/usr/bin/{cmd}" if cmd in ("wl-copy", "xclip") else None

    def fake_run(cmd, **kwargs):
        invoked.append(cmd[0])
        returncode = 1 if cmd[0] == "wl-copy" else 0
        return subprocess.CompletedProcess(cmd, returncode)

    monkeypatch.setattr(rolodex.shutil, "which", fake_which)
    monkeypatch.setattr(rolodex.subprocess, "run", fake_run)

    assert rolodex.copy_to_clipboard("secret") is True
    # wl-copy twice: with --sensitive, then without it (ROLO-0126).
    assert invoked == ["wl-copy", "wl-copy", "xclip"], "xclip must have been invoked after wl-copy failed"


def test_copy_to_clipboard_returns_false_only_when_every_available_tool_fails(monkeypatch):
    def fake_which(cmd):
        return f"/usr/bin/{cmd}" if cmd in ("wl-copy", "xclip") else None

    def fake_run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 1)

    monkeypatch.setattr(rolodex.shutil, "which", fake_which)
    monkeypatch.setattr(rolodex.subprocess, "run", fake_run)

    assert rolodex.copy_to_clipboard("secret") is False


# --- copy_to_clipboard: a tool that stays behind, and one that hides copies from history ----


def _fake_clipboard_tool(tmp_path, monkeypatch, name, script):
    """Put a stand-in *name* on an otherwise empty PATH, so no real clipboard is touched."""
    tool = tmp_path / name
    tool.write_text("#!/bin/sh\n" + script)
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="wl-copy and xclip are Linux tools")
@pytest.mark.parametrize("name", ["wl-copy", "xclip"])
def test_ROLO0142_copy_succeeds_when_the_tool_leaves_a_process_behind(tmp_path, monkeypatch, name):
    """wl-copy and xclip exit at once but leave a child serving the clipboard, and it keeps the
    stderr it was given. Capturing that stream waited for the child, so every copy hit the
    five-second timeout, was reported as failed, and was then never wiped.
    """
    _fake_clipboard_tool(tmp_path, monkeypatch, name, "/bin/cat >/dev/null\n/bin/sleep 8 &\n")
    assert rolodex.copy_to_clipboard("made-up") is True


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="wl-copy is a Linux tool")
@pytest.mark.parametrize("knows_sensitive", [True, False])
def test_ROLO0126_copy_is_marked_sensitive_where_wl_copy_can(tmp_path, monkeypatch, knows_sensitive):
    """--sensitive keeps a copy out of KDE's clipboard history. A wl-copy without the option
    exits non-zero, and the copy must still happen without it.
    """
    refuse = "" if knows_sensitive else 'case "$*" in *--sensitive*) exit 1;; esac\n'
    _fake_clipboard_tool(tmp_path, monkeypatch, "wl-copy",
                         f'{refuse}echo "$*" >>"{tmp_path}/args"\n/bin/cat >"{tmp_path}/copied"\n')
    assert rolodex.copy_to_clipboard("made-up") is True
    assert (tmp_path / "copied").read_text() == "made-up"
    expected = "--sensitive --trim-newline" if knows_sensitive else "--trim-newline"
    assert (tmp_path / "args").read_text().splitlines() == [expected]


# --- field_is_sensitive: a recognised TOTP seed masks even when sensitive=False ------------


def test_field_is_sensitive_masks_a_totp_seed_regardless_of_the_stored_flag():
    """SENSITIVE_KEYWORDS and TOTP_LABEL_KEYWORDS only overlap on "authenticator", so a field
    labelled "2FA", "TOTP" or "OTP" was stored non-sensitive and then rendered in permanent
    cleartext beside the live code derived from it. An otpauth:// URI under a totally
    non-sensitive label must be caught too -- no keyword list could catch its secret= value.
    """
    seed = base64.b32encode(b"12345678901234567890").decode()

    bare_2fa = {"label": "2FA", "value": seed, "sensitive": False}
    assert rolodex.field_is_sensitive(bare_2fa) is True

    uri_under_notes = {
        "label": "Notes",
        "value": f"otpauth://totp/GitHub?secret={seed}",
        "sensitive": False,
    }
    assert rolodex.field_is_sensitive(uri_under_notes) is True

    # And it has not become always-true.
    ordinary = {"label": "Username", "value": "octocat", "sensitive": False}
    assert rolodex.field_is_sensitive(ordinary) is False


def test_ROLO0097_a_seed_phrase_stored_unhidden_still_renders_masked():
    """A wallet's recovery words parse as no TOTP seed, and a field saved before "seed" was a
    masking keyword holds sensitive=False -- so only the label can mask it at render."""
    words = "abandon ability able about above absent absorb abstract absurd abuse access accident"
    for label in ("Seed phrase", "Recovery mnemonic"):
        assert rolodex.is_sensitive_label(label)
        assert rolodex.field_is_sensitive({"label": label, "value": words, "sensitive": False})


# --- generate_password: small lengths are not biased to declaration order ------------------


def test_generate_password_short_length_is_not_biased_to_declaration_order():
    """The per-class draws were sliced to `length` in the fixed lower/upper/digits/symbols
    order BEFORE shuffling, so generate_password(length=2) could only ever return a lowercase
    and an uppercase character -- digits and symbols were structurally unreachable.

    At length=2 with all four classes enabled, each draw keeps a random 2-of-4 selection of
    classes (post-shuffle), so any one class is absent from a given draw with probability
    C(3,2)/C(4,2) = 0.5. Across 300 independent draws the chance a genuinely-reachable class
    never appears is 0.5**300 -- indistinguishable from zero -- so this will not flake under
    the fix and would have failed every single run under the bug (digits/symbols always 0/300).
    """
    classes_seen = set()
    for _ in range(300):
        pw = rolodex.generate_password(length=2, lower=True, upper=True, digits=True, symbols=True)
        for c in pw:
            if c.islower():
                classes_seen.add("lower")
            elif c.isupper():
                classes_seen.add("upper")
            elif c.isdigit():
                classes_seen.add("digits")
            elif c in rolodex.PW_GEN_SYMBOLS:
                classes_seen.add("symbols")
    assert classes_seen == {"lower", "upper", "digits", "symbols"}, (
        f"only saw {classes_seen} across 300 draws of length=2 -- a class is unreachable"
    )


# --- _decode_base32: reject characters that fold INTO the alphabet via str.upper() ---------


def test_decode_base32_rejects_characters_that_fold_into_the_alphabet_via_upper():
    """str.upper() applies full Unicode case mapping, so a character that is not base32 can
    still fold into it: dotless i 'ı' -> 'I', long s 'ſ' -> 'S'. Checked after upper() rather
    than rejected outright, these would decode SILENTLY to a WRONG secret instead of failing.
    """
    assert rolodex._decode_base32("ı" * 16) is None
    assert rolodex._decode_base32("ſ" * 16) is None

    # A genuine seed must still decode.
    valid = base64.b32encode(b"12345678901234567890").decode()
    assert rolodex._decode_base32(valid) is not None


# --- _parse_otpauth_uri: digits and period bounds -------------------------------------------

_VALID_SEED = base64.b32encode(b"12345678901234567890").decode()


@pytest.mark.parametrize("digits,expected", [(5, None), (6, 6), (7, 7), (8, 8), (9, None)])
def test_parse_otpauth_uri_enforces_digits_bounds(digits, expected):
    uri = f"otpauth://totp/x?secret={_VALID_SEED}&digits={digits}"
    result = rolodex._parse_otpauth_uri(uri)
    if expected is None:
        assert result is None
    else:
        assert result["digits"] == expected


@pytest.mark.parametrize("period,expected", [(0, None), (1, 1), (30, 30), (300, 300), (301, None)])
def test_parse_otpauth_uri_enforces_period_bounds(period, expected):
    uri = f"otpauth://totp/x?secret={_VALID_SEED}&period={period}"
    result = rolodex._parse_otpauth_uri(uri)
    if expected is None:
        assert result is None
    else:
        assert result["period"] == expected


def test_parse_otpauth_uri_survives_a_malformed_authority():
    """urlsplit raises ValueError on an unbalanced or invalid bracketed host ("otpauth://[totp"
    has an opening '[' with no matching ']'). This runs per field from the detail-view render,
    so an exception here strands the whole entry behind an undrawable pane -- and
    parse_totp_field's docstring promises it never raises on user data.
    """
    assert rolodex._parse_otpauth_uri("otpauth://[totp") is None


# --- rename_category: refuse a collision, still rename cleanly -----------------------------


def test_rename_category_rejects_collision_with_an_existing_name():
    """Renaming onto an existing name would leave two identical entries in the ordered
    categories list, which the sidebar renders twice and delete_category half-removes.
    """
    vault = {"version": 2, "categories": ["Work", "Personal"], "entries": {}}
    with pytest.raises(ValueError, match="already exists"):
        rolodex.rename_category(vault, "Work", "Personal")
    # A rejected rename must not have mutated the list.
    assert vault["categories"] == ["Work", "Personal"]


def test_rename_category_normal_rename_preserves_position_and_rewrites_members():
    vault = {
        "version": 2,
        "categories": ["A", "Work", "B"],
        "entries": {
            "1": {"name": "X", "category": "Work"},
            "2": {"name": "Y", "category": "A"},
        },
    }
    rolodex.rename_category(vault, "Work", "Job")
    assert vault["categories"] == ["A", "Job", "B"]  # position preserved, not appended
    assert vault["entries"]["1"]["category"] == "Job"
    assert vault["entries"]["2"]["category"] == "A"  # unrelated entry untouched


# --- download_and_verify: an arbitrary exception becomes UpdateError -----------------------


def test_download_and_verify_converts_a_non_update_error_to_update_error(tmp_path):
    """download_and_verify's only caller catches UpdateError and UpdateVerificationError and
    nothing else, so an OSError (mkstemp on a read-only/full directory, or a network failure
    re-raised verbatim by download_to) escaping as its own type killed the worker thread with
    a stderr traceback and left the "Downloading..." toast simply hanging.

    A genuine signature failure raising UpdateVerificationError (the sibling this must NOT
    become) is already covered by test_update.py's
    test_INV8_a_one_byte_tamper_raises_and_leaves_no_temp, so it is not duplicated here.
    """
    target = str(tmp_path / "tinbox-linux-x86_64")

    def boom(url, dest, max_bytes):
        raise OSError("network unreachable")

    info = rolodex.UpdateInfo("9.9.9", "https://e.invalid/a", "https://e.invalid/a.sig2", "")
    with pytest.raises(rolodex.UpdateError) as excinfo:
        rolodex.download_and_verify(info, downloader=boom, target=target)

    assert type(excinfo.value) is rolodex.UpdateError, (
        "an OSError must become the plain UpdateError, not its UpdateVerificationError subclass"
    )
    assert isinstance(excinfo.value.__cause__, OSError)


# --- ROLO-0043: saving must not re-run the KDF ---------------------------------------------


def _counting_derive_key(monkeypatch):
    """Wrap rolodex.derive_key with a call counter, returning the counter list."""
    calls = []
    real = rolodex.derive_key

    def counted(password, salt, *params):
        calls.append((password, salt))
        return real(password, salt, *params)

    monkeypatch.setattr(rolodex, "derive_key", counted)
    return calls


def test_ROLO0043_save_vault_with_key_never_derives(tmp_path, monkeypatch):
    """save_vault_with_key must do zero KDF work.

    _save() calls it from a GTK signal handler on every mutation -- add, edit, delete, field
    reorder, drag-to-category. Deriving there put ITERATIONS rounds of PBKDF2 on the UI thread
    for each one, which is the freeze this function exists to remove. If a later refactor makes
    it derive again the app still works and the freeze silently returns, so the absence of the
    call is the thing worth asserting.
    """
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)

    calls = _counting_derive_key(monkeypatch)
    rolodex.save_vault_with_key(vault, key, salt, path)

    assert calls == [], f"save_vault_with_key ran the KDF {len(calls)} time(s); it must run none"


def test_ROLO0043_unlock_and_create_derive_exactly_once(tmp_path, monkeypatch):
    """The two session-opening paths must each derive once, not twice.

    The point of returning the key is that the caller keeps it. A wrapper that derived, then
    let its caller derive again, would pass a round-trip test while costing two KDF runs per
    unlock -- doubling the one wait the user cannot avoid.
    """
    path = str(tmp_path / "v.vault")

    calls = _counting_derive_key(monkeypatch)
    rolodex.create_vault_with_key(PW, path)
    assert len(calls) == 1, f"create_vault_with_key derived {len(calls)} times, expected 1"

    calls.clear()
    rolodex.load_vault_with_key(PW, path)
    assert len(calls) == 1, f"load_vault_with_key derived {len(calls)} times, expected 1"


def test_ROLO0043_returned_key_round_trips_through_the_password(tmp_path):
    """A vault written under the returned key must still open with the master password.

    The key and salt are a pair. Writing under a key derived from a different salt produces a
    file no password opens, and the vault is the user's only copy -- so this checks the key
    handed back really is the one the stored salt implies.
    """
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)
    vault["entries"]["id-1"] = {"name": "Bank", "category": "", "fields": [], "notes": ""}

    rolodex.save_vault_with_key(vault, key, salt, path)

    reloaded, reloaded_salt = rolodex.load_vault(PW, path)
    assert reloaded["entries"]["id-1"]["name"] == "Bank"
    assert reloaded_salt == salt


def test_ROLO0043_legacy_wrappers_keep_their_signatures(tmp_path):
    """save_vault / load_vault / create_vault must keep their exact pre-ROLO-0043 shape.

    They are the documented pure-layer contract and the tests, the spec and any future caller
    bind to them. The _with_key siblings were added beside them precisely so this did not
    change; a wrapper that leaked the third tuple member would break every existing caller.
    """
    path = str(tmp_path / "v.vault")

    vault, salt = rolodex.create_vault(PW, path)
    assert isinstance(salt, bytes) and len(salt) == 16

    rolodex.save_vault(vault, PW, salt, path)

    loaded, loaded_salt = rolodex.load_vault(PW, path)
    assert loaded == vault
    assert loaded_salt == salt


# --- ROLO-0066: password reuse is counted across entries, not fields -----------------------


def _reuse_vault():
    return {
        "version": 2,
        "categories": [],
        "entries": {
            "e1": {"name": "Bank", "category": "", "notes": "", "fields": [
                {"label": "Password", "value": "same-secret-value", "sensitive": True},
                {"label": "Backup password", "value": "same-secret-value", "sensitive": True},
            ]},
            "e2": {"name": "Mail", "category": "", "notes": "", "fields": [
                {"label": "Password", "value": "a-different-secret", "sensitive": True},
            ]},
        },
    }


def test_ROLO0066_two_fields_in_one_entry_are_not_reuse():
    """One account holding the same secret twice is not password reuse.

    Reuse warns that a single secret protects two different accounts. Counting per FIELD flagged
    an entry whose "Password" and "Backup password" hold one value -- which is one account, and
    a warning that fires there teaches the user to ignore the warning everywhere.
    """
    findings = {(f["entry_name"], f["label"]): f for f in rolodex.audit_passwords(_reuse_vault())}

    for label in ("Password", "Backup password"):
        f = findings[("Bank", label)]
        assert not f["reused"], f"Bank/{label} flagged as reused; both fields are one account"
        assert f["reuse_count"] == 1, f"Bank/{label} reuse_count {f['reuse_count']}, expected 1"


def test_ROLO0066_same_secret_in_two_entries_is_reuse():
    """The case the check exists for must still fire."""
    vault = _reuse_vault()
    vault["entries"]["e2"]["fields"][0]["value"] = "same-secret-value"

    findings = {(f["entry_name"], f["label"]): f for f in rolodex.audit_passwords(vault)}

    assert findings[("Mail", "Password")]["reused"]
    assert findings[("Bank", "Password")]["reused"]
    # Two entries share it, not three fields -- reuse_count counts accounts.
    assert findings[("Bank", "Password")]["reuse_count"] == 2, (
        "reuse_count must count distinct entries, not sensitive fields"
    )


# --- ROLO-0079: the master-password minimum is a floor -------------------------------------


def test_ROLO0079_min_password_length_is_a_floor_of_12():
    """MIN_PASSWORD_LENGTH may be raised, never lowered below 12.

    Same shape as the KDF iteration floor: an 8-character master password is weak against the
    offline guessing SECURITY.md names as the main threat, and lowering the bound is a silent
    security regression that no other test would notice. Raising it is fine and keeps this green.
    """
    assert rolodex.MIN_PASSWORD_LENGTH >= 12, (
        f"MIN_PASSWORD_LENGTH is {rolodex.MIN_PASSWORD_LENGTH}; 12 is the floor (ROLO-0079)"
    )


# --- ROLO-0065: one definition of "same entry name" ----------------------------------------


def test_ROLO0065_import_and_editor_agree_on_untrimmed_names():
    """An untrimmed name in a legacy vault must count as a duplicate for BOTH callers.

    find_entry_by_name stripped; import_entries did not, so " GitHub " in the vault was a
    duplicate to the editor's warning and a fresh name to the importer.
    """
    vault = {"version": 2, "categories": [], "entries": {}}
    rolodex.add_entry(vault, " GitHub ", [])
    assert rolodex.find_entry_by_name(vault, "github") is not None
    assert rolodex.duplicate_flags(vault, [{"name": "github", "fields": [], "notes": ""}]) == [True]
    imported, skipped = rolodex.import_entries(vault, [{"name": "github", "fields": [], "notes": ""}])
    assert (imported, skipped) == (0, 1)


# --- ROLO-0047 / ROLO-0067: the preview's ticks are what gets imported ---------------------


def test_ROLO0047_duplicate_flags_catch_duplicates_within_the_file():
    """The preview used to check the vault only, so two same-named file entries both showed
    unmarked and one then vanished at commit."""
    vault = {"version": 2, "categories": [], "entries": {}}
    rolodex.add_entry(vault, "Bank", [])
    parsed = [{"name": n, "fields": [], "notes": ""} for n in ("Mail", "bank", "MAIL", "Shop")]
    assert rolodex.duplicate_flags(vault, parsed) == [False, True, True, False]


def test_ROLO0047_a_ticked_duplicate_imports_when_skipping_is_off():
    """The preview hands over only ticked rows with skip_duplicates=False; a duplicate the
    user ticked deliberately must land rather than be silently discarded."""
    vault = {"version": 2, "categories": [], "entries": {}}
    rolodex.add_entry(vault, "Bank", [])
    parsed = [{"name": "Bank", "fields": [], "notes": "second"}]
    assert rolodex.import_entries(vault, parsed, skip_duplicates=False) == (1, 0)
    assert sorted(e["notes"] for e in vault["entries"].values()) == ["", "second"]


def test_ROLO0067_import_files_entries_under_the_chosen_category():
    vault = {"version": 2, "categories": ["Games"], "entries": {}}
    rolodex.import_entries(vault, [{"name": "Steam", "fields": [], "notes": ""}], category="Games")
    assert [e["category"] for e in vault["entries"].values()] == ["Games"]
    with pytest.raises(ValueError):
        rolodex.import_entries(vault, [{"name": "X", "fields": [], "notes": ""}], category="Nope")


# --- ROLO-0048: timestamps carry their offset ----------------------------------------------


def test_ROLO0048_new_timestamps_carry_a_utc_offset():
    from datetime import datetime

    vault = {"version": 2, "categories": [], "entries": {}}
    eid = rolodex.add_entry(vault, "A", [])
    rolodex.update_entry(vault, eid, notes="x")
    for key in ("created", "modified"):
        parsed = datetime.fromisoformat(vault["entries"][eid][key])
        assert parsed.utcoffset() is not None, f"{key} was written without a timezone"


# --- ROLO-0050: the importer refuses an oversized file -------------------------------------


def test_ROLO0050_oversized_import_file_is_a_message_not_an_oom(tmp_path, monkeypatch):
    monkeypatch.setattr(rolodex, "MAX_IMPORT_BYTES", 64)
    big = tmp_path / "big.txt"
    big.write_text("Name\nPassword: " + "x" * 100 + "\n")
    with pytest.raises(ValueError, match="too large"):
        rolodex.parse_text_file(str(big))
    small = tmp_path / "small.txt"
    small.write_text("Name\nUser: me\n")
    assert rolodex.parse_text_file(str(small))[0]["name"] == "Name"


# --- ROLO-0068: totp_code refuses arguments no config produces -----------------------------


@pytest.mark.parametrize("kwargs", [
    {"algorithm": "md5"}, {"digits": 9}, {"period": 0}, {"timestamp": -1},
])
def test_ROLO0068_totp_code_rejects_invalid_arguments_with_valueerror(kwargs):
    args = {"secret": b"12345678901234567890", "timestamp": 59, **kwargs}
    with pytest.raises(ValueError):
        rolodex.totp_code(**args)


def test_ROLO0068_clock_synchronized_reads_timedatectl(monkeypatch):
    monkeypatch.setattr(rolodex.shutil, "which", lambda cmd: "/usr/bin/" + cmd)
    for out, want in (("yes\n", True), ("no\n", False), ("garbage\n", None)):
        monkeypatch.setattr(rolodex.subprocess, "run", lambda *a, _o=out, **k:
                            subprocess.CompletedProcess(a, 0, stdout=_o, stderr=""))
        assert rolodex.clock_synchronized() is want
    monkeypatch.setattr(rolodex.shutil, "which", lambda cmd: None)
    assert rolodex.clock_synchronized() is None


# --- ROLO-0069: generated passwords are uniform over the guaranteed set --------------------


def test_ROLO0069_digit_share_matches_uniform_sampling():
    """Seeding one char per class over-weighted digits (~2.9 per 20 chars vs 2.35 uniform).

    Rejection sampling from the combined pool gives E[digits] ~2.49 given at least one of
    each class is present. 4000 samples put the seeded construction far outside the band.
    """
    n = 4000
    total = sum(sum(c.isdigit() for c in rolodex.generate_password()) for _ in range(n))
    mean = total / n
    assert 2.35 < mean < 2.65, f"mean digits per password {mean:.2f}"


def test_ROLO0069_every_class_still_guaranteed_and_short_lengths_work():
    for _ in range(200):
        pw = rolodex.generate_password(length=4)
        assert any(c.islower() for c in pw) and any(c.isupper() for c in pw)
        assert any(c.isdigit() for c in pw) and any(c in rolodex.PW_GEN_SYMBOLS for c in pw)
    assert len(rolodex.generate_password(length=2)) == 2


# --- ROLO-0071: a malformed legacy entry degrades instead of raising -----------------------


def test_ROLO0071_migrate_fills_missing_entry_and_field_keys():
    vault = {"entries": {"a": {"fields": [{"value": "hunter2"}, {"label": "User"}, "junk"]},
                         "b": {"name": "B"}}}
    rolodex.migrate_vault(vault)
    a, b = vault["entries"]["a"], vault["entries"]["b"]
    assert a["name"] == "" and a["notes"] == ""
    assert a["fields"] == [{"value": "hunter2", "label": "", "sensitive": False},
                           {"label": "User", "value": "", "sensitive": False}]
    assert b["fields"] == []
    # Every reader that used to index directly now works on the migrated vault.
    assert rolodex.search_entries(vault, "user")
    rolodex.audit_passwords(vault)
    # Idempotent: a second pass changes nothing.
    snapshot = json.dumps(vault, sort_keys=True)
    rolodex.migrate_vault(vault)
    assert json.dumps(vault, sort_keys=True) == snapshot


# --- ROLO-0035: remaining pure-logic gaps --------------------------------------------------


def test_ROLO0035_derive_key_pbkdf2_matches_an_independent_pbkdf2():
    """Locks the VLT1 KDF contract -- SHA-256, 600k iterations, 32 bytes, urlsafe base64 -- against
    hashlib's independent PBKDF2, so a change to any parameter fails here."""
    salt = bytes(range(16))
    expected = base64.urlsafe_b64encode(
        __import__("hashlib").pbkdf2_hmac("sha256", PW.encode(), salt, 600_000, dklen=32))
    assert rolodex.derive_key_pbkdf2(PW, salt) == expected


def test_ROLO0035_delete_entry_and_list_entries():
    vault = rolodex.migrate_vault({"version": 2, "categories": [], "entries": {}})
    b = rolodex.add_entry(vault, "beta", [])
    a = rolodex.add_entry(vault, "Alpha", [])
    assert [eid for eid, _ in rolodex.list_entries(vault)] == [a, b]
    rolodex.trash_entries(vault, [a])
    assert [eid for eid, _ in rolodex.list_entries(vault)] == [b]


# --- ROLO-0044: one unlocked copy per vault, and no silent overwrite ------------------------


def test_ROLO0044_a_second_lock_on_the_same_vault_is_refused_until_released(tmp_path):
    path = str(tmp_path / "v.vault")
    first, second = rolodex.VaultLock(path), rolodex.VaultLock(path)
    first.acquire()
    with pytest.raises(rolodex.VaultBusyError):
        second.acquire()
    first.release()
    second.acquire()
    assert second.held
    second.release()


def test_ROLO0044_two_symlinks_to_one_vault_share_one_lock(tmp_path):
    real = tmp_path / "v.vault"
    real.write_bytes(b"x")
    link = tmp_path / "link.vault"
    link.symlink_to(real)
    a, b = rolodex.VaultLock(str(real)), rolodex.VaultLock(str(link))
    a.acquire()
    with pytest.raises(rolodex.VaultBusyError):
        b.acquire()
    a.release()


def test_ROLO0044_fingerprint_changes_when_something_else_writes(tmp_path):
    path = str(tmp_path / "v.vault")
    assert rolodex.vault_fingerprint(path) is None
    rolodex.create_vault(PW, path)
    before = rolodex.vault_fingerprint(path)
    rolodex.write_private_file(path, b"VLT1" + b"\0" * 16 + b"other writer")
    assert rolodex.vault_fingerprint(path) != before


def test_ROLO0044_create_refuses_to_replace_a_vault_that_appeared(tmp_path):
    path = tmp_path / "v.vault"
    path.write_bytes(b"someone else's vault")
    with pytest.raises(FileExistsError):
        rolodex.create_vault(PW, str(path))
    assert path.read_bytes() == b"someone else's vault"


# --- ROLO-0078: a symlinked vault is written through, not replaced -------------------------


def test_ROLO0078_saving_through_a_symlink_keeps_the_link(tmp_path):
    real_dir = tmp_path / "synced"
    real_dir.mkdir()
    real = real_dir / "contacts.vault"
    link = tmp_path / "contacts.vault"
    vault, salt = rolodex.create_vault(PW, str(real))
    link.symlink_to(real)
    rolodex.add_entry(vault, "A", [])
    rolodex.save_vault(vault, PW, salt, str(link))
    assert link.is_symlink(), "the save replaced the symlink with a regular file"
    loaded, _ = rolodex.load_vault(PW, str(real))
    assert [e["name"] for e in loaded["entries"].values()] == ["A"]
    assert [p.name for p in real_dir.iterdir()] == ["contacts.vault"], "temp left behind"


# --- ROLO-0045: setting an unreadable vault aside, adopting a backup -----------------------


def test_ROLO0045_set_aside_renames_and_never_deletes(tmp_path):
    path = tmp_path / "v.vault"
    path.write_bytes(b"corrupt")
    aside = rolodex.set_aside_vault(str(path))
    assert not path.exists()
    assert os.path.basename(aside).startswith("v.vault.unreadable-")
    assert open(aside, "rb").read() == b"corrupt"
    assert rolodex.set_aside_vault(str(path)) is None


def test_ROLO0045_adopt_installs_a_backup_and_keeps_the_old_vault(tmp_path):
    backup = str(tmp_path / "backup.vault")
    vault, salt = rolodex.create_vault(PW, backup)
    rolodex.add_entry(vault, "From backup", [])
    rolodex.save_vault(vault, PW, salt, backup)
    live = tmp_path / "contacts.vault"
    live.write_bytes(b"corrupt")
    aside = rolodex.adopt_vault_file(backup, str(live))
    assert open(aside, "rb").read() == b"corrupt"
    loaded, _ = rolodex.load_vault(PW, str(live))
    assert [e["name"] for e in loaded["entries"].values()] == ["From backup"]
    assert (os.stat(live).st_mode & 0o777) == 0o600


def test_ROLO0045_adopt_refuses_a_file_that_is_not_a_vault(tmp_path):
    junk = tmp_path / "notes.txt"
    junk.write_text("hello")
    live = tmp_path / "contacts.vault"
    live.write_bytes(b"keep me")
    with pytest.raises(ValueError, match="not a Tinbox vault"):
        rolodex.adopt_vault_file(str(junk), str(live))
    assert live.read_bytes() == b"keep me"


# --- ROLO-0053: one reordering rule for drag and keyboard ----------------------------------


@pytest.mark.parametrize("item,target,expected", [
    ("a", "b", ["b", "a", "c"]),   # one down: a swap, which used to be a no-op for fields
    ("c", "b", ["a", "c", "b"]),   # one up
    ("a", "c", ["b", "c", "a"]),   # to the end
    ("c", "a", ["c", "a", "b"]),   # to the start
    ("a", "a", ["a", "b", "c"]),
    ("a", "zz", ["a", "b", "c"]),  # stale reference
])
def test_ROLO0053_move_item(item, target, expected):
    assert rolodex.move_item(["a", "b", "c"], item, target) == expected


# --- ROLO-0070: categories are unique and non-empty after load -----------------------------


def test_ROLO0070_migrate_drops_blank_and_repeated_categories():
    vault = {"entries": {}, "categories": ["Games", "", "Email", "Games", None, "Email"]}
    rolodex.migrate_vault(vault)
    assert vault["categories"] == ["Games", "Email"]


# --- ROLO-0143: copies kept out of clipboard history on Windows and macOS -------------------


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="uses stand-in tools on PATH")
def test_ROLO0143_powershell_line_ending_does_not_stop_the_wipe(tmp_path, monkeypatch):
    """Get-Clipboard ends its output with CRLF, so the copied value never matched and the secret
    stayed on the Windows clipboard for good."""
    _fake_clipboard_tool(tmp_path, monkeypatch, "powershell.exe", "printf 'made-up\\r\\n'\n")
    assert rolodex.read_clipboard() == "made-up"


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="uses stand-in tools on PATH")
@pytest.mark.parametrize("osascript_works", [True, False])
def test_ROLO0143_macos_copy_is_marked_and_falls_back_to_pbcopy(tmp_path, monkeypatch, osascript_works):
    """The marked copy goes first, with the secret on stdin and never in the arguments."""
    _fake_clipboard_tool(tmp_path, monkeypatch, "pbcopy", f'/bin/cat >"{tmp_path}/plain"\n')
    _fake_clipboard_tool(
        tmp_path, monkeypatch, "osascript",
        f'echo "$*" >"{tmp_path}/args"\n/bin/cat >"{tmp_path}/marked"\nexit {0 if osascript_works else 1}\n')
    assert rolodex.copy_to_clipboard("made-up") is True
    assert (tmp_path / "marked").read_text() == "made-up"
    args = (tmp_path / "args").read_text()
    assert "org.nspasteboard.ConcealedType" in args and "made-up" not in args
    assert (tmp_path / "plain").exists() is not osascript_works


def test_ROLO0143_windows_uses_the_native_clipboard_and_never_an_unmarked_tool(monkeypatch):
    """clip.exe cannot mark a copy private, so a refused native copy fails instead of using it."""
    calls = []
    monkeypatch.setattr(rolodex.sys, "platform", "win32")
    monkeypatch.setattr(rolodex.subprocess, "run", lambda *a, **k: pytest.fail("ran a helper tool"))
    monkeypatch.setattr(rolodex, "_windows_clipboard", lambda text=None: calls.append(text) or "made-up")
    assert rolodex.copy_to_clipboard("made-up") is True
    assert rolodex.read_clipboard() == "made-up"
    assert calls == ["made-up", None]

    def refuse(text=None):
        raise OSError("clipboard is held")

    monkeypatch.setattr(rolodex, "_windows_clipboard", refuse)
    assert rolodex.copy_to_clipboard("made-up") is False
    assert rolodex.read_clipboard() is None


def test_ROLO0143_windows_wipe_waits_for_a_held_clipboard(monkeypatch):
    """None from the Windows reader means the clipboard is held, not that no reader exists: the
    wipe is tried again, and never made without checking what is there."""
    monkeypatch.setattr(rolodex.sys, "platform", "win32")
    reads, wipes = [None, "made-up", "made-up"], [False, True]
    done = []
    monkeypatch.setattr(rolodex, "read_clipboard", lambda: reads.pop(0))
    monkeypatch.setattr(rolodex, "copy_to_clipboard", lambda t: done.append(t) or wipes.pop(0))
    rolodex.clear_clipboard_if_unchanged("made-up")
    assert done == ["", ""] and reads == []
    reads[:] = [None, "newer copy"]
    rolodex.clear_clipboard_if_unchanged("made-up")
    assert done == ["", ""], "a newer copy must survive a clipboard that was held at first"


def test_ROLO0143_empty_copy_never_arms_a_wipe(monkeypatch):
    """A clipboard holding an image reads as "", which an empty copied field would match."""
    monkeypatch.setattr(rolodex, "read_clipboard", lambda: "")
    monkeypatch.setattr(rolodex, "copy_to_clipboard", lambda t: pytest.fail("wiped a newer copy"))
    rolodex.clear_clipboard_if_unchanged("")


@pytest.mark.parametrize("copied", [True, False])
def test_ROLO0143_failed_copy_wipes_the_secret_before_it(monkeypatch, copied):
    wiped = []
    monkeypatch.setattr(rolodex, "copy_to_clipboard", lambda t: copied)
    monkeypatch.setattr(rolodex, "clear_clipboard_if_unchanged", wiped.append)
    assert rolodex.replace_clipboard("second", "first") is copied
    assert wiped == ([] if copied else ["first"])


# --- ROLO-0046: the clipboard wipe is a pure, thread-safe function -------------------------


def test_ROLO0046_clear_clipboard_if_unchanged(monkeypatch):
    writes = []
    monkeypatch.setattr(rolodex, "copy_to_clipboard", lambda t: writes.append(t) or True)
    for current, wiped in (("secret", True), ("secret", True), ("other", False), (None, True)):
        writes.clear()
        monkeypatch.setattr(rolodex, "read_clipboard", lambda _c=current: _c)
        rolodex.clear_clipboard_if_unchanged("secret\n" if current == "secret" and wiped else "secret")
        assert writes == ([""] if wiped else [])


# --- ROLO-0049: the toolkit floor is checked, not assumed -----------------------------------


def test_ROLO0049_toolkit_too_old_names_what_is_missing(monkeypatch):
    assert rolodex.toolkit_too_old() is None  # the machine running the tests is new enough
    monkeypatch.setattr(rolodex.Adw, "get_minor_version", lambda: 4)
    assert "libadwaita 1.5" in rolodex.toolkit_too_old()


# --- ROLO-0052: the pure layer is annotated, so mypy analyses it ---------------------------


def test_ROLO0052_pure_layer_functions_are_annotated():
    """coding-standards.md requires type hints in the pure-logic layer. mypy cannot scope
    disallow_untyped_defs to part of one file, so this enforces it by parsing the source:
    every def above the GUI banner annotates each parameter (bar self/cls) and its return."""
    import ast

    source_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                               "rolodex.py")
    with open(source_path, "r", encoding="utf-8") as fh:
        source = fh.read()
    banner = next(n for n, line in enumerate(source.splitlines(), 1)
                  if line.startswith("# GTK4 / Adwaita GUI"))
    missing = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or node.lineno > banner:
            continue
        args = node.args.posonlyargs + node.args.args + node.args.kwonlyargs
        unannotated = [a.arg for a in args if a.annotation is None and a.arg not in ("self", "cls")]
        for star in (node.args.vararg, node.args.kwarg):
            if star is not None and star.annotation is None:
                unannotated.append(star.arg)
        if unannotated or node.returns is None:
            missing.append(f"{node.name} (line {node.lineno})")
    assert missing == [], f"unannotated pure-layer functions: {missing}"


# --- ROLO-0029: the shipped sample import file parses as the README describes ---------------


def test_ROLO0029_sample_import_file_parses_as_documented():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parsed = rolodex.parse_text_file(os.path.join(root, "examples", "sample-import.txt"))
    assert [e["name"] for e in parsed] == ["GitHub", "Home Wi-Fi", "Email"]
    github, _wifi, email = parsed
    assert github["notes"] == "Recovery codes are in the safe."
    sensitive = {f["label"]: f["sensitive"] for f in github["fields"] + email["fields"]}
    assert sensitive == {"Username": False, "Password": True, "Website": False,
                         "Address": False, "2FA": True}


# --- ROLO-0009: word matching and the category filter --------------------------------------


def _search_vault():
    vault = {"version": 2, "categories": ["Email", "Games"], "entries": {}}
    rolodex.add_entry(vault, "Work Gmail", [{"label": "User", "value": "me@work.example",
                                             "sensitive": False}], category="Email")
    rolodex.add_entry(vault, "Steam", [], notes="gaming account", category="Games")
    rolodex.add_entry(vault, "Bank", [], category="Gone")  # orphaned category reference
    rolodex.add_entry(vault, "Wi-Fi", [])
    return vault


def _names(results):
    return [e["name"] for _eid, e in results]


def test_ROLO0009_every_word_must_match_in_any_field_and_order():
    vault = _search_vault()
    assert _names(rolodex.search_entries(vault, "gmail work")) == ["Work Gmail"]
    assert _names(rolodex.search_entries(vault, "work example")) == ["Work Gmail"]  # name + value
    assert _names(rolodex.search_entries(vault, "gmail steam")) == []
    # A single word is the old substring search.
    assert _names(rolodex.search_entries(vault, "stea")) == ["Steam"]


def test_ROLO0009_category_filter_including_uncategorised_and_orphans():
    vault = _search_vault()
    assert _names(rolodex.search_entries(vault, "", category="Games")) == ["Steam"]
    assert _names(rolodex.search_entries(vault, "", category="")) == ["Bank", "Wi-Fi"]
    assert _names(rolodex.search_entries(vault, "", category=None)) == [
        "Bank", "Steam", "Wi-Fi", "Work Gmail"]
    assert _names(rolodex.search_entries(vault, "gmail", category="Games")) == []


def test_ROLO0010_flatpak_keeps_data_in_the_user_data_dir(tmp_path):
    # A Flatpak installs rolodex.py under the read-only /app, so "next to the script" is
    # unwritable there. Flatpak sets FLATPAK_ID in every sandboxed process; with it set, the
    # vault and config must live under the user data dir, as in a frozen build.
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = dict(os.environ, FLATPAK_ID="io.github.milnet01.Tinbox", XDG_DATA_HOME=str(tmp_path))
    out = subprocess.run(
        ["python3", "-c", "import rolodex; print(rolodex.VAULT_FILE)"],
        cwd=repo, env=env, capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert out == str(tmp_path / "Rolodex" / "contacts.vault")
    assert (tmp_path / "Rolodex").is_dir()


def test_ROLO0106_prgname_is_the_app_id_before_any_window(monkeypatch):
    """On Wayland the compositor keys a window by the program name, which was "python3.13"."""
    from gi.repository import GLib

    seen = {}

    class FakeApp:
        def __init__(self):
            seen["prgname"] = GLib.get_prgname()

        def run(self, argv):
            return 0

    monkeypatch.setattr(rolodex, "RolodexApp", FakeApp)
    monkeypatch.setattr(rolodex, "toolkit_too_old", lambda: None)
    monkeypatch.setattr(rolodex.sys, "argv", ["rolodex.py"])
    with pytest.raises(SystemExit):
        rolodex.main()
    assert seen["prgname"] == rolodex.APP_ID == "io.github.milnet01.Tinbox"


# --- Medium findings of the code review (ROLO-0157) ----------------------------------------


def test_ROLO0157_windows_uses_the_display_language(monkeypatch):
    import ctypes
    import types
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(rolodex.sys, "platform", "win32")
    kernel32 = types.SimpleNamespace(GetUserDefaultUILanguage=lambda: 0x0407)
    monkeypatch.setattr(ctypes, "windll", types.SimpleNamespace(kernel32=kernel32), raising=False)
    assert rolodex._os_ui_languages() == ["de_DE"]


def test_ROLO0157_a_mac_save_is_flushed_to_the_drive(monkeypatch):
    import fcntl
    calls = []
    monkeypatch.setattr(rolodex.sys, "platform", "darwin")
    monkeypatch.setattr(fcntl, "F_FULLFSYNC", 51, raising=False)
    monkeypatch.setattr(fcntl, "fcntl", lambda fd, op: calls.append((fd, op)))
    rolodex._flush_to_disk(7)
    assert calls == [(7, 51)]


def test_ROLO0157_a_picture_on_x11_is_not_wiped(monkeypatch):
    monkeypatch.setattr(rolodex.sys, "platform", "linux")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(rolodex.shutil, "which", lambda c: c if c == "xclip" else None)
    ran = []

    def run(cmd, **_kwargs):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr=b"")
    monkeypatch.setattr(rolodex.subprocess, "run", run)
    rolodex.clear_clipboard_if_unchanged("pw")
    assert ran == [["xclip", "-selection", "clipboard", "-o"]], "read, and nothing written"


def test_ROLO0161_a_picture_on_wayland_with_only_xclip_is_not_wiped(monkeypatch):
    monkeypatch.setattr(rolodex.sys, "platform", "linux")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-test")
    monkeypatch.setattr(rolodex.shutil, "which", lambda c: c if c == "xclip" else None)
    ran = []

    def run(cmd, **_kwargs):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 1, stdout=b"", stderr=b"")
    monkeypatch.setattr(rolodex.subprocess, "run", run)
    rolodex.clear_clipboard_if_unchanged("pw")
    assert ran == [["xclip", "-selection", "clipboard", "-o"]], f"read only, ran {ran}"


def test_ROLO0157_a_packaged_build_keeps_its_libraries_from_clipboard_tools(monkeypatch):
    monkeypatch.setattr(rolodex.sys, "frozen", True, raising=False)
    monkeypatch.setattr(rolodex, "BUNDLE_DIR", "/tmp/_MEIx")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/tmp/_MEIx")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    env = rolodex._clipboard_env("wl-copy")
    assert env is not None and "LD_LIBRARY_PATH" not in env


# --- Low findings of the code review (ROLO-0158) -------------------------------------------


def test_ROLO0158_a_vault_that_arrives_while_one_is_made_is_kept(tmp_path, monkeypatch):
    path = tmp_path / "v.vault"
    real = rolodex.derive_key

    def slow(*args):
        path.write_bytes(b"synced")
        return real(*args)
    monkeypatch.setattr(rolodex, "derive_key", slow)
    with pytest.raises(FileExistsError):
        rolodex.create_vault_with_key("pw", str(path))
    assert path.read_bytes() == b"synced"


def test_ROLO0158_a_vault_cut_after_its_header_is_reported_as_damaged(tmp_path):
    path = tmp_path / "v.vault"
    rolodex.create_vault_with_key("pw", str(path))
    path.write_bytes(path.read_bytes()[:32])
    with pytest.raises(ValueError, match="truncated"):
        rolodex.load_vault_with_key("pw", str(path))


def test_ROLO0158_hand_typed_values_become_text():
    vault = {"version": 3, "categories": [], "trash": {}, "entries": {"a": {
        "name": 7, "notes": None, "category": "",
        "fields": [{"label": "PIN", "value": 1234}, {"label": None, "value": None}]}}}
    rolodex.migrate_vault(vault)
    entry = vault["entries"]["a"]
    assert (entry["name"], entry["notes"]) == ("7", "")
    assert [(f["label"], f["value"]) for f in entry["fields"]] == [("PIN", "1234"), ("", "")]


@pytest.mark.parametrize("secret", ["123456789!", "trustno1!!!!", "password2024!"])
def test_ROLO0158_a_common_password_with_an_ending_is_common(secret):
    assert rolodex.is_common_password(secret)


def test_ROLO0158_health_does_not_print_a_hidden_address():
    address = "http://x.example/?token=abc"
    vault = {"categories": [], "entries": {"a": {"name": "A", "modified": "", "fields": [
        {"label": "Seed backup", "value": address, "sensitive": False}]}}}
    assert address not in repr(rolodex.audit_entries(vault))


@pytest.mark.parametrize("name, query", [("Straße", "STRASSE"), ("İstanbul", "istanbul")])
def test_ROLO0158_search_ignores_case_in_every_language(name, query):
    vault = {"categories": [], "entries": {"a": {"name": name, "fields": [], "notes": ""}}}
    assert rolodex.search_entries(vault, query)


def test_ROLO0158_text_import_drops_the_mark_and_names_every_entry(tmp_path):
    path = tmp_path / "x.txt"
    path.write_bytes(b"\xef\xbb\xbfMail\nUser: a\n\n::\nUser: b\n")
    assert [e["name"] for e in rolodex.parse_text_file(str(path))] == ["Mail", "Untitled"]


def test_ROLO0158_an_imported_category_has_no_outer_spaces():
    assert rolodex._row_to_entry(["name", "category"], ["a", "b"], ["A", " Work "])["category"] == "Work"


def test_ROLO0158_updates_use_the_system_proxy(monkeypatch):
    import urllib.request
    monkeypatch.setenv("https_proxy", "http://proxy.example:3128")
    monkeypatch.setenv("http_proxy", "http://other.example:1")
    found = [h.proxies for h in rolodex._opener().handlers
             if isinstance(h, urllib.request.ProxyHandler)]
    assert found == [{"https": "http://proxy.example:3128"}]


def test_ROLO0158_the_windows_helper_does_not_get_powershell_7s_modules(monkeypatch):
    monkeypatch.setenv("PSModulePath", "x")
    assert "PSModulePath" not in rolodex._windows_helper_env()


def test_ROLO0158_the_windows_wipe_waits_between_tries(monkeypatch):
    waits = []
    monkeypatch.setattr(rolodex.sys, "platform", "win32")
    monkeypatch.setattr(rolodex, "read_clipboard", lambda: None)
    monkeypatch.setattr(rolodex.time, "sleep", waits.append)
    rolodex.clear_clipboard_if_unchanged("pw")
    assert waits == [0.5] * 9


def test_ROLO0158_a_wayland_clipboard_that_cannot_be_read_is_wiped(monkeypatch):
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-test")
    monkeypatch.setattr(rolodex.sys, "platform", "linux")
    monkeypatch.setattr(rolodex.shutil, "which",
                        lambda c: c if c in ("wl-paste", "wl-copy", "xclip") else None)
    ran = []

    def run(cmd, **_kwargs):
        ran.append(cmd[0])
        return subprocess.CompletedProcess(cmd, 0 if cmd[0] == "wl-copy" else 1, b"", b"")
    monkeypatch.setattr(rolodex.subprocess, "run", run)
    rolodex.clear_clipboard_if_unchanged("pw")
    assert "wl-copy" in ran


@pytest.mark.skipif(sys.platform != "linux", reason="the clock is Linux's")
def test_ROLO0158_the_two_minutes_go_on_while_the_computer_sleeps(monkeypatch):
    monkeypatch.setattr(rolodex.time, "clock_gettime",
                        lambda clock: 7.0 if clock == time.CLOCK_BOOTTIME else 0.0)
    assert rolodex.seconds_with_sleep() == 7.0


@pytest.mark.parametrize("label", [
    "Kennwort", "Clave", "Contrasena", "Clé", "密碼", "口令", "密钥", "暗証番号", "パスコード",
    "סיסמת כניסה", "קוד סודי", "كلمة مرور", "الرقم السري", "رمز المرور", "CVV", "CVC",
    "2FA backup codes", "Recovery codes", "Contrasen\N{COMBINING TILDE}a"])
def test_ROLO0154_more_words_for_a_password_are_hidden(label):
    assert rolodex.is_sensitive_label(label)


@pytest.mark.parametrize("label", ["MFA", "两步验证", "二段階認証"])
def test_ROLO0154_more_words_for_a_2fa_seed_are_known(label):
    assert rolodex.field_is_sensitive({"label": label, "value": "JBSWY3DPEHPK3PXP"})


def test_ROLO0154_a_text_import_puts_no_secret_in_the_notes(tmp_path):
    path = tmp_path / "in.txt"
    path.write_text("Shop\n密码：hunter2\nPassword:hunter3\notpauth://totp/x?secret=JBSWY3DPEHPK3PXP\n"
                    "Reset key at http://example.com\nOpen 9:30\nUser: sam\n", encoding="utf-8")
    (entry,) = rolodex.parse_text_file(str(path))
    assert [(f["label"], f["sensitive"]) for f in entry["fields"]] == [
        ("密码", True), ("Password", True), ("TOTP", True), ("User", False)]
    assert entry["notes"] == "Reset key at http://example.com\nOpen 9:30"


def test_ROLO0158_the_csv_sample_hides_an_otpauth_address():
    assert rolodex._csv_field("Link", "otpauth-migration://offline?data=x")["sensitive"]


def test_ROLO0158_a_number_as_a_category_becomes_text():
    vault = {"version": 3, "categories": [], "entries": {"a": {"name": "x", "category": 5}}}
    rolodex.migrate_vault(vault)
    assert vault["entries"]["a"]["category"] == "5"
    assert rolodex.search_entries(vault, "5")


def test_ROLO0158_a_long_secret_is_not_a_common_password():
    for strong in ("2000-58-19-73", "1234 мой длинный пароль"):
        assert not rolodex.is_common_password(strong), strong
    for weak in ("trustno1!!!!", "123456789!", "Qwerty123!", "1234", "letmein" + "9" * 50):
        assert rolodex.is_common_password(weak), weak


def test_ROLO0158_a_huge_secret_is_checked_at_once():
    start = time.monotonic()
    assert not rolodex.is_common_password("7" * 400_000)
    assert time.monotonic() - start < 2


def test_ROLO0158_a_reused_key_is_reported():
    vault = {"entries": {}}
    rolodex.migrate_vault(vault)
    for name in ("Home", "Office"):
        rolodex.add_entry(vault, name, [{"label": "Wi-Fi key", "value": "x9!kQ2vv7", "sensitive": True}], "")
    rolodex.add_entry(vault, "API", [{"label": "API key", "value": "abc", "sensitive": True}], "")
    assert [f["entry_name"] for f in rolodex.audit_passwords(vault)] == ["Home", "Office"]


def test_ROLO0158_a_category_with_spaces_round_trips():
    entry = rolodex._csv_entry("x", [], "", " Work ")
    assert entry["category"] == " Work "


def test_ROLO0154_a_text_import_knows_a_seed_from_a_time(tmp_path):
    path = tmp_path / "in.txt"
    path.write_text("Shop\n2FA:JBSWY3DPEHPK3PXP\nLink:otpauth://totp/x?secret=JBSWY3DPEHPK3PXP\n"
                    "Password://abc\nPassword:   \nPIN:4711\nShopping hours 9:30-17:00\n",
                    encoding="utf-8")
    (entry,) = rolodex.parse_text_file(str(path))
    assert [(f["label"], f["value"][:7], f["sensitive"]) for f in entry["fields"]] == [
        ("2FA", "JBSWY3D", True), ("Link", "otpauth", True), ("Password", "//abc", True),
        ("Password", "", True), ("PIN", "4711", True)]
    assert entry["notes"] == "Shopping hours 9:30-17:00"


@pytest.mark.parametrize("weak", ["12345678901234567890!", "1234!!!!!", "123456!!!!!!!"])
def test_ROLO0158_digits_in_order_stay_common(weak):
    assert rolodex.is_common_password(weak)


def test_ROLO0158_an_x11_picture_is_not_wiped_for_wl_clipboard(monkeypatch):
    monkeypatch.setattr(rolodex.sys, "platform", "linux")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(rolodex.shutil, "which", lambda c: c if c in ("wl-paste", "xclip") else None)
    monkeypatch.setattr(rolodex.subprocess, "run",
                        lambda cmd, **_k: subprocess.CompletedProcess(cmd, 1, b"", b""))
    assert rolodex.read_clipboard() == ""
