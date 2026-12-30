<!-- ants-spec-format: 1 -->
# ROLO-0116 — Lay out the version-3 vault for pins, bin, history, tags, expiry and attachments

**Status:** accepted (2026-12-12).
**Kind:** doc.
**Source:** ROADMAP ROLO-0116 (user-request-2026-12-09, password-manager feature survey).
**Blocker for:** ROLO-0014, ROLO-0117, ROLO-0118, ROLO-0119, ROLO-0120, ROLO-0121.
**Pairs with:** ROLO-0122 (an encrypted export is a v3 vault, without earlier versions or the bin).

**Layman:** The new things the vault file will hold — pins, a recycle bin, old versions, tags, expiry dates and attached files — and how an existing vault is upgraded to hold them.

## 1. Goal

The decrypted vault has one agreed version-3 shape that the six features build against:
a per-entry pin, tag list, expiry date, version history and attachment list, plus a
vault-level recycle bin. `migrate_vault` upgrades every version-2 vault to it on load, and the
pure-layer helpers each feature calls exist with fixed signatures. No feature item has to
invent a key, a cap or a migration step.

## 2. Problem

Six queued items each add data to the vault, and today's shape has room for none of it.

1. `migrate_vault` stamps `version = 2` and refuses any int version above 2
   (`docs/specs/vault-format-and-crypto.md` INV-12). Each item adding its own key with no
   version bump would write files a v2 reader opens.
2. Six items built separately would pick six migration steps, and the order they ship in would
   decide which vaults hold which keys.
3. The recycle bin and history both keep secrets the user thinks are gone. Every reader of
   `vault["entries"]` — `search_entries`, `audit_passwords`, `audit_entries`,
   `export_csv`, `MainWindow._on_export_file_chosen`, `duplicate_flags`,
   `entries_by_category` — would show them if the bin or history lived where those readers
   look.
4. Attachments are the first data that can make the vault large. `save_vault_with_key`
   re-encrypts the whole vault on every save, `auto_backup` keeps five full copies, and
   `adopt_vault_file` refuses a file over `MAX_IMPORT_BYTES * 10` (100 MiB). With no cap, an
   attachment can make a vault that its own restore path refuses.

## 3. Scope decisions (agreed with the user)

All four made by the user on 2026-12-12, each the recommended option.

- **The file switches to v3 on its first save in a v3 build**, whether or not a new feature
  was used. One write path.
- **History keeps whole versions — name, fields and notes — ten per entry.**
- **Attachments: 2 MiB per file, 10 MiB per vault**, counting the bin.
- **The bin keeps entries until the user empties it.** Nothing purges by age.
- **The first v3 save keeps a permanent copy of the old-layout file, and does not save when
  that copy cannot be written** (§ 4.8). Made by the user on 2026-12-12, the recommended
  option, after the review found the rotating `auto_backup` copy no lasting route back.

Made by the author, not the user, and open to the review:

- The bin is a separate top-level dict, not a flag on entries (§ 8 says why).
- CSV and text exports keep their current columns and lines; the new keys do not travel
  through them (§ 9).
- Changing a pin does not touch `modified`.

## 4. Design

### 4.1 The v3 shape

```
{ "version": 3,
  "categories": [str, ...],
  "entries": { "<uuid4>": Entry, ... },
  "trash":   { "<uuid4>": Entry + {"deleted": ISO-8601}, ... } }

Entry = {
  "name": str, "category": str, "fields": [Field], "notes": str,
  "created": ISO-8601, "modified": ISO-8601,          # unchanged from v2
  "pinned": bool,                                     # ROLO-0014
  "tags": [str],                                      # ROLO-0119
  "expires": "" | "YYYY-MM-DD",                       # ROLO-0120
  "history": [Version],                               # ROLO-0118, oldest first
  "attachments": [Attachment] }                       # ROLO-0121

Version    = { "name": str, "fields": [Field], "notes": str, "modified": ISO-8601 }
Attachment = { "id": "<uuid4>", "name": str, "size": int, "added": ISO-8601,
               "data": str }                          # standard base64 of exactly size bytes
```

