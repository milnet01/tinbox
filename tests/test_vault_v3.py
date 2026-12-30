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


# --- ROLO-0117: the recycle bin (INV-6 to INV-8) ---------------------------------------------


def _risky_vault():
    """One entry every live reader reports: weak password, http:// address, no 2FA, stale."""
    vault = rolodex.migrate_vault({"version": 2, "categories": ["Games"], "entries": {}})
    eid = rolodex.add_entry(vault, "Steam", [
        {"label": "Password", "value": "abc", "sensitive": True},
        {"label": "URL", "value": "http://store.example", "sensitive": False}],
        category="Games")
    vault["entries"][eid]["tags"] = ["games"]
    vault["entries"][eid]["expires"] = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%d")
    vault["entries"][eid]["modified"] = "2015-01-01T00:00:00+00:00"
    return vault, eid


def test_INV6_a_trashed_entry_is_in_no_live_view():
    vault, eid = _risky_vault()
    # Each reader sees the entry while it is live, so the empty results below mean something.
    assert rolodex.audit_passwords(vault) and rolodex.search_entries(vault, "steam")
    assert rolodex.trash_entries(vault, [eid]) == [eid]
    assert rolodex.search_entries(vault, "steam") == []
    assert rolodex.search_entries(vault, "") == []
    assert rolodex.list_entries(vault) == []
    assert rolodex.entries_by_category(vault).get("Games", []) == []
    assert rolodex.audit_passwords(vault) == []
    assert all(v == [] for v in rolodex.audit_entries(vault).values())
    assert "Steam" not in rolodex.export_csv(vault)
    assert rolodex.duplicate_flags(vault, [{"name": "Steam"}]) == [False]
    # all_tags (ROLO-0119) and expiring_entries (ROLO-0120) join this list when they exist.


def test_INV7_restore_from_trash_returns_the_entry_whole():
    vault, eid = _risky_vault()
    before = copy.deepcopy(vault["entries"][eid])
    assert rolodex.trash_entries(vault, [eid, "no-such-id"]) == [eid]
    assert eid not in vault["entries"]
    assert vault["trash"][eid]["deleted"], "trash_entries stamps when"
    assert rolodex.restore_from_trash(vault, [eid]) == 1
    assert vault["entries"][eid] == before and eid not in vault["trash"]

    # A category deleted while the entry sat in the bin is not revived.
    rolodex.trash_entries(vault, [eid])
    rolodex.delete_category(vault, "Games")
    assert rolodex.restore_from_trash(vault, [eid]) == 1
    assert vault["entries"][eid]["category"] == ""
    assert "Games" not in vault["categories"]

    # An id already live is skipped and its bin copy stays put.
    rolodex.trash_entries(vault, [eid])
    vault["entries"][eid] = {"name": "Live one"}
    assert rolodex.restore_from_trash(vault, [eid]) == 0
    assert vault["entries"][eid] == {"name": "Live one"} and eid in vault["trash"]


def test_INV8_the_bin_keeps_old_deletions(tmp_path):
    vault, eid = _risky_vault()
    rolodex.trash_entries(vault, [eid])
    ten_years_ago = (datetime.now(timezone.utc) - timedelta(days=3653)).isoformat()
    vault["trash"][eid]["deleted"] = ten_years_ago
    path = str(tmp_path / "v.vault")
    salt = os.urandom(16)
    rolodex.save_vault(vault, PW, salt, path)
    loaded = rolodex.migrate_vault(rolodex.load_vault(PW, path)[0])
    assert loaded["trash"][eid]["deleted"] == ten_years_ago

    # purge_trash is the one way out: by id, then everything.
    other = rolodex.add_entry(loaded, "Other", [])
    rolodex.trash_entries(loaded, [other])
    assert rolodex.purge_trash(loaded, [eid, "no-such-id"]) == 1
    assert list(loaded["trash"]) == [other]
    assert rolodex.purge_trash(loaded) == 1 and loaded["trash"] == {}


