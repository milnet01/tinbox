"""Tests for the version-3 vault layout (docs/specs/ROLO-0116-vault-v3-layout.md).

GTK-free: these drive the pure layer only. The two INV-5 and INV-19 window tests live in
tests/test_widgets.py, which needs a display.
"""

import copy
import os
from datetime import datetime, timedelta, timezone

import pytest

import rolodex


PW = "correct horse battery staple"
V3_KEYS = {"pinned": bool, "tags": list, "expires": str, "history": list, "attachments": list}


def _v2_vault():
    return {
        "version": 2,
        "categories": ["Games", "Email"],
        "entries": {
            "a": {"name": "Steam", "category": "Games",
                  "fields": [{"label": "Password", "value": "hunter2", "sensitive": True}],
                  "notes": "n", "created": "2026-01-01T00:00:00+00:00",
                  "modified": "2026-02-01T00:00:00+00:00"},
            "b": {"name": "Mail", "category": "", "fields": [], "notes": "",
                  "created": "2025-01-01T00:00:00", "modified": "2025-01-01T00:00:00"},
        },
    }


def _assert_v3_entry(entry):
    for key, kind in V3_KEYS.items():
        assert isinstance(entry[key], kind), key
    assert all(isinstance(t, str) for t in entry["tags"])


def test_INV1_migrate_gives_every_entry_the_v3_keys():
    v1 = {"entries": {"x": {"name": "Old", "fields": [], "notes": ""}}}
    v3_gappy = {"version": 3, "categories": [], "entries": {"y": {"name": "Y"}},
                "trash": {"z": {"name": "Z", "deleted": "2026-01-01T00:00:00+00:00",
                                "tags": "not a list", "history": None}}}
    for vault in (_v2_vault(), v1, v3_gappy):
        rolodex.migrate_vault(vault)
        assert vault["version"] == 3
        assert isinstance(vault["trash"], dict)
        for entry in [*vault["entries"].values(), *vault["trash"].values()]:
            _assert_v3_entry(entry)
    # The trashed entry got the v2 backfill too.
    assert v3_gappy["trash"]["z"]["category"] == ""
    vault = rolodex.migrate_vault(_v2_vault())
    eid = rolodex.add_entry(vault, "New", [])
    _assert_v3_entry(vault["entries"][eid])


def test_INV2_migrate_keeps_v2_data_and_is_idempotent():
    original = _v2_vault()
    once = rolodex.migrate_vault(copy.deepcopy(original))
    for key in original:
        if key not in ("version", "entries"):
            assert once[key] == original[key]
    for eid, entry in original["entries"].items():
        for key, value in entry.items():
            assert once["entries"][eid][key] == value
    twice = rolodex.migrate_vault(copy.deepcopy(once))
    assert twice == once


@pytest.mark.parametrize("vault", [
    {"version": 4, "categories": [], "entries": {}},
    {"version": 3, "categories": [], "entries": {}, "trash": []},
    {"version": 2, "entries": {}, "trash": "bin"},
])
def test_INV3_migrate_refuses_v4_and_a_bad_trash(vault):
    before = copy.deepcopy(vault)
    with pytest.raises(ValueError):
        rolodex.migrate_vault(vault)
    assert vault == before


def test_INV4_new_vault_is_v3(tmp_path):
    path = str(tmp_path / "v.vault")
    vault, _salt, _key = rolodex.create_vault_with_key(PW, path)
    expected = {"version": 3, "categories": [], "entries": {}, "trash": {}}
    assert vault == expected
    assert rolodex.load_vault_with_key(PW, path)[0] == expected


def test_INV12_tags_are_normalised():
    assert rolodex.normalize_tags(
        [" Work", "work", "", "Straße", 5, "STRASSE", "Bank "]) == ["Work", "Straße", "Bank"]
    assert rolodex.normalize_tags("Work") == []
    assert rolodex.normalize_tags(None) == []


def test_INV19_a_null_or_missing_version_reads_as_an_old_layout():
    assert rolodex.layout_version({"version": None, "entries": {}}) == 1
    assert rolodex.layout_version({"entries": {}}) == 1
    assert rolodex.layout_version({"version": 3, "entries": {}}) == 3


def test_INV19_pre_v3_copy_is_kept_and_never_rotated(tmp_path):
    path = str(tmp_path / "contacts.vault")
    salt = os.urandom(16)
    key = rolodex.derive_key(PW, salt)
    rolodex.save_vault_with_key(_v2_vault(), key, salt, path)
    v2_bytes = open(path, "rb").read()

    kept = rolodex.keep_pre_v3_copy(path)
    assert kept == str(tmp_path / "auto-backups" / "contacts_pre_v3.vault")
    assert open(kept, "rb").read() == v2_bytes
    assert os.stat(kept).st_mode & 0o777 == 0o600
    assert rolodex.load_vault_with_key(PW, kept)[0]["version"] == 2

    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for i in range(6):
        rolodex.auto_backup(path, now=start + timedelta(seconds=i))
    assert open(kept, "rb").read() == v2_bytes

    # Never overwritten: the first copy kept is the oldest layout.
    rolodex.save_vault_with_key(rolodex.migrate_vault(_v2_vault()), key, salt, path)
    assert rolodex.keep_pre_v3_copy(path) is None
    assert open(kept, "rb").read() == v2_bytes
    # With no vault file there is nothing to keep, and that is not a failure.
    assert rolodex.keep_pre_v3_copy(str(tmp_path / "gone.vault")) is None
