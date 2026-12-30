"""Regression + round-trip tests for Rolodex's GTK-free vault logic.

These cover the encryption layer and a couple of pure helpers. They are the seed of the
automated suite tracked as ROLO-0001; importing `rolodex` currently pulls in GTK because the
whole app is one file, so these run where GTK 4 is installed.

Run with: pytest tests/
"""

import errno
import os
import threading
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import InvalidToken

import rolodex


PW = "correct horse battery staple"


def test_save_load_roundtrip(tmp_path):
    path = str(tmp_path / "v.vault")
    vault, salt = rolodex.create_vault(PW, path)
    rolodex.add_entry(vault, "GitHub", [{"label": "Password", "value": "hunter2", "sensitive": True}])
    rolodex.save_vault(vault, PW, salt, path)

    loaded, loaded_salt = rolodex.load_vault(PW, path)
    assert loaded_salt == salt
    assert loaded["version"] == rolodex.VAULT_VERSION
    names = [e["name"] for e in loaded["entries"].values()]
    assert names == ["GitHub"]


def test_wrong_password_raises_invalid_token(tmp_path):
    path = str(tmp_path / "v.vault")
    rolodex.create_vault(PW, path)
    with pytest.raises(InvalidToken):
        rolodex.load_vault("wrong password", path)


def test_saved_vault_is_0600(tmp_path):
    path = str(tmp_path / "v.vault")
    rolodex.create_vault(PW, path)
    assert (os.stat(path).st_mode & 0o777) == 0o600


def test_migrate_vault_is_idempotent():
    v1 = {"entries": {"a": {"name": "X", "fields": [], "notes": ""}}}
    once = rolodex.migrate_vault(dict(v1, entries=dict(v1["entries"])))
    twice = rolodex.migrate_vault(once)
    assert twice["version"] == rolodex.VAULT_VERSION
    assert twice["categories"] == []
    assert twice["entries"]["a"]["category"] == ""
    # Running it again changes nothing.
    assert rolodex.migrate_vault(twice) == twice


def test_save_vault_write_error_surfaces_original_not_ebadf(tmp_path, monkeypatch):
    """Regression: the write-error path must not double-close the fd.

    The old code wrapped the fd in `with os.fdopen(...)` (which closes it) and *also* called
    `os.close(fd)` in an `except`, so a write failure raised OSError(EBADF) and masked the real
    error. This test forces `write` to fail and asserts the original exception propagates.
    """
    path = str(tmp_path / "v.vault")
    real_fdopen = os.fdopen

    class BoomFile:
        def __init__(self, fp):
            self._fp = fp

        def write(self, *_a):
            raise ValueError("disk full (simulated)")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            self._fp.close()  # close the fd exactly once, like a real file object
            return False

    def fake_fdopen(fd, *a, **k):
        return BoomFile(real_fdopen(fd, *a, **k))

    monkeypatch.setattr(rolodex.os, "fdopen", fake_fdopen)

    with pytest.raises(ValueError, match="disk full"):
        rolodex.save_vault({"version": 2, "categories": [], "entries": {}}, PW, os.urandom(16), path)




# --- Password generator (ROLO-0004) -------------------------------------------------------


def test_generate_password_length_and_default_classes():
    pw = rolodex.generate_password(length=24)
    assert len(pw) == 24
    # Default enables every class; each guaranteed at least once at this length.
    assert any(c.islower() for c in pw)
    assert any(c.isupper() for c in pw)
    assert any(c.isdigit() for c in pw)
    assert any(c in rolodex.PW_GEN_SYMBOLS for c in pw)


def test_generate_password_respects_disabled_classes():
    pw = rolodex.generate_password(length=40, upper=False, digits=False, symbols=False)
    assert pw and all(c.islower() for c in pw)


def test_generate_password_guarantees_each_selected_class():
    # length == number of selected classes → exactly one of each, no room for filler.
    pw = rolodex.generate_password(length=2, lower=True, upper=False, digits=True, symbols=False)
    assert len(pw) == 2
    assert any(c.islower() for c in pw) and any(c.isdigit() for c in pw)


def test_generate_password_requires_a_class():
    with pytest.raises(ValueError):
        rolodex.generate_password(lower=False, upper=False, digits=False, symbols=False)


def test_generate_password_rejects_zero_length():
    with pytest.raises(ValueError):
        rolodex.generate_password(length=0)


# --- Passphrases (ROLO-0112) --------------------------------------------------------------


def test_ROLO0112_the_bundled_word_list_is_the_eff_large_list():
    words = rolodex.load_wordlist()
    assert len(words) == 7776
    assert len(set(words)) == 7776
    assert all(w and w == w.strip().lower() for w in words)


def test_ROLO0112_a_passphrase_is_whole_words_joined_by_the_separator():
    words = set(rolodex.load_wordlist())
    phrase = rolodex.generate_passphrase(words=6, separator=".")
    parts = phrase.split(".")
    assert len(parts) == 6
    assert all(p in words for p in parts)


def test_ROLO0112_capitalise_and_add_a_number():
    pool = ["alpha", "bravo", "charlie"]
    phrase = rolodex.generate_passphrase(words=4, separator="-", capitalize=True,
                                         add_number=True, wordlist=pool)
    parts = phrase.split("-")
    assert len(parts) == 4
    assert all(p[0].isupper() for p in parts)
    digits = [c for c in phrase if c.isdigit()]
    assert len(digits) == 1
    assert sum(p[-1].isdigit() for p in parts) == 1
    assert all(p.rstrip("0123456789").lower() in pool for p in parts)


def test_ROLO0112_passphrase_rejects_no_words_and_an_empty_list():
    with pytest.raises(ValueError):
        rolodex.generate_passphrase(words=0)
    with pytest.raises(ValueError):
        rolodex.generate_passphrase(words=4, wordlist=[])