# --- ROLO-0118: earlier versions of an entry (INV-9 to INV-11) -------------------------------


def _password(value):
    return [{"label": "Password", "value": value, "sensitive": True}]


def _vault_with_history(*values):
    """One entry whose password took each of *values* in turn."""
    vault = rolodex.migrate_vault({"version": 2, "categories": [], "entries": {}})
    eid = rolodex.add_entry(vault, "Steam", _password(values[0]))
    for value in values[1:]:
        rolodex.update_entry(vault, eid, fields=_password(value))
    return vault, eid


def test_INV9_history_snapshots_and_caps():
    vault, eid = _vault_with_history("p0")
    entry = vault["entries"][eid]
    entry["modified"] = "2020-01-01T00:00:00+00:00"
    rolodex.update_entry(vault, eid, name="Steam 2", notes="n")
    assert entry["history"] == [{"name": "Steam", "fields": _password("p0"), "notes": "",
                                 "modified": "2020-01-01T00:00:00+00:00"}]
    # A version is a copy: the live fields, which that call left alone, can change in place.
    entry["fields"][0]["value"] = "edited in place"
    assert entry["history"][0]["fields"] == _password("p0")
    entry["fields"][0]["value"] = "p0"

    # Nothing kept changed, or only the category did: no version.
    rolodex.update_entry(vault, eid, name="Steam 2", fields=_password("p0"), notes="n")
    rolodex.update_entry(vault, eid, category="Games")
    assert len(entry["history"]) == 1

    vault, eid = _vault_with_history(*(f"p{i}" for i in range(13)))   # twelve changes
    kept = [v["fields"][0]["value"] for v in vault["entries"][eid]["history"]]
    assert kept == [f"p{i}" for i in range(2, 12)], "ten kept, the oldest dropped first"


def test_ROLO0118_an_entry_without_a_modified_stamp_can_still_be_edited():
    vault = rolodex.migrate_vault({"entries": {"x": {"name": "Old"}}})
    rolodex.update_entry(vault, "x", notes="n")
    assert vault["entries"]["x"]["history"] == [{"name": "Old", "fields": [], "notes": "",
                                                 "modified": ""}]


def test_INV10_old_passwords_are_not_searched_or_rated():
    vault = rolodex.migrate_vault({"version": 2, "categories": [], "entries": {}})
    old = [*_password("hunter2"), {"label": "URL", "value": "http://old.example",
                                   "sensitive": False}]
    eid = rolodex.add_entry(vault, "Steam", old)
    assert rolodex.search_entries(vault, "hunter2") and rolodex.audit_entries(vault)["insecure_url"]
    rolodex.update_entry(vault, eid, fields=[*_password("maple-River-cloud-seven-92"), {
        "label": "URL", "value": "https://new.example", "sensitive": False}])
    assert vault["entries"][eid]["history"][0]["fields"] == old
    assert rolodex.search_entries(vault, "hunter2") == []
    assert [f["strength"] for f in rolodex.audit_passwords(vault)] == [4]
    assert rolodex.audit_entries(vault)["insecure_url"] == []


def test_INV11_restore_version_keeps_what_it_replaces():
    vault, eid = _vault_with_history("p0", "p1", "p2")
    entry = vault["entries"][eid]
    rolodex.restore_version(vault, eid, 0)
    assert entry["fields"] == _password("p0")
    assert [v["fields"][0]["value"] for v in entry["history"]] == ["p0", "p1", "p2"]
    # The restored fields are a copy, so a later in-place edit cannot reach into history.
    entry["fields"][0]["value"] = "edited in place"
    assert entry["history"][0]["fields"] == _password("p0")

    # With history full, restoring the oldest still restores it, though the cap then drops it.
    vault, eid = _vault_with_history(*(f"p{i}" for i in range(11)))
    rolodex.restore_version(vault, eid, 0)
    assert vault["entries"][eid]["fields"] == _password("p0")
    assert len(vault["entries"][eid]["history"]) == rolodex.HISTORY_KEEP

    rolodex.clear_history(vault, eid)
    assert vault["entries"][eid]["history"] == []