`Field` is unchanged (`entries-and-fields.md` INV-3). `add_entry`, which import also calls,
writes the five new keys as `pinned: False`, `tags: []`, `expires: ""`, `history: []` and
`attachments: []`, so every reader can index them directly. A `Version`'s `modified` is the
stamp that version carried while it was current. A trashed entry keeps its history and
attachments.

### 4.2 Constants (`rolodex.py`, pure layer)

```python
VAULT_VERSION = 3
HISTORY_KEEP = 10
MAX_ATTACHMENT_BYTES = 2 * 1024 * 1024          # raw bytes, per file
MAX_ATTACHMENTS_TOTAL_BYTES = 10 * 1024 * 1024  # raw bytes, entries + trash
EXPIRY_WARN_DAYS = 30
```

`migrate_vault` and `create_vault_with_key` use `VAULT_VERSION` instead of the literal `2`
they carry today.

### 4.3 Migration

`migrate_vault(vault)` raises its refusal bound from 2 to `VAULT_VERSION` and, beside that
refusal and before any write, refuses a `trash` that is present and not a dict. Its v2
per-entry backfill then runs over `entries` and `trash` alike, and these v3 steps follow:

```python
trash = vault.setdefault("trash", {})
for entry in [*vault["entries"].values(), *trash.values()]:
    entry["pinned"] = entry.get("pinned") is True
    entry["tags"] = normalize_tags(entry.get("tags"))
    if not isinstance(entry.get("expires"), str):
        entry["expires"] = ""
    entry["history"] = [v for v in entry.get("history") or [] if isinstance(v, dict)]
    entry["attachments"] = [a for a in entry.get("attachments") or [] if isinstance(a, dict)]
vault["version"] = VAULT_VERSION
```

A non-list `history` or `attachments` reads as empty, as a non-list `fields` already does.
Each kept version gets the entry's own backfill of `name`, `notes` and `fields`
(`_fill_text_and_fields`), and a missing `modified` becomes `""`, so restoring a hand-edited
version cannot break the editor.
A string `expires` is left as stored; `entry_expiry` (§ 4.6) decides what it means.
Each attachment gets a new `id` where its own is missing or repeated within the entry, its
`name` goes through § 4.7's cleaning, and a `size` that is not an int from 0 to 2^63 - 1
becomes 0. Migration does not decode attachments.

### 4.4 Recycle bin (ROLO-0117)

```python
def trash_entries(vault, entry_ids: list[str]) -> list[str]   # ids moved; unknown ids skipped
def restore_from_trash(vault, entry_ids: list[str]) -> int     # how many came back
def purge_trash(vault, entry_ids: list[str] | None = None) -> int  # None = empty the bin
```

`trash_entries` moves each entry from `entries` to `trash` and stamps `deleted` with
`now_iso()`. `restore_from_trash` moves it back, removes `deleted`, and resets a category
no longer in `categories` to `""`. An id
already in `entries` is skipped and stays in the bin. Nothing else removes from the bin.

The delete action and ROLO-0013's Undo (`entries-and-fields.md` INV-20) move to these:
delete calls `trash_entries`, Undo calls `restore_from_trash`. ROLO-0117 removed
`delete_entries` and `restore_entries`.

### 4.5 History (ROLO-0118)

`update_entry` gains the snapshot. Before it writes, when the call would change `name`,
`fields` or `notes` (compared by value), it appends a deep copy of the entry's current
`name`, `fields`, `notes` and `modified` to `history`, then drops the oldest until
`len(history) <= HISTORY_KEEP`. An entry with no `modified` stamp gives a version whose
`modified` is `""`. A category, tag, expiry or pin change takes no snapshot.