def test_generate_password_is_random():
    # Two 32-char draws colliding by chance is astronomically unlikely; a match means a bug.
    assert rolodex.generate_password(length=32) != rolodex.generate_password(length=32)


# --- Import parser (ROLO-0001 scope) ------------------------------------------------------


def test_parse_text_file(tmp_path):
    path = tmp_path / "import.txt"
    path.write_text(
        "GitHub:\n"
        "Username: octocat\n"
        "Password: hunter2\n"
        "a free-form note\n"
        "\n"
        "Email\n"
        "Address: me@example.com\n",
        encoding="utf-8",
    )
    entries = rolodex.parse_text_file(str(path))
    assert [e["name"] for e in entries] == ["GitHub", "Email"]

    gh = entries[0]
    assert gh["fields"] == [
        {"label": "Username", "value": "octocat", "sensitive": False},
        {"label": "Password", "value": "hunter2", "sensitive": True},
    ]
    assert gh["notes"] == "a free-form note"
    assert entries[1]["fields"][0]["label"] == "Address"


# --- Search (ROLO-0001 scope) -------------------------------------------------------------


def _vault_with(entries):
    vault = {"version": 2, "categories": [], "entries": {}}
    for name, fields, notes, category in entries:
        rolodex.add_entry(vault, name, fields, notes, category)
    return vault


def test_search_entries_matches_name_field_category_notes():
    vault = _vault_with([
        ("GitHub", [{"label": "Password", "value": "hunter2", "sensitive": True}], "", ""),
        ("GitLab", [], "", "Work"),
        ("Bank", [], "savings account", ""),
    ])
    # Name matches, returned sorted by name.
    names = [e["name"] for _eid, e in rolodex.search_entries(vault, "git")]
    assert names == ["GitHub", "GitLab"]
    # Field value, category, and notes each match.
    assert [e["name"] for _e, e in rolodex.search_entries(vault, "hunter")] == ["GitHub"]
    assert [e["name"] for _e, e in rolodex.search_entries(vault, "work")] == ["GitLab"]
    assert [e["name"] for _e, e in rolodex.search_entries(vault, "savings")] == ["Bank"]
    assert rolodex.search_entries(vault, "no-such-thing") == []


# --- Duplicate-name detection (ROLO-0023) -------------------------------------------------


def test_find_entry_by_name_is_case_and_whitespace_insensitive():
    vault = _vault_with([("GitHub", [], "", "")])
    (eid,) = vault["entries"].keys()
    assert rolodex.find_entry_by_name(vault, "github") == eid
    assert rolodex.find_entry_by_name(vault, "  GITHUB  ") == eid
    assert rolodex.find_entry_by_name(vault, "GitLab") is None


def test_find_entry_by_name_excludes_self():
    vault = _vault_with([("GitHub", [], "", "")])
    (eid,) = vault["entries"].keys()
    # Editing the same entry must not flag it as a duplicate of itself.
    assert rolodex.find_entry_by_name(vault, "GitHub", exclude_id=eid) is None
    # But a *different* entry with the same name still counts.
    other = rolodex.add_entry(vault, "GitHub", [])
    assert rolodex.find_entry_by_name(vault, "GitHub", exclude_id=other) == eid


# --- Category helpers (ROLO-0001 scope) ---------------------------------------------------


def test_add_category_rejects_duplicates():
    vault = _vault_with([])
    assert rolodex.add_category(vault, "Work") is True
    assert rolodex.add_category(vault, "Work") is False
    assert vault["categories"] == ["Work"]


def test_rename_category_updates_member_entries():
    vault = _vault_with([("Job login", [], "", "Work")])
    rolodex.add_category(vault, "Work")
    rolodex.rename_category(vault, "Work", "Job")
    assert vault["categories"] == ["Job"]
    assert next(iter(vault["entries"].values()))["category"] == "Job"


def test_delete_category_orphans_member_entries():
    vault = _vault_with([("Thing", [], "", "Work")])
    rolodex.add_category(vault, "Work")
    rolodex.delete_category(vault, "Work")
    assert vault["categories"] == []
    assert next(iter(vault["entries"].values()))["category"] == ""


def test_entries_by_category_groups_and_treats_orphans_as_uncategorised():
    vault = _vault_with([
        ("A-entry", [], "", "Real"),
        ("B-entry", [], "", ""),
        ("C-entry", [], "", "Ghost"),  # category not in categories list
    ])
    rolodex.add_category(vault, "Real")
    groups = rolodex.entries_by_category(vault)
    assert [e["name"] for _eid, e in groups["Real"]] == ["A-entry"]
    # Uncategorised and orphaned-category entries both land under "".
    assert sorted(e["name"] for _eid, e in groups[""]) == ["B-entry", "C-entry"]


# --- Undo delete (ROLO-0013) ------------------------------------------------------------


def test_ROLO0013_deleted_entries_come_back_whole():
    vault = rolodex.migrate_vault({"version": 2, "categories": ["Games", "Work"], "entries": {}})
    a = rolodex.add_entry(vault, "Steam", [{"label": "Password", "value": "x", "sensitive": True}],
                          category="Games")
    b = rolodex.add_entry(vault, "VPN", [], category="Work")
    before = {k: dict(v) for k, v in vault["entries"].items()}
    moved = rolodex.trash_entries(vault, [a, b, "no-such-id"])
    assert vault["entries"] == {} and set(moved) == {a, b}
    rolodex.delete_category(vault, "Work")           # gone while the undo was pending
    assert rolodex.restore_from_trash(vault, moved) == 2
    assert vault["entries"][a] == before[a]
    assert vault["entries"][b]["category"] == "", "a category that no longer exists is not revived"


