# Spec: Entries & Fields

Genre: spec
Status: active
Describes: current

Retroactive spec for the entry data model and the add/edit/delete/detail flows
(`add_entry`, `update_entry`, `trash_entries`, `restore_from_trash`, `is_sensitive_label`, `field_category`,
`AddEditDialog`, `FieldRow`, `MainWindow._show_detail`, `_move_entry_to_category`, and related
handlers). Constants quoted below (`SENSITIVE_KEYWORDS` members, the `MASK` bullet count, the
`field_category` names) are current values; `rolodex.py` is authoritative if they change.

## Behaviour

### Entry model

- **INV-1** An entry is keyed by a `uuid4` string and has: `name`, `category`, `fields`,
  `notes`, `created`, `modified`, and the v3 keys `pinned`, `tags`, `expires`, `history` and
  `attachments` (`ROLO-0116-vault-v3-layout.md` § 4.1; test
  `test_INV1_migrate_gives_every_entry_the_v3_keys`). Timestamps are ISO-8601 strings. `now_iso()` writes them
  with a UTC offset; vaults from before ROLO-0048 hold offset-less values, which are left
  unchanged, so every reader accepts both forms.
- **INV-2** `add_entry` sets `created` and `modified` to the same current time. Any mutation
  via `update_entry` or a category move updates `modified` and leaves `created` alone. A changed
  name, field or note also adds an earlier version (INV-21).
- **INV-3** A field is `{"label": str, "value": str, "sensitive": bool}` (canonical data-model
  definition in `CLAUDE.md`). Fields are an ordered list; their order is preserved as authored.

### Add / edit dialog

- **INV-4** A new entry's editor starts with the first of `ENTRY_TEMPLATES`, Login:
  "Username" (not sensitive) and "Password" (sensitive). Choosing another template removes the
  old one's fields the user left as they were, keeps the rest, and adds no label twice (ROLO-0134). The vault
  stores no trace of a template. Test:
  `test_ROLO0134_a_template_swaps_the_empty_fields_and_keeps_filled_ones`.
- **INV-5** On save, a field is kept only if its label OR value is non-empty; an empty label
  on a kept field becomes "Unlabeled".
- **INV-6** Saving with an empty entry name is a no-op (the dialog does not commit).
- **INV-7** Fields can be reordered by dragging the handle, or with Ctrl+Up / Ctrl+Down on the
  focused row; the saved order matches the final visual order. Both routes use `move_item`: a
  move down lands after the target, a move up before it (ROLO-0053).
- **INV-8** The category selector appears only when at least one category exists. It defaults
  to "(None)" for a new entry and pre-selects the entry's current category when editing; an
  entry whose category is not in the current list (orphaned, or reset to `""` by deletion) falls
  back to "(None)". "(None)" maps to `category = ""`.

### Sensitive masking

- **INV-9** A label is auto-classified sensitive when it contains any `SENSITIVE_KEYWORDS`
  token (password, pass, secret, key, token, pin, authenticator, seed, mnemonic, cvv, cvc, backup
  code, recovery code, and the
  `PASSWORD_WORDS` of the shipped languages, ROLO-0154), case-insensitive. `seed` and `mnemonic` (ROLO-0097) cover a wallet's recovery phrase, which
  no TOTP parse recognises; an unrelated label containing either is masked, the safe error. In the
  editor, editing a label to contain a keyword auto-checks "Hide" — one-way: removing the keyword
  leaves the checkbox as-is, and the user un-checks it manually. Once the user toggles "Hide" by
  hand, later label edits no longer change it (`FieldRow._sens_user_set`). A field marked
  "Hide" renders masked in the editor by default. An eye toggle button beside the value box
  reveals it while editing (ROLO-0021). The button shows only on a field marked "Hide", takes
  keyboard focus, and is named "Show value" or "Hide value" by its state (ROLO-0091). That peek
  is view-only, never changes the "Hide" flag, and is reset whenever the checkbox is toggled.
- **INV-10** The "Hide" checkbox is the source of truth for `sensitive` on save — the user can
  override the auto-detection either way, except that two kinds of field are always stored and
  shown masked: one `parse_totp_field` recognises (`totp-codes.md` INV-15, INV-16), and one whose
  label contains a word in `ALWAYS_HIDDEN_KEYWORDS` (`seed`, `mnemonic`; ROLO-0097, the user's
  decision of 2026-10-19). Both go through `field_is_sensitive`, at save and at render, so a
  field stored with `sensitive: false` before ROLO-0097 is masked too. The "Hide" box cannot keep
  such a field visible; *Reveal sensitive* still shows it. A visible field whose label holds one
  of `PASSWORD_WORDS` may be stored so by a version that did not know the word (ROLO-0160):
  Password Health lists it, one in an earlier version too, and hides it only when the user asks,
  in the recycle bin as well. Test:
  `test_ROLO0160_health_offers_to_hide_visible_passwords`.