def test_ROLO0118_migrate_fills_a_malformed_version():
    """A hand-edited version missing keys must not break the history window, nor the editor
    once it is restored."""
    vault = _v2_vault()
    vault["entries"]["a"]["history"] = [{"fields": "not a list"}, {"name": "Old", "fields": [
        {"label": "Password"}, "not a field"]}, "not a version"]
    rolodex.migrate_vault(vault)
    first, second = vault["entries"]["a"]["history"]
    assert first == {"name": "", "fields": [], "notes": "", "modified": ""}
    assert second["fields"] == _password("")
    once = copy.deepcopy(vault)
    assert rolodex.migrate_vault(vault) == once


def test_INV14_pinning_is_not_an_edit():
    vault = {"version": rolodex.VAULT_VERSION, "categories": [], "entries": {}, "trash": {}}
    eid = rolodex.add_entry(vault, "Mail", [])
    entry = vault["entries"][eid]
    entry["modified"] = "2020-01-01T00:00:00+00:00"
    rolodex.set_pinned(vault, eid, True)
    assert entry["pinned"] is True
    rolodex.set_pinned(vault, eid, False)
    assert entry["pinned"] is False
    assert entry["modified"] == "2020-01-01T00:00:00+00:00" and entry["history"] == []


def test_INV15_expiry_window():
    vault = {"version": rolodex.VAULT_VERSION, "categories": [], "entries": {}, "trash": {}}
    on = rolodex.date(2030, 3, 1)
    for name, expires in (("day31", "2030-04-01"), ("day30", "2030-03-31"), ("none", ""),
                          ("past", "2030-02-28"), ("bad", "2026-02-30"), ("text", "soon")):
        rolodex.add_entry(vault, name, [], expires=expires)
    assert [e["name"] for _eid, e in rolodex.expiring_entries(vault, on)] == ["past", "day30"]
    bad = next(e for e in vault["entries"].values() if e["name"] == "bad")
    assert rolodex.entry_expiry(bad) is None and bad["expires"] == "2026-02-30"


def test_INV13_tags_are_searchable_and_listed_once():
    vault = {"version": rolodex.VAULT_VERSION, "categories": [], "entries": {}, "trash": {}}
    rolodex.add_entry(vault, "Bank", [], tags=["Work", "Zoo"])
    rolodex.add_entry(vault, "Mail", [], tags=["work", "apple"])
    rolodex.add_entry(vault, "Plain", [])
    assert [e["name"] for _eid, e in rolodex.search_entries(vault, "zoo")] == ["Bank"]
    assert [e["name"] for _eid, e in rolodex.search_entries(vault, "", tag="work")] == ["Bank", "Mail"]
    assert [t.casefold() for t in rolodex.all_tags(vault)] == ["apple", "work", "zoo"]


def _vault_with(*names):
    vault = {"version": rolodex.VAULT_VERSION, "categories": [], "entries": {}, "trash": {}}
    return vault, [rolodex.add_entry(vault, name, []) for name in names]


def test_INV16_attachment_caps_count_the_bin():
    mib = 1024 * 1024
    vault, (live, binned) = _vault_with("Live", "Binned")
    with pytest.raises(rolodex.AttachmentTooLargeError):
        rolodex.add_attachment(vault, live, "big", b"x" * (2 * mib + 1))
    for size in (2, 2, 2, 2, 1):
        rolodex.add_attachment(vault, binned, "part", b"x" * (size * mib))
    rolodex.trash_entries(vault, [binned])
    before = copy.deepcopy(vault)
    with pytest.raises(rolodex.AttachmentTooLargeError):
        rolodex.add_attachment(vault, live, "over", b"x" * (mib + 1))
    assert vault == before, "a refused file changes nothing"
    rolodex.add_attachment(vault, live, "fits", b"x" * mib)
    assert rolodex.attachments_total_bytes(vault) == 10 * mib