def test_ROLO0013_a_deleted_category_comes_back_in_place_with_its_entries():
    vault = {"version": 2, "categories": ["Email", "Games", "Work"], "entries": {}}
    steam = rolodex.add_entry(vault, "Steam", [], category="Games")
    gog = rolodex.add_entry(vault, "GOG", [], category="Games")
    record = rolodex.delete_category(vault, "Games")
    assert vault["categories"] == ["Email", "Work"]
    vault["entries"][gog]["category"] = "Work"         # moved by hand while the undo was pending
    rolodex.restore_category(vault, record)
    assert vault["categories"] == ["Email", "Games", "Work"]
    assert vault["entries"][steam]["category"] == "Games"
    assert vault["entries"][gog]["category"] == "Work", "a later move is not undone"


# --- Automatic backups (ROLO-0115) ------------------------------------------------------


def test_ROLO0115_auto_backup_copies_the_vault_file_owner_only(tmp_path):
    vault_path = tmp_path / "contacts.vault"
    vault_path.write_bytes(b"VLT2 ciphertext")
    made = rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, 9, 13, 5, 7, tzinfo=timezone.utc))
    assert made == str(tmp_path / "auto-backups" / "contacts_auto_20261209_130507.vault")
    with open(made, "rb") as fh:
        assert fh.read() == b"VLT2 ciphertext"
    assert os.stat(made).st_mode & 0o777 == 0o600
    assert os.stat(tmp_path / "auto-backups").st_mode & 0o777 == 0o700


def test_ROLO0115_auto_backup_keeps_only_the_newest(tmp_path):
    vault_path = tmp_path / "contacts.vault"
    vault_path.write_bytes(b"x")
    folder = tmp_path / "auto-backups"
    folder.mkdir()
    (folder / "notes.txt").write_text("not ours")
    for day in range(1, 8):
        rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, day, 9, 0, 0, tzinfo=timezone.utc))
    kept = sorted(p.name for p in folder.iterdir())
    assert kept == ["contacts_auto_202612%02d_090000.vault" % d for d in range(3, 8)] + ["notes.txt"]
    assert rolodex.AUTO_BACKUP_KEEP == 5


def test_ROLO0115_copies_are_named_in_utc_and_a_same_second_copy_is_kept(tmp_path):
    vault_path = tmp_path / "contacts.vault"
    vault_path.write_bytes(b"one")
    plus2 = timezone(timedelta(hours=2))
    first = rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, 9, 15, 5, 7, tzinfo=plus2))
    vault_path.write_bytes(b"two")
    second = rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, 9, 15, 5, 7, tzinfo=plus2))
    assert os.path.basename(first) == "contacts_auto_20261209_130507.vault"
    assert first != second and sorted([first, second]) == [first, second], "newer sorts last"
    with open(first, "rb") as a, open(second, "rb") as b:
        assert (a.read(), b.read()) == (b"one", b"two")


def test_ROLO0115_a_failed_prune_does_not_report_the_copy_as_failed(tmp_path, monkeypatch):
    vault_path = tmp_path / "contacts.vault"
    vault_path.write_bytes(b"x")
    for day in range(1, 7):
        rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, day, tzinfo=timezone.utc))

    def refuse(_path):
        raise PermissionError("read-only")
    monkeypatch.setattr(rolodex.os, "unlink", refuse)
    made = rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, 8, tzinfo=timezone.utc))
    assert os.path.exists(made)


def test_ROLO0115_auto_backup_of_a_missing_vault_writes_nothing(tmp_path):
    assert rolodex.auto_backup(str(tmp_path / "contacts.vault")) is None
    assert not (tmp_path / "auto-backups").exists()


# --- Password health: entry checks (ROLO-0114) -----------------------------------------


def _vault_of(*entries):
    vault = {"version": 2, "categories": [], "entries": {}}
    for name, fields, modified in entries:
        eid = rolodex.add_entry(vault, name, fields)
        vault["entries"][eid]["modified"] = modified
    return vault


NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)
RECENT = "2026-06-01T10:00:00+00:00"
PW_FIELD = {"label": "Password", "value": "Xk#9-dragon2024!", "sensitive": True}


def test_ROLO0114_a_plain_http_address_is_flagged():
    vault = _vault_of(
        ("Router", [{"label": "URL", "value": "HTTP://192.168.1.1", "sensitive": False}], RECENT),
        ("Bank", [{"label": "Website", "value": "https://bank.example", "sensitive": False}], RECENT))
    found = rolodex.audit_entries(vault, now=NOW)
    assert [(f["entry_name"], f["detail"]) for f in found["insecure_url"]] == [
        ("Router", "HTTP://192.168.1.1")]


def test_ROLO0114_a_password_entry_untouched_for_three_years_is_flagged():
    vault = _vault_of(
        ("Old", [PW_FIELD], "2023-12-01T10:00:00+00:00"),
        ("Naive old", [PW_FIELD], "2020-01-01T10:00:00"),       # written before ROLO-0048
        ("Fresh", [PW_FIELD], RECENT),
        ("Old note", [{"label": "Notes", "value": "x", "sensitive": False}], "2020-01-01T10:00:00"),
        ("Garbled", [PW_FIELD], "not a date"))
    names = [f["entry_name"] for f in rolodex.audit_entries(vault, now=NOW)["stale"]]
    assert names == ["Naive old", "Old"]


def test_ROLO0114_a_hidden_http_value_is_named_by_its_label_not_shown():
    vault = _vault_of(("Hook", [{"label": "Webhook", "value": "http://x/?token=s3cret",
                                 "sensitive": True}], RECENT))
    assert [f["detail"] for f in rolodex.audit_entries(vault, now=NOW)["insecure_url"]] == [
        "Webhook"]


def test_ROLO0114_a_hand_edited_entry_does_not_break_the_checks():
    vault = _vault_of(("Odd", [{"label": "Password", "value": None, "sensitive": True},
                               {"label": "URL", "value": None, "sensitive": False}], RECENT))
    next(iter(vault["entries"].values()))["modified"] = None
    rolodex.audit_entries(vault, now=NOW)


