# Spec: Import, Export, Backup & Restore

Genre: spec
Status: active
Describes: current

Retroactive spec for the data-movement features (`parse_text_file`, `import_entries`,
`ImportPreviewDialog`, and the backup/restore/export handlers on `MainWindow`).

## Text import

- **INV-1** The importer splits the file into blocks separated by blank lines. Each block is
  one entry: the first line is the `name`, with `rstrip(":")` then `strip()` applied — so all
  trailing colons are removed, but a colon followed by whitespace (e.g. `"Name: "`) is not.
- **INV-2** Within a block, a line matching the regex `^([^:：]+?)(?::\s+|：\s*)(.+)$` becomes a field
  `{label, value, sensitive}`. Consequences: the label may **not** contain a colon (the first
  colon splits label from value), and there must be at least one whitespace character (space or
  tab) after the colon, except after the full-width `：` of Chinese and Japanese. Two more lines
  become fields, so that no secret lands in the notes in the clear: `label:value` without the space
  when the field would be a hidden one and the colon is not part of a web address or a time, and a
  bare otpauth address, labelled "TOTP". Test: `test_ROLO0154_a_text_import_puts_no_secret_in_the_notes`. The captured value is then `strip()`ped, so a colon followed by only
  whitespace yields an empty value. `sensitive` is auto-detected from the label via the same
  `SENSITIVE_KEYWORDS` rule used elsewhere.
- **INV-3** Non-matching non-empty lines in a block are collected into the entry's `notes`
  (joined by newlines).
- **INV-4** The import file picker opens in the user's home directory (no hardcoded path).
- **INV-5** Both parse failure and an empty parse surface via the same `_show_message` dialog —
  parse failure with title "Import Error" (the exception text), an empty parse with title
  "Import" and body "No entries found in file." Neither modifies the vault.
- **INV-5a** A file larger than `MAX_IMPORT_BYTES` (10 MB) is refused before it is read in
  full. `parse_text_file` raises `ValueError`, which INV-5's "Import Error" dialog shows
  (ROLO-0050).

## Import preview & commit

- **INV-6** `ImportPreviewDialog` lists every parsed entry with its field count, a `+notes`
  marker, and a duplicate marker. `duplicate_flags` decides the marker: a name matching a vault
  entry **or an earlier entry in the same file**, under `name_key` (case-insensitive,
  whitespace-trimmed). Duplicates are unchecked by default; non-duplicates checked.
- **INV-7** "Select All" / "Select None" toggle every checkbox. Exactly the checked entries
  import, **a checked duplicate included** — it lands as a second entry with the same name
  (ROLO-0047).
- **INV-7a** The preview carries an "Add to category" picker listing "No category" and the
  vault's categories. Every imported entry is filed under the choice; the default is
  uncategorised (ROLO-0067). When a parsed entry carries a non-empty `category` (a CSV
  import), the picker gains a first option, "Categories from file", which is then the default
  and files each entry under its own category (ROLO-0012 spec § 4.4).
- **INV-8** `import_entries(vault, parsed, skip_duplicates=True, category="")` skips entries
  `duplicate_flags` marks when `skip_duplicates` is true, and returns `(imported, skipped)`. The
  preview's commit path, `_finish_import`, passes `skip_duplicates=False`, because the preview
  has already applied the user's choice. An unknown `category` raises `ValueError`. Entries are
  added via `add_entry` (fresh UUID + timestamps) inside `import_entries`; `import_entries`
  itself does not persist — `_finish_import` saves the vault afterwards.
  `category=None` files each entry under its own `category` key, creating a missing category
  once, in first-named order, for imported entries only. A parsed `created` or `modified`
  replaces the fresh timestamp (ROLO-0012 spec § 4.4).