def test_INV16_a_copy_of_an_entry_counts_towards_the_cap(monkeypatch):
    monkeypatch.setattr(rolodex, "MAX_ATTACHMENTS_TOTAL_BYTES", 15)
    vault, (eid,) = _vault_with("Mail")
    rolodex.add_attachment(vault, eid, "codes", b"x" * 7)
    rolodex.duplicate_entry(vault, eid)
    before = copy.deepcopy(vault)
    with pytest.raises(rolodex.AttachmentTooLargeError):
        rolodex.duplicate_entry(vault, eid)
    assert vault == before


def test_INV17_attachments_round_trip_and_stay_out_of_history(tmp_path):
    data = bytes(range(256)) * 5 + b"\xfb\xff\xfe"  # holds the characters url-safe base64 changes
    vault, (eid,) = _vault_with("Mail")
    aid = rolodex.add_attachment(vault, eid, "codes.bin", data)
    rolodex.update_entry(vault, eid, notes="changed")
    path = str(tmp_path / "v.vault")
    rolodex.save_vault(vault, PW, b"\x01" * 16, path)
    entry = rolodex.migrate_vault(rolodex.load_vault(PW, path)[0])["entries"][eid]
    [attachment] = entry["attachments"]
    assert attachment["id"] == aid and attachment["size"] == len(data)
    assert rolodex.attachment_bytes(attachment) == data
    assert "attachments" not in entry["history"][0]
    for damage in ({"size": len(data) + 1}, {"data": "not base64!"}, {"data": None}):
        with pytest.raises(ValueError):
            rolodex.attachment_bytes({**attachment, **damage})
    rolodex.remove_attachment(vault, eid, aid)
    assert vault["entries"][eid]["attachments"] == []


def test_INV18_attachment_names_carry_no_path():
    vault, (eid,) = _vault_with("Mail")
    for name in ("../../.bashrc", "/home/me/scan.pdf", "a\\b", "/", ""):
        rolodex.add_attachment(vault, eid, name, b"x")
    assert [a["name"] for a in vault["entries"][eid]["attachments"]] == [
        ".bashrc", "scan.pdf", "ab", "attachment", "attachment"]


def test_ROLO0121_a_file_name_that_is_not_utf8_can_be_shown():
    """Linux allows such names. Python reads the odd byte as a lone surrogate, which GTK refuses,
    so the entry could not be shown again."""
    vault, (eid,) = _vault_with("Mail")
    rolodex.add_attachment(vault, eid, os.fsdecode(b"/home/me/caf\xe9.txt"), b"x")
    vault["entries"][eid]["attachments"][0]["name"].encode("utf-8")


def test_ROLO0121_migrate_repairs_hand_edited_attachments():
    """Two files without an id were both removed when the user removed one, and a size GTK
    cannot format left the entry's page blank."""
    vault = _v2_vault()
    good = {"id": "g", "name": "codes.txt", "size": 1, "added": "", "data": "eA=="}
    vault["entries"]["a"]["attachments"] = [
        good, {**good, "name": "../../.bashrc"}, {"size": 2 ** 64}, {"size": "9", "name": None}]
    before = copy.deepcopy(good)
    rolodex.migrate_vault(vault)
    fixed = vault["entries"]["a"]["attachments"]
    assert fixed[0] == before, "a sound one is left alone"
    assert len({a["id"] for a in fixed}) == 4
    assert [a["name"] for a in fixed] == ["codes.txt", ".bashrc", "attachment", "attachment"]
    assert [a["size"] for a in fixed] == [1, 1, 0, 0]
    once = copy.deepcopy(vault)
    assert rolodex.migrate_vault(vault) == once
    rolodex.remove_attachment(vault, "a", fixed[2]["id"])
    assert len(vault["entries"]["a"]["attachments"]) == 3