```python
def restore_version(vault, entry_id: str, index: int) -> None  # via update_entry, so the
                                                                 # current version is kept too
def clear_history(vault, entry_id: str) -> None
```

### 4.6 Tags, pin and expiry (ROLO-0119, ROLO-0014, ROLO-0120)

```python
def normalize_tags(tags) -> list[str]        # non-list -> []; each str stripped; empty and
                                             # non-str dropped; first spelling of each
                                             # casefold() kept, in order
def all_tags(vault) -> list[str]             # every tag on a live entry, one per casefold(),
                                             # sorted by casefold(); the bin is not read
def set_pinned(vault, entry_id: str, pinned: bool) -> None   # leaves "modified" alone
def entry_expiry(entry) -> date | None       # "" or not a valid YYYY-MM-DD -> None
def expiring_entries(vault, today: date,
                     within_days: int = EXPIRY_WARN_DAYS) -> list[tuple[str, dict]]
    # live entries whose expiry <= today + within_days, past ones included, soonest first
```

`date` is `datetime.date`; `rolodex.py` imports only the `datetime` class today, so it adds
`date` to that import.

`update_entry` gains `tags` and `expires` keyword arguments beside `category`. It stores
`normalize_tags(tags)`, and like a category change they update `modified`. A tag filter matches by `casefold()`, the key `all_tags` lists by.

`_entry_search_texts` adds each tag. It reads no history and no attachment.

### 4.7 Attachments (ROLO-0121)

```python
class AttachmentTooLargeError(ValueError): ...
def add_attachment(vault, entry_id: str, name: str, data: bytes) -> str  # returns its id
def attachment_bytes(attachment: dict) -> bytes
def remove_attachment(vault, entry_id: str, attachment_id: str) -> None
def attachments_total_bytes(vault) -> int    # sum of "size" over entries and trash
```

`add_attachment` checks both caps before it changes anything. It stores
`os.path.basename` of `name` with `/` and `\\` removed, `""` becoming `"attachment"`
and each character UTF-8 cannot hold becoming `?`. Attaching and removing update `modified`.
`duplicate_entry` raises the same error when the copied attachments would not fit.
The error's `free` is the room left in bytes, or `None` for the per-file cap; the window words it.
`attachment_bytes` decodes `data` and raises `ValueError` when the decoded length is not
`size`. Writing an attachment to disk goes through `write_private_file`, to a path the user
picks in a save dialog; the stored name is only the suggested filename.

### 4.8 The pre-v3 copy

```python
PRE_V3_SUFFIX = "_pre_v3.vault"
def keep_pre_v3_copy(vault_path: str) -> str | None
    # copies the vault file byte for byte to auto-backups/<stem>_pre_v3.vault through
    # write_private_file; returns its path, or None when that copy already exists or
    # there is no vault file.
    # Raises OSError when the copy cannot be written.
```

The name does not start with `<stem>_auto_`, so `auto_backup`'s pruning never removes it.
An existing copy is never overwritten: the first one kept is the oldest layout.

`MainWindow` records the layout version of the file on disk: the `version` read at unlock,
before `migrate_vault`, through `layout_version`, which reads a missing or non-int `version`
as 1. A restore does not change it, since the file on disk is what the copy
keeps. While that version is below `VAULT_VERSION`, `_write_vault` calls
`keep_pre_v3_copy(self.vault_path)` before it writes. An `OSError` from it propagates and
nothing is written; the save reports that the old-layout copy could not be kept. After a
successful write the recorded version is `VAULT_VERSION`.

## 5. Invariants

The tests below are written with the code; none can run before it exists.

- **INV-1** — After `migrate_vault`, the vault has `version == 3` and a dict `trash`, and every
  entry in `entries` and `trash` has `pinned` (bool), `tags` (list of str), `expires` (str),
  `history` (list) and `attachments` (list). An entry `add_entry` creates has the same five keys.
  *Test:* `tests/test_vault_v3.py::test_INV1_migrate_gives_every_entry_the_v3_keys`, over a v2
  vault, a v1 vault, a v3 vault missing keys, and an entry `add_entry` made.
  *Breaks when:* the backfill skips `trash`, so a trashed v3 entry missing `tags` raises
  `KeyError` on restore.
