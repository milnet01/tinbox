# CLAUDE.md

Genre: record
Status: active

## What this is

Tinbox (named Rolodex before 2.3.0) is a single-file GTK4/Adwaita desktop app (`rolodex.py`) that stores
credentials in one AES-encrypted vault file. There is no build system; the only manifest is
`requirements.txt` (the single pip dependency, `cryptography`). Tests are a seed suite in
`tests/` (pytest — run `python3 -m pytest tests/`; bare `pytest` cannot import `rolodex`); broader coverage is ROLO-0001. The project is a git
repository, published publicly at `github.com/milnet01/tinbox`.

## Running

```bash
python3 rolodex.py
```

Runtime deps: GTK 4 and libadwaita (`gi` / PyGObject) come from the system (not on PyPI);
`cryptography` is the one pip-installable dependency (`requirements.txt`), though a distro
package works too. No virtualenv is used — deps come from the system Python.

The `.desktop` launcher (`rolodex.desktop`) ships with `/path/to/tinbox` placeholders for
`Exec`/`Icon`; the user substitutes their own clone path (see the README's "Desktop launcher"
section). Don't hardcode a machine-specific absolute path into it.

## Architecture

The file is organised top-to-bottom as **pure logic → GUI**. The pure layer — everything above
the `# GTK4 / Adwaita GUI` banner — builds no windows or widgets and is the safest place to make and
reason about changes. (Grep for the banner rather than trusting a line number.)

**Encryption layer** (`derive_key`, `save_vault`, `load_vault`, `create_vault`, plus their
`*_with_key` siblings) — canonical contract: `docs/specs/vault-format-and-crypto.md`:
- On-disk format is `"VLT2"` + Argon2id parameters (three 4-byte ints) + salt(16 bytes) +
  Fernet ciphertext. Key = Argon2id over the master password + salt, at the parameters the
  header records, fed into Fernet. The header is in the clear (standard practice).
- The older `"VLT1"` format (PBKDF2, 600k iterations) is read, never written: `unlock_vault`
  rewrites it as `VLT2` right after a successful unlock. Builds 1.6 and older cannot open a
  `VLT2` vault.
- Secret files are written owner-only (`0o600`) through **one helper**: `write_private_file()`,
  which `mkstemp`s at 0600, `fsync`s and `os.replace`s. `save_vault`, the plaintext export and
  the backup path all route through it. Keep any new secret-writing path on that helper — a
  plain `open(path, "w")` respects the umask, and `shutil.copy2` + `chmod` leaves the file
  world-readable for the length of the copy.

**Data model** — the decrypted vault is one dict:
```
{ "version": 3,
  "categories": ["Games", "Email", ...],      # ordered list, drives sidebar grouping
  "entries": { "<uuid>": { "name", "category", "fields": [...], "notes",
                           "created", "modified",
                           "pinned", "tags", "expires", "history", "attachments" } },
  "trash":   { "<uuid>": { ...an entry..., "deleted" } } }
```
The v3 keys and their rules are `docs/specs/ROLO-0116-vault-v3-layout.md`.
Each field is `{"label", "value", "sensitive": bool}`. `sensitive` fields are masked in the
UI and auto-detected from the label via `SENSITIVE_KEYWORDS`. Separately, `field_category()`
classifies a label into one of `credential/key/identity/url/date/other`, which picks both the
colored border and the type icon at the head of the row in the detail view
(`FIELD_CATEGORIES`, first-match-wins; `FIELD_CATEGORY_CUES` holds each category's icon and
the name a screen reader speaks) — that is presentational and unrelated to the `sensitive`
flag or the user-defined `categories`.

**Migration** — `migrate_vault()` upgrades older vaults in place (adds `categories`, backfills
`entry["category"]`, stamps `VAULT_VERSION`). It is idempotent and MUST be called after every
successful load. Not after `load_vault` — nothing calls that; the app calls
`unlock_vault` / `load_vault_with_key` / `create_vault_with_key`, and unlock, restore and create each migrate
before the data is used. If you change the on-disk shape, bump the
version and extend this function rather than assuming fields exist.