def test_ROLO0114_a_website_login_with_no_2fa_code_is_listed():
    url = {"label": "URL", "value": "https://mail.example", "sensitive": False}
    seed = {"label": "2FA seed", "value": "JBSWY3DPEHPK3PXP", "sensitive": True}
    vault = _vault_of(("Mail", [PW_FIELD, url], RECENT),
                      ("Mail with 2FA", [PW_FIELD, url, seed], RECENT),
                      ("Wi-Fi", [PW_FIELD], RECENT))
    names = [f["entry_name"] for f in rolodex.audit_entries(vault, now=NOW)["no_2fa"]]
    assert names == ["Mail"]


# --- Password health (ROLO-0008) ---

def test_password_strength_tiers():
    assert rolodex.password_strength("") == 0             # empty
    assert rolodex.password_strength("abc") == 1          # too short
    assert rolodex.password_strength("abcdefghij") == 1   # long but single class
    assert rolodex.password_strength("aB3!") == 1         # all classes but too short
    assert rolodex.password_strength("abcdefgh12") == 2   # 10 chars, 2 classes
    assert rolodex.password_strength("Abcdefgh1234") == 3  # 12 chars, 3 classes
    assert rolodex.password_strength("Abcdefgh1234!xyz") == 4  # 16 chars, 4 classes


def test_ROLO0113_a_long_passphrase_rates_by_its_length():
    """A generated word passphrase has only lowercase and a separator, so the class count alone
    rated it Fair (ROLO-0112 made such passphrases a generator mode)."""
    assert rolodex.password_strength("maple-river-cloud-seven") == 4   # 23 chars, 2 classes
    assert rolodex.password_strength("tulipglaciermarblequilt") == 1   # 23 chars, 1 class
    assert rolodex.password_strength("aaaaaaaaaaaaaaaaaaa1") == 2      # long, but a repeat
    assert rolodex.password_strength("abcdefghijklmnopqrs") == 1       # 19 chars, 1 class
    assert rolodex.password_strength("password1234567890123") == 1  # common, any length


def test_ROLO0093_common_passwords_rate_weak():
    # Length and variety alone rated these Fair or better.
    for pw in ("password1", "Qwerty123!", "Football2024", "iloveyou!!"):
        assert rolodex.password_strength(pw) == 1, pw
    # A common word inside a longer secret is not the whole password.
    assert rolodex.password_strength("Xk#9-dragon2024!") == 4


def _sensitive(label, value):
    return {"label": label, "value": value, "sensitive": True}


def test_audit_passwords_flags_weak_and_orders_worst_first():
    vault = _vault_with([
        ("Strong", [_sensitive("Password", "Abcdefgh1234!xyz")], "", ""),
        ("Weak", [_sensitive("Password", "abc")], "", ""),
    ])
    findings = rolodex.audit_passwords(vault)
    assert [f["entry_name"] for f in findings] == ["Weak", "Strong"]
    assert findings[0]["strength_label"] == "Weak"
    assert findings[1]["strength_label"] == "Strong"


def test_audit_passwords_detects_reuse_across_entries():
    vault = _vault_with([
        ("GitHub", [_sensitive("Password", "shared-secret-123")], "", ""),
        ("GitLab", [_sensitive("Password", "shared-secret-123")], "", ""),
        ("Unique", [_sensitive("Password", "a-different-secret")], "", ""),
    ])
    findings = {f["entry_name"]: f for f in rolodex.audit_passwords(vault)}
    assert findings["GitHub"]["reused"] and findings["GitHub"]["reuse_count"] == 2
    assert findings["GitLab"]["reused"] and findings["GitLab"]["reuse_count"] == 2
    assert not findings["Unique"]["reused"] and findings["Unique"]["reuse_count"] == 1


def test_audit_passwords_ignores_non_sensitive_and_empty_fields():
    vault = _vault_with([
        ("A", [{"label": "Username", "value": "same", "sensitive": False},
               {"label": "Password", "value": "", "sensitive": True}], "", ""),
        ("B", [{"label": "Username", "value": "same", "sensitive": False}], "", ""),
    ])
    # Non-sensitive duplicate usernames and the empty password produce no findings.
    assert rolodex.audit_passwords(vault) == []


def _leaked_list(path, *hashes):
    """Write a made-up list spread evenly like the real one, holding *hashes* too."""
    even = {f"{i * (16**40 - 1) // 1999:040X}" for i in range(2000)}
    path.write_text("\n".join(f"{digest}:1" for digest in sorted(even | set(hashes))),
                    encoding="ascii")
    return path