- **INV-24** After an import that saved, a question naming the file offers to delete it, since it
  holds every password unprotected (ROLO-0137). It says how many of its entries, and of the
  columns the user skipped, were not imported. Cancel is the default. A link is followed to the
  file itself, and a file that changed after it was read is kept. A failed save
  asks nothing: the file may be the only copy. Tests:
  `test_ROLO0137_an_import_offers_to_delete_its_file_and_asks_first`,
  `test_ROLO0137_a_failed_save_keeps_the_only_copy_out_of_reach`,
  `test_ROLO0137_a_link_is_followed_to_the_file_with_the_passwords`,
  `test_ROLO0137_a_file_replaced_since_it_was_read_is_kept`.

## Encrypted backup

- **INV-9** Backup first saves the current vault, then writes the encrypted `contacts.vault`
  byte-for-byte to the chosen path through `write_private_file` — `0600` from creation, and
  atomic, so an interrupted backup cannot destroy a previous one. The backup is encrypted with
  the *current* master password (it is a copy of the live file).
- **INV-10** The default backup filename is `contacts_backup_<YYYYMMDD>_<HHMMSS>.vault`.

## Automatic backup

ROLO-0115. `auto_backup` copies the vault file; `MainWindow._write_vault` decides when.

- **INV-17** `auto_backup` copies the vault file byte for byte into an `auto-backups` folder
  beside it, through `write_private_file`, so each copy is `0600`. It creates the folder
  `0700`. A copy is ciphertext under the password the file had when copied. With no vault
  file it writes nothing. Breaks if a copy is re-encrypted, readable by others, or made when
  there is nothing to copy. Tests: `test_ROLO0115_auto_backup_copies_the_vault_file_owner_only`,
  `test_ROLO0115_auto_backup_of_a_missing_vault_writes_nothing`.
- **INV-18** A copy is named `<stem>_auto_<YYYYMMDD>_<HHMMSS>.vault` in UTC, where `<stem>` is
  the vault file's name without `.vault`, so name order is age order across a clock change. A
  second copy in the same second takes a `_2`, `_3` … suffix before `.vault`, which sorts
  after it. After each copy, all but the newest `AUTO_BACKUP_KEEP` (5) copies are deleted.
  Files in the folder with any other name are left alone. Breaks if more than five copies
  remain, a copy overwrites another, or a file Tinbox did not name is deleted. Tests:
  `test_ROLO0115_auto_backup_keeps_only_the_newest`,
  `test_ROLO0115_copies_are_named_in_utc_and_a_same_second_copy_is_kept`.
- **INV-19** A session copies the file before its first write, and again before a write once
  `AUTO_BACKUP_INTERVAL_SECONDS` (24 hours) have passed since its last copy. A restore
  (INV-13), a master-password change, and an Overwrite chosen after the vault changed elsewhere
  always copy first. Breaks if every save makes a copy, or one of those writes makes none.
  Tests: `test_ROLO0115_the_first_save_of_a_session_backs_up_and_later_ones_do_not`,
  `test_ROLO0115_overwriting_a_vault_changed_elsewhere_backs_it_up_first`.
- **INV-20** A copy that fails shows the toast "Automatic backup failed: {error}" and the write
  goes ahead. Nothing tests the toast. A prune that fails after the copy landed is ignored, not
  reported as a failed copy. Test: `test_ROLO0115_a_failed_prune_does_not_report_the_copy_as_failed`.
- **INV-21** Before `unlock_vault` rewrites a `VLT1` file as `VLT2`, it copies the `VLT1`
  file. A copy that fails skips the rewrite, which the session's first save then makes
  (`vault-format-and-crypto.md` INV-25). Breaks if the old-format file is replaced with no
  copy kept. Test: `test_ROLO0115_unlock_backs_up_a_vlt1_vault_before_rewriting_it`.
- **INV-22** After a master-password change, when `auto-backups` holds any file, a message says
  that copies made before the change still open with the old password, and how to remove them.
  Otherwise the toast "Master password changed" shows as before. Breaks if a user who changed a
  leaked password is not told. Test:
  `test_ROLO0115_a_password_change_says_older_backups_keep_the_old_password`.