**GUI layer** (GTK4 + libadwaita):
- `RolodexApp` (`Adw.Application`) → `UnlockDialog` (create-or-unlock) → `MainWindow`.
- `MainWindow` holds the live `self.vault`/`self.salt`/`self.password` and is the single
  owner of persistence: `self._save()` re-encrypts and writes the whole vault. Mutations end by
  calling `_save()`, plus `_refresh_list()` when the sidebar changes (a few save-only paths, e.g.
  password change and backup, skip the refresh). Follow that pattern — no autosave or dirty-tracking.
- `_refresh_list()` rebuilds the sidebar from scratch on every change and has three modes:
  flat search results, category-grouped (with collapsible `CategoryHeaderRow`s), or a plain
  flat list when no categories exist.
- Decryption (unlock, restore) runs on a background `threading.Thread`, marshalling results
  back with `GLib.idle_add` so the KDF doesn't freeze the UI. Preserve that
  when adding any password-checking flow.
- The sidebar and detail sit in an `Adw.NavigationSplitView` that a breakpoint collapses
  into two pages on a narrow window (ROLO-0024). Activating an entry row opens the detail
  page; selecting one does not, because `_refresh_list()` re-selects the current entry after
  every rebuild. A detail pane switched to "empty" returns to the list.
- Drag-and-drop is used in two places: entries → category headers (sidebar), and reordering
  fields/categories inside dialogs (`Gtk.DragSource`/`Gtk.DropTarget` with typed content).
- TOTP live codes (ROLO-0006): `parse_totp_field()` (pure layer) decides which fields get a
  code; `_show_detail` injects a "Code" row per match and runs one shared 1-second
  `GLib.timeout` (`_totp_tick`) that refreshes every visible code + countdown ring. The timer
  is cancelled in `_cancel_totp_tick` on every rebuild and on close/lock — keep that lifecycle
  intact if you touch the detail pane, or the timer leaks across entries.

**Styling** — all visual design lives in one `CUSTOM_CSS` string near the bottom. It names
colours (`@rolo_*`) and never states them: each theme in `PALETTES` (pure layer) supplies them,
and `theme_css()` joins the palette, `CUSTOM_CSS` and the palette's `extra_css`, in that order.
`ThemeManager` owns the one CSS provider and reloads it when the theme, the accent or the
desktop's light/dark changes (ROLO-0015). A new colour goes into every palette, not into
`CUSTOM_CSS`; `tests/test_themes.py` fails on a name a palette forgets, on field colours
that merge under a colourblindness simulation, and on text below 4.5:1. The field-category
border classes (`.field-credential`, `.field-key`, etc.) correspond to `FIELD_CATEGORIES` keys.
**A one-sided border needs a `:dir(rtl)` twin after it** (ROLO-0101): GTK's CSS has no
`border-inline-start`, and the window mirrors when `catalog_is_rtl()` says the catalog in use
is right to left. `tests/test_themes.py` fails on a rule with no twin.

## Sibling files

- `contacts.vault` — the user's real encrypted vault. **Never** read, move, or overwrite it
  without explicit instruction; it's live user data.
- `.rolodex.conf` — plaintext JSON: window geometry plus non-secret preferences
  (`idle_lock_seconds`, `clipboard_clear_seconds`, `theme`, `accent`, `text_size`,
  `leaked_passwords_file`). No secrets.
- `auto-backups/` — the app's own copies of the vault, made before a session's first save
  and kept five deep (ROLO-0115; `docs/specs/import-export-backup.md` INV-17 to INV-21).
- `Backups/` — a user-maintained folder for backup copies (git-ignored). The app never writes
  here automatically; its Backup action just defaults the save-dialog filename to
  `contacts_backup_<timestamp>.vault` at a location the user picks.

## Conventions

Release, packaging and auto-updater rules load from `.claude/rules/release-and-updater.md`
when a file they cover is opened.