- **INV-11** In the detail view a sensitive field shows the mask string (8 bullets) until
  *Reveal sensitive* is toggled; non-sensitive fields always show their value.
- **INV-12** Reveal is a single window-level toggle (`self._revealed`), not stored per entry; it
  resets to hidden whenever the selected entry changes, so each entry opens hidden.

### Field colour classification

- **INV-13** `field_category(label)` maps a label to exactly one of
  `credential | key | identity | url | date | other` using `FIELD_CATEGORIES`, first match
  wins, case-insensitive substring match. Unmatched labels are `other`.
- **INV-14** This classification is presentational only (it selects the `.field-<category>`
  CSS border colour and the row's type icon) and is independent of the `sensitive` flag and of
  the user's category.

### Detail view & delete

- **INV-15** The detail view shows name, fields (each with a type icon and a copy button, and
  a web address with a button that opens it, INV-22),
  notes (only if present), Reveal/Edit/Attach/Delete actions, created/modified timestamps, and, when
  the entry has earlier versions, a button that opens them (INV-21). It lists each attached file
  with its size, a button that saves a copy, never over the open vault, and one that removes it;
  each asks first (ROLO-0121; limits and stored name: `ROLO-0116-vault-v3-layout.md` § 4.7). Tests:
  `test_ROLO0121_a_file_is_attached_saved_out_and_removed`,
  `test_ROLO0121_a_file_that_is_too_large_or_damaged_is_reported`,
  `test_ROLO0121_a_locked_window_attaches_and_removes_nothing`.
- **INV-16** Copying a field puts its raw value on the clipboard and shows a "Copied <label>"
  toast, which also says when the clipboard clears if auto-clear is on; if no clipboard tool is available it shows "Clipboard not available".
- **INV-17** Delete requires confirmation via an `Adw.AlertDialog`; on confirm the entry moves
  to the recycle bin through `trash_entries` (ROLO-0117), the vault is saved, the detail pane
  cleared, and the list refreshed. Only the Recycle Bin dialog removes an entry for good, through
  `purge_trash`, after its own confirmation. Test:
  `test_ROLO0117_delete_goes_to_the_bin_and_the_bin_restores_and_purges`.
- **INV-18** Values placed into a Pango-markup sink are escaped with `GLib.markup_escape_text`
  — specifically the field label in the detail `Adw.ActionRow` title and the entry name in the
  import-preview `Adw.ActionRow` title, and every message `MainWindow._toast` shows, which it
  escapes once because `Adw.Toast` reads its title as markup. Plain `Gtk.Label` sinks (the
  detail-view entry name, field values, notes body, and timestamps) are not markup and receive
  their text verbatim, so no escaping is needed there.
- **INV-19** Every detail-view field row carries a type icon before its label, one per
  `field_category` value, named for a screen reader from `FIELD_CATEGORY_CUES` (ROLO-0016).
  It is the non-colour half of the cue: the border colour alone fails WCAG 1.4.1. Two
  constraints hold on the icon names. Each must be one GTK 4 ships inside the library, so no
  desktop icon theme can leave one missing — breeze-dark, which a KDE session supplies, has no
  `x-office-calendar-symbolic` and would draw a broken-image square. And the six must stay
  visually distinct *from each other* under whichever theme draws them: breeze-dark draws both
  `dialog-password-symbolic` and `changes-prevent-symbolic` as a padlock, which would leave
  credential and key indistinguishable. Only the first is mechanically checked
  (`test_ROLO0016_every_cue_icon_resolves_on_this_theme`); the second needs the set rendered
  and looked at.
- **INV-20** Deleting one entry or several shows a toast with an Undo button for
  `UNDO_TOAST_SECONDS` (8) (ROLO-0013). Undo takes each entry back out of the bin unchanged
  through `restore_from_trash` and saves the vault. An entry whose category was deleted meanwhile comes
  back uncategorised. Undo does nothing once the vault was locked or replaced by a restore,
  and a lock or a restore dismisses the pending toast so it no longer holds the vault. Breaks
  if undo changes an entry, revives a deleted category, or writes into another vault, or if a
  toast keeps a locked vault reachable. Tests: `test_ROLO0013_deleted_entries_come_back_whole`,
  `test_ROLO0013_a_restore_drops_the_pending_undo`,
  `test_ROLO0013_undo_brings_a_deleted_entry_back_and_saves`,
  `test_ROLO0013_undo_does_nothing_once_the_vault_was_replaced`,
  `test_ROLO0117_a_restore_dismisses_every_pending_undo`.
- **INV-21** `HistoryDialog` lists an entry's earlier versions, newest first
  (`ROLO-0116-vault-v3-layout.md` § 4.5). Sensitive values are masked until Reveal is clicked
  there, whatever the detail pane shows. Restore goes through `restore_version` and saves. It
  asks nothing, because the replaced values become the newest version. Clear History asks first,
  then saves. Closing the dialog, a lock included, drops the old values from its widgets. Tests:
  `test_ROLO0118_history_restores_a_version_and_saves`,
  `test_ROLO0118_history_masks_old_secrets_until_revealed`,
  `test_ROLO0118_clearing_history_asks_first_and_saves`,
  `test_ROLO0118_a_lock_drops_the_old_values_from_an_open_history`.
- **INV-22** Only a field that is not hidden and whose value `web_url` accepts can be opened in
  the browser: `http://` or `https://`, with a host, and no space or control character. Every
  route to the browser checks it first, because the desktop would start whatever program claims
  another scheme. A packaged build takes its own folder out of the browser's environment.
  Tinbox itself makes no network request. Tests:
  `test_ROLO0131_only_a_web_address_may_be_opened`,
  `test_ROLO0131_the_open_button_stands_beside_web_addresses_only`,
  `test_ROLO0131_the_browser_gets_the_address_and_a_failure_is_said`,
  `test_ROLO0131_only_what_the_bundle_changed_is_taken_out_of_the_environment`.
- **INV-23** The shortcuts for the first filled hidden field (ROLO-0148), the username, the 2FA
  code, the web address and editing (ROLO-0132) act only on the entry on show, never on one a search has hidden, and do nothing
  behind a dialog. `ShortcutsDialog` lists every shortcut the window binds. Tests:
  `test_ROLO0132_an_entry_hidden_by_a_search_is_left_alone`,
  `test_ROLO0132_the_shortcuts_do_nothing_behind_a_dialog`,
  `test_ROLO0148_copy_secret_leaves_an_entry_hidden_by_a_search_alone`,
  `test_ROLO0132_every_window_shortcut_is_listed_with_its_own_keys`.
- **INV-24** `duplicate_entry` adds a new entry holding a deep copy of the original's fields,
  notes, category, tags, expiry and attachments. It is named "{name} (copy)", gets its own
  stamps, is not pinned and has no earlier versions (ROLO-0133). When the copied attachments would
  not fit the vault, no copy is made and the user is told (ROLO-0121). Tests:
  `test_ROLO0133_a_copy_is_a_new_entry_that_shares_nothing`,
  `test_ROLO0121_a_copy_that_would_not_fit_is_not_made`.
- **INV-25** `LargeTypeDialog` shows one value a character at a time, each numbered, with a solid
  line under a digit and a dashed one under a symbol, so colour is never the only cue
  (ROLO-0128). It is offered for a value of 1 to `LARGE_TYPE_MAX` characters and for a live 2FA
  code, which it keeps current. For a longer 2FA address it shows only the QR code, and is not
  offered when the address does not fit in one (ROLO-0161). Closing it, a lock included, drops the
  value. Tests: `test_ROLO0161_a_long_2fa_address_shows_only_a_qr_code_and_drops_it_on_close`,
  `test_ROLO0161_a_2fa_address_too_large_for_qr_has_only_the_live_code_button`,
  `test_ROLO0128_each_character_is_numbered_and_its_kind_is_marked`,
  `test_ROLO0128_a_2fa_code_follows_the_clock_until_the_dialog_closes`,
  `test_ROLO0128_a_lock_closes_it`.
- **INV-26** The editor takes an expiry date typed as `YYYY-MM-DD` or picked from a calendar, and
  refuses anything else, except an unreadable date the vault already holds (ROLO-0120). The
  detail view states the date. From `EXPIRY_WARN_DAYS` before it, the detail view marks it, a
  line above the entry list counts such entries, and Password Health lists them. Tests:
  `test_ROLO0120_the_editor_takes_a_real_date_only`,
  `test_ROLO0120_a_date_is_saved_shown_and_warned_about`.

## Notes

- The three orthogonal axes — user `category`, cosmetic `field_category`, and `sensitive` —
  are deliberately independent (see `DESIGN.md`).
- Built-in password generation for sensitive fields shipped as ROLO-0004; it is offered only
  on fields marked "Hide".