- **INV-23** The first write of a vault whose file was read below layout v3 is preceded by a
  permanent copy, `auto-backups/<stem>_pre_v3.vault`, made by `keep_pre_v3_copy`. Rotation never
  removes it and nothing overwrites it. When it cannot be written, the save stops and writes
  nothing (`ROLO-0116-vault-v3-layout.md` § 4.8, INV-19). Breaks if the old-layout file is
  replaced with no lasting copy. Tests: `test_INV19_pre_v3_copy_is_kept_and_never_rotated`,
  `test_ROLO0116_no_save_without_the_pre_v3_copy`.

## Restore

- **INV-11** Restore requires confirmation (it replaces all current entries). The user then
  selects a backup file and enters **that backup's** master password.
- **INV-12** Decryption runs off the UI thread; a wrong password shows "Wrong password for this
  backup." and does not alter the current vault.
- **INV-13** On success the restored vault is migrated, becomes the live vault with its
  password, and is immediately re-saved to `contacts.vault` (so the app's file now uses the
  backup's password). The detail pane clears and a count toast is shown.

- **INV-25** *Check a backup* decrypts and migrates a chosen backup in memory, as a restore does,
  and reports its entry count and the date an entry in it was last edited (ROLO-0136). It writes nothing
  and leaves the live vault alone. Tests:
  `test_ROLO0136_a_good_backup_is_reported_and_not_touched`,
  `test_ROLO0136_a_backup_that_cannot_be_restored_fails_the_check`.

## Emergency sheet

- **INV-26** *Emergency sheet* writes an HTML page through `write_private_file` and opens it in the
  browser to be printed (ROLO-0135). It holds the vault's and the automatic copies' places, the
  computer's name and how to open the vault: nothing out of the vault, and never the master
  password. Tests: `test_ROLO0135_the_sheet_says_where_the_vault_is_and_leaves_the_password_blank`,
  `test_ROLO0135_the_sheet_is_saved_and_opened_and_holds_no_secret`.

## Export with its own password

- **INV-27** This export is an ordinary vault file (`vault-format-and-crypto.md`) under a password
  chosen for it, with a salt of its own, so *Restore* and a first start open it (ROLO-0122). It
  holds the entries and categories, not earlier versions or the bin, since it may be meant for
  someone else. The open vault is not changed. Quitting waits for the file, however slow the drive,
  and a failure is then shown in a window of its own (ROLO-0161).
  Tests: `test_ROLO0161_export_holds_until_the_result_is_reported`,
  `test_ROLO0122_the_export_opens_with_its_own_password_only`,
  `test_ROLO0122_the_password_is_checked_before_a_file_is_chosen`.

## Plaintext export

- **INV-14** Export requires confirmation because it writes **unencrypted** data, and says
  to delete the file once it is no longer needed.
- **INV-15** The export is a human-readable text dump (name, optional category, aligned
  label/value pairs, optional notes) written through `write_private_file`, which stages a
  `0600` temp and `os.replace`s it into place — so the export is `0600` on creation **and** on
  overwrite, without needing its own `chmod`. Before
  1.3.1 it used `os.open(..., 0o600)` directly and an overwrite kept the existing file's
  permissions; see `vault-format-and-crypto.md` INV-9.
- **INV-15a** The staged temp lives in the directory the user picked, not a private one. That is
  accepted: the export itself lands in that directory, and a same-directory temp is what makes
  the write atomic. A SIGKILL or power cut can leave that temp behind as a `.rolodex-*.tmp`
  dotfile holding the plaintext (ROLO-0064).
- **INV-16** The default export filename is `rolodex_export_<YYYYMMDD>_<HHMMSS>.txt`.

## Notes

- Backup/restore round-trips ciphertext; export is a deliberate one-way plaintext escape hatch.
- CSV import and export (ROLO-0012) are specified in
  [ROLO-0012-csv-import-export.md](ROLO-0012-csv-import-export.md).