def test_ROLO0125_password_hash():
    assert rolodex.password_sha1("café") == "F424452A9673918C6F09B0CDD35B20BE8E6AE7D7"
    assert len(rolodex.password_sha1("\ud800")) == 40


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
@pytest.mark.parametrize("final_newline", [True, False])
def test_ROLO0125_searches_large_list(tmp_path, newline, final_newline):
    numbers = [i * (16**40 - 1) // 5999 for i in range(6000)]
    hashes = [f"{number:040X}" for number in numbers]
    path = tmp_path / "pwnedpasswords.txt"
    path.write_bytes(newline.join(f"{digest}:{i + 1}".encode()
                                  for i, digest in enumerate(hashes))
                     + (newline if final_newline else b""))
    assert path.stat().st_size > 4 * 65536
    middle = len(hashes) // 2
    expected = {hashes[0], hashes[middle], hashes[-1]}
    adjacent = f"{numbers[middle] + 1:040X}"
    absent = "A" * 40
    assert rolodex.find_leaked_hashes(path, expected | {adjacent, absent}) == expected


@pytest.mark.parametrize(("lines", "reason"), [
    ([], "empty"),
    (["0" * 32 + ":1", "F" * 32 + ":1"], "SHA-1"),
    (["0" * 40 + ":1", "F" * 40 + ":x"], "SHA-1"),
    (["Z" * 300000], "SHA-1"),
    (["1" * 40 + ":1", "F" * 40 + ":1"], "incomplete"),
    (["0" * 40 + ":1", "E" * 40 + ":1"], "incomplete"),
    (["0" * 40 + ":4", "A" * 40 + ":3", "1" * 40 + ":2", "F" * 40 + ":1"], "sorted"),
    (["0" * 40 + ":1", "F" * 40 + ":1"], "incomplete"),
    ([f"{i * (16**40 - 1) // 1999:040X}:1" for i in range(2000) if not 900 < i < 1100],
     "incomplete"),
])
def test_ROLO0125_refuses_unusable_list(tmp_path, lines, reason):
    path = tmp_path / "bad.txt"
    path.write_bytes("\n".join(lines).encode())
    with pytest.raises(rolodex.LeakedListError, match=reason):
        rolodex.find_leaked_hashes(path, {"2" * 40})


def test_ROLO0125_refuses_malformed_line_during_search(tmp_path):
    path = _leaked_list(tmp_path / "bad.txt")
    lines = path.read_text(encoding="ascii").split("\n")
    wanted = lines[101][:40]
    path.write_text("\n".join([*lines[:101], lines[101][:-1] + "x", *lines[102:]]),
                    encoding="ascii")
    with pytest.raises(rolodex.LeakedListError, match="SHA-1"):
        rolodex.find_leaked_hashes(path, {wanted})


def test_ROLO0125_refuses_swapped_lines_met_during_search(tmp_path):
    path = _leaked_list(tmp_path / "bad.txt")
    lines = path.read_text(encoding="ascii").split("\n")
    lines[101], lines[103] = lines[103], lines[101]
    path.write_text("\n".join(lines), encoding="ascii")
    with pytest.raises(rolodex.LeakedListError, match="sorted"):
        rolodex.find_leaked_hashes(path, {lines[102][:40]})


def test_ROLO0125_stops_between_hashes(tmp_path):
    path = _leaked_list(tmp_path / "list.txt")
    first, last = "0" * 40, "F" * 40
    stop = threading.Event()

    class Hashes(list):
        def __iter__(self):
            yield first
            stop.set()
            yield last

    assert rolodex.find_leaked_hashes(path, Hashes([first, last]), stop) == {first}


def test_ROLO0125_missing_list_passes_oserror_through(tmp_path):
    with pytest.raises(FileNotFoundError):
        rolodex.find_leaked_hashes(tmp_path / "missing.txt", {"0" * 40})


def test_ROLO0125_audit_marks_leaks_first_and_excludes_pin():
    password, pin = "K4!r0v-Snow+kite", "0123"
    vault = _vault_with([
        ("Strong", [_sensitive("Password", password)], "", ""),
        ("Weak", [_sensitive("Password", "abc")], "", ""),
        ("Other", [_sensitive("Password", "hello")], "", ""),
        ("PIN", [_sensitive("PIN", pin)], "", ""),
    ])
    before = rolodex.audit_passwords(vault)
    assert [f.get("leaked") for f in before] == [False, False, False], before
    leaked = {rolodex.password_sha1(value) for value in (password, pin)}
    after = rolodex.audit_passwords(vault, leaked)
    expected = ["Strong"] + [f["entry_name"] for f in before if f["entry_name"] != "Strong"]
    assert [(f["entry_name"], f["leaked"]) for f in after] == [
        (name, name == "Strong") for name in expected]


# --- Vault format guards (ROLO-0001 scope) ------------------------------------------------


def test_load_vault_rejects_bad_magic(tmp_path):
    # A file that doesn't start with the VLT1 magic is rejected before any decryption.
    path = tmp_path / "bad.vault"
    path.write_bytes(b"XXXX" + b"\x00" * 32)
    with pytest.raises(ValueError, match="Not a valid vault file"):
        rolodex.load_vault(PW, str(path))


def test_create_vault_writes_empty_structure(tmp_path):
    path = str(tmp_path / "v.vault")
    vault, salt = rolodex.create_vault(PW, path)
    assert vault == {"version": rolodex.VAULT_VERSION, "categories": [], "entries": {}, "trash": {}}
    assert len(salt) == 16


def test_tampered_ciphertext_raises_invalid_token(tmp_path):
    # Fernet authenticates the ciphertext; flipping any byte must fail closed, not decrypt.
    path = str(tmp_path / "v.vault")
    rolodex.create_vault(PW, path)
    with open(path, "rb") as f:
        raw = bytearray(f.read())
    raw[-1] ^= 0xFF
    with open(path, "wb") as f:
        f.write(raw)
    with pytest.raises(InvalidToken):
        rolodex.load_vault(PW, str(path))


def test_write_private_file_atomically_overwrites_at_0600(tmp_path):
    path = str(tmp_path / "secret.bin")
    rolodex.write_private_file(path, b"first")
    rolodex.write_private_file(path, b"second")  # overwrite an existing file
    with open(path, "rb") as f:
        assert f.read() == b"second"
    assert (os.stat(path).st_mode & 0o777) == 0o600
    # The temp-file-then-rename write must leave no stray temp files behind.
    assert [p for p in os.listdir(tmp_path) if p != "secret.bin"] == []


def test_write_private_file_overwrite_tightens_world_readable_mode(tmp_path):
    """A pre-existing 0644 file comes back 0600 after an overwrite (INV-9).

    The sibling test above creates the file through write_private_file, so it is already
    0600 before the overwrite — it cannot tell "the mode was preserved" from "the replace
    carried 0600 across". This starts from a world-readable file, which is the only shape
    that distinguishes them.

    This is the half of INV-9 that CHANGED in 1.3.1. Under the previous
    os.open(..., O_TRUNC, 0o600) write, an overwrite kept the existing file's permissions,
    so a vault that was somehow 0644 stayed 0644. os.replace swaps the inode instead, so
    the temp's 0600 now lands on the destination.
    """
    path = str(tmp_path / "secret.bin")
    with open(path, "wb") as f:
        f.write(b"world readable")
    os.chmod(path, 0o644)
    assert (os.stat(path).st_mode & 0o777) == 0o644  # precondition, not the assertion

    rolodex.write_private_file(path, b"now private")

    assert (os.stat(path).st_mode & 0o777) == 0o600
    with open(path, "rb") as f:
        assert f.read() == b"now private"


def test_write_private_file_failure_leaves_original_intact(tmp_path):
    """A write that raises mid-way leaves the previous file byte-for-byte intact (INV-16).

    This is the vault-corruption case the atomic write exists to prevent: the user's only
    copy of their credentials must survive an interrupted save. Passing a str where bytes
    are required raises inside the temp write, after mkstemp has already run — so it
    exercises the cleanup path rather than failing before any file was created.
    """
    path = str(tmp_path / "vault.bin")
    rolodex.write_private_file(path, b"original")

    with pytest.raises(TypeError):
        rolodex.write_private_file(path, "not bytes")

    with open(path, "rb") as f:
        assert f.read() == b"original"
    # And the aborted write orphans no temp next to it.
    assert [p for p in os.listdir(tmp_path) if p != "vault.bin"] == []


@pytest.mark.parametrize("signal_exc", [KeyboardInterrupt, SystemExit])
def test_write_private_file_signal_mid_write_leaves_no_temp(tmp_path, monkeypatch, signal_exc):
    """A signal raised mid-write still unlinks the temp holding the full ciphertext (INV-16).

    KeyboardInterrupt and SystemExit derive from BaseException, not Exception, so a cleanup
    handler catching Exception lets them past and orphans a .rolodex-*.tmp next to the vault
    — a complete second copy of the ciphertext, at 0600 but unremoved (ROLO-0060).

    os.replace is the interruption point on purpose: by then the temp has been written and
    fsynced, so it holds the entire payload. That is the worst moment for the leak, not an
    arbitrary one.
    """
    path = str(tmp_path / "vault.bin")
    rolodex.write_private_file(path, b"original")

    def interrupted(src, dst):
        raise signal_exc

    monkeypatch.setattr(rolodex.os, "replace", interrupted)

    with pytest.raises(signal_exc):
        rolodex.write_private_file(path, b"new ciphertext")

    assert [p for p in os.listdir(tmp_path) if p != "vault.bin"] == []
    with open(path, "rb") as f:
        assert f.read() == b"original"


# --- Field classification (entries-and-fields spec) ---------------------------------------


def test_field_category_classifies_by_first_match():
    assert rolodex.field_category("Password") == "credential"
    assert rolodex.field_category("API Key") == "key"
    assert rolodex.field_category("Email") == "identity"
    assert rolodex.field_category("Website URL") == "url"
    assert rolodex.field_category("Expiry Date") == "date"
    assert rolodex.field_category("Colour") == "other"


def test_ROLO0094_two_factor_seed_labels_are_key_fields():
    # These drew the grey "other" strip and icon before ROLO-0094.
    for label in ("2FA seed", "TOTP", "Seed phrase", "2fa backup codes"):
        assert rolodex.field_category(label) == "key", label


def test_field_category_first_match_wins():
    # "password" (credential, bucket 0) is checked before "token" (key, bucket 1).
    assert rolodex.field_category("Password reset token") == "credential"


def test_ROLO0016_every_field_category_has_a_non_colour_cue():
    # A category with no cue would fall back to colour alone, which is what ROLO-0016 fixes.
    assert set(rolodex.FIELD_CATEGORY_CUES) == {c for c, _ in rolodex.FIELD_CATEGORIES} | {"other"}


def test_ROLO0016_each_category_cue_is_distinct_and_named():
    icons = [icon for icon, _ in rolodex.FIELD_CATEGORY_CUES.values()]
    # Two categories sharing an icon tell them apart no better than the border colour does.
    assert len(set(icons)) == len(icons)
    assert all(name.strip() for _, name in rolodex.FIELD_CATEGORY_CUES.values())


def test_is_sensitive_label_matches_keywords_case_insensitively():
    for label in ("Password", "PIN", "Secret", "API Key", "Token", "Authenticator", "passphrase"):
        assert rolodex.is_sensitive_label(label) is True
    for label in ("Username", "Email", "URL", "Nickname"):
        assert rolodex.is_sensitive_label(label) is False


# --- Entry / import edge behavior (entries-and-fields + import-export specs) ---------------


def test_update_entry_bumps_modified_not_created():
    vault = _vault_with([("X", [], "", "")])
    (eid,) = vault["entries"].keys()
    entry = vault["entries"][eid]
    entry["created"] = entry["modified"] = "2000-01-01T00:00:00"
    rolodex.update_entry(vault, eid, name="Y")
    assert entry["name"] == "Y"
    assert entry["created"] == "2000-01-01T00:00:00"
    assert entry["modified"] != "2000-01-01T00:00:00"


def test_rename_category_does_not_bump_member_modified():
    vault = _vault_with([("Job", [], "", "Work")])
    rolodex.add_category(vault, "Work")
    entry = next(iter(vault["entries"].values()))
    entry["modified"] = "2000-01-01T00:00:00"
    rolodex.rename_category(vault, "Work", "Career")
    assert entry["category"] == "Career"
    assert entry["modified"] == "2000-01-01T00:00:00"


def test_import_entries_skips_case_insensitive_duplicates_and_counts():
    vault = _vault_with([("GitHub", [], "", "")])
    (existing_id,) = list(vault["entries"].keys())
    parsed = [
        {"name": "github", "fields": [], "notes": ""},  # duplicate (case-insensitive)
        {"name": "NewSite", "fields": [{"label": "User", "value": "z", "sensitive": False}], "notes": ""},
    ]
    imported, skipped = rolodex.import_entries(vault, parsed)
    assert (imported, skipped) == (1, 1)
    # The imported entry got a fresh UUID distinct from the pre-existing one.
    new_ids = [i for i in vault["entries"] if i != existing_id]
    assert len(new_ids) == 1
    assert vault["entries"][new_ids[0]]["name"] == "NewSite"


def test_parse_text_file_strips_trailing_colons_from_name(tmp_path):
    path = tmp_path / "i.txt"
    path.write_text("MyName:::\nUser: bob\n", encoding="utf-8")
    (entry,) = rolodex.parse_text_file(str(path))
    assert entry["name"] == "MyName"


def test_parse_text_file_label_splits_at_first_colon_only(tmp_path):
    # Colons inside the value survive; only the first colon separates label from value.
    path = tmp_path / "i.txt"
    path.write_text("Site\nURL: http://example.com:8080/x\n", encoding="utf-8")
    (entry,) = rolodex.parse_text_file(str(path))
    assert entry["fields"] == [
        {"label": "URL", "value": "http://example.com:8080/x", "sensitive": False}
    ]


def test_parse_text_file_colon_without_space_becomes_notes(tmp_path):
    # "label:value" with no whitespace after the colon is not a field — it falls to notes.
    path = tmp_path / "i.txt"
    path.write_text("Site\nfoo:bar\n", encoding="utf-8")
    (entry,) = rolodex.parse_text_file(str(path))
    assert entry["fields"] == []
    assert entry["notes"] == "foo:bar"


# --- Safety copies (ROLO-0151) --------------------------------------------------------------


def test_ROLO0151_a_copy_made_after_the_clock_went_back_is_kept(tmp_path):
    vault_path = tmp_path / "contacts.vault"
    vault_path.write_bytes(b"x")
    for day in range(10, 15):
        rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, day, tzinfo=timezone.utc))
    made = rolodex.auto_backup(str(vault_path), now=datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert os.path.exists(made)
    assert len(list((tmp_path / "auto-backups").iterdir())) == rolodex.AUTO_BACKUP_KEEP


def test_ROLO0151_rotation_leaves_files_the_user_named(tmp_path):
    vault_path = tmp_path / "contacts.vault"
    vault_path.write_bytes(b"x")
    folder = tmp_path / "auto-backups"
    folder.mkdir()
    mine = ["contacts_auto_20200101_000000 (copy).vault", "contacts_auto_before-trip.vault"]
    for name in mine:
        (folder / name).write_bytes(b"mine")
    for day in range(1, 8):
        rolodex.auto_backup(str(vault_path), now=datetime(2026, 12, day, tzinfo=timezone.utc))
    names = {p.name for p in folder.iterdir()}
    assert names >= set(mine) and len(names) == len(mine) + rolodex.AUTO_BACKUP_KEEP


def test_ROLO0151_a_failed_adopt_puts_the_old_vault_back(tmp_path, monkeypatch):
    backup = str(tmp_path / "backup.vault")
    rolodex.create_vault("pw", backup)
    live = tmp_path / "contacts.vault"
    live.write_bytes(b"old")

    def full(_path, _data):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(rolodex, "write_private_file", full)
    with pytest.raises(OSError):
        rolodex.adopt_vault_file(backup, str(live))
    assert live.read_bytes() == b"old"


def test_ROLO0151_only_a_held_lock_reads_as_another_window(tmp_path, monkeypatch):
    lock = rolodex.VaultLock(str(tmp_path / "v.vault"))

    def unsupported(_fd):
        raise OSError(errno.ENOLCK, "No locks available")
    monkeypatch.setattr(rolodex, "_lock_fd", unsupported)
    with pytest.raises(OSError) as caught:
        lock.acquire()
    assert not isinstance(caught.value, rolodex.VaultBusyError) and not lock.held


def test_ROLO0153_a_rename_reaches_the_bin():
    vault = {"version": 3, "categories": ["Work"], "entries": {}, "trash": {}}
    eid = rolodex.add_entry(vault, "Job login", [], category="Work")
    rolodex.trash_entries(vault, [eid])
    rolodex.rename_category(vault, "Work", "Office")
    rolodex.restore_from_trash(vault, [eid])
    assert vault["entries"][eid]["category"] == "Office"


def test_ROLO0153_a_mistyped_settings_file_is_kept(tmp_path):
    conf = tmp_path / "conf"
    conf.write_text('{"idle_lock_seconds": 60,}')
    assert rolodex.save_config({"theme": "dark"}, str(conf))
    assert rolodex.load_config(str(conf)) == {"theme": "dark"}
    assert (tmp_path / "conf.unreadable").read_text() == '{"idle_lock_seconds": 60,}'
    assert rolodex.save_config({"theme": "light"}, str(conf))
    assert (tmp_path / "conf.unreadable").exists()


def test_ROLO0153_odd_json_reads_as_no_settings(tmp_path):
    conf = tmp_path / "conf"
    conf.write_text('{"a": ' + "9" * 5000 + "}")
    assert rolodex.load_config(str(conf)) == {}


# --- What is hidden and rated (ROLO-0154) ---------------------------------------------------


@pytest.mark.parametrize("label", ["Passwort", "Contraseña", "Mot de passe", "密码", "パスワード",
                                   "סיסמה", "كلمة المرور"])
def test_ROLO0154_a_password_label_in_a_shipped_language_is_hidden(label):
    assert rolodex.is_sensitive_label(label)
    assert rolodex.field_category(label) == "credential"


@pytest.mark.parametrize("value", [
    "otpauth://hotp/x?secret=JBSWY3DPEHPK3PXP", "otpauth-migration://offline?data=AAAA",
    "otpauth://totp/x?secret=JBSWY3DPEHPK3PXP&digits=5"])
def test_ROLO0154_an_otpauth_address_is_hidden_even_when_it_makes_no_code(value):
    assert rolodex.parse_totp_field("Link", value) is None
    assert rolodex.field_is_sensitive({"label": "Link", "value": value, "sensitive": False})


def test_ROLO0154_a_padded_seed_makes_the_same_code():
    seed = "JBSWY3DPEHPK3PXPJBSWY3DPEE"
    padded = rolodex.parse_totp_field("2FA", seed + "======")
    assert padded is not None and padded == rolodex.parse_totp_field("2FA", seed)


def test_ROLO0154_letters_without_capitals_are_a_class():
    assert rolodex.password_strength("س" * 16) == 1
    assert rolodex.password_strength("密码" * 8) == 1


def test_ROLO0154_health_rates_no_seed_or_key():
    vault = {"version": 3, "categories": [], "entries": {}}
    rolodex.add_entry(vault, "Shop", [
        {"label": "2FA", "value": "JBSWY3DPEHPK3PXP", "sensitive": True},
        {"label": "API key", "value": "abc", "sensitive": True},
        {"label": "Password", "value": "abc", "sensitive": True}])
    assert [f["label"] for f in rolodex.audit_passwords(vault)] == ["Password"]


# --- The emergency sheet (ROLO-0135) --------------------------------------------------------


def test_ROLO0135_the_sheet_says_where_the_vault_is_and_leaves_the_password_blank(tmp_path):
    from datetime import datetime, timezone
    path = str(tmp_path / "a & <b>" / "v.vault")
    page = rolodex.emergency_sheet(path, datetime(2026, 12, 24, tzinfo=timezone.utc))
    assert "a &amp; &lt;b&gt;" in page and "<b>" not in page
    assert rolodex.AUTO_BACKUP_DIR in page
    assert "github.com/milnet01/tinbox/releases/latest" in page
    assert "2026-12-24" in page
    assert page.count('class="write"></') == 2  # the password and the user's own backups


# --- QR codes (ROLO-0138) -------------------------------------------------------------------


@pytest.mark.parametrize("length, digest", [
(1, "28497f16e94fab06"),
    (14, "10cc2e838831b7ba"),
    (100, "a9d353cf51cb1452"),
    (200, "fb69395f5f8d8d01"),
    (400, "8f048274792a9560"),
    (666, "ffdca6e77f4291b4"),
])
def test_ROLO0138_a_qr_code_is_what_the_standard_says(length, digest):
    """The digests are of codes that matched the qrcode library square for square (2026-12-24)."""
    import hashlib
    grid = rolodex.qr_code("".join(chr(33 + i * 7 % 90) for i in range(length)))
    assert hashlib.sha256(bytes(square for row in grid for square in row)).hexdigest()[:16] == digest


def test_ROLO0138_a_text_too_long_makes_no_qr_code():
    assert len(rolodex.qr_code("x" * rolodex.QR_MAX_BYTES)) == 97
    assert rolodex.qr_code("x" * (rolodex.QR_MAX_BYTES + 1)) is None


def test_ROLO0138_what_each_kind_of_field_puts_in_the_code():
    seed = {"label": "2FA", "value": "jbsw y3dp ehpk 3pxp", "sensitive": True}
    wifi = {"label": "Password", "value": 'a;b\\c:"d', "sensitive": True}
    ssid = {"label": "SSID", "value": "My, net", "sensitive": False}
    entry = {"name": "Home & Co", "fields": [seed, wifi, ssid]}
    text, _hint = rolodex.qr_payload(entry, seed)
    assert text == "otpauth://totp/Home%20%26%20Co?secret=JBSWY3DPEHPK3PXP"
    assert rolodex.parse_totp_field("", text) == rolodex.parse_totp_field("2FA", seed["value"])
    text, hint = rolodex.qr_payload(entry, wifi)
    assert text == 'WIFI:T:WPA;S:My\\, net;P:a\\;b\\\\c\\:\\"d;;' and "My, net" in hint
    assert rolodex.qr_payload(entry, ssid)[0] == "My, net"
    assert rolodex.qr_payload({"name": "x", "fields": [wifi]}, wifi)[0] == wifi["value"]
    address = {"label": "TOTP", "value": "otpauth://totp/x?secret=JBSWY3DPEHPK3PXP&digits=8"}
    assert rolodex.qr_payload(entry, address)[0] == address["value"]


def test_ROLO0160_earlier_versions_and_the_bin_are_hidden_too():
    vault = {"entries": {}}
    rolodex.migrate_vault(vault)
    ids = [rolodex.add_entry(vault, name, [{"label": "Contraseña", "value": "pw", "sensitive": False}])
           for name in ("Kept", "Binned")]
    for eid in ids:
        rolodex.update_entry(vault, eid, notes="edited")
        vault["entries"][eid]["fields"][0]["sensitive"] = True
    rolodex.trash_entries(vault, ids[1:])
    assert [eid for eid, _f in rolodex.visible_passwords(vault)] == ids[:1]
    rolodex.hide_visible_passwords(vault)
    for entry in (vault["entries"][ids[0]], vault["trash"][ids[1]]):
        assert entry["history"][0]["fields"][0]["sensitive"]


def test_ROLO0138_the_wifi_template_joins_with_its_own_password_only():
    def field(label, value, hidden):
        return {"label": label, "value": value, "sensitive": hidden}
    wifi, admin = field("Password", "pw", True), field("Router admin password", "root", True)
    entry = {"name": "Home", "fields": [
        field("BSSID", "00:11", False), field("Network name", "Net", False), wifi, admin]}
    assert rolodex.qr_payload(entry, wifi)[0] == "WIFI:T:WPA;S:Net;P:pw;;"
    assert rolodex.qr_payload(entry, admin)[0] == "root"