- Keep the pure logic layer GTK-free so it stays trivially testable/reasoned-about.
- **To exercise the GUI headlessly, hide the Wayland session from GTK.**
  `env -u WAYLAND_DISPLAY -u WAYLAND_SOCKET GDK_BACKEND=x11 xvfb-run -a python3 …`, or start
  `Xvfb :99 -screen 0 1280x1024x24 &` yourself and pass `DISPLAY=:99`. Setting `DISPLAY` alone is
  not enough on a Wayland desktop: GTK prefers the session's Wayland socket, so the "headless"
  windows open on the user's real screen, and a stopped Xvfb goes unnoticed. Do NOT reach for
  `GDK_BACKEND=broadway`: `Gtk.init_check()` returns **True** under it and window construction
  then raises `RuntimeError: Gtk couldn't be initialized`, so the probe says the display works
  and every later step fails for a reason that looks like a product defect. With a real
  `DISPLAY`, `MainWindow` can be constructed directly against a throwaway vault and its
  handlers driven in-process — `contacts.vault` is never involved.
- **For screenshots, run `scripts/demo-screenshots.py <scene> [theme] [accent]` under
  `demoreel shot`.** It builds a vault of made-up entries in a temporary folder, so neither
  `contacts.vault` nor `.rolodex.conf` is touched. Starting `rolodex.py` itself opens the real
  vault. Check behaviour by printing widget state in-process first; a screenshot is the
  costliest thing a session reads, so take one only to judge how something looks.
- **The live TOTP code renders grouped: `"543 878"`, not `"543878"`.** A check asserting six
  contiguous digits fails against a working feature. Strip spaces before comparing.
- **Never derive the key on a save path.** `MainWindow._key` holds the key derived at unlock,
  and `_save()` writes through `save_vault_with_key`. Calling `save_vault` there instead still
  works and still passes every round-trip test — it just silently puts a full Argon2id
  derivation back on the GTK main thread on every mutation (ROLO-0043). Re-derive only where the
  salt rotates: `_finish_change_password` and `_finish_restore`. A cached key and its salt are a
  pair; writing one with the other's salt yields a vault no password opens.
- Master-password changes (`_finish_change_password`) rotate the salt and re-encrypt on save;
  they verify the *current* password against the in-memory `self.password`, not by re-decrypting.
- **Lint scope is `ruff check rolodex.py tests/`, never `ruff check .`** — a bare `.` also
  sweeps `build/`, `dist/`, `out/` and `build_pyi/` and reports findings CI never sees.
  The rule set is declared in `ruff.toml` (its `select` line) precisely because `ci.yml`
  installs ruff unpinned, so ruff's changing defaults would otherwise drift the gate under
  a codebase that hasn't changed. Widening that set is ROLO-0038, not a drive-by.
- **The pre-push gate needs two `git config` keys per clone, and says nothing if unset.**
  `git config ants.gate.command ./CI-local.sh` and
  `git config ants.gate.docsGlob '*.md|docs/**|LICENSE|.github/ISSUE_TEMPLATE/**'`.
  The separator is `|`; with `:` the list is one pattern that matches nothing, and every
  docs push runs the full gate.
  `core.hooksPath` is a third, set to `.githooks` so the delegating hooks run.
  All three are local git config, so they do not survive a fresh clone and an unset gate is
  indistinguishable from a passing one — the hook warns, then pushes anyway. `CI-local.sh`
  runs `ci.yml`'s steps (ruff → mypy → pytest) and then `build.yml`'s Linux build; keep them in lockstep or the
  local run returns green for a pipeline that will fail. A docs-only push runs its `--docs`
  mode, a markdown link check. That holds only while no leg reads a document
  (`~/.claude/standards/local-gate.md` § 6.1).
- **`_` is gettext in `rolodex.py` (ROLO-0028), never a throwaway name.** A `for x, _ in …`
  or `a, _ = …` inside a function makes `_` local there, and every `_("…")` in that function
  then raises. Wrapping, editing or adding UI text turns `tests/test_translations.py` red
  until `scripts/update-translations.sh` has run and each `po/*.po` is translated; that is
  deliberate. The workflow is in `CONTRIBUTING.md` § Translations.

---

Why these rules say what they say: [`docs/history/claude-md.md`](docs/history/claude-md.md).