- **INV-2** — Migrating a well-formed v2 vault changes no v2 value but `version`, and
  migrating twice equals migrating once.
  *Test:* `tests/test_vault_v3.py::test_INV2_migrate_keeps_v2_data_and_is_idempotent`: deep-copy
  a v2 fixture, migrate, compare every v2 key but `version`; migrate again, compare whole.
  *Breaks when:* migration rewrites `modified`, or appends a second history copy on the
  second run.
- **INV-3** — `migrate_vault` raises `ValueError` for an int `version` above 3, and for a
  `trash` that is present and not a dict, before it writes any key.
  *Test:* `tests/test_vault_v3.py::test_INV3_migrate_refuses_v4_and_a_bad_trash` → the input
  dict is unchanged after the raise.
  *Breaks when:* the bound stays at 2 (every v3 vault refused), or a `version: 4` vault is
  stamped 3.
- **INV-4** — `create_vault_with_key` writes `{"version": 3, "categories": [], "entries": {},
  "trash": {}}`.
  *Test:* `tests/test_vault_v3.py::test_INV4_new_vault_is_v3`.
  *Breaks when:* the literal `2` stays in `create_vault_with_key`.
- **INV-5** — Opening a v2 vault and saving once writes a file that decrypts to version 3, and
  `auto_backup`'s copy from that first save decrypts to version 2.
  *Test:* `tests/test_widgets.py::test_ROLO0116_first_save_writes_v3_and_backs_up_v2`, a
  `MainWindow` over a throwaway v2 vault.
  *Breaks when:* the backup is taken after the write, so no v2 copy survives.
- **INV-6** — A trashed entry is in no live view: `search_entries`, `list_entries`,
  `entries_by_category`, `audit_passwords`, `audit_entries`, `export_csv`,
  `duplicate_flags`, `all_tags` and `expiring_entries` all leave it out.
  *Test:* `tests/test_vault_v3.py::test_INV6_a_trashed_entry_is_in_no_live_view`: one entry
  with a weak password, an `http://` field, a tag and an expiry in 3 days, trashed; each
  reader returns nothing for it.
  *Breaks when:* the bin is a flag on entries and one reader misses the filter.
- **INV-7** — `restore_from_trash` returns an entry to `entries` equal to what
  `trash_entries` took, less `deleted`, with a category no longer listed reset to `""`. An id
  already live is skipped and stays in the bin.
  *Test:* `tests/test_vault_v3.py::test_INV7_restore_from_trash_returns_the_entry_whole`.
  *Breaks when:* restore keeps `deleted`, revives a deleted category, or overwrites a live
  entry.
- **INV-8** — Only `purge_trash` removes an entry from the bin; no code path purges by age.
  *Test:* `tests/test_vault_v3.py::test_INV8_the_bin_keeps_old_deletions`: an entry with
  `deleted` ten years ago survives migrate, save and load.
  *Breaks when:* migration or load drops entries past an age.
- **INV-9** — `update_entry` that changes `name`, `fields` or `notes` appends one `Version`
  holding the values before the call; a call changing none of them, or only `category`,
  appends nothing. `history` never exceeds `HISTORY_KEEP`, and the oldest goes first.
  *Test:* `tests/test_vault_v3.py::test_INV9_history_snapshots_and_caps`: twelve password
  changes leave ten versions, the newest holding the eleventh value.
  *Breaks when:* the snapshot is taken after the write, or is not deep-copied, so editing a
  field in place also edits history.
- **INV-10** — History is read by nothing that shows or rates live data:
  `search_entries`, `audit_passwords` and `audit_entries` ignore it.
  *Test:* `tests/test_vault_v3.py::test_INV10_old_passwords_are_not_searched_or_rated`: an old
  version holds `"hunter2"` and an `http://` field; a search for `"hunter2"` finds nothing,
  the audit rates only the current password, and `audit_entries` flags neither old value.
  *Breaks when:* `_entry_search_texts` walks `history`.
- **INV-11** — `restore_version(vault, eid, i)` makes version `i`'s `name`, `fields` and
  `notes` current and keeps the replaced ones as the newest version; `clear_history` leaves
  `history == []`.
  *Test:* `tests/test_vault_v3.py::test_INV11_restore_version_keeps_what_it_replaces`.
  *Breaks when:* restore writes directly and skips `update_entry`, losing the current values.
- **INV-12** — `normalize_tags([" Work", "work", "", "Straße", 5, "STRASSE", "Bank "])` returns
  `["Work", "Straße", "Bank"]`.
  *Test:* `tests/test_vault_v3.py::test_INV12_tags_are_normalised`.
  *Breaks when:* uniqueness uses `lower()` on a string where it differs from `casefold()`
  (`"Straße"` against `"STRASSE"`), or order is not kept.
- **INV-13** — A search for a tag finds an entry carrying it, and `all_tags` lists each tag once
  across differently cased spellings.
  *Test:* `tests/test_vault_v3.py::test_INV13_tags_are_searchable_and_listed_once`.
  *Breaks when:* `_entry_search_texts` leaves out `tags`.
- **INV-14** — `set_pinned` changes `pinned` and leaves `modified` unchanged.
  *Test:* `tests/test_vault_v3.py::test_INV14_pinning_is_not_an_edit`.
  *Breaks when:* pinning goes through `update_entry`, so pinning resets Password Health's
  stale-entry age (`audit_entries`).
- **INV-15** — `entry_expiry` returns `None` for `""` and for any string that is not a valid
  `YYYY-MM-DD` date, and leaves the stored value alone. `expiring_entries(vault, today)`
  returns live entries whose expiry is on or before `today + EXPIRY_WARN_DAYS`, past ones
  included, soonest first.
  *Test:* `tests/test_vault_v3.py::test_INV15_expiry_window`: expiries at today − 1, today +
  30, today + 31 and `"2026-02-30"` → the first two, in that order.
  *Breaks when:* the bound is exclusive, or an invalid date raises.
- **INV-16** — `add_attachment` raises `AttachmentTooLargeError` and changes nothing when the
  file exceeds `MAX_ATTACHMENT_BYTES`, or when `attachments_total_bytes` plus its size exceeds
  `MAX_ATTACHMENTS_TOTAL_BYTES`. The total counts entries in the bin.
  *Test:* `tests/test_vault_v3.py::test_INV16_attachment_caps_count_the_bin`: 2 MiB + 1 byte
  refused; with 9 MiB attached to a trashed entry, a 1 MiB + 1 byte file refused and a 1 MiB
  file accepted.
  *Breaks when:* the total sums only live entries, so the bin grows the vault past the cap.
- **INV-17** — `attachment_bytes(a)` returns exactly the bytes `add_attachment` was given, after
  a save and a load; it raises `ValueError` when `data` decodes to a length other than
  `size`. History versions hold no attachments.
  *Test:* `tests/test_vault_v3.py::test_INV17_attachments_round_trip_and_stay_out_of_history`.
  *Breaks when:* `data` is url-safe base64 on one side and standard on the other.
- **INV-18** — Trust boundary: an attachment's stored name never chooses where a file is
  written. `add_attachment` stores `"../../.bashrc"` as `".bashrc"`, and saving an
  attachment writes only to the path the save dialog returns, through `write_private_file`.
  *Test:* `tests/test_vault_v3.py::test_INV18_attachment_names_carry_no_path`; the dialog half
  by review of ROLO-0121's handler.
  *Breaks when:* the handler joins the stored name onto a folder.
- **INV-19** — The first write of a vault read below v3 is preceded by
  `auto-backups/<stem>_pre_v3.vault`, which decrypts to the version read. That copy survives
  any number of later `auto_backup` calls and is never overwritten. When it cannot be written,
  `_write_vault` raises and the vault file is unchanged.
  *Test:* `tests/test_vault_v3.py::test_INV19_pre_v3_copy_is_kept_and_never_rotated` (six
  `auto_backup` calls after it; a second `keep_pre_v3_copy` returns `None`), and
  `tests/test_widgets.py::test_ROLO0116_no_save_without_the_pre_v3_copy` (the
  `auto-backups` folder read-only; the vault's bytes unchanged after the save).
  *Breaks when:* the copy's name starts with `<stem>_auto_`, so rotation deletes it, or the
  failed copy is only reported, as an `auto_backup` failure is.

## 6. Failure modes

- **A v3 vault opened by an older build.** Every build that reads `VLT2` has
  INV-12's refusal, which has been in `migrate_vault` since 1.4.0
  (`git tag --contains 5db68d2`): the unlock shows "written by a newer version". No
  build relabels a v3 vault as v2.
- **A save fails mid-write.** `write_private_file` leaves the old file whole
  (`vault-format-and-crypto.md` INV-16). The first failed v3 save leaves a v2 file, which the
  next unlock migrates again.
- **The user regrets the upgrade.** The pre-v3 copy (§ 4.8) restores in an older build.
  Nothing converts v3 back to v2.
- **The pre-v3 copy cannot be written** (a full disk, a read-only folder). The save stops
  and says so; the vault stays in its old layout until a save succeeds (INV-19).
- **Overwrite after the vault changed elsewhere.** The window cannot read the replacing file's
  layout without its password, so it keeps the version it recorded. The rotating copy that
  Overwrite always takes first (`import-export-backup.md` INV-19) is the only copy of that
  file. Accepted by the author on 2026-12-12, at build.
- **A corrupt attachment.** `attachment_bytes` raises; the vault still opens, because migration
  never decodes attachments. ROLO-0121's UI reports that one file.
- **Attachments near the cap.** Measured below (§ 13): saving stays near 0.1 s.
- **A bad `trash`.** A v3 vault whose `trash` is not a dict is refused like any other invalid
  vault (INV-3); the restore and start-fresh options on the unlock screen apply.

## 7. Tests

All in a new `tests/test_vault_v3.py`, except INV-5 in `tests/test_widgets.py` (needs a
display, per `CLAUDE.md`). Each is written with its feature item and seen failing against the
code before that item: INV-1 to INV-5 and INV-19 with the migration, built first; INV-6 to INV-8 with
ROLO-0117; INV-9 to INV-11 with ROLO-0118; INV-12 and INV-13 with ROLO-0119; INV-14 with
ROLO-0014; INV-15 with ROLO-0120; INV-16 to INV-18 with ROLO-0121.

Existing tests that pin `version == 2` change in the migration commit:
`grep -n '"version"' tests/*.py` lists them.

## 8. Alternatives considered (and rejected)

- **A `deleted` flag on entries instead of a `trash` dict.** Every one of the readers in § 2
  item 3, and every future one, would need the filter; one miss leaks a deleted secret into
  search or an export. A separate dict keeps every current reader correct unchanged.
- **Stamping v3 only once a new feature is used.** Rejected by the user (§ 3): two write paths,
  and the version would depend on which keys happen to be present.
- **History of hidden fields only (Bitwarden's password history).** Rejected by the user
  (§ 3): a bad edit to a username, address or note could not be undone.
- **Attachments as top-level blobs referenced by id.** Saves nothing while history holds no
  attachments, and adds a second place to keep consistent on delete and purge.
- **Age-based purge of the bin.** Rejected by the user (§ 3).
- **A vault-level tag list like `categories`.** Tags come from entries; a separate list could
  go stale against them, which `categories` already shows (ROLO-0070's duplicate repair in
  `migrate_vault`).

## 9. Out of scope

- Each feature's UI — the bin view, history list, tag filter, pinned group, expiry warning and
  attachment rows — is its own item: ROLO-0117, ROLO-0118, ROLO-0119, ROLO-0014, ROLO-0120,
  ROLO-0121.
- CSV and text exports carrying tags, pin or expiry — deferred; not yet queued. Both exports
  leave out the bin, history and attachments, so a plaintext export holds no deleted or old
  secrets. Encrypted export is ROLO-0122.
- A key file — ROLO-0124, its own spec.
- Converting v3 back to v2 — not planned.

## 10. What checks this

| Rule | What catches a breach |
|------|----------------------|
| INV-1 to INV-4 | `tests/test_vault_v3.py` INV-1 to INV-4 tests |
| INV-5 | `tests/test_widgets.py::test_ROLO0116_first_save_writes_v3_and_backs_up_v2` |
| INV-6 | Partial: `test_INV6_a_trashed_entry_is_in_no_live_view` covers the readers named; a new reader of `trash` is caught by nothing |
| INV-7 to INV-17 | `tests/test_vault_v3.py`, one test each |
| INV-19 | `test_INV19_pre_v3_copy_is_kept_and_never_rotated`, `test_ROLO0116_no_save_without_the_pre_v3_copy` |
| INV-18 | Partial: the test covers the stored name; the save handler is checked by review only |
| Older builds refuse v3 | Partial: INV-3's test covers this build's refusal; nothing runs an older build |
| § 13 size figures | **nothing** — measured once, 2026-12-12 |

## 11. Cross-doc impact

Each lands in the commit that changes the code it describes:

- `docs/specs/vault-format-and-crypto.md` INV-11 (empty vault is v3 with `trash`) and INV-12
  (refusal bound 3, the v3 backfill) — amended with the migration.
- `docs/specs/entries-and-fields.md` INV-1 (the five new keys), INV-17 and INV-20 (delete moves
  to the bin; Undo restores from it) — amended with ROLO-0117 and the migration.
- `docs/specs/import-export-backup.md` § Automatic backup — the pre-v3 copy sits beside the
  rotated copies and is never pruned (§ 4.8); amended with the migration.
- `docs/specs/search.md` — tags searched, history not (ROLO-0119).
- `docs/specs/ROLO-0012-csv-import-export.md` INV-1 — the round trip covers the v2 keys only.
- `CLAUDE.md` § Data model — the v3 shape.
- `CHANGELOG.md` — older Tinbox cannot open a vault once this build has saved it.

## 12. Cold-eyes loop log

Rows live in `../reviews/ROLO-0116-vault-v3-layout-loop-log.md`.

## 13. Resource cost

Measured 2026-12-12 on the maintainer's desktop with a vault holding one 10 MiB random
attachment (`MAX_ATTACHMENTS_TOTAL_BYTES`): plaintext JSON 13,981,125 bytes, Fernet token
18,641,592 bytes, encrypt 0.10 s, decrypt 0.07 s. So the vault file stays near 18.6 MB at the
cap, under `adopt_vault_file`'s 100 MiB limit, and `auto_backup`'s five copies under 100 MB.
Peak memory on save holds the dict, the JSON and the token together, about 50 MB at the cap.
History adds at most `HISTORY_KEEP` copies of each entry's text. No new dependency.

## 14. Migration / compatibility

v1 and v2 vaults migrate in memory on every load (§ 4.3) and are written as v3 on the first
save (§ 3). Restoring a v2 backup migrates it the same way. A v3 vault is refused by every
older build that can decrypt it (§ 6). The `VLT2` header and the key derivation do not change;
this is a change to the encrypted JSON only.

## 15. Open questions

None for the user. The § 3 author choices are open to the review.
