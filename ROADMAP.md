<!-- ants-roadmap-format: 1 -->
<!-- Generated from the Ants Terminal roadmap store. Edit it with roadmap_log; hand edits are discarded by the next write. -->
<!-- ants-roadmap-id-high-water: ROLO=163 -->

# Rolodex Roadmap

Genre: record
Status: active

Planned and proposed work for Rolodex, grouped by priority. Each item is written to be
spec-ready: a future session can pick one up, write a spec under `docs/specs/`, and implement.

Status legend: 📋 planned · 🚧 in-progress · ✅ shipped · 💭 considered

## 1.6.0 — Signed releases

Released 2026-09-24 as v1.6.0: the first signed release. Every binary carries a .sig that verifies against the key the app ships with.

- ✅ [ROLO-0089] **Add ROLODEX_SIGNING_KEY as a repository secret so releases are actually signed.**
  ROLO-0041 put the real public key in rolodex.py. The other half of that
  job is not done: build.yml reads the private key from the repository
  secret ROLODEX_SIGNING_KEY, and when it is unset the signing step
  no-ops with "::warning::ROLODEX_SIGNING_KEY is not set - shipping
  unsigned" and attaches no .sig files. A release cut in that state makes
  no update offer at all, so the updater is still inert.

  MAINTAINER ACTION, and it cannot be done from a session: the private
  key must never enter this repository or a transcript. Settings ->
  Secrets and variables -> Actions -> New repository secret, named
  ROLODEX_SIGNING_KEY, holding the contents of the rolodex-signing.key
  file generated on 2026-09-21. Then move that file somewhere backed up
  and out of the working tree; .gitignore keeps it untracked, which is not
  the same as keeping it safe.

  Done when a release's assets carry a matching .sig each. The end-to-end
  install path needs two signed releases to prove — one to install from,
  one to install — so the first signed release only closes this item, not
  the proof.
  Resolved 2026-09-24: the user added the secret with `gh secret set
  ROLODEX_SIGNING_KEY < rolodex-signing.key`. v1.6.0 then published with
  a .sig for all three binaries, and each verified against
  RELEASE_PUBLIC_KEY_B64 in rolodex.py. The end-to-end install proof
  still waits for 1.7.0, the second signed release.
  **Layman:** The signing key exists, but GitHub does not have its half yet, so releases still go out unsigned.
  Kind: security.
  Source: in-session-2026-09-21.

## 2.0.0 — Accessibility, layout and Argon2id

The accessibility and UX batch the user chose on 2026-09-21. ROLO-0036's
discovery conversation follows this release. 1.7.0 is also the second signed
release, which is what proves the in-app updater end to end: it installs from
1.6.0.

- ✅ [ROLO-0017] **Screen-reader support: accessible names, roles, and relationships.**
  Why: icon-only buttons (add, copy, rename, delete, drag handles) and masked fields need explicit accessible names/descriptions; masked values must not be announced as raw dots, and reveal state should be conveyed.
  Scope: set Gtk.Accessible names/descriptions and appropriate roles across the UI, ensure focus order and keyboard operability (pairs with ROLO-0007 shortcuts), and test end-to-end with Orca. Announce toasts and dialog headings.
  Groundwork 2026-09-21, no code yet.
  NO SPEC NEEDED, decided against spec-format.md section 1: this is one
  subsystem (the GUI layer of rolodex.py), the shape is obvious, and
  nothing else binds to it as a contract. The roadmap bullet plus
  write-code is the whole contract. Do not open write-spec for it.
  Start from a11y_label (rolodex.py), which ROLO-0053 added: it sets
  Gtk.AccessibleProperty.LABEL, because a tooltip is exposed as a
  DESCRIPTION and leaves the widget announced as nameless. That helper is
  the pattern; the job is finding every icon-only control that lacks it.
  READ docs/specs/entries-and-fields.md INV-19 before touching any icon.
  It carries the trap ROLO-0016 hit: the icon theme is the desktop's, not
  Adwaita, so a KDE session supplies breeze-dark and a name Adwaita has
  may be missing there entirely (x-office-calendar-symbolic) or drawn as a
  different shape that collides with another cue (two padlocks). Use names
  GTK 4 ships inside the library; enumerate them with
  Gio.resources_enumerate_children over /org/gtk/libgtk/icons/.
  That trap is deliberately NOT in CLAUDE.md. Adding a new rule to its
  Conventions list would arm the CLAUDE.md rule 14 gate, and INV-19 is the
  rule's one home. If a later session wants it in CLAUDE.md, that is its
  own gated change.
  Decision (user, 2026-09-25): verify with automated tests that walk
  the widget tree and fail on any interactive control without an
  accessible name. No Orca run; Orca is not installed on this machine.
  This replaces the scope's 'test end-to-end with Orca'.
  Resolved (2026-09-25): named the controls that had no spoken name -
  the sidebar search box, the Add/Edit dialog's field label and value
  boxes and its Notes box, and the new-category box. Masked values now
  read "Hidden value" instead of eight bullets. Category headers carry
  their name, count and expanded state; their arrow and the 2FA row's
  icon are hidden from the reader as decorative. Toasts needed nothing:
  libadwaita already announces them ("A toast appeared: ..."), confirmed
  over AT-SPI. Verified by tests/test_widgets.py ROLO0017 tests, which
  walk every window and dialog through GTK's test probes and were
  cross-checked against a live AT-SPI dump. Each fix was reverted in turn
  and reddened a test. Left over: the edit dialog's show-value eye,
  which GTK cannot name; filed as ROLO-0091.
  **Layman:** Make the app work properly with screen readers that read the interface aloud.
  Kind: accessibility.
  Source: user-request-2026-07-04.

- ✅ [ROLO-0015] **User-selectable themes and accent colours.**
  Why: the UI is currently a single hardcoded dark 'glass' theme in CUSTOM_CSS; users want choice.
  Scope: refactor CUSTOM_CSS into named, swappable theme definitions (e.g. dark-glass, light, high-contrast, plus an accent-colour picker), a theme setting persisted in .rolodex.conf, and a Preferences UI to choose one. The field-category border colours must remain distinguishable in every theme. Absorbs ROLO-0011 (dropped 2026-09-24 as a duplicate): the theme list includes an 'Auto' option that follows the desktop's light/dark setting through Adw.StyleManager's color-scheme and switches live when the desktop changes, gating the dark overrides on the active scheme rather than hardcoding them. 'Auto' is the default theme (user decision 2026-09-24).
  Inherited from ROLO-0016 on 2026-09-21: checking the palettes against
  common colourblindness simulations belongs here, since ROLO-0016 shipped
  before any theme palette existed to check. The field-type icons landed
  there, so a palette that fails a simulation is no longer the only cue —
  but it is still a defect.
  Also inherited: a palette must not be the only thing separating two
  field categories, and the icon set in FIELD_CATEGORY_CUES is drawn by
  whatever icon theme the desktop supplies, so a theme change can alter
  the shapes without touching this code.
  Decision (user, 2026-09-25): themes are Auto (default), Dark
  (today's glass look), Light and High contrast. Each palette is checked
  against colourblindness simulations. Accent colour follows the
  desktop's accent by default; Preferences offers a small preset list as
  an override. No free colour picker.
  Decision (user, 2026-09-25, second round): the choices live in a new
  Preferences window (Appearance: Theme, Accent) reached from the main
  menu. High contrast is one look, white on black, not following the
  desktop's light/dark. Accent presets are Blue, Teal, Green, Orange,
  Pink, Purple and Slate, plus Follow desktop as the default; red and
  yellow are left out. Light keeps the glass feel in light colours.
  Resolved (2026-09-25): PALETTES + theme_css() in the pure layer,
  ThemeManager and PreferencesDialog in the GUI. tests/test_themes.py
  checks every palette against Machado protan/deutan/tritan simulations
  (CIE76 at least 20 between any two field colours) and WCAG contrast;
  tests/test_widgets.py checks the dialog applies, saves and names its
  controls. Real AT-SPI walk of the Preferences window read "Theme" and
  "Accent colour" as named combo boxes.
  **Layman:** Let people pick from several looks (colour schemes) instead of the one fixed dark theme.
  Kind: ux.
  Source: user-request-2026-07-04.

- ✅ [ROLO-0024] **Adaptive layout for narrow windows using libadwaita breakpoints.**
  Why: the fixed two-pane Gtk.Paned doesn't collapse; on a narrow window the sidebar and detail fight for space.
  Scope: migrate to Adw.NavigationSplitView with an Adw.Breakpoint so the sidebar and detail become a single navigable stack below a width threshold. Presentational restructure of MainWindow.
  Resolved (2026-10-15): Adw.NavigationSplitView with an Adw.Breakpoint at
  max-width 560sp; minimum window 360x400. Activating a row opens the
  entry page; a blank detail pane and Ctrl+F return to the list. Checked
  on Xvfb at 390 and 890 px wide, and by click-through screenshots
  (scripts/demo-screenshots.py narrow, narrow-detail).
  **Layman:** Make the app usable when the window is small or on a phone-sized screen.
  Kind: enhancement.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0025] **Multi-select entries for bulk delete and bulk move-to-category.**
  Why: every operation is one-entry-at-a-time; tidying a large vault is tedious.
  Scope: a selection mode in the sidebar (checkboxes / Ctrl-click) with a bulk action bar for delete (single confirm) and move-to-category. Interacts with _refresh_list selection handling — best sequenced after ROLO-0018.
  Shipped 2026-10-19: the sidebar list is SelectionMode.MULTIPLE
  (Ctrl-click, Shift-click, Ctrl+A). Two or more selected entries show a
  two-row bulk bar (count + Clear; Move to… + Delete). Delete confirms
  once and saves once; move saves once. The bar's minimum width measured
  193 px with 120 selected, inside the 240 px sidebar minimum (one row
  measured 335). Selection is dropped by any list rebuild. Four widget
  tests failed on the old code; removing the activation guard fails one.
  **Layman:** Select several entries at once to delete or re-file them together.
  Kind: feature.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0012] **CSV import and export for interoperability with other managers.**
  Why: the current importer only understands one bespoke text layout; CSV eases migration from other tools.
  Scope: a CSV parser/writer alongside parse_text_file, reusing the ImportPreviewDialog. Warn loudly that CSV export is plaintext (same gating as the existing export).
  Decision (user, 2026-09-25): import auto-detects the header row of
  Bitwarden, KeePassXC, Chrome/Edge/Brave, Firefox and 1Password CSV
  exports. An unrecognised header falls back to a column-mapping step.
  Export writes Rolodex's own column layout.
  Spec: docs/specs/ROLO-0012-csv-import-export.md, accepted 2026-11-05
  after review-contract (2 loops, capped, calm; run
  review-contract-2026-11-05-ROLO-0012-csv-import-export in
  docs/reviews/gate-log.md). The review's one surfaced finding, a vault too big for the
  import caps, was resolved by the user 2026-11-05: the export's
  confirmation warns (spec § 3, § 4.6, INV-13).
  Shipped 2026-11-08 to the spec: "Import from CSV file..." (five
  formats, plus a column-mapping step for any other CSV) and "Export as
  CSV (decrypted)...", lossless on re-import. tests/test_csv.py covers
  INV-1 to INV-8 and INV-13; tests/test_widgets.py covers INV-9 to
  INV-12.
  **Layman:** Move data in and out using the spreadsheet format other password apps use.
  Kind: feature.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0091] **Make the edit dialog's show-value eye reachable by keyboard and screen reader.**
  Why: FieldRow puts the peek toggle (ROLO-0021) inside the value box as
  a Gtk.Entry secondary icon. GTK gives an entry icon no accessible name
  and no keyboard focus. AT-SPI on 2026-09-25 read each one as an
  unnamed "image", one per field row, in the Add/Edit dialog.
  Scope: replace the entry icon with a real toggle button beside the
  value box, named "Show value" / "Hide value", in the same shape
  Adw.PasswordEntryRow uses. Keep the rule that peeking never changes the
  Hide flag. Then drop the Gtk.Entry skip from _unnamed() in
  tests/test_widgets.py so the test covers the new button.
  How to verify against a real screen-reader view (used for ROLO-0017,
  2026-09-25): the desktop session runs the AT-SPI bus, and python3 has
  gi Atspi 2.0. Present the window on Xvfb :99 in one process
  (env -u WAYLAND_DISPLAY GDK_BACKEND=x11 DISPLAY=:99), then from a second
  process walk Atspi.get_desktop(0), picking the app whose
  get_process_id() matches the first process's pid; its name is just
  "python3". Print get_role_name() and get_name() for SHOWING nodes. An
  Adw.Dialog has no children until presented, so present it first.
  Note (2026-10-19): docs/specs/entries-and-fields.md INV-9 says "An eye
  icon inside the value box reveals it while editing". Moving it to a
  button beside the box changes that line, so amend INV-9 and run
  review-contract (rule 14) before the code.
  Shipped 2026-11-05: FieldRow.peek_btn, a flat Gtk.Button beside the
  value box, named by state; INV-9 amended (no review, rule 14 as
  settled 2026-10-31); _unnamed() now walks Gtk.Entry. The AT-SPI check
  did not run: the desktop's a11y bus refused connections and a private
  bus could not start its registry.
  **Layman:** The eye button that shows a hidden value while editing can only be clicked with a mouse, and a screen reader calls it just "image".
  Kind: accessibility.
  Source: in-session-2026-09-25 (ROLO-0017).

- ✅ [ROLO-0092] **Send the website refreshed screenshots once 1.7.0 ships.**
  Why: the Ants Projects Hub website session (antsprojectshub.co.za)
  holds a logo and three screenshots taken before the themes landed, and
  asked for refreshed ones after 1.7.0.
  Scope: retake docs/screenshots/*.png with scripts/demo-screenshots.py
  under `demoreel shot -s 1280x800`, and consider one picture per theme.
  That script uses a throwaway vault, never contacts.vault. Then send the
  absolute paths, with one sentence per picture for the screen reader,
  via SendMessage to the session named ants-projects-hub-website-*, or
  session_message if it has gone.
  Progress (2026-10-02): the website now carries a 33-second demo video
  recorded on the 1.6.0 dark look. Also owed when 1.7.0 ships: a short
  plain-text description of the themes and the Preferences window, plus
  at least one themes screenshot.
  Done 2026-11-11: seven pictures on the 2.0.0 look in docs/screenshots
  (detail, edit, health in dark; theme-light, theme-high-contrast,
  preferences, narrow), sent to the website session with screen-reader
  text.
  **Layman:** After the new themes are released, retake the pictures on the project website so they show the current look.
  Kind: chore.
  Source: in-session-2026-09-25 (ants-projects-hub-website session).

- ✅ [ROLO-0093] **Rate passwords on a common-passwords list as weak in Password Health.**
  Why: password_strength() scores only length and character-class
  variety, as its docstring says, so "password1" and "qwerty123" rate 2
  (Fair). Not a bug in that contract; a gap in it.
  Scope: a common-passwords check in password_strength(); the user said yes on 2026-10-15.
  Decided (2026-10-15): the user said yes. Scheduled for 1.7.0.
  Shipped 2026-10-19: COMMON_PASSWORDS embeds the first 1000 lines of
  SecLists' 10k-most-common.txt (MIT). is_common_password() matches
  whole or with trailing digits/symbols stripped, case-insensitive;
  password_strength() returns 1 on a match. Leetspeak ("p@ssw0rd") is not
  normalised. Test failed before (password1 rated 2) and passes after.
  **Layman:** Password Health calls "password1" merely fair; it should know that is one of the most-guessed passwords.
  Kind: enhancement.
  Source: in-session-2026-09-25 (ROLO-0015 screenshots).

- ✅ [ROLO-0094] **Classify 2FA-seed labels as a key field, not other.**
  Why: FIELD_CATEGORIES has no "seed", "2fa", "totp" or "otp"
  keyword, so field_category("2FA seed") is "other" and the row draws
  the grey strip and the uncategorised icon (seen in AT-SPI as
  "Uncategorised field").
  Scope: add the keywords; the user said yes on 2026-10-15.
  Adds keywords under docs/specs/entries-and-fields.md INV-13.
  Decided (2026-10-15): the user said yes. Scheduled for 1.7.0.
  Shipped 2026-10-19: FIELD_CATEGORIES "key" gains seed, 2fa, totp and
  otp. Test test_ROLO0094_two_factor_seed_labels_are_key_fields failed
  before the change ('other' == 'key') and passes after.
  **Layman:** A field named "2FA seed" gets the grey 'other' colour instead of the key colour.
  Kind: enhancement.
  Source: in-session-2026-09-25 (ROLO-0015 screenshots).

- ✅ [ROLO-0095] **Record trailer clips of the released app for the website's YouTube trailer.**
  Why: the website session asked every app for trailer footage; the user said yes.
  Scope: after 1.7.0 ships, so themes are in. 3 to 6 clips of released
  features with `demoreel record -s 1920x1080 --cursor`, demo data only,
  plus notes.md (hook lines, tagline, captions, feature lines, platforms,
  no sound). Put both in /mnt/Games/Trailers/incoming/rolodex/ and message
  ants-projects-hub-website. Brief:
  ~/.local/share/claude-handoff/ants-projects-hub-website-trailers-2026-10-10.md
  (shared; do not delete). Style: the finished trailers in /mnt/Games/Trailers/, such as
  slipcase-trailer.mp4 (the brief's slipcase-sample.mp4 is gone).
  Method: memory note demo-video-method (in-process GLib-timer tour).
  Done 2026-11-11: four clips (2FA code, search, password health,
  themes) and notes.md in /mnt/Games/Trailers/incoming/rolodex/; website
  session told.
  **Layman:** Short video clips of Rolodex in use, with made-up data, for a trailer on the website.
  Kind: marketing.
  Source: user-request-2026-10-15 (ants-projects-hub-website msg 570).

- ✅ [ROLO-0096] **Replace the dead pre-commit delegator with the skeleton's own pre-commit hook.**
  Why: .githooks/pre-commit delegates to ~/.claude/hooks/pre-commit, which
  was retired on purpose (CFG-0493, ~/.claude 14da31f, 2026-09-27). So
  every commit prints "NOTHING WAS CHECKED". Rolodex is the last repo
  still delegating to it.
  Scope: copy ~/.claude/skeleton/files/.githooks/pre-commit, a
  self-contained hook. It blocks on broken markdown links and on deleted
  text that is still cited elsewhere. Before adopting it, replay it over
  recent document commits (ROADMAP.md is generated; check it does not
  block a roadmap_log commit). If it misfires, remove the delegator
  instead. claude-config recommends the copy.
  Shipped 2026-10-19: .githooks/pre-commit is now a verbatim copy of the
  skeleton hook. Replayed over the 40 most recent commits touching
  markdown, roadmap_log commits included: none blocked. Control: a staged
  README link to a missing file blocked with rc=1.
  **Layman:** Every commit warns that nothing was checked; swap in a hook that checks document links again.
  Kind: chore.
  Source: claude-config reply 2026-10-15 (CFG-0493).

- ✅ [ROLO-0005] **Offer Argon2id key derivation with a transparent vault migration.**
  Why: Argon2id is memory-hard and resists GPU/ASIC cracking better than PBKDF2.
  Scope: add an argon2 KDF path, record the algorithm + parameters in the vault header, bump the format version, and re-wrap the vault on next save. migrate_vault gains a KDF-upgrade branch. Requires the argon2-cffi dependency — weigh against the one-file/minimal-deps goal.
  **Layman:** Upgrade the password-scrambling to a newer, tougher method, converting old vaults automatically.
  Kind: security.
  Source: in-session-2026-07-04.
  Progress (2026-09-02): review-contract loop 2 on vault-format-and-crypto.md
  surfaced two decisions this item must settle, and deliberately did NOT settle
  them in the spec -- they are design choices, not corrections.

  1. The successor magic's SHAPE. INV-5 requires a new magic but pins nothing. Two
     implementers picking `ARG1` and `VLT2` produce headers today's loader cannot
     tell apart from garbage.
  2. What a build PREDATING the new format does on meeting one. INV-2 currently
     raises "Not a valid vault file", so a vault written by a newer Rolodex is
     reported as not a vault at all -- the same class of misreport INV-2 and
     INV-12 each spend a sentence forbidding. A recognisable family (a shared
     prefix with a version digit, say) would let the old loader raise INV-12's
     "upgrade Rolodex" error instead.

  INV-2 was amended in that loop to reject "a magic it does not recognise" rather
  than "not VLT1", so a successor joins the recognised set instead of being
  rejected by the invariant that mandates it. The shape itself remains open.

  Also noted, not filed: this item's Scope line says "bump the format version",
  where INV-5 requires a NEW MAGIC. The `version` field lives inside the encrypted
  JSON, so it cannot be read before choosing a KDF. Two lanes raised it
  independently; the spec is the correct side.
  Decided (user, 2026-10-19): convert a vault to Argon2id right after a
  successful unlock; builds 1.6 and older failing to open a converted
  vault is acceptable; ship in 1.7.0. No new dependency: cryptography
  >=44 ships Argon2id (installed here: 47.0.0).
  Gate (2026-10-19): review-contract on vault-format-and-crypto.md,
  genre spec, cap 2 reached, calm. Loop-log rows 3 and 4. Fixed: INV-25
  names _read_vault and its current flag; the forward-clause search in
  the opening paragraph; master-password.md INV-7a excepts
  VaultTooNewError; import-export-backup.md INV-13 drops "its own salt".
  Filed: ROLO-0098 (fingerprint taken after the unlock read). The spec
  is ready to build from; the last loop's one fix was read by no lane,
  so implementation is its next reviewer.
  Decided (user, 2026-10-19, superseding "ship in 1.7.0"): the release is
  2.0.0, because docs/versioning-standards.md calls a magic/KDF change
  that old builds cannot open MAJOR. The release planned as 1.7.0 is now
  2.0.0. CHANGELOG still owes a plain-words line: once 2.0.0 opens a
  vault, 1.6 and older cannot.
  Build from docs/specs/vault-format-and-crypto.md INV-20 to INV-26 (gate
  closed at its cap, 2026-10-19; loop-log rows 3-4). Its opening
  paragraph gives the search for every forward clause. Not yet written:
  any code. Docs to move WITH the code (they describe VLT1/PBKDF2 today):
  project CLAUDE.md (Encryption layer, "Never derive the key on a save
  path"), SECURITY.md, DESIGN.md, README.md (PBKDF2 sentence),
  docs/security-standards.md rule 4, docs/specs/master-password.md INV-6,
  docs/coding-standards.md ("600k-iteration derive"). Once built, delete
  the spec's "INV-20 to INV-26 are forward" paragraph.
  Shipped (2026-11-05): VLT2 + Argon2id per vault-format-and-crypto.md
  INV-20 to INV-26. unlock_vault upgrades a stale vault right after
  unlock; VaultTooNewError hides the unlock screen's recovery options.
  Tests: tests/test_vault_format.py and two in tests/test_widgets.py.
  The listed docs moved with the code, and the spec's forward paragraph
  is deleted. Suite time rose from about 7 s to about 34 s, because
  every test vault now derives a real 256 MiB Argon2id key.

- ✅ [ROLO-0097] **Hide fields labelled as a seed phrase by default.**
  Why: SENSITIVE_KEYWORDS has no "seed", so a "Seed phrase" or
  "Recovery seed" field is stored non-sensitive and shown in cleartext.
  field_is_sensitive() only rescues a value that parses as a TOTP seed,
  which a wallet's recovery words never do. Checked 2026-10-19:
  field_category("Seed phrase") is now "key" (ROLO-0094) but the field
  is not masked.
  Scope: add "seed" (and weigh "recovery", "mnemonic") to
  SENSITIVE_KEYWORDS; docs/specs/entries-and-fields.md lists the set, so
  the spec line moves with it and rule 14 applies.
  review-contract 2026-10-19 on entries-and-fields.md: capped at
  2 loops, spec ready to implement. Open decision before coding:
  does the new keyword reach fields ALREADY stored with sensitive
  false? migrate_vault only fills a missing flag and the detail view
  reads the stored flag, so changing SENSITIVE_KEYWORDS alone leaves
  an existing "Seed phrase" in cleartext. Re-deriving at render (the
  TOTP precedent, totp-codes.md INV-15/16) would override INV-10's
  user un-tick. Log: docs/reviews/entries-and-fields-loop-log.md.
  Decided (user, 2026-10-19): always hide them. A field whose label
  contains seed or mnemonic is masked at render, as a TOTP field is,
  whatever its stored flag, so fields already in a vault are covered.
  The cost accepted: the Hide box cannot keep such a field visible; the
  reveal button still shows it.
  Shipped 2026-10-19: SENSITIVE_KEYWORDS gains seed and mnemonic;
  ALWAYS_HIDDEN_KEYWORDS makes field_is_sensitive() mask those labels at
  render and the editor store them hidden. Two tests failed before and
  pass after. entries-and-fields.md lost its "lead the code" sentence.
  **Layman:** A field called "Seed phrase" (a crypto wallet's recovery words) shows in plain text unless you tick Hide yourself.
  Kind: security.
  Source: in-session-2026-10-19 (found while shipping ROLO-0094).

- ✅ [ROLO-0098] **Take the vault fingerprint when unlock reads the file, not when the window opens.**
  vault-format-and-crypto.md INV-19 says the fingerprint check is what
  covers a vault in a synced folder. But MainWindow.__init__ takes
  the first fingerprint after the unlock thread has read and
  decrypted the file. A change landing between that read and the
  window opening is adopted as the baseline, so the session's first
  save overwrites it silently. That race exists today. ROLO-0005's
  INV-25 rewrite at unlock sits inside the same gap and does not
  change the outcome, but Argon2id (two derivations for a stale
  file) widens the gap.
  Fix direction, for whoever takes it: take the fingerprint before
  the read in the unlock path, hand it to MainWindow, and have the
  INV-25 rewrite skip itself, as it does on an OSError, when the
  file changed in between. This is a design choice the spec leaves
  open; it was filed rather than invented during the review.
  Shipped 2026-11-05: unlock_vault takes the fingerprint before the read
  and returns it; MainWindow starts from it; the INV-25 rewrite is
  skipped when the file changed in between. INV-25 amended.
  **Layman:** If a sync tool changes the vault file in the second or so while Rolodex is unlocking it, Rolodex can later save over that change without warning.
  Kind: review-fix.
  Source: review-contract 2026-10-19 on vault-format-and-crypto.md (out-of-radius finding, one lane).

## Unscheduled

Wanted work not yet promised to any release.

- ✅ [ROLO-0036] **Nothing here says how we would know Rolodex works, outside security.**
  Diagnosed 2026-08-14 by `adopt-project`, run from ~/.claude. Two cold
  readers, five documents each, plus a second pass. No source was read
  and no test was run -- this is not an audit and says nothing about
  code quality.

  **Verdict: state 1**, on ~/.claude/workflow.md's five states. That is
  the discovery state, and it holds however much code exists.

  What the reading found:

  - **What it is for: YES**, stated and quotable, non-goals included.
  - **How we would know it works: NO** -- for one half of the purpose.

  `SECURITY.md`'s threat model **does** state judgeable outcomes, and the
  reader was right to count them. But they cover security alone, and the
  stated purpose begins *"A safe, **simple** place..."*. There is no
  criterion for usability, speed or durability anywhere.

  The seven specs do not fill the gap. They are explicitly *"retroactive
  ... extracted from the shipped code"*, so every invariant in them
  describes what **was built** rather than what would count as **working**.
  A spec written backwards from the code cannot fail.

  **What would close this.** Success criteria for the "simple" half --
  what a first-time user must be able to do, and how fast. Discovery is
  a conversation, not a writing task, so this is not a doc someone
  drafts alone.

  Recorded rather than acted on: the diagnosis was produced elsewhere,
  and what to do about it is this project's call.
  Timing decided with the user 2026-09-21: have this conversation AFTER the
  current batch of accessibility/UX features (ROLO-0017, 0015, 0024, 0025,
  0012) and the release that follows them. It is not blocking that work.
  The user's words for the choice were "after this batch of features" over
  "now, before any more features" and "skip it" — so it is deferred, not
  declined, and a future session should not re-ask which.
  Closed 2026-11-11. The user agreed the "simple" criterion: DESIGN.md
  "Signs it is working", label SIMPLE-1 (a first-time user, with no
  help, creates a vault, adds an entry, finds it with search and copies
  its password within five minutes). The security half stays judged by
  SECURITY.md's threat model.
  **Layman:** The security side has real, judgeable goals. The "simple to use" half of the promise has none, so nothing can tell us whether we delivered it.
  Kind: doc.
  Source: adopt-project-run-2026-08-14 (from ~/.claude).

- ✅ [ROLO-0042] **Extend in-app auto-update to Windows.**
  Deferred from ROLO-0037 (its scope decision S4), and refused up front rather
  than half-working: PLATFORM_ASSETS has no win32 entry, so is_update_supported()
  is False there and no offer is made.

  Windows needs a materially different mechanism. os.replace cannot swap a
  running, locked .exe, and the relaunch goes through /bin/sh, which Windows does
  not have. finbreak solved the same problem with a detached PowerShell helper
  that polls until the image is free, then moves the new binary in and restarts it
  -- see docs/specs/FIBR-0131.md at /mnt/Games/Scripts/Linux/finbreak.

  It also cannot be tested from this machine at all, so the swap and relaunch are
  empirical-only: they need a real two-cycle run on Windows against two signed
  releases. Specify it separately rather than folding it into ROLO-0037's spec.
  2026-11-11: spec drafted at
  docs/specs/ROLO-0042-windows-auto-update.md, not yet reviewed.
  review-contract runs before any build. Open question Q1 for the user:
  may the live test publish throwaway signed test releases on a new
  PUBLIC repo milnet01/rolodex-update-test, deleted after each run? The
  user said (2026-11-11) never to ask them to run anything on the
  Windows PC: an agent drives `ssh wintest` itself (know_how topic
  windows-test-machine). The draft says GLib may put Windows data in
  %LOCALAPPDATA%, not the %APPDATA% the README claims; this is
  unverified.
  2026-11-11: review-contract gate run on
  docs/specs/ROLO-0042-windows-auto-update.md. Two loops (the cap for a
  spec): 9 verified, 9 fixed, nothing deferred. Spec now accepted
  (2026-11-11); implementation is its next reader. Q1 (a public
  test-release repository) is still open with the user. Loop log:
  docs/reviews/ROLO-0042-windows-auto-update-loop-log.md.
  2026-11-11 (user): Q1 approved: the live test may publish throwaway
  signed releases on a new public repo milnet01/rolodex-update-test (not
  yet created). Also accepted: a hand-made frozen build on a machine
  with no listed asset fails --selftest. Spec is accepted and ready to
  build.
  2026-11-11: built. (win32, AMD64) row; a PowerShell helper waits
  on the .exe image path (60 s clock cap), re-hashes the staged bytes,
  swaps by two renames and relaunches. Frozen --selftest now fails with
  no asset row. Test builds via scripts/make-update-test-source.py and
  update-test-build.yml. Verified on the Windows test PC over ssh, with
  nobody at either machine: helper probe H1-H5 PASS, and
  scripts/wintest-update-e2e.sh PASS cycle 1 and PASS cycle 2 (twice).
  Found and fixed on the way: a poll-count cap that ran past 75 s (H2),
  a base64 dispatch input that made GitHub fail every run at startup
  (now hex), and a cmd if-chain that skipped the LOCALAPPDATA guard.
  Windows data folder is %LOCALAPPDATA%\Rolodex (README corrected).
  Feed repo milnet01/rolodex-update-test created, left empty.
  **Layman:** Windows users can't yet update from inside the app; the swap has to work differently there.
  Kind: feature.
  Source: in-session-2026-08-27.

- ✅ [ROLO-0010] **Package Rolodex as a Flatpak.**
  Why: today users must hand-install GTK4, libadwaita, and cryptography and edit the .desktop file.
  Scope: a Flatpak manifest (GNOME runtime) bundling the cryptography wheel, a proper desktop file and icon install, and filesystem access scoped to where the vault lives.
  Done 2026-11-11, self-hosted (Flathub refuses AI-assisted apps).
  packaging/flatpak/ holds the manifest, desktop file, icon and
  build.sh; build.yml's flatpak job attaches rolodex.flatpak to each
  release. Bundles wl-clipboard and xsel, which copy_to_clipboard needs
  and the GNOME runtime lacks. Verified locally: bundle built,
  installed, vault round-trip and GUI launch inside the sandbox, then
  uninstalled. The README download row lands with the next release, when
  the file exists.
  2026-11-11: the CI `flatpak` job is NOT yet verified. Manual run
  43055277650 failed before any build step: the runner could not resolve
  security.ubuntu.com during apt-get, and the Linux leg failed the same
  way (macOS and Windows passed). Rerun with `gh workflow run "Build
  binaries" --ref main` before the next release tag, and watch whether
  the cold GNOME SDK download fits the job's 30-minute limit.
  2026-11-11: CI flatpak job verified. Run 43079351316 passed all four
  legs; the flatpak job took about 90 s and uploaded rolodex.flatpak.
  2026-11-11: manual "Build binaries" run 43099028783 at commit
  b47cdf2 passed every leg, including the
  `rolodex.flatpak` job; Sign + publish skipped (no tag). A second green
  run of the CI flatpak job.
  **Layman:** A one-click install that bundles the app and its dependencies for any Linux distro.
  Kind: package.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0027] **Ship AppStream metainfo so the app appears properly in software centers.**
  Why: a com.rolodex.Contacts.metainfo.xml is needed for GNOME Software / KDE Discover listings and pairs with the Flatpak (ROLO-0010).
  Scope: author the AppStream metainfo XML with summary, description, categories, and screenshots, and mirror release notes from CHANGELOG.md into its <releases> block (per documentation standards).
  Done 2026-11-11: packaging/com.rolodex.Contacts.metainfo.xml,
  appstreamcli validate passes. tests/test_packaging.py keeps its
  releases in step with CHANGELOG.md.
  **Layman:** Make the app show up nicely (name, screenshots, description) in Linux app stores.
  Kind: package.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0028] **Externalize UI strings for translation (gettext/i18n).**
  Why: all UI text is hardcoded English; internationalization widens reach and is expected of a desktop app.
  Scope: wrap user-facing strings in gettext _(), add a translation template (.pot) and a build step, and document the workflow. Touches every UI string — do it as one deliberate pass.
  Re-requested by the user 2026-09-18: "add other language support to
  the app." Confirms this item is wanted, not a nice-to-have left for
  its own sake. Which languages are wanted first is still to be settled
  with the user.
  Languages decided 2026-09-21 (user): the plumbing first, then
  German, French and Spanish; then Chinese and Japanese; then the RTL
  languages, Hebrew and Arabic. RTL is not just a catalogue — it needs the
  layout mirrored (Gtk.Widget direction, start/end margins rather than
  left/right, and the CSS border-left field cues become border-inline-start).
  Treat RTL as its own unit of work, not as two more catalogues.
  2026-11-11: plumbing done but NOT merged. Commit d787f4c on branch
  worktree-agent-ae0c16ba197240044 (worktree
  .claude/worktrees/agent-ae0c16ba197240044): gettext setup in the pure
  layer, every UI string wrapped, tests/conftest.py forces LANGUAGE=en,
  scripts/update-translations.sh, po/rolodex.pot. Its author reported
  398 tests passed and ruff clean; nobody else has read the diff yet.
  Next: read that diff, merge to main, then German/French/Spanish .po
  files, ship locale/ in packaging/rolodex.spec and the Flatpak
  manifest, and add tests that each .po covers the .pot and its .mo is
  current. Agent-reported English change: Password Health with one
  password now reads "The 1 password looks strong."
  2026-11-11: plumbing merged (79fa785) after a cold read found no
  defects. German, French and Spanish shipped in 808d09d: po/*.po,
  compiled locale/, both installers carry locale/ (checked in a local
  PyInstaller build and a local Flatpak build),
  tests/test_translations.py guards template, coverage, placeholders and
  .mo freshness. Workflow in CONTRIBUTING.md § Translations. Next:
  Chinese and Japanese; then RTL (Hebrew, Arabic) as its own unit.
  Unchecked: a German UI screenshot of the running app.
  Closed 2026-11-18 at the 2.1.0 release (user decision): this item
  covers the gettext plumbing plus German, French and Spanish. Chinese
  and Japanese moved to ROLO-0100; right-to-left (Hebrew, Arabic) to
  ROLO-0101.
  **Layman:** Prepare the app so it can be translated into other languages.
  Kind: accessibility.
  Source: in-session-2026-07-04.

- 🚫 [ROLO-0090] **CI-local.sh skips the mypy step that ci.yml runs.**
  ci.yml runs `mypy rolodex.py` between ruff and pytest (ROLO-0052).
  CI-local.sh runs ruff, pytest and the Linux build only, so the
  pre-push gate is green for a type error GitHub will fail on. CLAUDE.md
  says the two are kept in lockstep. Found while cutting 1.6.0; mypy was
  run by hand for that release and passed. Add the step to CI-local.sh.
  Dropped 2026-09-24: filed in error. CI-local.sh already runs `mypy
  rolodex.py` in step 1, beside ruff. The search that suggested otherwise
  was cut short by `| head` before it reached that line. The one real gap
  was the header comment, which listed ruff but not mypy. That is fixed in
  the same commit as this drop.
  **Layman:** The local pre-push check can pass code that GitHub's check then rejects for a type error.
  Kind: fix.
  Source: in-session-2026-09-24 (cut-release 1.6.0).

- ✅ [ROLO-0099] **Forget a noted click that never activated its row.**
  _note_click records the row and modifiers on every press, but only
  _apply_click_selection clears _pending_click. A press that is dragged
  off the row never activates it, so the note survives. A later Enter on
  that same row then reads the old Ctrl or Shift state instead of acting
  as a plain activation. Fix: clear the note on the gesture's release or
  cancel, or when the selection changes for another reason.
  Shipped 2026-11-05: the capture gesture's "stopped" signal clears
  _pending_click. On Xvfb with xdotool, a drag past the threshold
  emits "stopped" before the release and the row never activates;
  a normal click emits it only after activation.
  **Layman:** After you press on an entry and drag off it, a later Enter on that entry can still act as if Ctrl or Shift were held.
  Kind: fix.
  Source: pr-1-review-2026-10-29.
  Lanes: gui.

- ✅ [ROLO-0100] **Translate Rolodex into Chinese and Japanese.**
  Why: the user's language order (2026-09-21) puts Chinese and Japanese
  next after German, French and Spanish, which shipped in 2.1.0 under
  ROLO-0028.
  Scope: po/zh_CN.po (or zh_Hans) and po/ja.po from po/rolodex.pot via
  scripts/update-translations.sh; compiled locale/; tests in
  tests/test_translations.py already cover any new .po. Workflow:
  CONTRIBUTING.md § Translations. Check the fonts render CJK in the
  Flatpak and the frozen builds.
  Shipped in 8540b55, unreleased (CHANGELOG Unreleased). po/zh_CN.po
  and po/ja.po; tests now read nplurals from each header. Also
  fixed: a macOS language with a script subtag (zh-Hans_CN) fell
  to English; _without_script() strips it. CJK rendering checked
  2026-11-18 from source, the frozen Linux binary and the Flatpak
  via flatpak run (fonts come from the host, /run/host/fonts).
  Unchecked: Windows and macOS builds; a native speaker's read.
  **Layman:** Add Chinese and Japanese to the languages Rolodex speaks.
  Kind: accessibility.
  Source: user-decision-2026-11-18 (split from ROLO-0028 at the 2.1.0 release).
  Splits-from: ROLO-0028.

- ✅ [ROLO-0101] **Support right-to-left languages: Hebrew and Arabic.**
  Why: last in the user's language order (2026-09-21). Not just two
  catalogues: the layout must mirror.
  Scope: Gtk.Widget direction, start/end margins rather than left/right,
  and each one-sided CSS border gets a :dir(rtl) twin (GTK's CSS has
  no border-inline-start). Then
  po/he.po and po/ar.po. Treat it as its own unit of work.
  Shipped in 1290793, unreleased (CHANGELOG Unreleased). po/he.po
  and po/ar.po (six Arabic plural forms). The direction follows the
  catalog shown (catalog_is_rtl), set in do_startup, so Windows and
  macOS mirror too. Also fixed: a right-to-left paragraph reversed
  digit groups, so a 2FA code "123 456" read "456 123";
  keep_digit_order() lays values, the live code and the editor's
  value box out left to right. Checked 2026-11-18 from source with
  Hebrew screenshots, dark and high-contrast. Unchecked: Windows and
  macOS builds; a native speaker's read; other text boxes holding
  numbers (search, the password generator's length).
  **Layman:** Add Hebrew and Arabic, with the window laid out right to left.
  Kind: accessibility.
  Source: user-decision-2026-11-18 (split from ROLO-0028 at the 2.1.0 release).
  Splits-from: ROLO-0028.

- ✅ [ROLO-0102] **Find a way for KDE Discover to list and update Rolodex without Flathub.**
  Discover searches only the sources configured on a machine. Rolodex
  ships as a single-file bundle (`rolodex.flatpak`, built by
  `packaging/flatpak/build.sh`) attached to each GitHub release, and
  Flathub is ruled out (it refuses AI-assisted apps). A search for
  "rolodex" in Discover finds nothing (user, 2026-11-18).

  Investigate:
  - A self-hosted Flatpak repository (for example on GitHub Pages),
    signed with a GPG key, plus a `.flatpakrepo` file the user adds
    once. Cost of hosting, signing and publishing it from CI.
  - Whether `build-bundle --repo-url` lets an installed bundle take
    updates through Discover.
  - How this sits beside the app's own signed updater: one update path
    per install, not two.
  - Any other route Discover searches (a distro package, an OBS repo).

  Done when: a written recommendation with its cost, and a follow-up
  item to build it if the user agrees.
  Done 2026-11-18. Recommendation: a signed Flatpak repository on
  GitHub Pages; the user agreed, follow-up ROLO-0103.

  Measured in a sandbox (FLATPAK_USER_DIR, local HTTP, throwaway GPG key):
  - Discover 6.8.3 search lists Rolodex from an added repository.
  - `flatpak update` pulls a new signed build from the repository, and
    also into a bundle install built with `--repo-url --gpg-keys`.
  - Today's bundle has no `--repo-url`, so its `contacts-origin` remote
    is empty: Flatpak installs never update. Discover never lists
    no-enumerate remotes, so a bundle alone is never searchable.
  - The repository is about 10 MB per release; GitHub Pages allows 1 GB.
  Not proven: Discover's Updates page (it never finished loading in the
  sandbox) and the search icon (the listing carries it; Discover showed
  a placeholder).
  Discover has no single-file-binary backend, so the PyInstaller Linux
  download can never be listed there.
  **Layman:** Searching for Rolodex in KDE Discover finds nothing today; work out how to make it show up and update there without using Flathub.
  Kind: investigate.
  Source: user-request-2026-11-18.

- 💭 [ROLO-0103] **Publish a signed Flatpak repository on GitHub Pages so Discover lists Rolodex and Flatpak installs update.**
  Design from ROLO-0102's sandbox test (method:
  `know_how` topic `flatpak-sandboxed-testing`).

  - A GPG key for the repository, made once. Private half only as a
    `release`-environment secret plus the maintainer's backup; losing it
    means every Flatpak user re-adds the source by hand.
  - `build.yml`: on a release tag, export the build into the repository
    on GitHub Pages, signed (`build-update-repo --gpg-sign
    --generate-static-deltas --prune`), keeping the previous history so
    installed copies can update. The `flatpak` job stays secret-free.
  - `packaging/flatpak/build.sh`: `build-bundle --repo-url=<pages
    repo> --gpg-keys=<public key>`, so a bundle install updates from it.
  - Publish `rolodex.flatpakrepo` (and a `.flatpakref` with
    `RuntimeRepo=` Flathub) and link it from the README; tell the
    website session.
  - Keep one update path per install: the Flatpak never offers the
    in-app updater (`FLATPAK_ID` already gates it).

  Done when: on the first release after this lands, Discover on this
  machine finds Rolodex in search after the source is added, shows its
  icon, and lists a Rolodex update in the Updates page. The sandbox could
  not prove the Updates page or the icon.
  Parked 2026-11-18: the user wants Tinbox found in Discover with no
  source added by hand, so chose openSUSE's main repository (ROLO-0107
  to ROLO-0109) over this one-click link. Flathub is out: its team told
  the user it is not interested in AI-assisted apps.
  **Layman:** Rolodex shows up in KDE Discover after one click on an "Add to Discover" link, and the .flatpak download keeps itself up to date.
  Kind: package.
  Source: user-request-2026-11-18.
  Blocked-by: ROLO-0104, ROLO-0106.

- ✅ [ROLO-0104] **Check whether the name "Rolodex" and the app ID com.rolodex.Contacts are safe to keep.**
  Raised while checking store rules for ROLO-0102: Flathub's
  requirements forbid names that violate trademarks, and an app ID
  must use a domain its author controls (`com.rolodex` implies
  rolodex.com). Flathub itself stays out (user, reconfirmed 2026-11-18),
  but distros and other channels may object to the name too.

  Investigate:
  - Who holds the "Rolodex" trademark today, in which classes, and
    whether software is covered.
  - What a rename touches: app name, Flatpak app ID (a new ID is a new
    app, so the data folder under ~/.var/app moves), the GitHub
    repository, release asset names the updater matches exactly
    (PLATFORM_ASSETS), the website.
  - Candidate names, checked for clashes.

  Done when: a written recommendation (keep, or rename with a migration
  plan) for the user to decide. Do this before ROLO-0103 publishes the
  app ID to users, since changing it later strands their installs.
  Recommendation written 2026-11-18: docs/name-and-app-id.md. Change the
  app ID to io.github.milnet01.<Name> before ROLO-0103 whatever the
  name; rename in the same release. The user decides.
  **Layman:** "Rolodex" is a brand name for card files; find out whether using it for a free app is a risk, and what renaming would cost existing users.
  Kind: investigate.
  Source: user-request-2026-11-18.

- ✅ [ROLO-0105] **Clear the name "Tinbox" before adopting it.**
  User chose on 2026-11-18 to rename and take a new app ID
  (docs/name-and-app-id.md § Recommendation), with Tinbox as the
  candidate. Search the trademark registers (USPTO, EUIPO, South Africa's
  CIPC, WIPO), GitHub, Flathub and distro package lists for it.

  Done when: the findings are added to docs/name-and-app-id.md and the
  user confirms Tinbox or picks another name.
  User adopted Tinbox on 2026-11-18 after the web checks in
  docs/name-and-app-id.md § Tinbox; the official registers stay
  unsearched.
  **Layman:** Make sure nobody else already owns or uses the name Tinbox for software.
  Kind: investigate.
  Source: user-decision-2026-11-18.

- ✅ [ROLO-0106] **Rename Rolodex to Tinbox and change its app ID to io.github.milnet01.Tinbox in one release.**
  Plan: docs/name-and-app-id.md § What a change touches and
  § Recommendation step 3. Keep the internal names that section lists, so
  no user data moves. Publish each binary and its .sig under both old
  and new asset names for a transition period, and test the updater
  against the renamed repository's redirect before release.
  Also call GLib.set_prgname(APP_ID) before the first window maps. On
  KDE Wayland the window's app_id is "python3.13" today, so Perch and
  KWin key its saved size under a name every Python app shares (Perch,
  2026-11-21).
  write-spec (2026-12-04): no new spec. The updater contract is
  ROLO-0037's, so its clauses (D2 asset table, the repository the check
  calls, the redirect test) are amended in place at
  docs/specs/ROLO-0037-auto-update.md; check ROLO-0042 for the Windows
  asset. The rest builds from this body and docs/name-and-app-id.md.
  User decisions 2026-12-04: publish each binary and its .sig under both
  rolodex-* and tinbox-* names for a transition period (length still to
  set), then drop the old names; no review-contract on the amendment.
  User decisions 2026-12-04: the transition period is 3 releases, then
  the rolodex-* names are dropped. Rename the GitHub repository to
  milnet01/tinbox when the code is ready; release as 2.3.0. Migration
  plan for Rolodex users (user request 2026-12-04) goes into the
  ROLO-0037 spec amendment.
  Shipped in 2.3.0 (2026-12-04). Repository renamed to milnet01/tinbox;
  live redirect checked with the v2.2.0 updater code; Windows e2e PASS
  both cycles.
  **Layman:** Give the app its new name and a proper ID, without anyone losing their vault or their updates.
  Kind: implement.
  Source: user-decision-2026-11-18.
  Blocked-by: ROLO-0105.

- 📋 [ROLO-0107] **Find out what openSUSE requires before Tinbox can enter its main repository.**
  Goal (user, 2026-11-18): install openSUSE, open Discover, search
  "Tinbox", install it, with no source added by hand. Discover reads
  the AppStream catalogue of the main OSS repository
  (/var/cache/swcatalog/xml/download.opensuse.org-oss.xml.gz lists
  KeePassXC, checked 2026-11-18), so the package must reach
  openSUSE:Factory, which feeds Tumbleweed.

  Find out:
  - Whether openSUSE has a rule on AI-written code or packaging, and
    what disclosure it expects. A web search on 2026-11-18 found none.
  - Which devel project to submit to, and its maintainers' rules.
  - What the user must do in person: an openSUSE account, and whose
    name goes on the submit requests.
  - Whether Leap reaches Discover by the same route, or separately.

  Done when: the findings are written up and the user has decided.
  Found 2026-11-18 (web search, list archives not read in full):
  openSUSE has no adopted AI policy. A draft is under debate on the
  project@lists.opensuse.org thread "Discuss openSUSE AI Policy" (since
  August 2026). Most posters keep a human submitter accountable and
  argue for disclosure; some want generated code banned. No vote or
  final text was found. The Factory wiki pages predate the debate and
  say nothing on it. New packages get a full licence and copyright
  review. Asking openSUSE directly before packaging is the cheap test,
  as Flathub's direct answer was.
  2026-11-18: the user will ask openSUSE in person, on the factory
  mailing list, whether an AI-assisted app would be accepted and which
  devel project fits. ROLO-0108 and ROLO-0109 wait for the answer;
  ROLO-0106 (rename) goes ahead meanwhile.
  Waiting-on: user. 2026-12-07: the user's first ask to openSUSE was
  closed almost at once; a second ask is being drafted for the user to
  send.
  2026-12-07: the 2026-11-18 post ("Publishing AI assisted software on
  Discover") was rejected by the factory list moderator, no reason
  given; likely sent unsubscribed. Next: subscribe, resend a technical
  question, and ask factory-owner@lists.opensuse.org why if rejected
  again.
  Correction 2026-12-07: the user is already subscribed, so not being
  subscribed was not the cause. Next: ask
  factory-owner@lists.opensuse.org why the post was rejected before
  resending.
  2026-12-07: the user asked factory-owner@lists.opensuse.org why the
  post was rejected and where to ask instead. Waiting on their reply.
  2026-12-24: the list owners have not replied. A reminder is drafted for
  the user to send. Waiting on their reply.
  **Layman:** Learn openSUSE's rules for adding a new app to its official store, before doing the work.
  Kind: investigate.
  Source: user-request-2026-11-18.

- 📋 [ROLO-0108] **Let Tinbox run when installed system-wide by a distro package.**
  Run from source, APP_DIR is the script's own folder. Installed under
  /usr that folder is read-only, so the vault cannot be saved. A
  distro install needs the user data folder, as frozen and Flatpak
  builds already use, and translations from the system locale folder
  (LOCALE_DIR). It must never offer the in-app updater: the distro
  updates it.

  Done when: a package installed under /usr creates, saves and
  reopens a vault, shows a translated UI, and offers no update.
  **Layman:** Make the app work when openSUSE installs it in the system folders instead of running it from a download.
  Kind: implement.
  Source: user-request-2026-11-18.

- 📋 [ROLO-0109] **Package Tinbox for openSUSE and get it into Tumbleweed's main repository.**
  An RPM spec built on the openSUSE Build Service from the release
  tarball, installing the app, its .desktop file, icon, metainfo
  and translations. Build it in the user's OBS home project first,
  then submit to the devel project and on to openSUSE:Factory, per
  the rules ROLO-0107 finds.

  Done when: on a fresh Tumbleweed install (a virtual machine),
  Discover finds Tinbox by search and installs it, and it opens.
  **Layman:** Tinbox appears in Discover on any openSUSE Tumbleweed computer, ready to install.
  Kind: package.
  Source: user-request-2026-11-18.
  Blocked-by: ROLO-0106, ROLO-0107, ROLO-0108.

- ✅ [ROLO-0110] **Stop publishing the old rolodex-* download names after the third Tinbox release.**
  ROLO-0106 spec D11 (docs/specs/ROLO-0037-auto-update.md): builds up to
  2.2.0 find their update only under rolodex-* names, so build.yml copies
  each binary to its old name for three releases, 2.3.0 first (user,
  2026-12-04). In the release after the third: remove the step "Publish
  each binary under its old rolodex-* name too" from build.yml, withdraw
  INV-16 and its test, and drop the README's note about the old names.
  Done 2026-12-30, on the user's answer that day: 2.3.0 to 2.5.1 carried
  the old names; 2.6.0 is the first release without them.
  **Layman:** After three Tinbox releases, stop putting copies under the old Rolodex download names.
  Kind: release.
  Source: user-decision-2026-12-04.

- ✅ [ROLO-0111] **Retake the README and metainfo screenshots so they show the Tinbox name.**
  Found shipping ROLO-0106: docs/screenshots/*.png predate the rename, so
  their window titles say Rolodex. Retake each with
  scripts/demo-screenshots.py under demoreel shot (CLAUDE.md).
  Resolved (2026-12-07): detail, edit, health, preferences and both
  theme shots retaken; narrow.png kept, since the phone-width entry page
  shows no app name. Added docs/brand/tinbox-logo.svg in place of
  rolodex-logo.svg.
  **Layman:** The pictures of the app still say Rolodex at the top.
  Kind: doc.
  Source: found-2026-12-04-ROLO-0106.

- ✅ [ROLO-0112] **Generate word-based passphrases as well as random passwords.**
  Seen in KeePassXC, Bitwarden and Proton Pass. A bundled word list (EFF
  large list), word count, separator and capitalisation options, chosen
  with `secrets`. No vault change. Build step 2.
  Built 2026-12-09 in e2b7d25; review fixes in f8b5d6d. Unreleased:
  ships with the next version.
  **Layman:** The password generator can also make memorable passwords made of words, like maple-river-cloud-seven.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0113] **Show a live strength meter while a password is typed or generated.**
  Seen in KeePassXC and Proton Pass. Reuses `password_strength()`, which
  today only feeds Password Health. No vault change. Build step 2.
  Built 2026-12-09 in 29ffb29; review fixes in f8b5d6d. Unreleased:
  ships with the next version.
  **Layman:** While you type or generate a password, Tinbox shows Weak, Fair, Good or Strong.
  Kind: ux.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0114] **Flag plain http:// addresses, logins with no 2FA saved, and passwords unchanged for years in Password Health.**
  Seen in 1Password Watchtower and Enpass. Extends the existing report;
  the age check reads `modified`. No vault change. Build step 2.
  Built 2026-12-09 in 656eb1f; review fixes in f8b5d6d. Unreleased:
  ships with the next version.
  **Layman:** Password Health also warns about insecure web addresses, accounts without two-step login, and very old passwords.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0115] **Keep the five newest backup copies automatically on each save.**
  User chose this 2026-12-09, reversing the manual-only backup policy.
  Seen in KeePassXC and Strongbox. Writes through
  `write_private_file()`. The CLAUDE.md line saying the app never writes
  backups automatically changes with it. Build step 2.
  Built 2026-12-09 in 37d08da; review fixes in f8b5d6d. Unreleased:
  ships with the next version.
  **Layman:** Tinbox quietly keeps the last five copies of your vault, so a damaged file can be rolled back.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0116] **Design the version-3 vault layout for pins, recycle bin, history, tags, expiry and attachments.**
  One spec amending docs/specs/vault-format-and-crypto.md's data model,
  with migration from version 2. Expensive to build wrong, so it gets
  review-contract before building (rule 14). Covers ROLO-0014. Build step 3.
  review-contract 2026-12-12: two loops, 10 findings verified and fixed
  (commits 56e0168, 7629c10); calm cap; spec accepted. Loop log:
  docs/reviews/ROLO-0116-vault-v3-layout-loop-log.md. Open for the user:
  should the first v2-to-v3 save keep its v2 copy outside auto_backup's
  five-copy rotation, and stop when that backup fails?
  Built 2026-12-12 (e528019): migrate_vault upgrades every vault to v3,
  with a permanent pre-v3 copy on the first v3 save. The user answered
  the open question on 2026-12-12: keep that copy, and refuse the save
  when it cannot be written (spec § 4.8).
  **Layman:** A written design for the new things the vault file will hold, reviewed before any of it is built.
  Kind: doc.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0117] **Move deleted entries to a recycle bin the user empties.**
  Seen in KeePassXC. Pairs with ROLO-0013's undo. Build step 4.
  Built 2026-12-12 to docs/specs/ROLO-0116-vault-v3-layout.md § 4.4:
  trash_entries, restore_from_trash, purge_trash; delete and Undo go
  through the bin; Recycle bin… lists, restores, deletes for good and
  empties.
  **Layman:** Deleted entries wait in a bin, so a mistake found days later can still be undone.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).
  Blocked-by: ROLO-0116.

- ✅ [ROLO-0118] **Keep earlier values of each entry's fields so a bad edit can be undone.**
  Seen in KeePassXC and Bitwarden. Needs a cap on versions and a
  clear-history action. Build step 4.
  Built 2026-12-22 to docs/specs/ROLO-0116-vault-v3-layout.md § 4.5:
  update_entry keeps ten versions, restore_version and clear_history act
  on them, and Earlier Versions, under an entry, shows, copies, restores
  and clears them. Unreleased: ships with the next version.
  **Layman:** Each entry remembers its old passwords, so you can go back after a bad change.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).
  Blocked-by: ROLO-0116.

- ✅ [ROLO-0119] **Let an entry carry several tags, and filter by tag.**
  Seen in KeePassXC. Categories stay. Build step 4.
  Built 2026-12-23, reviewed and merged 2026-12-24 (470f283).
  **Layman:** An entry can be both Work and Banking, and you can list everything with one tag.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).
  Blocked-by: ROLO-0116.

- ✅ [ROLO-0120] **Give entries an expiry date and warn before it passes.**
  Seen in KeePassXC and 1Password. Build step 4.
  A line above the list, the entry itself and Password Health warn from
  30 days before.
  **Layman:** Tinbox warns you before a card or password runs out.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).
  Blocked-by: ROLO-0116.

- ✅ [ROLO-0121] **Attach files to an entry inside the encrypted vault.**
  Seen in KeePassXC, Bitwarden and Proton Pass. Needs a size cap, since
  every save re-encrypts the whole vault. Build step 4.
  Built 2026-12-30 to docs/specs/ROLO-0116-vault-v3-layout.md § 4.7:
  2 MiB per file, 10 MiB per vault, the bin included.
  **Layman:** Keep recovery-code files or scans with the login they belong to, encrypted.
  Kind: feature.
  Source: user-request-2026-12-09 (password-manager feature survey).
  Blocked-by: ROLO-0116.

- ✅ [ROLO-0122] **Export to a file protected by its own password.**
  Seen in Bitwarden. Same Argon2id and Fernet path as the vault. Build step 5.
  An ordinary vault file under its own password. Leaves out earlier
  versions and the bin.
  **Layman:** Exports can be locked with a password instead of saved as plain text.
  Kind: security.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0123] **Ask for the master password again before revealing, copying or exporting secrets.**
  Seen in Bitwarden. Optional, off by default. Build step 5.
  Off by default. A typed password counts for two minutes; the current
  2FA code is not covered, as it is in view anyway.
  **Layman:** Someone at your unlocked computer cannot read your passwords without typing the master password.
  Kind: security.
  Source: user-request-2026-12-09 (password-manager feature survey).

- 📋 [ROLO-0124] **Optionally require a key file alongside the master password to unlock.**
  Seen in KeePassXC. Changes the on-disk format, so it needs its own
  spec and review-contract before building. Losing the file locks the
  vault, so the app must say so plainly. Build step 6.
  **Layman:** You can make the vault need a file, for example on a USB stick, as well as your password.
  Kind: security.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0125] **Check passwords against a downloaded list of leaked passwords, offline.**
  Seen in KeePassXC (`keepassxc-cli analyze -H`). The user downloads the
  Have I Been Pwned hash file (tens of GB); the check runs on a
  background thread with progress. Build step 6.
  **Layman:** Tinbox can tell you if a password appears in known leaks, without sending anything online.
  Kind: security.
  Source: user-request-2026-12-09 (password-manager feature survey).

- ✅ [ROLO-0126] **Keep copied passwords out of the desktop's clipboard history.**
  copy_to_clipboard runs wl-copy or xclip with no hint that the text is
  secret, so a clipboard manager such as KDE's Klipper can record it, and
  the auto-clear (ROLO-0003) wipes only the live clipboard. KeePassXC
  marks its copies with the x-kde-passwordManagerHint type, which Klipper
  skips. wl-copy has a --sensitive option (seen in 2.3.0's --help); an
  older one may refuse it, so fall back to a plain copy. Find the
  equivalent for xclip, Windows and macOS, and say where there is none.

  Done when: on KDE, a copied password never appears in Klipper's
  history, and an ordinary copy still does.
  Built for wl-copy. Checked 2026-12-22 against the real Klipper history
  on a private display: the copy is absent, an ordinary copy is present.
  xclip, Windows and macOS are a separate item.
  **Layman:** A password you copy no longer stays behind in your desktop's clipboard history after Tinbox wipes it.
  Kind: security.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0127] **Lock the vault when the computer sleeps or its screen locks.**
  Today only the idle timer, Ctrl+L or closing locks it. Other password
  managers offer this. On Linux: logind's PrepareForSleep signal and the
  screen saver's ActiveChanged, over Gio's D-Bus. Find out what Windows
  and macOS offer from Python; a Linux-only first step is fine. Must do
  nothing, quietly, where the signal is missing (the Flatpak sandbox).
  Shipped 2026-12-23 for Linux; contract: docs/specs/auto-lock.md
  INV-16 to INV-20. `idle_lock_seconds` 0 turns it off too.
  **Layman:** Closing the laptop lid or locking the screen locks Tinbox too, instead of waiting for its timer.
  Kind: security.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0128] **Show passwords and codes in large type.**
  Seen in 1Password ("Show in Large Type"). A window with the value in
  large, numbered, evenly spaced characters; letters, digits and symbols
  told apart by more than colour. Works for any field and the live 2FA
  code. Closes on lock and drops its text, as HistoryDialog does.
  A button on each value of 1 to 128 characters and on the live 2FA
  code.
  **Layman:** Click a password or code to see it big, one character per box, so it is easy to read or type elsewhere.
  Kind: accessibility.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0129] **Add a text-size setting.**
  KeePassXC added one in 2.7.10. In Preferences beside theme and accent,
  kept in .rolodex.conf. Check the narrow layout (ROLO-0024) and every
  dialog at the largest size.
  Shipped 2026-12-23: Preferences > Appearance. Every dialog and the entry
  page were surveyed at 200% in a 370 px and a 1280 px window, in English
  and German, and Arabic at 1280 px; what was cut off was fixed.
  **Layman:** Make all of Tinbox's text bigger without changing the rest of the desktop.
  Kind: accessibility.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0130] **Put the auto-lock and clipboard-clear times in Preferences.**
  Both exist only as idle_lock_seconds and clipboard_clear_seconds in
  .rolodex.conf. Amends auto-lock.md INV-1, which says there is no
  preferences UI. Offer sensible choices, "Never" included, and apply a
  change at once.
  Shipped 2026-12-23: Preferences > Security. Contracts: docs/specs/auto-lock.md
  INV-1 and INV-3, docs/specs/clipboard-auto-clear.md INV-1. A clipboard time
  applies from the next copy.
  **Layman:** Choose how soon Tinbox locks, and how soon it wipes a copied password, without editing a settings file.
  Kind: ux.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0131] **Open an entry's web address in the browser.**
  KeePassXC and Secrets have it. A button beside url fields, plus a
  shortcut. Only http:// and https:// may open: a vault or an imported
  file can hold any scheme, and handing those to the desktop could start
  another program. Tinbox itself still makes no network request.
  The button and Ctrl+O. A hidden field never opens. Not tried: opening a
  real browser from the Windows, macOS and Flatpak builds.
  **Layman:** Click a button beside a web address to open that site.
  Kind: feature.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0132] **Add shortcuts for copying the username, the 2FA code and the web address, and for editing.**
  Today only the password has one (Ctrl+Shift+C). KeePassXC has one for
  each. Add them to ShortcutsDialog. Avoid Ctrl+C, which copies selected
  text.
  Ctrl+B username, Ctrl+T 2FA code, Ctrl+U web address, Ctrl+E edit.
  **Layman:** Do the common things from the keyboard: copy a username or code, or start editing.
  Kind: ux.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0133] **Duplicate an entry.**
  KeePassXC (Clone Entry) and Secrets have it. On the entry's right-click
  menu. The copy gets a new id, a name that says it is a copy, fresh
  created and modified stamps, and no history (ROLO-0118).
  Right-click menu and Ctrl+D.
  **Layman:** Make a copy of an entry and change only what differs.
  Kind: feature.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0134] **Start a new entry from a template.**
  Proton Pass and Enpass offer these. Today every new entry starts with
  Username and Password. A template only fills in field labels and their
  Hide setting, so the vault layout does not change. Keep the list short
  and Login the default.
  Login, Payment card, Wi-Fi, Bank account, ID document.
  **Layman:** Pick Login, Card, Wi-Fi, Bank account or ID document, and the right boxes are already there.
  Kind: feature.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0135] **Make a printable emergency sheet.**
  Seen in 1Password (Emergency Kit). A forgotten master password cannot be
  recovered, so this is the safety net. It says where the vault and its
  backups are and how to open them, with a blank line to write the master
  password by hand. Tinbox must never fill that line in or save it.
  Mention a key file if ROLO-0124 ships.
  Built as a web page the browser prints: printing from GTK needs
  pycairo, which the packaged builds may not carry.
  **Layman:** Print a page that tells you, or someone you trust, how to open your vault if you cannot.
  Kind: feature.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0136] **Check that a backup opens, without restoring it.**
  Our own idea. The only test today is a restore, which replaces the live
  vault. Reuse the restore path's decrypt and migrate steps, on a
  background thread, and report the date and entry count. Never writes.
  Check a backup... in the menu.
  **Layman:** Test a backup with its password and see how many entries it holds. Your vault is not touched.
  Kind: feature.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0137] **Offer to delete the unencrypted file after an import.**
  Our own idea. A CSV exported from a browser holds every password in
  plain text, and the import says nothing about it. After a successful
  import and save, name the file and offer to delete it, never without
  asking. Say honestly that deleting does not scrub the disk. The two
  plaintext exports deserve the same reminder.
  Offered after an import that saved. Not tried: deleting from inside a
  Flatpak, where the file is reached through a portal.
  **Layman:** After importing passwords from another app, Tinbox reminds you to delete the unprotected file they came from.
  Kind: security.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0138] **Show a field as a QR code for a phone to scan.**
  KeePassXC shows a 2FA seed this way and 1Password does Wi-Fi. Two uses:
  joining Wi-Fi, and moving a 2FA seed to a phone. Needs a QR generator:
  choose between a small pure-Python package and our own code, by
  docs/dependency-management-standards.md. Hidden until asked for, as the
  seed itself is.
  Built 2026-12-24 (6deeb25) with a generator of our own. Checked against the
  qrcode library over all 20 versions; not yet scanned with a real phone.
  **Layman:** Show your Wi-Fi password or a 2FA setup code as a square a phone can scan.
  Kind: feature.
  Source: user-request-2026-12-22 (second feature survey).

- 🚫 [ROLO-0139] **Add a 2FA code by reading its QR image.**
  1Password scans them. Decoding needs a compiled library (zxing-cpp has
  Python wheels) in every build, which weighs against "trivially
  auditable" in DESIGN.md. Dropped 2026-12-22, the user leaving
  the choice to Claude: pasting the key does the same job, and it is not
  worth a compiled image decoder in the app that holds the passwords.
  **Layman:** Set up a sign-in code from a picture of the site's QR code instead of typing the long key.
  Kind: research.
  Source: user-request-2026-12-22 (second feature survey).

- 🚫 [ROLO-0140] **Unlock again with a fingerprint or the computer's own password.**
  Secrets has quick unlock and fingerprint support; KeePassXC 2.8 added
  Polkit on Linux. The cost: the vault key must stay in memory while
  locked, which breaks today's promise that a lock forgets it. Dropped
  2026-12-22, the user leaving the choice to Claude: that promise matters
  more than the time saved. A longer auto-lock time (ROLO-0130) eases the
  retyping.
  **Layman:** After the first unlock, reopen Tinbox with your fingerprint instead of the long master password.
  Kind: research.
  Source: user-request-2026-12-22 (second feature survey).

- 📋 [ROLO-0141] **Merge entries from another copy of the vault.**
  KeePassXC merges databases. Today a vault changed elsewhere offers
  Reload or Overwrite, and either loses one side's changes. Sync is a
  non-goal in DESIGN.md; this would be a one-off merge the user starts.
  Expensive to get wrong, so it needs a spec first. History (ROLO-0118)
  could hold the losing side of a conflict. Planned 2026-12-22, the user
  leaving the choice to Claude: "hard to lose data" is a DESIGN.md goal,
  and both choices offered today lose some.
  **Layman:** If you changed the vault on two computers, combine both sets of changes instead of losing one.
  Kind: feature.
  Source: user-request-2026-12-22 (second feature survey).

- ✅ [ROLO-0142] **A copy on Linux is reported as failed, so the password is never wiped.**
  copy_to_clipboard captured the output of wl-copy and xclip. Both leave a
  process behind that keeps the captured stderr open, so subprocess.run
  waited out its five-second timeout and the copy was reported as failed.
  No wipe was then armed, nor done on lock. Measured with wl-clipboard
  2.3.0 and xclip 0.13; the same call is in every tag from v1.1.0 to
  v2.3.0. Fixed by discarding the output.
  **Layman:** On Linux, Tinbox said a copy had failed when it had worked, and then left the password on the clipboard.
  Kind: fix.
  Source: session-2026-12-22 (found while building ROLO-0126).

- ✅ [ROLO-0143] **Keep copied passwords out of clipboard history on Windows, macOS and X11.**
  ROLO-0126 covers wl-copy only. clip.exe, pbcopy, xclip and xsel are run
  with no mark, and the wipe does not reach a history. Check first, from
  their own documentation, which clipboard formats Windows clipboard
  history and macOS clipboard managers honour, and whether an X11 copy can
  offer the KDE hint beside the text. Where there is no way, say so in
  SECURITY.md.

  Done when: on Windows, a copied password does not appear in the Win+V
  history, and each other platform is either covered or named as not.
  Built 2026-12-23; contract in docs/specs/clipboard-auto-clear.md INV-3,
  INV-5, INV-8 to INV-10 and INV-16. Windows: native clipboard calls with
  the three documented exclusion formats; scripts/wintest-clipboard-probe.sh
  PASS on the Windows test PC, with an ordinary copy present in the history
  and Tinbox's absent. macOS: org.nspasteboard.ConcealedType through
  osascript; checked on a GitHub macOS runner (marked, wiped, accents kept).
  X11 and WSL: not covered, named in SECURITY.md. GTK advertises the KDE
  hint but cannot deliver it, because its name has no slash.
  Found and fixed on the way: Windows never wiped a copied secret, because
  Get-Clipboard adds a line ending and the comparison never matched.
  **Layman:** On Windows, Macs and older Linux desktops, a copied password can still stay in the clipboard history.
  Kind: security.
  Source: session-2026-12-22 (found while building ROLO-0126).

- ✅ [ROLO-0144] **Lock on sleep and on screen lock on Windows and macOS too.**
  ROLO-0127 did Linux only. Find out what each system offers a Python
  GTK app: a Windows session or power notification through ctypes, and
  what macOS allows without a new dependency. Check first whether the
  idle clock already counts sleep there.
  Built 2026-12-24 by asking the system every three seconds, no new dependency.
  Untried: a real sleep or locked screen on Windows, and everything on a Mac
  (the build's self-test makes both calls there).
  **Layman:** On Windows and Macs, closing the lid or locking the screen would lock Tinbox straight away, as on Linux.
  Kind: security.
  Source: in-session-2026-12-23 (ROLO-0127).

- ✅ [ROLO-0145] **A number too big in the settings file stops Tinbox opening.**
  config_int let Infinity raise, and passed on numbers past 32 bits, which
  GTK refuses: the window never opened after unlocking, or a copied password
  was never wiped. Such a number now falls back to the default. Contract:
  docs/specs/auto-lock.md INV-2. Found by the cold review of ROLO-0130.

  Priority: 3 — needs a hand-typed absurd value; no data is lost.
  **Layman:** A mistyped, enormous number in the settings file no longer stops Tinbox opening or leaves a copied password on the clipboard.
  Kind: fix.
  Source: review-code-2026-12-23.

- ✅ [ROLO-0146] **Release 2.5.0.**
  It holds everything under Unreleased in CHANGELOG.md: locking on sleep and screen lock, text size, lock and
  clipboard times, large type, web addresses, shortcuts, duplicating,
  checking a backup, and deleting an imported file.
  Now also holds the restore fix (ROLO-0147): every release since 1.4.0
  cannot restore a backup, which makes this release more urgent.
  It also carries ROLO-0159: no 2.x Linux download starts on Ubuntu
  24.04.
  User decision 2026-12-24: yes, release once the full gate, GitHub's tests
  and all its builds have passed. Attached files (ROLO-0121) come in the
  next release. Nothing waits on the user any more.
  Shipped 2026-12-24 as v2.5.0. The Windows update test passed both
  cycles; all signatures verify; a 2.4.1 copy is offered it.
  **Layman:** Put the finished features in the hands of people who download Tinbox.
  Kind: release.
  Source: session-2026-12-23.

- ✅ [ROLO-0147] **Restoring a backup stops at "Decrypting...".**
  The restore dialog called a method libadwaita does not have, in every
  release since 1.4.0; the old test supplied the method itself. Reproduced
  through the open dialog, then fixed. Enter, refused backups and the old
  vault's values left in the pane are fixed with it.
  **Layman:** Restoring a backup works again.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 1 — the recovery path of an app with no other one.

- ✅ [ROLO-0148] **The wrong password copied or shown.**
  Ctrl+Shift+C copied from an entry a search had hidden, or an empty field.
  Large type mirrored brackets in Hebrew and Arabic windows.
  **Layman:** The copy shortcut and large type always give the password you see.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 1 — a wrong password can be pasted into another site.

- ✅ [ROLO-0149] **An update discards an open editor.**
  The install waits until no dialog is open, and wipes a copied password
  from the clipboard before the restart.
  **Layman:** An update never throws away what you are typing.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 1 — loses typed data.

- ✅ [ROLO-0150] **A CSV with an unclosed quote loses entries in silence.**
  It is now refused with the row's number. A web address that cannot be
  parsed no longer stops a Firefox import.
  **Layman:** A damaged import file is refused instead of partly read.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 1 — the app then offered to delete the file.

- ✅ [ROLO-0151] **Safety copies of the vault lost or hidden.**
  Rotation after a clock change, files the user named, a failed adopt, a
  drive without file locking, and an unreadable backup folder.
  **Layman:** Automatic backups are kept when they should be.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 2 — touches the only copies of the vault.

- ✅ [ROLO-0152] **Gaps in locking and wiping.**
  A still pointer, a value copied twice, an open editor and the category
  Undo each left something behind or held off the lock.
  **Layman:** Locking clears everything it should.
  Kind: security.
  Source: review-code-2026-12-23.
  Priority: 2 — weakens the lock.

- ✅ [ROLO-0153] **Edits that lose data in silence.**
  Values over 65,534 characters, a renamed category and the bin, a category
  named like "(None)", and a settings file that cannot be read.
  **Layman:** An edit no longer loses anything without telling you.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 2 — silent data loss, each in a rare case.

- ✅ [ROLO-0154] **Passwords and 2FA seeds shown in clear.**
  Password labels in the shipped languages, otpauth addresses that make no
  code, padded seeds, and the rating of letters without capitals. Password
  Health no longer rates keys and 2FA seeds.
  **Layman:** Passwords in more languages are hidden by themselves.
  Kind: security.
  Source: review-code-2026-12-23.
  Priority: 2 — secrets on screen.

- ✅ [ROLO-0155] **Updates on a bad connection or from an odd folder.**
  A cut download, a trickling server, a curly quote in the Windows path, an
  unreadable version, and the old build's folders in the environment. The
  curly quote is not yet tried on Windows: add a leg to the helper probe.
  **Layman:** Updates cope with more situations.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 2 — an update that fails closed can still confuse.

- ✅ [ROLO-0156] **Release workflow findings of the code review.**
  A re-run release can stay a draft, the runner versions float, the signing
  job installs without hashes, and two Windows test scripts can pass when
  they should fail. Settle each against today's files, then fix.
  All five settled. The build on the named runners is still to be seen on
  GitHub.
  **Layman:** Make publishing a release more dependable.
  Kind: review-fix.
  Source: review-code-2026-12-23.
  Priority: 2 — a bad release reaches every user.

- ✅ [ROLO-0157] **Medium findings of the code review still open.**
  Backups and exports to a folder with no local path are skipped in
  silence, a failed save still says it worked, long category names widen
  the sidebar, dialog text contrast in the Dark theme, a slow Ctrl-click
  and rows kept after a rebuild (both unconfirmed), clipboard tools in the
  packaged build, a failed window start, and the Windows display language.
  Confirm each before fixing.
  Two did not hold: Dark dialogs have enough contrast (measured on a
  screenshot), and a slow Ctrl-click keeps the selection (simulated).
  **Layman:** Smaller faults found by the review, waiting their turn.
  Kind: review-fix.
  Source: review-code-2026-12-23.
  Priority: 3 — none loses data by itself.

- ✅ [ROLO-0158] **Low findings of the code review.**
  About 70 small ones, some of them documents that no longer match the
  code. Confirm each before fixing.
  Left out, as they cannot be tested here: Ctrl+click as the secondary
  click on a Mac, and non-ASCII text through WSL's clipboard tools.
  Not changed: a forged lock signal on GLib before 2.80.1 can only lock
  the app, and moving the category reorder to the pure layer fixes
  nothing a user sees.
  **Layman:** Small faults and outdated notes found by the review.
  Kind: review-fix.
  Source: review-code-2026-12-23.
  Priority: 4 — each is small.

- ✅ [ROLO-0159] **The Linux download does not start on Ubuntu 24.04.**
  GitHub's ubuntu-latest moved to 26.04, so every binary from 2.0.0 to
  2.4.1 needs glibc 2.43. Seen in a 24.04 container. The runner is named
  now. The fix reaches users only with the next release; a copy that broke
  through an in-app update cannot update itself and needs a new download.
  **Layman:** Tinbox opens again on Ubuntu 24.04 and systems of its age.
  Kind: fix.
  Source: review-code-2026-12-23.
  Priority: 1 — the program does not start at all.

- ✅ [ROLO-0160] **Offer to hide passwords that an older version stored as visible.**
  A field such as "Contraseña" imported before ROLO-0154 is stored with
  `sensitive: false`, which entries-and-fields.md INV-10 treats as the
  user's choice, so it stays visible. Password Health lists such fields
  and offers to hide them; it never hides them by itself.
  Built 2026-12-24 (3f55301).
  **Layman:** If Tinbox once saved a password without hiding it, it will tell you and hide it with one click.
  Kind: security.
  Source: review-2026-12-24.
  Priority: 2 — secrets on screen, for people already using Tinbox in another language.

- ✅ [ROLO-0161] **Small faults the review of 2026-12-24 left open.**
  - On Wayland with xclip but no wl-clipboard, the timed wipe also clears a
    picture copied after the password (clipboard-auto-clear.md INV-9).
  - Large type has no length limit for a long otpauth address
    (entries-and-fields.md INV-25); show only its QR code.
  - An export with its own password that fails after Tinbox was closed is
    never reported.
  - In the Flatpak, Preferences implies a lock on screen lock, which it has
    not (auto-lock.md INV-18).
  Shipped 2026-12-31: all four fixed; closing the window also stops its
  idle clock and drops the open vault.
  **Layman:** Four small rough edges in unusual setups, found by a review.
  Kind: review-fix.
  Source: review-code-2026-12-24.
  Priority: 4 — small faults in rare setups.

- ✅ [ROLO-0162] **Check that the mouse works in Tinbox on Windows.**
  Measured 2026-12-24 on the Windows 10 test PC. A simulated click
  (SetCursorPos, then mouse_event) reaches Tinbox's window, by
  WindowFromPoint, but no button reacts, and GetForegroundWindow
  returns 0 afterwards. The same click works on Firefox. The keyboard
  works in Tinbox. 2.1.0, 2.3.0, 2.4.1 and the 2.5.0 code all do it.
  Not known: whether a real mouse does. One real click settles it. If
  it works, this is the test method and the item closes.
  Resolved (2026-12-30): the mouse works. Measured on the Windows 10 test PC with 2.5.0
  and a made-up vault. Both SendInput clicks (stepped movement, 90 ms press) and the
  older SetCursorPos + mouse_event clicks worked: Create Vault, the show-password eye,
  the close button, list entries, the menu and Add entry. The 2026-12-24 failure did not
  recur and its cause was not found; no code changed.
  **Layman:** On the Windows test PC, simulated mouse clicks do nothing in Tinbox. Check whether a real mouse does the same.
  Kind: investigate.
  Source: session-2026-12-24.
  Priority: 1 — if a real mouse does the same, Tinbox is hard to use on that PC.

- ✅ [ROLO-0163] **Show one title bar on the unlock window, not two.**
  Seen on the Windows 10 test PC with 2.5.0. UnlockDialog put its header bar
  inside the content, so GTK added its own title bar above it.
  Built 2026-12-30. Test: tests/test_widgets.py,
  test_ROLO0163_unlock_window_has_one_title_bar. Seen fixed on
  the same PC the same day, in a test build of e31738e.
  **Layman:** On Windows the unlock window showed the title and its buttons twice. Now it shows them once.
  Kind: fix.
  Source: session-2026-12-30.
  Priority: 4 — cosmetic.

## High priority

- ✅ [ROLO-0001] **Add an automated test suite for the pure-logic layer.**
  Why: there are zero automated tests today, so every change is verified by hand and refactors are risky.
  Scope: pytest over the GTK-free functions — derive_key/save_vault/load_vault round-trip, migrate_vault idempotency, parse_text_file, search_entries, category helpers. No GUI harness needed because the logic layer is already GTK-free.
  **Layman:** Safety net that checks the encryption and data code still works after any change.
  Kind: test.
  Source: in-session-2026-07-04.
  Seeded (2026-07-04): tests/test_vault.py added with round-trip, wrong-password, 0600, migrate-idempotency, and the save-vault write-error regression. Remaining: parse_text_file, search_entries, category helpers, and CI wiring (ROLO-0020).
  Resolved (2026-07-16): broadened the pure-logic suite to cover parse_text_file, search_entries, the category helpers (add/rename/delete + entries_by_category), and the new generate_password(). CI wiring remains tracked separately as ROLO-0020.

- ✅ [ROLO-0002] **Auto-lock the vault on idle and add a manual Lock button.**
  Why: once unlocked, the vault and master password stay in memory indefinitely — a real gap if the user walks away. This is the biggest security improvement available.
  Scope: a configurable idle timeout that returns to UnlockDialog and clears the decrypted vault + password from memory, plus a toolbar Lock action. Interacts with the session lifetime in MainWindow.
  **Layman:** Re-locks the app after a period of inactivity so an unlocked vault can't sit open.
  Kind: security.
  Source: in-session-2026-07-04.
  Resolved (2026-07-16): configurable idle auto-lock (idle_lock_seconds, default 300s; 0 disables) that wipes vault+salt+password from memory and returns to UnlockDialog. Activity tracked via motion + key EventControllers; plus a header Lock button and Ctrl+L accelerator. Smoke-tested end-to-end.

- ✅ [ROLO-0003] **Clear the clipboard automatically a few seconds after a copy.**
  Why: copied secrets currently sit in the system clipboard until overwritten, readable by any app.
  Scope: after copy_to_clipboard, schedule a GLib timeout that clears the clipboard if its contents are unchanged. Make the delay configurable; show a countdown in the toast.
  **Layman:** Wipes a copied password from the clipboard shortly after, so it doesn't linger.
  Kind: security.
  Source: in-session-2026-07-04.
  Resolved (2026-07-16): a successful copy schedules a GLib timeout (configurable clipboard_clear_seconds, default 20s; 0 disables) that clears the clipboard only when its contents are unchanged (new read_clipboard helper mirrors the wl/xclip/xsel writer priority). Toast shows the clear delay.

- ✅ [ROLO-0004] **Built-in password generator in the add/edit field editor.**
  Why: a credential manager should help create strong secrets, not just store them.
  Scope: a generator control on sensitive FieldRows with length and character-class options, using the secrets module. Pure-logic function generate_password() below the boundary; small popover UI above it.
  **Layman:** A button that fills a field with a strong random password.
  Kind: feature.
  Source: in-session-2026-07-04.
  Resolved (2026-07-16): pure generate_password() using the secrets module — length + per-class toggles, guarantees one char from each selected class. Popover generator control (view-refresh button) on sensitive FieldRows in the add/edit editor; disables Generate when no class is selected. Unit-tested.

- ✅ [ROLO-0018] **Replace the full-sidebar rebuild with a model-backed list and debounced search.**
  Why: _refresh_list() tears down and recreates every sidebar row on every mutation AND on every search keystroke (search_entries scans all entries each time). Fine for a small vault, visibly wasteful for a large one.
  Scope: move to a Gtk.ListView/GtkSelectionModel backed by a data model with incremental updates, and debounce the search-changed handler (e.g. 150ms) so typing doesn't recompute per character. Keep search_entries pure and covered by ROLO-0001 tests. Biggest efficiency win in the app.
  **Layman:** Make the list update smoothly instead of rebuilding the whole thing on every keystroke.
  Kind: perf.
  Source: in-session-2026-07-04.
  Progress (2026-07-17): debounced the search-changed handler (SEARCH_DEBOUNCE_MS=150) so rapid keystrokes coalesce into one rebuild once typing pauses; pending timer is cancelled on lock/close. This removes the per-character rebuild — the efficiency win the body calls out. Verified headlessly: 5 keystrokes -> 1 rebuild; cancel path fires 0. The model-backed Gtk.ListView migration (the larger half) is intentionally deferred pending a go/no-go: after reading the sidebar's surface (3 render modes, collapsible category headers, entry->header drag-and-drop, per-row context menus, ~10 _refresh_list call-sites) it is a high-risk rewrite that is hard to verify without interactive testing on the live vault, and for a personal-scale vault the debounce already resolves the perceived jank.
  Resolved (2026-07-17): closing as shipped on the debounce alone. The 150ms search debounce (SEARCH_DEBOUNCE_MS) removed the per-keystroke rebuild — the efficiency win the body calls out — and is the real perf gain for this app's scale. The model-backed Gtk.ListView migration (the larger half) was evaluated and deliberately DESCOPED, not merely deferred: for a personal-scale vault the debounce resolves the felt jank, while the rewrite is high-risk (3 render modes, collapsible category headers, entry->header drag-and-drop, per-row context menus, ~10 _refresh_list call-sites) and unverifiable without interactive testing on the live vault. If a large vault ever makes incremental updates necessary, open a fresh scoped item for the ListView work rather than reviving this one.

- ✅ [ROLO-0037] **Opt-in, signed in-app auto-update.**
  Requested 2026-08-27, modelled on the finbreak implementation at
  /mnt/Games/Scripts/Linux/finbreak (docs/specs/FIBR-0054.md + FIBR-0131.md).

  Shape: opt-in and OFF by default. On a newer, Ed25519-signed, non-skipped
  GitHub release, offer Later / Skip this version / Update now. Update now
  downloads, verifies the signature, swaps the binary, relaunches.

  Two things Rolodex does not have today and this needs:
  - No __version__ anywhere in the app. .claude/bump.json states this outright
    ("no __version__ in the single-file app"); the version lives only in the
    CHANGELOG heading and the git tag. An updater cannot compare against a
    version the running process cannot read, so this introduces one and the
    bump recipe gains a version-bearing file.
  - No release signing. build.yml attaches unsigned binaries. An updater that
    installs unverified downloads is a remote-code-execution path into the app
    holding the user's credentials, so signing is a prerequisite, not a polish
    item. Ed25519 verification needs no new dependency -- cryptography already
    provides it.

  DESIGN.md states "No account, no cloud, no network access of any kind." This
  feature contradicts that non-goal and the design doc must be amended to carve
  out the opt-in exception rather than leaving the two in conflict.
  Resolved (2026-08-27): implemented and merged. Spec docs/specs/ROLO-0037-auto-update.md
  was gated by review-contract over two cold loops -- 18 findings verified and fixed
  -- and accepted before any code was written.

  Shipped: the opt-in check, the "Check for updates..." menu entry, the
  Later / Skip / Update Now prompt, Ed25519 verification, the same-filesystem
  swap and the wait-for-exit relaunch. Linux and macOS; Windows refused up
  front (ROLO-0042).

  97 tests pass (46 new), ruff clean, Linux build + selftest green. The new
  tests were mutation-checked rather than assumed: four deliberate breaks --
  adding win32 to the asset map, switching asset matching from equality to
  startswith, making the opt-in gate truthy, and swallowing forced errors --
  redden 1, 7, 3 and 1 tests respectively.

  NOT yet functional at the install step, deliberately: the built-in signing
  key is an all-zero placeholder that verifies nothing, so the feature offers
  updates and refuses to install them. ROLO-0041 is the maintainer action that
  completes it. The swap-and-relaunch path needs a frozen binary and two real
  signed releases, so it is untested end to end and says so in the spec.
  Progress (2026-08-27): the DESIGN.md contract gate found a defect in the CODE, after
  this item was already marked shipped. All three cold lanes found the same false
  claim and two traced its cause: check_for_update had one call site passing
  force=True, and set_update_check_enabled had none -- so there was no automatic
  check, no in-app way to set the preference, and INV-1 gated a branch nothing
  reached. Fixed by wiring the silent startup check and a stateful menu toggle,
  plus a source-scan test that reddens on a revert to what shipped. 99 tests.

  Worth remembering: the feature passed its own spec gate, 97 tests and a green
  build while its central preference was inert. What caught it was a cold read of
  a DIFFERENT document, asking whether the design claim was true of the code.
  **Layman:** Let Rolodex tell you when a new version is out and install it for you — off by default, and only if the download is cryptographically signed by us.
  Kind: feature.
  Source: user-request-2026-08-27.

- ✅ [ROLO-0038] **Decide deliberately which of ruff's newer default rules to adopt.**
  ruff.toml now declares select = [E4, E7, E9, F] -- ruff's historical default,
  and the set this codebase was written against. That fixed a CI gate that had
  drifted (see the ruff.toml header), but it also parks 20 real findings that
  ruff 0.16's wider defaults surface. They were deferred, not dismissed:

  - DTZ005 x5 -- datetime.now() without tz. NOT a free fix: created/modified
    are written into the vault as isoformat strings, so making them tz-aware
    changes the on-disk data format and needs a migration decision.
  - BLE001 x5 -- blind `except Exception` in GUI handlers. Mostly deliberate
    (a dialog must not die on an unexpected error), so this is probably a
    per-site noqa rather than a code change.
  - PLW1510 x2 -- subprocess.run without explicit check=. Free fix.
  - RUF012 x1 -- mutable class attribute (SHORTCUTS). Free fix (ClassVar).
  - I001 x3 / RUF100 x4 -- import sorting and now-unused noqa: E402. Both are
    entangled with the gi.require_version() ordering, which MUST run before the
    gi.repository import, so import sorting cannot simply be enabled.

  Each class wants its own decision. Adopting all of them in one sweep would
  breach coding-standards' surgical-change rule.
  Resolved 2026-09-18: adopted DTZ, BLE (per-site noqa with reasons),
  PLW1510, RUF012 and RUF100; declined I001 because sorting would put
  `from gi.repository` above `import rolodex` in tests/, loading GTK
  unversioned. Reasons recorded in ruff.toml. The DTZ005 timestamps were
  ROLO-0048.
  **Layman:** Ruff learned some new warnings; decide one by one which are worth keeping rather than taking or ignoring all of them by accident.
  Kind: chore.
  Source: in-session-2026-08-27.

- ✅ [ROLO-0041] **Generate the release-signing key and retire the fail-closed placeholder.**
  ROLO-0037 shipped with an all-zero placeholder public key. It loads and
  verifies nothing, so the updater offers updates and refuses to install any of
  them -- it fails closed rather than open, which is the right interim state but
  is not the finished one.

  This is a MAINTAINER action, not a code change, and it cannot be done by a
  session: the private key must not enter this repository or any transcript.

  1. Run `python3 scripts/gen-signing-key.py`.
  2. Paste the printed public key into rolodex.py's RELEASE_PUBLIC_KEY_B64.
  3. Add the private key as the repository secret ROLODEX_SIGNING_KEY.
  4. Move the private key file somewhere backed up and OUT of the repo.

  `test_INV11_shipped_key_is_the_all_zero_placeholder` will then fail ON PURPOSE.
  Retire INV-11 in the same commit that pastes the key -- that is the test's whole
  job, since a test asserting only "a throwaway signature is rejected" stays green
  whether the placeholder or a real key is shipped and would never notice.

  Until this is done, build.yml's signing step no-ops with a warning and attaches
  no .sig, so the updater makes no offer at all rather than offering something it
  cannot verify.

  Losing the private key later is unrecoverable: shipped binaries will refuse
  every update signed by any other key.
  Resolved 2026-09-21. The user ran scripts/gen-signing-key.py and pasted
  back the public half; the private half never entered this session. The
  pasted key was verified against ./rolodex-signing.key by signing a random
  message and verifying it, so a transcription slip could not ship.
  INV-11 was INVERTED rather than retired. It asserted the constant WAS 32
  zero bytes so it would fail the day a real key landed; it now asserts the
  constant is 32 non-zero bytes that load as an Ed25519 point. The state it
  guarded against is still reachable by a revert or a bad merge, and
  nothing else in the suite would notice: a throwaway key's signature fails
  against any key at all, placeholder or real. Proved by reverting the
  constant and watching the test redden.
  STILL OPEN, and it is the half nobody has done: the repository secret
  ROLODEX_SIGNING_KEY. build.yml skips signing when it is unset and warns
  "shipping unsigned", so a release cut before the secret is added produces
  no .sig files and offers no update. The end-to-end path also needs two
  real signed releases to prove — one to install from, one to install.
  **Layman:** One manual step by the maintainer turns the update feature from "can look" into "can install".
  Kind: security.
  Source: in-session-2026-08-27.

- ✅ [ROLO-0043] **Cache the derived Fernet key so saving does not re-run the 600k KDF on the UI thread.**
  save_vault() calls derive_key(), which runs ITERATIONS = 600_000 PBKDF2 rounds. _save()
  calls it from a GTK signal handler on EVERY mutation -- add, edit, delete, field reorder,
  drag-to-category, category rename. That is the identical work the unlock and restore paths
  are deliberately threaded to avoid (master-password.md INV-6).

  Three review lanes reached the same fix independently: derive once at unlock, hold the
  Fernet on MainWindow, and invalidate it only where the salt actually rotates --
  _finish_change_password and _finish_restore. Preferred over moving saves to a background
  thread because it introduces no new secret exposure (the password is already resident for
  the session, per security-standards.md) and no mutation/write race.

  Already acknowledged as a known gap in DESIGN.md and docs/coding-standards.md, which is why
  this is queued rather than fixed in the audit pass: it changes the crypto call path and
  wants its own change with tests.
  Resolved (2026-09-02): implemented as three `_with_key` siblings in the pure
  layer -- save_vault_with_key / load_vault_with_key / create_vault_with_key --
  each doing the real work, with save_vault / load_vault / create_vault kept as
  thin wrappers at their original signatures so no existing caller or test
  changed. MainWindow holds the key derived at unlock in self._key; _save()
  writes through save_vault_with_key. The key is re-derived only where the salt
  rotates (_finish_change_password, _finish_restore) and is cleared alongside
  self.password in _lock and _wipe_secrets_for_update.

  Measured, not estimated: a save went from 81 ms to 0.09 ms (858x). Driven
  headlessly against a real MainWindow, 20 consecutive saves took 3 ms total
  with zero KDF runs, the vault still reloaded under the master password, and a
  password change rotated both salt and key with the vault reopening under the
  new password.

  Four regression tests added to tests/test_regressions.py, and proved red
  against a mutant that puts the KDF back inside save_vault_with_key (2 of the 4
  fail on the mutant, all 4 pass on the fix). Full CI-local green.

  The item's Layman line said "about a second" per edit; the measured figure is
  about 81 ms. Corrected in the trailer rather than left standing.
  **Layman:** Every edit used to pause the window for about a tenth of a second while it re-scrambled your master password. Doing that work once at unlock instead makes saving effectively instant.
  Kind: perf.
  Source: review-code 2026-08-31 lanes 1, 5, 9 (independently).
  Lanes: crypto, gui.

- ✅ [ROLO-0044] **Guard against two Rolodex instances writing the vault last-writer-wins.**
  _save() writes the whole vault with no lock file, no mtime check and no generation counter.
  The single-instance guard added to do_activate() closes the common route to this, but it is
  not a guarantee: it relies on D-Bus registration, and it does nothing about a second
  checkout, a second user, or the vault living on a shared or synced volume.

  The create path compounds it -- is_new is computed once at startup and create_vault ->
  write_private_file -> os.replace overwrites unconditionally, so a vault that appears between
  the check and the write is destroyed.

  Needs a design decision rather than an edit, which is why it is queued: flock on the vault,
  a .lock sidecar, or stat-before-replace with a refuse-or-merge prompt. The atomic-write work
  from 1.3.1 does not address this and was never meant to.
  Resolved 2026-09-18 (user decision: lock + change check): VaultLock on
  a <vault>.lock sidecar held while unlocked; MainWindow._write_vault
  compares vault_fingerprint before every write and a save offers Reload
  or Overwrite; create refuses an existing file. Driven end to end on
  Xvfb. vault spec INV-11, 18, 19; master-password INV-7c.
  **Layman:** If two copies of Rolodex ever have the vault open at once, whichever saves last wipes out the other's changes with no warning.
  Kind: fix.
  Source: review-code 2026-08-31 lane 5.
  Lanes: crypto, gui.

- ✅ [ROLO-0045] **Offer restore-from-backup when the vault will not open.**
  do_activate decides create-or-unlock on os.path.exists alone, so a truncated or corrupt
  vault reads as "existing" and the app enters unlock mode. load_vault then raises, the
  unlock dialog shows the error text, and the user is stuck: there is no create path and no
  restore path, because Restore is a MainWindow action that needs an unlocked vault.

  A user with a good backup in Backups/ has no in-app route to it.

  The salt-length check landed in this audit makes the diagnosis honest -- a corrupt vault now
  says so instead of reporting "Wrong password." -- but it does not give the user anywhere to
  go. Offer "Restore from backup..." and "Start a new vault" in the unlock dialog on a
  format/magic error, as distinct from an InvalidToken (wrong password).
  Resolved 2026-09-18: a ValueError load reveals Restore from Backup and
  Start a New Vault; set_aside_vault renames and never deletes;
  adopt_vault_file checks the header. master-password INV-7a.
  **Layman:** If your vault file gets corrupted, the app just says it cannot open it and there is no way in. Your backups are right there but nothing offers them to you.
  Kind: feature.
  Source: review-code 2026-08-31 lane 9.
  Lanes: gui.

- ✅ [ROLO-0058] **Constrain the update download to GitHub hosts and give it a wall-clock budget.**
  Two verified findings in the same fetch path, neither addressed by the audit pass.

  HOST: asset_url and sig_url come straight from the release JSON and are passed to download_to
  with no constraint beyond _require_https. A tampered or attacker-authored release record can
  point a 250 MB fetch at any TLS host, disclosing the user's IP and User-Agent outside GitHub --
  weaker than INV-3's "the app's only network egress". The Ed25519 check still protects the
  installed bytes, so this is defence in depth rather than an install compromise. Fix: require the
  URL host to end in .github.com / .githubusercontent.com.

  TIMEOUT: UPDATE_TIMEOUT_S is passed as urlopen's timeout, which is per socket OPERATION, not a
  budget for the transfer. A server sending one byte every 29 s holds the connection open
  indefinitely; MAX_UPDATE_BYTES bounds the bytes and nothing bounds the time. INV-9 specifies
  only the socket timeout, so the invariant needs a sentence as well as the code.

  The daemon thread means neither hangs the UI, which is why these are queued rather than urgent.
  Resolved 2026-09-18: _require_update_url allows github.com,
  *.github.com and *.githubusercontent.com on the first URL and every
  redirect; _read_capped enforces UPDATE_DOWNLOAD_BUDGET_S (15 min) and
  UPDATE_TIMEOUT_S for the API. Live-checked against the v1.3.1 release.
  Spec INV-9 amended.
  **Layman:** The updater will follow a download link to any secure address, and a server that trickles data can keep the download open forever.
  Kind: security.
  Source: review-code 2026-08-31 lane 4 (verified, not fixed in the audit pass).
  Lanes: updater.

- ✅ [ROLO-0059] **Clear the master password and secret values out of their widgets.**
  Three widget buffers keep plaintext alive past the point the code believes it has disposed of
  it:

  - UnlockDialog.pw_entry is never cleared after a successful unlock, so _lock's "Wipe secrets
    from memory" comment is an overstatement -- the same plaintext is still referenced by that
    buffer.
  - RestorePasswordDialog.pw_entry, likewise.
  - FieldRow value entries are not cleared when AddEditDialog closes (neither _commit nor
    _on_close_attempt touches them).

  SECURITY.md puts in-process memory scraping outside the threat model, which is why this is
  queued rather than fixed, and why it is not urgent. It is filed anyway because the code makes
  a claim it does not honour, and the cheap half -- set_text("") on the entries once they have
  been read -- costs nothing.

  Note what this CANNOT fix: a Python str is immutable and cannot be zeroed, so holding the
  password as a bytearray that can be overwritten is the only version of this that fully
  delivers. That is a design decision, not an edit.
  Resolved (2026-09-03): the cheap half is done.
  UnlockDialog._wipe_password_entries clears pw_entry on both success
  paths, and pw_confirm too -- the create path holds the same master
  password twice, which this item did not list. RestorePasswordDialog
  clears its entry once the restore is handed over. AddEditDialog routes
  every close through _close_wiped, so save and discard both clear the
  row buffers. Wiping is a success-path action only: master-password.md
  INV-7 refocuses the password field after a wrong password, and
  clearing it there would hand the user an empty box to correct. Locked
  by tests/test_widgets.py, a new GTK-touching file kept out of
  test_regressions.py because that module's docstring promises it is
  GTK-free. The tests construct real dialogs and drive their handlers
  without presenting anything, so they need no display and no Xvfb and
  run on the CI runner unchanged; all six were proved red first. What is
  still NOT delivered, and is the design decision this item names: a
  Python str is immutable, so the plaintext already read out of a buffer
  cannot be zeroed. That needs the password held as a bytearray and is
  not this change.
  **Layman:** After you unlock, your master password is still sitting in the text box that took it, and a closed edit dialog still holds the secrets you were editing.
  Kind: security.
  Source: review-code 2026-08-31 lanes 5 and 8 (verified, not fixed in the audit pass).
  Lanes: gui.

- ✅ [ROLO-0060] **An interrupted vault write can still leave a temp holding the full ciphertext.**
  write_private_file unlinks its temp on `except Exception`. KeyboardInterrupt and SystemExit are
  BaseException, not Exception, so a Ctrl-C at the wrong moment -- and a power cut, which catches
  nothing at all -- leaves a .rolodex-*.tmp holding the complete ciphertext in the vault
  directory.

  vault-format-and-crypto.md INV-16 claims an interrupted write "leaves no temp behind" for "a
  crash, a full disk, a power cut". Only the disk-full case is actually covered, so the code and
  the invariant disagree in the document's favour.

  Both sides need deciding together, which is why this is queued rather than a one-word edit:
  `except BaseException:` (or try/finally with a success flag) closes the signal case, and the
  power-cut clause in INV-16 has to be narrowed regardless, because no handler can cover it.

  RECORDED AS A CORRECTION: this session's close-findings ledger marked this finding `fixed`.
  It was not -- the handler is unchanged at rolodex.py:120. Filed here so the wrong disposition
  does not stand as the record.
  Resolved (2026-09-02): the cleanup handler is now `except BaseException`, so a
  signal that raises -- KeyboardInterrupt, SystemExit -- unlinks the temp instead
  of walking past it. Regression test parametrised over both, interrupting at
  `os.replace`, which is the worst moment: the temp is written and fsynced by then,
  so it holds the whole ciphertext. Proved red before the fix (the failure named
  the orphaned .rolodex-*.tmp), green after; suite 137 -> 139.

  INV-16 narrowed in the same change rather than left over-claiming. It now says
  cleanup reaches only what a handler reaches, and that a power cut or SIGKILL
  strands a 0600 temp nothing removes later. That is a direction change and owes
  its own cold read -- tracked on ROLO-0081, not silently skipped.
  **Layman:** If the app is killed at exactly the wrong moment while saving, it can leave behind a hidden copy of your whole encrypted vault next to the real one.
  Kind: fix.
  Source: review-code 2026-08-31 lane 1 (verified; a LEDGER CORRECTION -- the audit pass recorded this as fixed and it was not).
  Lanes: crypto, docs.

- ✅ [ROLO-0084] **security-standards.md calls cryptography "the one security-critical dependency"; certifi is a second one.**
  docs/security-standards.md reads "`cryptography` is the one security-critical
  dependency, and it follows `dependency-management-standards.md` like any other".

  certifi is a second one. It is the CA bundle the frozen binaries' TLS trust
  depends on: rolodex.py uses it for the updater's SSL context, build.yml installs
  it on all three platforms, packaging/*-build.sh names it a prerequisite with
  "certifi is NOT optional", and CI-local.sh fails the gate when it is missing. It
  is deliberately absent from requirements.txt because it is build-time only
  (ROLO-0037 D7), so it matches none of that standard's dependency bullets either.

  Consequence: a conformer running the freshness sweep checks cryptography, never
  certifi, and ships release binaries carrying a stale CA bundle -- the staleness
  risk the latest-by-default policy exists to prevent.

  dependency-management-standards.md was corrected in this session's gate; this
  is the same claim in the second document.

  Filed rather than fixed inline for two reasons. It is a neighbouring document's
  rule, and the run that found it had the dependency standard as its subject. And
  security-standards.md reached its review-contract cap on 2026-09-02 (ROLO-0062);
  this edit changes what a conformer sweeps, so it is a direction change that
  re-arms that document's gate rather than a correction that rides along.
  Resolved 2026-09-18: security-standards.md names certifi as the second
  security-critical dependency and says a requirements.txt-only sweep
  misses it. The re-armed review-contract gate ran three loops (loops
  4-6 in docs/review-2026-09-02-security-standards.md), fixed six
  findings, and converged on an empty loop.
  **Layman:** A security document says we have only one security-sensitive add-on library. We have two, and the second one supplies the list of trusted certificates the auto-updater checks downloads against.
  Kind: doc-fix.
  Source: review-contract 2026-09-02 loop 1 on dependency-management-standards.md (4b sweep collateral).
  Lanes: docs, security.

- ✅ [ROLO-0085] **Locking with a dialog open left the entry window on screen.**
  With an AdwDialog presented, Gtk.Window.close() closes the dialog and not the
  window (measured on libadwaita 1.9). MainWindow._lock ends in self.close(), so an
  idle lock during an edit hid the dialog, nulled self.vault, and presented the
  unlock screen over a still-visible main window. With ROLO-0044's lock it would
  also never have released the vault lock, so the next unlock was refused.

  Resolved 2026-09-18: _lock force-closes every visible dialog first (a loop over
  get_visible_dialog, verified synchronous on Xvfb) and releases the vault lock
  explicitly before presenting the unlock screen.
  **Layman:** If auto-lock fired while an editor was open, only the editor closed and your entry list stayed visible behind the unlock screen.
  Kind: fix.
  Source: in-session-2026-09-18 (found driving ROLO-0044 on Xvfb).
  Lanes: gui.

- ✅ [ROLO-0086] **CI has been red since ROLO-0059: the widget tests segfault with no display.**
  tests/test_widgets.py (added by ROLO-0059) constructs real GTK widgets. Its
  docstring said no display was needed, and locally that looked true -- but GTK
  falls back to the desktop session's Wayland socket even with DISPLAY unset, so
  the claim was never tested. On the ubuntu-latest runner (GTK 4.14, libadwaita
  1.5) three tests fail and the fourth segfaults the run (exit 139), so every
  push from 3f3f964 onward was red and nobody saw it.

  Resolved 2026-09-18: reproduced in a podman ubuntu:24.04 container -- no
  display fails, xvfb-run passes all 212. ci.yml installs xvfb and runs pytest
  under `xvfb-run -a`; the docstring and CI-local.sh say why.
  **Layman:** The automatic checks on GitHub had been failing for two weeks because some tests need a screen and the build server has none.
  Kind: fix.
  Source: in-session-2026-09-18 (gh run 35341065208).
  Lanes: tooling.

- ✅ [ROLO-0087] **The macOS build fails: its self-test calls GNU timeout, which macOS does not ship.**
  The 2026-08-31 audit sweep (5db68d2) wrapped the macOS self-test in
  `timeout 120`. macOS has no GNU coreutils, so the call fails with "timeout:
  command not found" and the step reports "binary failed to run". Every macOS
  build since then has failed; nothing noticed because Build binaries runs only
  on a tag or by hand. Linux and Windows (MSYS2 ships coreutils) are unaffected.

  Progress 2026-09-18: packaging/macos-build.sh uses perl's alarm instead, which
  every macOS runner has. Tested locally: a hang exits 142, a pass exits 0.
  Awaiting a green macOS job on the real runner before this is shipped.
  Resolved 2026-09-18: Build binaries run 35343968871 is green on all
  three OSes, macOS included, with the perl-alarm self-test.
  **Layman:** The Mac download could not be built since the last audit, so the next release would have shipped without it.
  Kind: fix.
  Source: in-session-2026-09-18 (Build binaries run 35342986603).
  Lanes: packaging.

- ✅ [ROLO-0088] **The released Linux binary bundles no GTK 4 typelibs and fails outside Debian-family systems.**
  Found verifying the published v1.4.0: `rolodex-linux-x86_64 --selftest` on openSUSE
  raises `ValueError: Namespace Gtk not available`. The v1.3.1 binary fails the same
  way, so this is not a 1.4.0 regression. The archive lists 13 typelibs (Adw, GLib, Gio,
  Pango...) and no Gtk-4.0, Gdk-4.0 or Gsk-4.0; a local openSUSE build bundles 16 and
  works.

  Why CI stays green: build.yml's Linux job self-tests on the Ubuntu runner, whose
  system typelibs fill the gap. Suspected root cause: PyInstaller's gi hook for
  gi.repository.Gtk collects GTK 3.0 unless hooksconfig names 4.0. The self-test
  also needs to assert the typelibs come from the bundle, or CI will pass the next one.
  Resolved 2026-09-18: root cause confirmed — PyInstaller's
  gi.repository.Gtk hook defaults to GTK 3.0. rolodex.spec pins Gtk/Gdk
  4.0 via hooksconfig; the frozen --selftest fails unless Gtk-4.0,
  Gdk-4.0, Gsk-4.0 and Adw-1 are in the bundle. A binary built in
  ubuntu:24.04 passes --selftest and opens its window on openSUSE. Ships
  in 1.5.0; the macOS binary had the same default and is covered by the
  same fix.
  Cosmetic, not fixed: the Ubuntu-built binary prints Fontconfig
  warnings on openSUSE (the bundled fontconfig is older than the host's
  /etc/fonts/conf.d/48-guessfamily.conf). It runs normally.
  **Layman:** The Linux download only starts on Ubuntu-like systems; on others, such as openSUSE, it crashes immediately.
  Kind: fix.
  Source: in-session-2026-09-18 (post-release check of v1.4.0).
  Lanes: packaging.

## Medium priority

- ✅ [ROLO-0006] **Generate TOTP 2FA codes from stored authenticator secrets.**
  Why: 'authenticator' is already a recognised sensitive keyword; users store 2FA seeds but must go elsewhere to use them.
  Scope: detect otpauth:// or base32 seeds in a field, render a live 6-digit code with a countdown ring, one-click copy. Pure-logic TOTP (RFC 6238) using hmac/hashlib — no new dependency.
  **Layman:** Show the rotating 6-digit login codes right next to the account they belong to.
  Kind: feature.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): TOTP pure-logic layer (parse_totp_field/totp_code/totp_remaining, RFC 6238) + live "Code" row in _show_detail with countdown ring and one-click copy. 12 new tests (RFC 6238 vectors + detection rule); verified end-to-end against the running app. No new dependency.

- ✅ [ROLO-0007] **Keyboard shortcuts for the common actions.**
  Why: a keyboard-driven tool is faster and expected on the Linux desktop.
  Scope: wire Gtk.Application accelerators — Ctrl+F focus search, Ctrl+N add, Ctrl+L lock (pairs with ROLO-0002), Ctrl+C copy focused field, Escape to clear search. Add a shortcuts window (Ctrl+?).
  **Layman:** Hotkeys like Ctrl+F to search, Ctrl+N for a new entry, Ctrl+L to lock.
  Kind: enhancement.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): Gtk.Application accelerators wired via win.* actions — Ctrl+F focus search, Ctrl+N add, Ctrl+Shift+C copy secret (plain Ctrl+C left for text selection per user choice), Ctrl+L lock (pre-existing), Esc clears search via SearchEntry stop-search, Ctrl+? opens a hand-built ShortcutsDialog (Gtk.ShortcutsWindow is deprecated in GTK 4.22). Verified: 20/20 pytest + functional checks driving a real MainWindow.

- ✅ [ROLO-0008] **Password health audit: flag weak, reused, and duplicate secrets.**
  Why: storing passwords is only half the value; surfacing bad ones is the other half.
  Scope: a report view scoring sensitive fields on length/variety and detecting reuse across entries. All analysis in the pure-logic layer over the decrypted vault; never leaves the process.
  **Layman:** A checkup screen that points out weak or repeated passwords across your entries.
  Kind: feature.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): pure-logic password_strength(secret)->0-4 (length + character-class variety; short or single-class is always weak) and audit_passwords(vault)->findings (worst-first, each with strength label + reuse flag; reuse = same secret value in >1 sensitive field). Non-sensitive and empty fields are excluded. A read-only PasswordHealthDialog (built on the new ROLO-0019 make_dialog_scaffold) shows a summary line + a boxed list with Weak/Fair/Good/Strong and Reused chips (Adwaita .error/.warning/.success classes, no new CSS). Opened via a new "Password health..." menu item / win.health action. All analysis in-process. Verified: 4 new unit tests (24/24 pytest), ruff clean, selftest OK, and a headless smoke test (5/5) building the dialog against a mixed weak/reused/strong vault.

- ✅ [ROLO-0009] **Filter the sidebar by category and improve search matching.**
  Why: with many entries the flat search and full grouped view are the only options today.
  Scope: a category filter control above the list, and optional fuzzy/substring-token matching in search_entries. Keep search_entries pure and covered by the ROLO-0001 tests.
  Resolved 2026-09-18: search_entries(vault, query, category=None)
  matches when every whitespace-separated word appears in some field (a
  one-word query is the old substring search); a Gtk.DropDown above the
  list filters by category, hidden without categories and falling back
  when the chosen one is deleted. search.md INV-1, 2, 5, 5a, 6 amended
  as built. Screenshot-checked on Xvfb.
  **Layman:** A quick way to show just one category, plus more forgiving search.
  Kind: enhancement.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0016] **Colourblind-friendly field cues that don't rely on colour alone.**
  Why: field types (credential/key/identity/url/date/other) are distinguished only by a coloured left-border today — invisible to many colourblind users, and colour-alone fails WCAG 1.4.1.
  Scope: add a redundant non-colour cue per field category — a small type icon and/or a short text tag next to the label — so the category is legible in greyscale. Verify the theme palettes (ROLO-0015) against common colourblindness simulations. Touches _show_detail and the CSS.
  Groundwork 2026-09-18, no code yet: field rows are built in
  MainWindow._show_detail, which adds the CSS class
  field-<field_category>. Plan: one prefix icon per category plus
  a11y_label(icon, <category name>). Icons present in Adwaita:
  dialog-password-symbolic (credential), channel-secure-symbolic (key),
  avatar-default-symbolic (identity), x-office-calendar-symbolic (date),
  text-x-generic-symbolic (other). For url use insert-link-symbolic:
  web-browser-symbolic lives in Adwaita's legacy/ set, which themes are
  dropping.
  Resolved 2026-09-21. Each detail-view field row carries a symbolic icon
  before its label, named for a screen reader via a11y_label, from the new
  pure-layer FIELD_CATEGORY_CUES. Spec: INV-19 in
  docs/specs/entries-and-fields.md. The user chose icon-only over an
  icon-plus-text-tag on 2026-09-21.
  Two things the plan above did not anticipate, both found by rendering
  the result rather than by reading code. The planned icon names were
  wrong: the icon theme is the desktop's, not Adwaita, and a KDE session
  supplies breeze-dark, which has no x-office-calendar-symbolic — that
  name draws a broken-image square. Every cue name is now one GTK 4 ships
  inside the library, which also keeps the icons in the frozen build
  (ROLO-0088), and test_ROLO0016_every_cue_icon_resolves_on_this_theme
  holds it. And presence is not enough: breeze-dark draws both
  dialog-password and changes-prevent as a padlock, so the semantically
  obvious pairing left credential and key indistinguishable. The set was
  re-picked by rendering it under breeze-dark and Adwaita.
  NOT done here: verifying the theme palettes against colourblindness
  simulations. There are no theme palettes yet — that belongs with
  ROLO-0015, which is still open.
  **Layman:** Make the field types tell-apart-able without needing to see colour.
  Kind: accessibility.
  Source: user-request-2026-07-04.

- ✅ [ROLO-0019] **Extract shared dialog scaffolding and a single 0600 file-write helper.**
  Why: every dialog rebuilds the same ToolbarView + HeaderBar + Clamp boilerplate, the sidebar/field/category lists each hand-roll the same 'remove all rows' loop, and the secure 0600 os.open pattern is duplicated in save_vault and the export path. Duplication invites drift — and the file-write duplication is a security-consistency risk.
  Scope: a small make_dialog_scaffold() helper, a clear_listbox() helper, and one write_private_file() helper used by every secret-writing path. Pure refactor, no behaviour change; lean on ROLO-0001 tests to prove it.
  **Layman:** Tidy up repeated code so the app is easier to maintain and less error-prone.
  Kind: refactor.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): three helpers extracted. write_private_file(path, data) centralises the 0600 os.open/fdopen dance — used by save_vault and the plaintext export (backup path left as copy2+chmod, a different op). clear_container(widget) replaces the sidebar / detail_box / category-list clear loops (works on ListBox and Box alike). make_dialog_scaffold(dialog, title, *, width, height, clamp_max, margin, scrolled) collapses the ToolbarView+HeaderBar+[scroll]+Clamp boilerplate across all 6 Adw.Dialogs, returning (header, clamp) with each dialog's exact original params so there is zero visual change. UnlockDialog (Gtk.Window) and MainWindow layout untouched. Net -53 lines. Verified: ruff clean, 20/20 pytest, selftest OK, and a headless smoke test that constructs MainWindow + all 6 dialogs (8/8) — each builds with a valid child + title.

- ✅ [ROLO-0020] **Add GitHub Actions CI: lint (ruff) plus the test suite.**
  Why: there is no CI; nothing currently guards a PR. Public repo = free Linux runner minutes.
  Scope: a workflow running ruff (style/lint) and the ROLO-0001 pytest suite on push/PR, on the current stable Python. Pin actions to current major versions per dependency standards. Depends on ROLO-0001 for the test half; the lint half can land immediately.
  **Layman:** Automatic checks on every change so mistakes get caught before merge.
  Kind: chore.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): added .github/workflows/ci.yml — ruff check + pytest on push/PR to main. Uses the system GTK stack from apt (tests import rolodex.py → gi at module load; a setup-python interpreter lacks gi), mirroring build.yml's install so the two can't drift. actions/checkout pinned to current major v7. The 4 unavoidable E402s (gi imports gated behind gi.require_version) are silenced per-line with a documented reason. Verified: ruff clean, YAML valid, 20/20 pytest. Note: build.yml still on checkout@v4 — separate bump, left out of scope.

- ✅ [ROLO-0021] **Show-password (eye) toggle on sensitive fields in the editor.**
  Why: sensitive field values are hidden while editing with only the 'Hide' checkbox to flip visibility of the whole row; users expect a per-field reveal eye.
  Scope: add a peek toggle to sensitive FieldRow value entries (Gtk.Entry secondary icon) that flips visibility without changing the saved sensitive flag. Small, self-contained UI change.
  **Layman:** An eye icon to peek at what you're typing into a password field.
  Kind: ux.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): view-only eye toggle added to sensitive value entries in FieldRow via a secondary entry icon; peek never alters the stored sensitive flag. Verified headlessly across masked/peek/hide-off states.

- ✅ [ROLO-0022] **Warn before discarding unsaved changes in the add/edit dialog.**
  Why: Cancel/close on AddEditDialog discards everything with no confirmation — easy to lose work.
  Scope: track a dirty flag on the editor; on cancel/close with changes, show an Adw.AlertDialog to confirm discard. Applies to add and edit.
  **Layman:** Ask 'are you sure?' if you close the editor with unsaved edits.
  Kind: ux.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): AddEditDialog takes over close via can-close(False)+close-attempt; a form snapshot drives an _is_dirty() check, prompting a Discard confirmation only when edited. Save bypasses via force_close(). Verified: clean dialog closes, dirty dialog stays open.

- ✅ [ROLO-0023] **Warn when a new entry duplicates an existing entry name.**
  Why: the importer detects duplicate names, but manually adding a duplicate is silent — inconsistent and confusing.
  Scope: on save in AddEditDialog for a new entry, if the name (case-insensitive) already exists, prompt to confirm/rename. Reuse the same case-insensitive comparison used by import_entries.
  **Layman:** Flag it when you add an entry with the same name as one you already have.
  Kind: ux.
  Source: in-session-2026-07-04.
  Resolved (2026-07-17): pure find_entry_by_name() (case/whitespace-insensitive, excludes self on edit) + tests; AddEditDialog._on_save prompts a Save-Anyway confirmation on a name collision.

- ✅ [ROLO-0030] **Self-contained Linux build (single AppImage, no system dependencies).**
  Why: today Linux users must install GTK4, libadwaita, PyGObject and cryptography from their distro; the user wants a zero-dependency single file.
  Scope: bundle the Python runtime + GTK4/libadwaita + cryptography into one relocatable executable — AppImage (packaging the GNOME platform runtime) or PyInstaller/Nuitka one-file. Ship it as a release asset. The hard part is bundling the GTK stack and its typelib/GObject-introspection data, not the Python. Supersedes part of ROLO-0010 (Flatpak) as the dependency-free distribution path; keep Flatpak for software-center listing.
  **Layman:** A single Linux file you double-click to run — no installing Python or GTK first.
  Kind: package.
  Source: user-request-2026-07-04.
  Linux self-contained binary built and smoke-tested locally via PyInstaller (packaging/rolodex.spec, 72MB single file, GTK4/libadwaita bundled, launches; frozen build persists data to ~/.local/share/Rolodex). CI workflow (.github/workflows/build.yml) builds it on ubuntu-latest. Ships on the first v* tag.
  Shipped in v1.1.0: rolodex-linux-x86_64 (single-file PyInstaller, GTK4/libadwaita bundled). CI builds on ubuntu-latest and gates on a native --selftest before publishing to the GitHub Release.

- ✅ [ROLO-0031] **Self-contained Windows build (single .exe, no dependencies to install).**
  Why: the user wants a Windows version that needs no separate downloads.
  Scope: produce a bundled Windows executable via PyInstaller/Nuitka with the GTK4 + libadwaita runtime from MSYS2/gvsbuild and the cryptography wheel packed in. Major effort: GTK4/libadwaita on Windows is not turnkey (theme, DLLs, GI typelibs, icon themes must all be bundled), and libadwaita's Windows support lags. Investigate feasibility first; if bundling GTK proves impractical, this is the item where a more portable UI toolkit would be evaluated (a large architectural decision, flagged not decided).
  **Layman:** A single Windows .exe that just runs, with everything bundled inside.
  Kind: package.
  Source: user-request-2026-07-04.
  CI job added (.github/workflows/build.yml, windows-latest via MSYS2 UCRT64: gtk4 + libadwaita + python-gobject + cryptography, PyInstaller). Best-effort/untested from the Linux dev box; needs CI-run iteration to confirm the GTK bundle launches on Windows.
  Blocked (2026-07-04): CI builds the .exe on windows-latest (MSYS2 UCRT64) but the binary fails the --selftest gate — it hangs on launch (headless error dialog), meaning the GTK4/libadwaita typelibs/DLLs are not loading from the PyInstaller bundle. Withheld from v1.1.0. Next steps: force-collect the MSYS2 GI typelibs + GTK DLLs + GdkPixbuf loaders in the spec, and confirm on real Windows hardware (a Linux/Wine container does not help — it ships no GTK and Wine != real Windows). Needs a Windows tester for final verification.
  Resolved (2026-07-16): the MSYS2 GTK typelib/DLL bundling was fixed in the spec + workflow and the windows-latest --selftest now passes. Verified green on a GitHub native-runner build of all three OSes. Shipping in v1.2.0 as rolodex-windows-x86_64.exe (self-contained single .exe; unsigned). Build recipe extracted to packaging/windows-build.sh.

- ✅ [ROLO-0032] **Self-contained macOS build (single .app bundle, no dependencies to install).**
  Why: the user wants a macOS version that needs no separate downloads.
  Scope: produce a bundled .app (py2app / Briefcase / PyInstaller) with the GTK4 + libadwaita runtime (Homebrew/jhbuild) and cryptography embedded; code-sign and notarize for Gatekeeper. Same major caveat as the Windows build: GTK4/libadwaita on macOS is non-trivial to bundle and does not feel native. Investigate feasibility; shares the portable-toolkit question raised in ROLO-0031.
  **Layman:** A single macOS app you drag to Applications; everything is inside it.
  Kind: package.
  Source: user-request-2026-07-04.
  CI job added (.github/workflows/build.yml, macos-latest via Homebrew gtk4/libadwaita/pygobject3, PyInstaller, unsigned per user). Best-effort/untested; needs CI-run iteration. Unsigned .app requires right-click->Open past Gatekeeper (no Apple Developer account).
  Shipped in v1.1.0: rolodex-macos-arm64 (unsigned; right-click->Open past Gatekeeper). CI builds on macos-latest via Homebrew and passes the native --selftest gate. Signing/notarization is future work if an Apple Developer account is obtained.

- ✅ [ROLO-0039] **Publish release notes from CHANGELOG.md instead of an empty body.**
  build.yml's "Attach to Release" step uses softprops/action-gh-release@v3 with
  `files:` only -- no `body` and no `body_path`. So a v* tag creates the GitHub
  Release with an EMPTY body. Found on v1.3.1, which published with no notes at
  all and had to be corrected by hand with `gh release edit --notes-file`.

  releases.md section 5 wants the notes to be the changelog section verbatim.
  The fix is to extract that section in the workflow and pass it as body_path,
  so the release page, the annotated tag and CHANGELOG.md all carry one text.

  Note the matrix runs the attach step three times (once per OS). Whichever job
  lands first creates the release, so the body must be supplied identically by
  all three, or supplied by a separate single-run job that the three attach to.
  The second shape is the safer one -- three jobs racing to set a body is how
  they come to disagree.

  Also worth pinning while in there: the action is on a mutable major tag (@v3)
  rather than a commit SHA.
  Resolved 2026-09-18: a sparse checkout of CHANGELOG.md, an awk
  extraction (checked against the 1.3.1 section locally), and
  --notes-file. A tag with no CHANGELOG section fails before publishing.
  **Layman:** When a new version is published, the release page should show what changed instead of being blank.
  Kind: fix.
  Source: in-session-2026-08-27.

- ✅ [ROLO-0046] **Run the clipboard helpers off the GTK main thread.**
  copy_to_clipboard and read_clipboard both use subprocess.run(..., timeout=5) and are called
  from a button click and from a GLib timeout. A hung wl-paste freezes the UI for 5 s, or 10 s
  across _clear_clipboard_if_unchanged's read-then-write.

  The project already keeps the KDF and the update fetch off the main thread for exactly this
  reason. Either move both through a short-lived thread with GLib.idle_add, or drop the
  external tools for the async Gdk.Clipboard API -- which would also remove the per-platform
  tool list the macOS/Windows fix had to extend.
  Resolved 2026-09-18: one ThreadPoolExecutor(max_workers=1) per window
  runs copy and wipe in order; clear_clipboard_if_unchanged moved to the
  pure layer. Xvfb: a 2 s helper returns control in 3 ms.
  clipboard-auto-clear.md INV-15.
  **Layman:** Copying a password shells out to a helper program with a five-second limit, and it does that on the thread that draws the window — so if the helper hangs, the app freezes.
  Kind: fix.
  Source: review-code 2026-08-31 lane 6.
  Lanes: gui.

- ✅ [ROLO-0047] **Settle whether a re-ticked duplicate should import, and make preview and commit agree.**
  Two lanes found the same disagreement from opposite ends. import_entries dedups against the
  vault AND within the import file; ImportPreviewDialog computes its duplicate set from the
  vault only, so two identically-named entries in one file both render unmarked and
  pre-checked, and one is then silently skipped.

  Separately, _finish_import passes skip_duplicates=True, so a duplicate the user deliberately
  re-ticks is discarded -- the checkbox has no effect for exactly the rows it draws attention
  to.

  import-export-backup.md contradicts itself here: INV-7 says "only checked entries import",
  which reads as a promise that checked entries DO import, while its own Notes record the
  skip_duplicates behaviour. The spec needs deciding before the code moves, so this is a
  review-contract item first. The preview is the user's consent surface for a bulk write into
  an encrypted vault; whichever way it is settled, it must not show one thing and do another.
  Resolved 2026-09-18 (user decision: a tick means import):
  duplicate_flags drives the preview marker and covers in-file
  duplicates; _finish_import passes skip_duplicates=False. Spec
  INV-6/7/8 amended as built.
  **Layman:** The import preview lets you tick a duplicate entry, then throws it away anyway. Either the tick should work or it should not be offered.
  Kind: doc-fix.
  Source: review-code 2026-08-31 lanes 3 and 8.
  Lanes: import-export.

- ✅ [ROLO-0048] **Store entry timestamps with a timezone.**
  add_entry and update_entry write datetime.now().isoformat() -- naive local time. Across a
  timezone change or a DST fall-back, `modified` can precede `created`, and the detail pane
  renders the value with no offset marker.

  entries-and-fields.md INV-1 says only "ISO-8601 strings", which this technically satisfies,
  so the spec needs a sentence too. The fix itself is datetime.now().astimezone().isoformat(),
  but it is queued rather than done inline because existing vaults hold naive values: readers
  must tolerate both forms, and whether to rewrite old timestamps on migration is a decision,
  not an edit.
  Resolved 2026-09-18 (user decision: leave old values): now_iso()
  writes the offset; old naive values stay; entries-and-fields.md INV-1
  amended.
  **Layman:** Saved-at times have no timezone, so a vault carried to another country — or across a clock change — shows edits in the wrong order.
  Kind: fix.
  Source: review-code 2026-08-31 lanes 3, 6, 7.
  Lanes: data-model.

- ✅ [ROLO-0049] **Declare the GTK and libadwaita minimum versions the code already requires.**
  Two hard floors are used with no minimum stated in README.md, requirements.txt, the
  packaging scripts or the workflows:

  - Gtk.CssProvider.load_from_string (do_startup) is GTK 4.12+. Debian bookworm ships 4.8, so
    this is an AttributeError before any window appears. Using load_from_data(CUSTOM_CSS.encode())
    instead would drop the floor to 4.0.
  - Adw.Dialog, set_can_close, close-attempt, force_close and Adw.AlertDialog are libadwaita
    1.5+. On a distro shipping 1.4 the whole editor stack fails at attribute lookup.

  Verify both floors against the real API history before writing them down -- the lanes read
  them from usage, not from a compatibility table.
  Resolved 2026-09-18: floors read from the installed GIRs - libadwaita
  1.5 (Dialog, AlertDialog, force_close, get_visible_dialog), GTK 4.12
  (load_from_string). toolkit_too_old() exits with a message; README
  states both.
  **Layman:** The app needs fairly recent versions of its UI libraries but never says so, so on an older Linux it fails at startup with a confusing error.
  Kind: doc.
  Source: review-code 2026-08-31 lanes 8 and 9.
  Lanes: packaging.

- ✅ [ROLO-0050] **Bound the size of a chosen import file.**
  parse_text_file reads the whole user-chosen file into memory and re.splits the entire string.
  A mis-picked multi-GB file is an OOM rather than a message. The regex itself is not
  ReDoS-prone -- [^:]+? cannot overlap the literal colon, so backtracking is linear.

  Queued rather than fixed because the ceiling is a number somebody has to choose, and it
  should be stated in import-export-backup.md rather than only in the code.
  Resolved 2026-09-18: MAX_IMPORT_BYTES = 10 MB, checked on fstat and on
  the read. Spec INV-5a.
  **Layman:** Picking a huge file by mistake in the import dialog will make the app run out of memory and die, with no message.
  Kind: security.
  Source: review-code 2026-08-31 lanes 3 and 7.
  Lanes: import-export.

- ✅ [ROLO-0051] **Guard the update check and download against re-entry.**
  _on_check_updates and _start_update_download take no re-entrancy guard, so repeated menu
  clicks spawn N threads and N offer dialogs, and two accepted offers give two concurrent
  downloads racing on the same os.replace.

  The INV-15 cancellation flag added in this audit makes the teardown correct but does not make
  the start path idempotent -- a second download still begins. Wants a simple in-flight flag on
  MainWindow, plus disabling the menu item while a check or download is running.
  Resolved 2026-09-18: MainWindow._update_busy covers check, offer and
  download; the check-updates action is disabled while it is held.
  **Layman:** Clicking “Check for updates” repeatedly starts a new check each time, and accepting two update offers downloads twice at once.
  Kind: fix.
  Source: review-code 2026-08-31 lane 6.
  Lanes: updater.

- ✅ [ROLO-0052] **Turn on mypy's untyped-def checking and annotate the public signatures it then reports.**
  coding-standards.md requires type hints on every public function signature. mypy runs clean
  because unannotated defs are UNCHECKED by default -- so roughly twenty functions are
  reported as passing without being analysed at all.

  Three review lanes independently found unannotated public signatures and independently tagged
  it a tool gap, which is the strongest signal in the run that the checker is not doing what
  the standard assumes.

  Two parts, in order: add the annotations, then enable --disallow-untyped-defs so it cannot
  regress. Doing it the other way round turns the whole file red at once. This is check-code's
  tool set, not the project's CI gate, so it also wants recording wherever that calibration
  lives.
  Resolved 2026-09-18: mypy.ini sets check_untyped_defs, so every body
  is analysed; it found two real issues (an asset name that could be
  None, a mistyped reassignment). Every pure-layer def is annotated,
  enforced by test_ROLO0052_pure_layer_functions_are_annotated since
  mypy cannot scope disallow_untyped_defs to half a file. mypy now runs
  in ci.yml and CI-local.sh.
  **Layman:** The type checker is skipping about twenty functions because they have no type labels, so it reports the code as clean without having looked at them.
  Kind: chore.
  Source: review-code 2026-08-31 lanes 3, 4, 8 (tool gap).
  Lanes: tooling.

- ✅ [ROLO-0057] **Run review-contract over the four spec claims this audit falsified.**
  Four document-side findings, each verified against source, none fixable without deciding
  which side is authoritative. Grouped because they want one review-contract pass, not four.

  1. entries-and-fields.md INV-9 -- "the value entry's visibility always tracks the Hide
     checkbox, so a field is never shown in cleartext while it will be saved as sensitive" is
     falsified by the peek toggle (ROLO-0021), which is a deliberate, commented feature. The
     DOCUMENT is the wrong side. Its Notes are also stale: they call built-in password
     generation a roadmap item, and it shipped.

  2. ROLO-0037 D5 -- says the update entry is "disabled with a tooltip when
     is_update_supported() is False". The disable is there; a Gio.Menu model item cannot carry a
     tooltip in GTK4, so the promise is unimplementable as written. The DOCUMENT is the wrong
     side; the manual action already compensates with an explanatory dialog.

  3. ROLO-0037 D5 again -- justifies keeping the update preferences out of the vault "because
     the check runs at startup while the app is locked", and INV-4 says it "runs correctly while
     the app is locked". The invariant holds (no vault dependency), but the check is scheduled
     from MainWindow.__init__, which only exists AFTER a successful unlock. So a user who leaves
     Rolodex at the lock screen is never told about a release. Cannot tell from the documents
     which side is intended.

  4. vault-format-and-crypto.md INV-16 -- claims an interrupted write "leaves no temp behind"
     for "a crash, a full disk, a power cut". write_private_file unlinks only on `except
     Exception`, so a KeyboardInterrupt/SystemExit (both BaseException) or a power cut leaves a
     .rolodex-*.tmp holding the full ciphertext in the vault directory. Only the disk-full case
     is actually covered. Either narrow the claim or widen the handler.

  Also for that pass: INV-15's test surface reads "none -- GTK-layer behaviour, verified by
  hand", and two lanes independently found its teardown clause had no implementing code at all.
  Whatever that hand-verification exercised, it was not this. The clause is implemented as of
  this audit; the spec should say how it is now checked.
  Resolved 2026-09-18. (1) entries-and-fields.md INV-9 now describes the
  view-only peek; the stale ROLO-0004 note is corrected. (2) ROLO-0037
  D5 describes the explanatory dialog; a Gio.Menu item cannot carry a
  tooltip. (3) User decision: the check runs after unlock. D5, INV-4,
  DESIGN.md and SECURITY.md now say so. (4) vault INV-16 had already
  been narrowed by ROLO-0060. INV-15's test surface was updated in batch
  2. No review-contract run: each edit records what was built, which
  CLAUDE.md rule 14 exempts from the gate.
  **Layman:** Four places in the design documents now describe behaviour the code does not have. Each needs a decision about which side is wrong.
  Kind: doc-fix.
  Source: review-code 2026-08-31 lanes 2, 4, 8, 9.
  Lanes: docs.

- ✅ [ROLO-0061] **Write the missing specs for five shipped features that have no contract at all.**
  docs/specs/ holds six feature specs. These five shipped features have NONE, so a reviewer has
  no contract to judge them against and a change has nothing to conform to:

  - ROLO-0002 auto-lock on idle + manual Lock. Lane 5 judged the activity-tracking defect
    against a CODE COMMENT because there was nothing else, and that comment turned out to be
    the thing that was wrong.
  - ROLO-0003 clipboard auto-clear. Lane 6 could not tell whether "a lock must clear the
    clipboard" was a requirement or its own inference, and had to say so rather than rule.
  - ROLO-0004 built-in password generation.
  - ROLO-0006 TOTP / live 2FA codes -- the largest gap. Its whole contract today is six lines of
    CLAUDE.md, one line of DESIGN.md and a ROADMAP entry, so the digit range, the period bounds,
    the >=80-bit floor and the label-keyword list were all reviewed against the RFCs alone.
  - ROLO-0021 the peek/eye toggle, which is the feature that falsifies entries-and-fields.md
    INV-9 (see ROLO-0057).

  Password health (audit_passwords) is a sixth: it is not a roadmap feature of its own but it is
  user-visible, and lane 3 could not settle whether "duplicate" and "reused" are two checks or
  one because nothing states it.

  Each wants spec-format.md's §1 test applied first -- several may honestly not need a full
  spec, and that is a legitimate outcome. What is not legitimate is the current state, where
  nobody has asked.
  Resolved (2026-09-02): spec-format.md §1's test applied to all five features
  first, as this item asked. Three needed a spec and now have one; two are
  recorded skips, which §1 names as a legitimate outcome.

  WRITTEN:
  - docs/specs/totp-codes.md — the largest gap, and the clearest trigger: the
    otpauth:// Key URI is a contract something else binds to, and the detection
    rules, the digit/period bounds and the 80-bit floor were reviewable against
    the RFCs alone. 22 invariants.
  - docs/specs/auto-lock.md — a security boundary plus a config key
    (idle_lock_seconds), and edge cases nobody holds in their head: the sampling
    interval, the monotonic clock, and the teardown order at lock. 16 invariants,
    one of them (INV-4a, the CAPTURE propagation phase) a detail I had omitted
    from the draft and caught by checking the code rather than trusting it.
  - docs/specs/clipboard-auto-clear.md — config key clipboard_clear_seconds, a
    security boundary, and the clear-only-if-unchanged rule with its
    trailing-newline and no-reader-available branches. 13 invariants.

  SKIPPED, with reasons:
  - ROLO-0004 password generation. One subsystem, obvious in shape, cheap to
    redo, and nothing else binds to it. §1's skip case exactly. The invariant
    worth having (a generated password includes at least one character from each
    enabled class) is a test, not a document.
  - ROLO-0021 the peek/eye toggle. One subsystem, view-only, never persists. Its
    real problem is not a missing spec but that it falsifies
    entries-and-fields.md INV-9's "the value entry's visibility always tracks the
    Hide checkbox" — which is ROLO-0057, already filed. A new document would not
    fix that sentence.
  - Password health (audit_passwords) was the sixth candidate named here. Its
    open contract question -- what "reused" means -- was settled by the user this
    session and implemented as ROLO-0066, so the ambiguity that made it a
    candidate is gone.

  These are RETROACTIVE specs, so per docs/specs/README.md they carry no Status
  line and no review loop log, and the cold-read gate that README specifies is
  for specs written BEFORE implementation. Global CLAUDE.md rule 14 points the
  same way: a document recording what was actually built has nothing left to
  protect, because the build was the review. A gate on them is therefore
  available but not owed; ROLO-0082 records the offer rather than an obligation.
  **Layman:** Five features that are finished and in use were never written down anywhere, so there is nothing to check them against when they change.
  Kind: doc.
  Source: review-code 2026-08-31 lanes 2, 3, 6 (each hit the gap independently).
  Lanes: docs.

- ✅ [ROLO-0062] **Run review-contract over docs/security-standards.md §2, which this audit rewrote.**
  The audit pass rewrote security-standards.md §2. It had prescribed
  `os.open(path, O_WRONLY|O_CREAT|O_TRUNC, 0o600)` for every secret write -- the pre-1.3.1 form,
  which a contributor following it literally would have used to reintroduce the non-atomic write
  and silently undo INV-16. It now routes every secret write through write_private_file, adds
  the explicit ban on shutil.copy2-then-chmod, and adds a clause for the signing key as a fourth
  class of secret file. The project CLAUDE.md carried the same stale claim and was corrected in
  the same commit.

  Why this is filed rather than closed: security-standards.md is a STANDARD, and under global
  CLAUDE.md rule 14 the test is "would someone conforming to this document now do something
  different?" -- which for this edit is plainly yes. That makes it a direction change owing a
  `review-contract <path> --genre standard` cold read, and that gate has NOT been run. The
  commit body records the same thing.

  The edit is believed correct and is strictly better than what it replaced; this is about the
  gate being owed, not about doubting the content.
  Resolved (2026-09-02): gate run as `review-contract docs/security-standards.md
  --genre standard`. Three loops, three cold lanes each, cap reached.
  **Twelve verified findings, twelve fixed, one dismissed and recorded.**

  Not one Q1 across three loops -- every factual claim the standard makes about
  the code held, including four the lanes could not settle and the orchestrator
  resolved by opening the code. What the document got wrong was internal
  coherence, and two findings could only be settled by RUNNING something:
  applying rule 2's helper to a signing key would silently destroy it
  (write_private_file overwrote an existing file; O_EXCL raised FileExistsError),
  and the retired O_TRUNC form cost the permission guarantee as well as
  atomicity (re-opening a 0644 file with mode 0o600 left it 0644).

  The sharpest finds: rule 2 forbade shutil.copy2 + chmod while citing a spec
  that prescribed it (all three lanes, loop 1); rule 1 forbade temp files holding
  field values while rule 2 mandated one for the plaintext export (two lanes,
  loop 2); and the merge checklist twice tested something weaker than the rule it
  gates, so a reviewer could tick the box on the exact code the rule forbids.

  Collateral corrected in four neighbouring documents rather than carried into
  the subject: vault-format-and-crypto.md INV-5 and INV-9,
  import-export-backup.md INV-9 and INV-15, SECURITY.md's permissions table (the
  outward-facing document this standard says must agree with it), and
  dependency-management-standards.md's pin exception.

  Cap verdict: two of loop 3's three findings landed on text this run wrote, so
  by the measure it is a violent cap -- the review of the document as it stands
  ends here and a fourth loop is not filed. Size is not the signal; the subject
  is 105 lines. About a quarter of the twelve findings anchor inside the span
  this item named, so the run was mostly audit rather than gate.

  Loop log: docs/review-2026-09-02-security-standards.md. Two orchestrator packet
  defects are recorded there honestly -- both were mis-cut source windows, and in
  both cases every lane routed the discrepancy to Open questions rather than
  filing a false finding.
  **Layman:** A rule book that told developers to do the wrong thing was corrected, but the correction has not itself been reviewed.
  Kind: doc-fix.
  Source: close-findings 2026-08-31 (surfaced by the sweep; recorded in commit 5db68d2).
  Lanes: docs.

- ✅ [ROLO-0063] **Preference and config writes report success when the write was swallowed.**
  _on_toggle_auto_updates calls set_update_check_enabled(enabled) and then unconditionally
  toasts "Rolodex will check for updates on startup". save_config swallows OSError by design, so
  a preference that failed to persist is reported to the user as set, and the app is not in fact
  checking for updates.

  ROLO-0037 INV-7 licenses the silent drop for the SKIP-a-version case explicitly -- "a skip that
  cannot be written is dropped silently" -- and says nothing about the opt-in itself, which is the
  one preference the whole feature's security value depends on.

  The audit pass made save_config atomic, which removes the truncation route to losing it, but
  not this one: a read-only directory or a full disk still fails silently. Fix: have save_config
  report success, and toast the failure for the opt-in specifically.
  Resolved 2026-09-18: save_config and set_update_check_enabled return
  bool; the opt-in toggle toasts the failure and leaves the checkbox
  unchanged. Spec INV-7 amended.
  **Layman:** Turning on automatic update checks says it worked even when the setting could not be saved — so it silently goes back to off.
  Kind: fix.
  Source: review-code 2026-08-31 lane 6 (verified, not fixed in the audit pass).
  Lanes: updater, gui.

- ✅ [ROLO-0064] **The plaintext export stages its temp in the directory the user picked.**
  write_private_file stages `.rolodex-*.tmp` in the DESTINATION directory, which is correct and
  necessary for the vault (INV-10 requires a same-filesystem os.replace) but is a different
  trade for the plaintext export, whose destination is wherever the user pointed the file
  chooser -- plausibly a cloud-synced or shared folder.

  The temp is created 0600 and unlinked on the way out, so the exposure is narrow. A SIGKILL or
  a power cut leaves decrypted credentials as a dotfile in that directory, and ROLO-0060's
  BaseException gap widens the window to include Ctrl-C.

  Two defensible answers and the choice is the work: document it in
  import-export-backup.md as accepted, or accept a non-atomic 0600 os.open for the export alone,
  where atomicity buys much less than it does for the vault.
  Resolved 2026-09-18 (user decision: accept and document):
  import-export-backup.md INV-15a records the same-directory temp and
  its residue on SIGKILL or power cut. No code change.
  **Layman:** Exporting your passwords briefly writes a hidden copy into whatever folder you chose — which might be a shared or cloud-synced one.
  Kind: security.
  Source: review-code 2026-08-31 lane 7 (verified, not fixed in the audit pass).
  Lanes: import-export.

- ✅ [ROLO-0065] **Two diverged implementations of “same name, case-insensitively”.**
  import_entries compares `e["name"].lower()`; find_entry_by_name compares
  `name.strip().lower()`. ROADMAP ROLO-0023 explicitly directed the second to "reuse the same
  case-insensitive comparison used by import_entries", and it added .strip() instead.

  Unreachable through normal paths today because both writers strip before storing, so it bites
  only a hand-edited, legacy or restored vault holding an untrimmed name -- which is exactly the
  population ROLO-0060 and the migrate_vault guard are about. Fix: one helper, both callers.
  Resolved 2026-09-18: name_key() is the one rule; find_entry_by_name,
  duplicate_flags and import_entries all use it.
  **Layman:** Two places in the code decide whether two entries have the same name, and they disagree about spaces.
  Kind: fix.
  Source: review-code 2026-08-31 lane 3 (verified, not fixed in the audit pass).
  Lanes: data-model.

- ✅ [ROLO-0066] **Decide what “reused” means in the password health report.**
  audit_passwords counts occurrences of a value across all sensitive fields, so an entry holding
  "Password" and "Password (recovery copy)" with the same value is reported "Reused x2" though
  the secret is used in exactly one place.

  The code matches its own docstring and ROADMAP ROLO-0009's wording -- "more than one sensitive
  field" -- so this is the CONTRACT being questioned rather than the implementation being wrong.
  Counting distinct entry_ids per value is the alternative.

  Lane 3 also could not settle whether the lane contract's "duplicate detection" is a third check
  or a second word for reuse; there is no mechanism for a third. Settling both belongs with the
  missing password-health spec.
  Resolved (2026-09-02): settled by the user as "reuse means across entries".
  audit_passwords now counts distinct entry ids per secret value rather than
  sensitive fields, so two fields inside one entry -- a password and its backup
  password -- are one account and are not flagged. reuse_count changes meaning
  with it, from fields to entries; it is returned but never displayed, and the
  only consumer of the finding is the boolean. Two regression tests added and
  proved red against a mutant that restores per-field counting. The pre-existing
  test_audit_passwords_detects_reuse_across_entries still passes unchanged.
  **Layman:** The health report can tell you a password is “reused twice” when it is only stored once, in two fields of the same entry.
  Kind: investigate.
  Source: review-code 2026-08-31 lane 3 (verified; a contract question, not a defect).
  Lanes: data-model.

- ✅ [ROLO-0067] **Imported entries always land uncategorised, and nothing says whether that is intended.**
  import_entries calls add_entry with name, fields and notes and never passes a category, so
  every imported entry gets "". Neither import-export-backup.md nor categories.md says whether
  that is the intended behaviour or an omission.

  Small on its own; filed because it is a promise nobody made either way, and the import preview
  (ROLO-0047) is being revisited anyway -- offering a target category there would be the natural
  place if the answer is that it should be settable.
  Resolved 2026-09-18 (user decision: add a picker): 'Add to category'
  ComboRow on the import preview; import_entries(category=). Spec
  INV-7a.
  **Layman:** Importing from a text file drops every entry into no category at all.
  Kind: fix.
  Source: review-code 2026-08-31 lane 3 (verified; unstated in either spec).
  Lanes: import-export.

- ✅ [ROLO-0068] **TOTP robustness: unvalidated direct-call arguments, and no clock-skew signal.**
  Two items from the same lane.

  VALIDATION: totp_code's digits, period and algorithm are validated in _parse_otpauth_uri and
  nowhere else. _TOTP_HASHES[algorithm] raises KeyError, `// period` raises ZeroDivisionError,
  and struct.pack(">Q", counter) raises struct.error for a negative counter (a system clock set
  before 1970). Latent rather than live -- both real call sites receive a validated config -- so
  this is a guard on a public function, not a bug fix.

  CLOCK SKEW: RFC 6238 §6 requires prover and validator to agree on time. A machine whose clock
  has drifted emits wrong codes with no user-visible indication, and it presents to the user as
  "the site rejected my code" with nothing pointing at the real cause. The fix is UI-side -- a
  hint in the detail pane when the system clock looks unsynchronised -- and wants stating in the
  missing TOTP spec first.
  Progress 2026-09-18: totp_code validates its arguments;
  clock_synchronized() reads timedatectl. The detail-pane hint and its
  spec invariant are still to do.
  Resolved 2026-09-18: clock_synchronized() once per unlock off the main
  thread; an explicit 'no' adds a subtitle to Code rows. totp-codes.md
  INV-23, INV-24.
  **Layman:** If your computer's clock drifts, your 2FA codes are silently wrong and the app gives no hint why.
  Kind: fix.
  Source: review-code 2026-08-31 lane 2 (verified, not fixed in the audit pass).
  Lanes: totp, gui.

- ✅ [ROLO-0079] **Decide whether the 8-character master password floor is still the right one.**
  MIN_PASSWORD_LENGTH = 8. The master password is the ONLY protection on a file an attacker can
  brute-force offline as fast as their hardware allows -- SECURITY.md says so itself, and there is
  no recovery path.

  NIST SP 800-63B permits an 8-character floor for memorized secrets, so this is not a breach;
  OWASP ASVS V2.1.1 requires 12, and this is a key-derivation passphrase rather than a
  server-side credential with rate limiting behind it. security-standards.md §3 pins ITERATIONS
  and the salt size and states no password minimum at all, so nothing is currently violated --
  the floor is simply low and undocumented.

  If raised: apply it to NEW vaults and password changes only (rolodex.py's two validation sites),
  and leave existing vaults unlockable -- locking someone out of their own data to enforce a
  policy change is worse than the policy gap. Whichever way it is settled, it belongs in
  security-standards.md §3 rather than only in a constant.
  Resolved (2026-09-02): MIN_PASSWORD_LENGTH raised from 8 to 12 on the user's
  call, per OWASP ASVS. Verified first that this locks nobody out: the constant
  gates only vault creation (rolodex.py:1360) and the change-password dialog
  (rolodex.py:3404), plus the generator's lower slider bound; unlock never
  re-checks length, so an existing vault with a shorter password still opens.
  master-password.md INV-2/INV-10 and the README's first-launch line updated in
  the same change. Locked by a floor test in the shape of the KDF iteration
  floor -- the value may be raised, never lowered below 12.
  **Layman:** The shortest master password Rolodex accepts is 8 characters, which is on the low side for the one password protecting everything.
  Kind: security.
  Source: review-code 2026-08-31 lane 1 (verified, not fixed in the audit pass).
  Lanes: crypto.

- ✅ [ROLO-0080] **Structural hardening of the updater's HTTP layer.**
  Two observations from the same lane, neither a live defect, both worth recording so they are
  not rediscovered.

  - _opener() uses urllib.request.build_opener, which still registers the default HTTPHandler.
    So plain http:// remains reachable AT THE URLLIB LAYER and only _require_https keeps it out.
    Passing an explicit handler set would make the https-only property structural rather than
    enforced by a check that a future edit could bypass. The check itself is correct today and is
    re-applied on every redirect hop (INV-9).
  - download_and_verify reads the whole asset (up to MAX_UPDATE_BYTES = 250 MB) into RAM to
    verify it. cryptography's Ed25519 needs the full message, so a streaming verify is not
    available, and the cap is what sizes the peak -- this is recorded as a known consequence
    rather than something to fix. Revisit only if the cap is ever raised substantially.

  Also noted: _opener() rebuilds an SSLContext and re-parses certifi's CA bundle on each of the
  three requests a check-and-download makes. Cheap to cache, and purely a cost item.
  Resolved 2026-09-18: _opener is an OpenerDirector with HTTPS,
  redirect, error and UnknownHandler only, so http:// is 'unknown url
  type'; _tls_context() is built once. The whole-asset-in-RAM verify
  stays as recorded (Ed25519 needs the full message).
  **Layman:** The update code disallows insecure connections by a check rather than by construction, and holds an entire downloaded file in memory to verify it.
  Kind: security.
  Source: review-code 2026-08-31 lane 4 (verified; defence-in-depth, not live defects).
  Lanes: updater.

- ✅ [ROLO-0081] **Run review-contract over the two documents this session gave new rules: the vault spec and the dependency standard.**
  ROLO-0043 added INV-17 to docs/specs/vault-format-and-crypto.md: the KDF runs
  once per credential rather than once per save, the `_with_key` siblings carry
  an already-derived key, a key must only be written alongside the salt it was
  derived from, and the derived key is cleared wherever the password is.

  Under global CLAUDE.md rule 14 the test is "would someone conforming to this
  document now do something different?" -- and the answer is plainly yes: a new
  save path written against the spec before this edit would call save_vault and
  silently reintroduce the defect ROLO-0043 removed. That makes it a direction
  change owing `review-contract docs/specs/vault-format-and-crypto.md
  --genre spec`, which has NOT been run.

  The same commit also added a matching convention bullet to the project
  CLAUDE.md, which is a built-under document and carries the same obligation.

  Two corrections landed in the same commit and are NOT what this item is about,
  since neither changes what a conformer builds: the spec's Notes said the
  password-change handler "calls `_save`" when it has always written directly so
  it can order the write before adopting new credentials, and CLAUDE.md placed
  the pure/GUI boundary at "roughly the first 590 lines" when the banner sits far
  below that.

  The edits are believed correct; this is about the gate being owed.
  Progress (2026-09-02): a second document joins this item.
  `docs/dependency-management-standards.md` gained a precedence rule during
  ROLO-0062's loop 3 -- its forced-older-pin exception now says outright that it
  cannot take a dependency below a security floor, naming
  `security-standards.md`'s `cryptography >= 44.0.0`.

  That is a direction change for anyone reading only that document: before it,
  a conformer facing a break fixable at 43.x would pin there with an inline
  reason and a ledger row, exactly as that standard's process instructs, and ship
  a crypto library with known CVEs. So it owes
  `review-contract docs/dependency-management-standards.md --genre standard`,
  which has NOT been run.

  Both documents on this item are believed correct. What is owed is the gate.
  Resolved (2026-09-02): both gates run and closed at their caps.

  vault-format-and-crypto.md, genre spec, cap 2. Loop 1 Q1 3 / Q2 1 / Q3 1 -- five
  verified, five fixed. Loop 2 Q1 2 / Q2 2 -- four verified, four fixed. Violent
  cap: three of loop 2's four landed on loop 1's own text. The gate does not
  re-arm on this text; the spec routes to implementation.

  dependency-management-standards.md, genre standard, cap 3. Loop 1 six fixed,
  loop 2 five fixed, loop 3 seven fixed. Violent cap: every one of loop 3's seven
  landed on text this run wrote.

  Twenty-two verified findings fixed across five loops. The best of them landed on
  INV-17 itself -- the text that armed this item -- which claimed all three
  _with_key siblings take an already-derived key when two take a password and
  derive internally, a signature that cannot exist because the salt lives inside
  the file being opened.

  Records: the spec carries its loop log as section 12; the standard's is in
  docs/review-2026-09-02-dependency-management-standards.md, per this project's
  convention for standards.

  Filed rather than fixed: ROLO-0083 (master-password.md ordering), ROLO-0084
  (security-standards.md's "one security-critical dependency"), and two design
  decisions annotated onto ROLO-0005.

  Procedural defect recorded in the spec's loop-2 row: a project-wide
  workspace_search returns the loop-log row from the unscrubbed original, so
  scrubbing does not withhold review history from a lane that searches the tree.
  Two lanes disclosed it unprompted.
  **Layman:** A rule about how the vault must be saved was added to the design document, and that addition has not itself been reviewed by a fresh pair of eyes.
  Kind: doc-fix.
  Source: in-session-2026-09-02 (ROLO-0043 implementation).
  Lanes: docs, crypto.

- 💭 [ROLO-0082] **Optionally cold-read the three retroactive specs ROLO-0061 wrote.**
  ROLO-0061 produced docs/specs/totp-codes.md, auto-lock.md and
  clipboard-auto-clear.md. Filed as CONSIDERED rather than PLANNED, because the
  gate is available but not owed, and recording it as owed would be false.

  Two rules agree on that. docs/specs/README.md says the review-contract gate is
  for specs written BEFORE implementation, and marks retroactive specs as
  carrying no Status line and no loop log -- which these do not. Global CLAUDE.md
  rule 14 exempts a document that records what was actually built, on the grounds
  that a cold read before implementation has nothing left to protect once the
  code exists.

  What a gate would still buy is a check that each invariant matches the code,
  since these were extracted by one reader in one pass. That is real value, just
  not an obligation. Two invariants were already corrected that way before the
  files landed -- the CAPTURE propagation phase in auto-lock.md INV-4a, and the
  immediate first tick in totp-codes.md INV-21 -- both found by opening the code
  rather than trusting the draft.

  If it is run: `review-contract docs/specs/<name>.md --genre spec`, cap 2 each.
  Distinct from ROLO-0081, which covers two documents that DID gain new rules and
  therefore do owe a gate.
  **Layman:** Three newly written descriptions of how existing features work could be checked by a fresh reader, but nothing depends on that happening.
  Kind: doc.
  Source: in-session-2026-09-02 (ROLO-0061).
  Lanes: docs.

- ✅ [ROLO-0083] **master-password.md states adopt-then-save, where the code and the vault spec both require save-then-adopt.**
  docs/specs/master-password.md INV-11 reads "On success the session password is
  replaced, a **new random salt** is generated, and the vault is re-encrypted and
  saved with the new password + salt" -- adopt, then save.

  The code does the opposite, deliberately. `_finish_change_password` calls
  `save_vault_with_key` first and only then assigns `self.password`, `self.salt`
  and `self._key`, and its own docstring says why: the other order rotated the
  session credentials unconditionally, so a failed write left the session holding
  credentials the on-disk vault did not use -- the change looked like it had not
  taken, and the next save silently re-encrypted the vault under a password the
  user may never have written down, with no recovery path.

  vault-format-and-crypto.md's Notes state the correct order, so the two specs
  disagree and master-password.md is the stale side.

  Fix: reword INV-11 to make the ordering explicit -- the vault is re-encrypted
  and written first, and the session password, salt and key are adopted only once
  that write has landed.

  Filed rather than fixed inline: it is a neighbouring document's rule, and the
  review-contract run that found it had vault-format-and-crypto.md as its subject.
  Reordering INV-11 changes what a conformer builds, so the edit owes its own
  rule-14 gate.
  Resolved 2026-09-18: master-password.md INV-11 now states
  write-then-adopt. Rule 14: the code already does this, so the edit
  records what was built and does not re-arm the gate.
  **Layman:** A design document describes the password-change steps in the wrong order, which could lead someone to rebuild it in a way that loses your new password if the save fails.
  Kind: doc-fix.
  Source: review-contract 2026-09-02 loop 1 on vault-format-and-crypto.md (out-of-scope finding, one lane).
  Lanes: docs, crypto.

## Low priority / nice-to-have

- ✅ [ROLO-0013] **Undo for entry and category deletion.**
  Why: deletion is immediate and permanent; the confirm dialog is the only guard.
  Scope: keep the deleted record in memory and offer Undo via the existing toast overlay for a few seconds before the save is finalised.
  Moved to planned 2026-12-09 (weekly considered review; user chose it).
  Nothing blocks it.
  Built 2026-12-09 in 9c039bf; review fixes in f8b5d6d. Unreleased:
  ships with the next version.
  **Layman:** A brief 'Undo' after deleting so an accidental delete is recoverable.
  Kind: enhancement.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0014] **Pin or favourite frequently used entries to the top.**
  Why: quality-of-life for users with large vaults.
  Scope: a per-entry 'pinned' flag (schema addition — version bump + migrate_vault) and a pinned group rendered first in _refresh_list.
  Moved to planned 2026-12-09 (weekly considered review; user chose it).
  Nothing blocks it.
  Right-click menu and Ctrl+P. A pinned entry is listed at the top only.
  **Layman:** Keep your most-used logins pinned at the top of the list.
  Kind: feature.
  Source: in-session-2026-07-04.
  Blocked-by: ROLO-0116.

- ✅ [ROLO-0026] **Remember and restore the last-selected entry across sessions.**
  Why: the app already persists window geometry to .rolodex.conf; restoring the last selection is a cheap continuity win.
  Scope: store the last-selected entry id (and optionally scroll position / collapsed-category state) in .rolodex.conf and reselect on launch. Config-only; no vault change.
  Resolved 2026-09-18: LAST_ENTRY_KEY (`last_entry_id`) in
  .rolodex.conf, written by _lock and by close-request, restored through
  _refresh_list(select_id=...) when the id is in the vault. Driven on
  Xvfb (lock -> reopen shows the entry's detail) and covered by
  test_ROLO0026. Collapsed-category state was not added.
  **Layman:** Reopen the app where you left off, on the same entry.
  Kind: ux.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0029] **Provide a documented sample import file and format reference.**
  Why: the text-import format (blank-line-separated blocks, 'Label: value' lines) is only described in the import spec; new users have nothing to copy.
  Scope: add examples/sample-import.txt plus a short format section in the README, kept in sync with parse_text_file (spec: docs/specs/import-export-backup.md).
  Resolved 2026-09-18: examples/sample-import.txt and README § Importing
  a list. test_ROLO0029_sample_import_file_parses_as_documented keeps
  the sample and the parser in step.
  **Layman:** A ready-made example file showing exactly how to format data for import.
  Kind: doc.
  Source: in-session-2026-07-04.

- ✅ [ROLO-0033] **Document the project's versioning standard (SemVer).**
  Adds docs/versioning-standards.md (MAJOR.MINOR.PATCH per SemVer, with Rolodex-specific rules for what counts as each — the vault format is the breaking-change hinge) and links it from CONTRIBUTING.md's Standards list. Formalises the practice the CHANGELOG already claimed ('aims to follow Semantic Versioning').
  **Layman:** Write down the rule for version numbers so it's clear when to bump the big, middle, or last number.
  Kind: doc.
  Source: user-request-2026-07-17.

- ✅ [ROLO-0034] **Track and cancel the clipboard auto-clear timer on lock/close.**
  The clipboard auto-clear GLib.timeout (ROLO-0003) is fire-and-forget: its source id is never stored, so it isn't cancelled when the vault locks or the window closes. Harmless today (the callback clears the clipboard safely regardless), but fragile if the callback ever grows to touch window state. Track the source id alongside the TOTP/search timers and cancel it in the same lock/close paths. Surfaced by the 2026-07-17 debt sweep (source-audit lane).
  Resolved 2026-09-18: the timer id was already tracked and cancelled on
  lock; close-request now applies the lock's clear too. INV-14.
  **Layman:** Tidy up a background timer so it can't fire after the window it belongs to is gone.
  Kind: refactor.
  Source: debt-sweep-2026-07-17.

- ✅ [ROLO-0035] **Fill remaining info-level pure-logic test gaps (derive_key KAT, delete_entry, list_entries).**
  The 2026-07-17 debt sweep added tests for field_category, load_vault magic-byte reject, is_sensitive_label, import_entries, parse_text_file edge rules, update_entry/rename_category timestamp behaviour, tampered-ciphertext, create_vault, and atomic write_private_file (suite 36 -> 49). Remaining info-level gaps deferred: a derive_key known-answer test on a fixed salt/password (locks the exact PBKDF2 contract), and trivial delete_entry / list_entries coverage.
  Resolved 2026-09-18: derive_key checked against hashlib's independent
  PBKDF2; delete_entry and list_entries covered.
  **Layman:** A few more small safety-net tests for the least-risky helper functions.
  Kind: test.
  Source: debt-sweep-2026-07-17.

- ✅ [ROLO-0040] **Run the contract gate on documentation-standards.md.**
  Two rules were added to the Style section on 2026-08-27 at the user's
  instruction: don't write counts or line numbers, and every claim must be
  checkable.

  That changes direction for anyone writing docs under this standard -- a
  conformer now writes "the offer table" where they would have written "the
  ten-case table" -- so CLAUDE.md rule 14's test answers yes and the cold-read
  gate is owed on it.

  It was NOT run, deliberately and not silently. A review-contract run was
  already in flight on the auto-update spec, and that skill's Phase 1a forbids
  widening a run's subject mid-flight; starting a second concurrent gate was
  judged worse than filing this. Run `review-contract
  docs/documentation-standards.md --genre standard` (cap 3 for a standard).
  Resolved 2026-09-18: review-contract ran three cold loops on
  docs/documentation-standards.md (record:
  docs/review-2026-09-18-documentation-standards.md). Ten findings
  verified and fixed, none on the two Style rules that armed it. Cap
  reached, calm, tail empty. Neighbour fixes to coding-standards.md and
  rolodex.py's banners.
  **Layman:** A rule change to the writing standard is owed an independent read-through that has not happened yet.
  Kind: doc.
  Source: in-session-2026-08-27.

- ✅ [ROLO-0053] **Make field and category reordering reachable from the keyboard.**
  The drag handle is a Gtk.Image, which is not focusable, and no accelerator or move action
  exists. entries-and-fields.md INV-7 and categories.md INV-13 both promise reordering as a
  feature; for a keyboard-only or motor-impaired user the feature does not exist.

  Ctrl+Up / Ctrl+Down on the focused row calling the existing _reorder_field / _reorder_category
  is the cheap version. Several icon-only buttons across the app also carry tooltip_text but no
  accessible name, and the category count badge is a bare numeral -- worth doing in the same
  pass.
  Resolved 2026-09-18: attach_reorder_keys gives Ctrl+Up/Down to
  FieldRow and CategoryRow; move_item fixed field drag-down-by-one,
  which was a no-op; a11y_label names every icon-only button and the
  count badge.
  **Layman:** You can only reorder fields and categories by dragging them with a mouse, so anyone using just a keyboard cannot do it at all.
  Kind: accessibility.
  Source: review-code 2026-08-31 lane 8.
  Lanes: gui.

- ✅ [ROLO-0054] **Give the project a .yamllint so the linter measures its own style.**
  yamllint has no project config, so it runs on defaults the project never adopted: 26 of the
  32 findings are the 80-column limit (coding-standards.md declares ~100, and that rule is
  Python-scoped anyway -- only one line in the tree exceeds 100), two are the GitHub Actions
  `on:` key flagged as non-truthy, and the rest are document-start and comment spacing.

  As it stands the tool produces noise on every run and decides nothing, so its output is
  skipped rather than read -- which is how a real finding would be missed. A .yamllint stating
  the project's actual line length and disabling the truthy and document-start rules for
  workflows would make a yamllint finding mean something.

  NOT a suppression of a rule that caught something: no finding here is a defect.
  Resolved 2026-09-18: .yamllint extends default with line-length 100,
  one space before trailing comments (the pinned-action convention),
  truthy check-keys off, document-start off. Clean on both workflows
  after wrapping one 110-column line.
  **Layman:** The YAML checker currently complains about 32 things using its own default rules, none of which this project ever agreed to.
  Kind: chore.
  Source: check-code 2026-08-31 (whole-tree).
  Lanes: tooling.

- ✅ [ROLO-0055] **Decide whether zizmor should run at the auditor persona in the audit sweep.**
  check-code runs zizmor at its default `regular` persona, which suppressed 9 of 17 findings on
  this tree. Lane 10 reported excessive-permissions on build.yml's workflow-wide `contents:
  write`; that audit does not emit at the default persona, and a re-run at --persona=auditor
  confirmed it, plus template-injection x4, secrets-outside-env and concurrency-limits.

  The permissions finding is now fixed by the build/sign job split, so this is about the
  instrument rather than the tree: at the default persona the sweep could not have found it.
  The auditor persona is noisier -- the template-injection hits are ${{ matrix.asset }} in run:
  blocks, which is workflow-controlled and not attacker-controllable -- so this is a calibration
  decision, not an obvious yes.
  Resolved 2026-09-18 by clearing the auditor findings, so the persona
  question no longer decides anything here: matrix.asset moved to env
  ASSET, signing job uses environment: release, CI has a concurrency
  group, permissions are commented. The one remaining auditor finding is
  `shell: msys2 {0}`, which the Windows build needs and which is
  commented at the site. check-code's own persona default is a
  global-skill calibration, not changed from this project.
  **Layman:** The workflow security scanner has a stricter mode that is turned off by default, and it spots things the default mode stays quiet about.
  Kind: chore.
  Source: review-code 2026-08-31 lane 10 (tool gap).
  Lanes: tooling.

- ✅ [ROLO-0056] **Replace softprops/action-gh-release with a gh release script step.**
  zizmor's superfluous-actions audit (informational) points out that `gh release upload` in a
  run: step does what softprops/action-gh-release@v3 is being used for, using the CLI already
  present on the runner.

  Worth doing mainly to remove a third-party action from the job that now holds the signing key
  and contents: write -- one fewer upstream in the blast radius. The action is hash-pinned as of
  this audit, so it is not urgent.
  Resolved 2026-09-18: softprops/action-gh-release replaced by `gh
  release create/upload/edit` with GH_TOKEN; a re-run replaces files and
  notes.
  **Layman:** The release step uses a third-party add-on to do something the runner can already do by itself.
  Kind: chore.
  Source: check-code 2026-08-31 (zizmor superfluous-actions).
  Lanes: packaging.

- ✅ [ROLO-0069] **Password generation over-weights the smaller character classes.**
  generate_password guarantees one character per enabled class and fills the rest from the
  combined pool. That construction over-represents the smaller classes: at the default 20
  characters over an 85-character pool, expected digits are about 2.9 against 2.35 under uniform
  sampling.

  Explicitly NOT a security defect -- the entropy loss is on the order of a few bits out of ~128,
  and the class guarantee is a deliberate usability feature (sites that demand a digit). Filed so
  the trade is recorded rather than rediscovered. The uniform alternative is rejection sampling:
  draw all `length` characters from the combined pool, redraw while a selected class is missing.

  The related fixed-order truncation bug at small lengths WAS fixed in the audit pass; this is
  the remaining statistical half.
  Resolved 2026-09-18: rejection sampling from the combined pool;
  digit-share test locks it.
  **Layman:** Generated passwords contain slightly more digits and symbols than pure chance would give, which costs a little randomness.
  Kind: fix.
  Source: review-code 2026-08-31 lane 3 (verified; NOT a security defect).
  Lanes: data-model.

- ✅ [ROLO-0070] **GUI robustness: silent no-ops, a rebuild inside a drop handler, and unbounded preview rows.**
  Six small verified findings, grouped because they are one pass over the dialog layer.

  - Silent no-ops with no feedback: AddEditDialog._on_save returns on an empty name (blessed by
    INV-6, but the Save button visibly does nothing); ImportPreviewDialog._on_import with nothing
    ticked; ManageCategoriesDialog rename on an empty/unchanged/duplicate name; _add_category
    when add_category returns False. A user trying to merge two categories by renaming gets
    silence.
  - _move_entry_to_category runs _refresh_list() synchronously INSIDE the ::drop handler,
    destroying the CategoryHeaderRow that owns the still-executing DropTarget. GLib.idle_add the
    rebuild so the drop completes first.
  - The create-a-vault path runs create_vault (a 600k-iteration KDF) on the main thread with the
    button still sensitive and no "Creating..." label, so the window freezes with no feedback.
    master-password.md INV-6 requires the thread for UNLOCK only, so this is the inconsistent
    half rather than a breach.
  - _refresh_list would render a category header and its entries TWICE if "" or a duplicate ever
    reached vault["categories"]. Belt-and-braces given ROLO-0064's rename guard.
  - ChangePasswordDialog connects no `activate` handler, so Enter does not submit -- unlike
    RestorePasswordDialog and UnlockDialog, which both do.
  - ImportPreviewDialog builds one Adw.ActionRow per parsed entry synchronously with no cap, so a
    large import file freezes the UI in the constructor.
  Resolved 2026-09-18: all six parts. Visible feedback for the four
  no-ops; drop move deferred via GLib.idle_add; create runs its KDF on a
  thread; migrate_vault dedupes categories; Enter submits
  ChangePasswordDialog; imports over MAX_IMPORT_ENTRIES (2000) refused
  (a 2000-row preview builds in 0.57 s on Xvfb).
  **Layman:** Several actions do nothing at all when they fail, with no message — and a couple of screens can misbehave in unusual cases.
  Kind: fix.
  Source: review-code 2026-08-31 lanes 5, 8, 9 (all verified, none fixed in the audit pass).
  Lanes: gui.

- ✅ [ROLO-0071] **A legacy or hand-edited vault can raise KeyError instead of degrading.**
  Direct dict indexing sits beside defensive .get() calls in the same functions, so the code is
  inconsistent about whether a malformed field is survivable:

  - audit_passwords uses f["label"] after .get()-ing `sensitive` and `value` two lines earlier.
  - search_entries uses field["label"] and field["value"] directly -- inside search-as-you-type.
  - AddEditDialog.__init__ uses entry["name"] and field["label"]/["value"] while defensively
    .get()-ing `sensitive`, so a vault missing either key makes Edit appear dead.

  The migrate_vault guard added in the audit pass now rejects a vault with no `entries` dict, but
  it does not validate individual FIELDS, so this population is still reachable. One finding was
  dismissed during the audit as unreachable-in-practice; the AddEditDialog case is the one that
  makes it worth doing anyway, since it presents as a dead button rather than an error.
  Resolved 2026-09-18: migrate_vault fills missing entry and field keys
  at load, so every reader is safe; search and the audit also use .get.
  **Layman:** An old or hand-edited vault file can make an entry refuse to open, rather than showing what it can.
  Kind: fix.
  Source: review-code 2026-08-31 lanes 3 and 8 (verified, not fixed in the audit pass).
  Lanes: data-model, gui.

- ✅ [ROLO-0072] **Error text puts the full backup path on screen.**
  RestorePasswordDialog._try_unlock catches broadly and passes str(e) to _unlock_fail, so an
  OSError's message -- which carries the full path of the backup file -- is rendered in the
  dialog. Minor local disclosure, on a screen the user opened themselves.

  Fix: map non-InvalidToken failures to a fixed "Could not read that backup file." and keep the
  detail out of the UI. Pairs with the broader `except Exception` narrowing the audit pass began
  but did not finish -- python.md § Spellings asks for named exceptions and several call sites
  still catch Exception.
  Resolved 2026-09-18: OSError maps to 'Could not read that backup
  file.'; a catch-all shows a fixed message.
  **Layman:** If a backup file cannot be read, the message shows exactly where it lives on your disk.
  Kind: security.
  Source: review-code 2026-08-31 lane 9 (verified, not fixed in the audit pass).
  Lanes: gui.

- ✅ [ROLO-0073] **GTK deprecations and an unguarded default display.**
  Two items in do_startup:

  - Gtk.StyleContext.add_provider_for_display has been deprecated since GTK 4.10. The project
    deliberately avoided a comparable deprecation for Gtk.ShortcutsWindow, so this is
    inconsistent rather than merely old. Gtk.StyleProvider on the display is the replacement.
  - Gdk.Display.get_default() can return None, which makes that call a TypeError rather than a
    diagnosable message. This session's verify-delivery run hit exactly that class of failure
    headlessly, so it is not hypothetical.

  Related to ROLO-0049, which covers declaring the GTK 4.12 floor that load_from_string needs;
  switching to load_from_data would remove that floor and could be done in the same pass.
  Resolved 2026-09-18: Gdk.Display.get_default() None is guarded. The
  deprecation half was false: the GTK 4.22 GIR marks
  gtk_style_context_add_provider_for_display as NOT deprecated. It marks
  load_from_data deprecated since 4.12, so ROLO-0049's suggested switch
  was not taken.
  **Layman:** The startup code uses an older way of loading styles that newer versions warn about, and assumes a screen is always available.
  Kind: chore.
  Source: review-code 2026-08-31 lane 9 (verified, not fixed in the audit pass).
  Lanes: gui.

- ✅ [ROLO-0074] **CI-local.sh invokes ruff differently from ci.yml.**
  CI-local.sh runs `python3 -m ruff check rolodex.py tests/`; ci.yml runs bare
  `ruff check rolodex.py tests/`. The module form only works for a pip-installed ruff, not a
  distro-packaged or standalone-installer one.

  It fails LOUDLY rather than silently, so the gate does not go falsely green -- which is why this
  is low rather than medium. But it makes the local mirror unusable on a machine where CI's own
  invocation would work, and CLAUDE.md's whole argument for CI-local.sh is that the two stay in
  lockstep.
  Resolved 2026-09-18: CI-local.sh runs bare `ruff check rolodex.py
  tests/`, as ci.yml does.
  **Layman:** The local pre-push check runs the linter in a way that only works for one kind of install, unlike the real CI.
  Kind: chore.
  Source: review-code 2026-08-31 lane 10 (verified, not fixed in the audit pass).
  Lanes: tooling.

- ✅ [ROLO-0075] **Three packaging assumptions nobody has verified.**
  Lane 10 raised these as open questions rather than findings, having verified it could not
  settle them from a read. Each is cheap to answer and expensive to be wrong about.

  - rolodex.spec passes ["../rolodex.py"] to Analysis. All three build scripts cd to the repo
    root first, so this resolves only if PyInstaller anchors Analysis script paths to SPECPATH
    rather than CWD. CI is green, so it evidently does -- but the two rules disagree here, and
    os.path.join(SPECPATH, "..", "rolodex.py") is unambiguous under both.
  - build.yml's signing step is `shell: bash` (Git Bash) and calls python3. On the
    windows-latest image, python3 on Git Bash's PATH is the classic WindowsApps store-alias trap.
    It fails safe (the job fails, nothing is attached) but the Windows binary would then be
    silently missing from a release. NOTE: the audit pass moved signing to an ubuntu-latest job,
    which removes the exposure -- confirm and then close this half.
  - packaging/rolodex.spec's ROLODEX_CONSOLE escape hatch appears nowhere else in the tree, so
    the Windows console-diagnostic path has never been exercised from CI.
  Resolved 2026-09-18: (1) Analysis now uses os.path.join(SPECPATH,
  '..', 'rolodex.py'); the Linux build and selftest pass locally. (2)
  Signing runs on ubuntu-latest in sign-and-release, confirmed in
  build.yml, so the Git Bash python3 trap is gone. (3) ROLODEX_CONSOLE
  is a manual diagnostic switch; the spec comment now says so and how to
  use it.
  **Layman:** Three things in the build setup work today but for reasons nobody has actually confirmed.
  Kind: investigate.
  Source: review-code 2026-08-31 lane 10 (open questions the lane declined to guess at).
  Lanes: packaging.

- ✅ [ROLO-0076] **Publish build provenance alongside the Ed25519 signature.**
  The release carries an Ed25519 signature over the artifact bytes, which meets the spec's stated
  threat model (artifact authenticity). OpenSSF/SLSA would additionally expect
  actions/attest-build-provenance, which binds the artifact to the workflow run, commit and
  builder that produced it.

  Lane 10 explicitly filed this as a coverage note rather than a defect, and it is recorded on
  those terms. It becomes more valuable now that the audit pass split signing into its own job:
  provenance is what would let a user verify WHICH run signed a binary, not merely that the key
  did.
  Resolved 2026-09-18: actions/attest-build-provenance v4.2.2
  (SHA-pinned) in sign-and-release with id-token and attestations write;
  SECURITY.md says how to verify. First exercised by the next v* tag.
  **Layman:** Releases are signed, but there is no machine-checkable record of which workflow run built them.
  Kind: security.
  Source: review-code 2026-08-31 lane 10 (recorded as a coverage note, not a defect).
  Lanes: packaging.

- ✅ [ROLO-0077] **A registered move-to-category action that nothing can fire.**
  MainWindow registers a `move-to-category` window action with a (ss) parameter wired to
  _on_move_to_category_action. A project-wide search (tests excluded) finds no menu model, no
  set_action_name, no accelerator and no activate_action that fires it -- the shipped right-click
  menu uses plain Gtk.Buttons and make_move_handler instead.

  Not a zombie feature: categories.md INV-11/INV-12 promise the MENU, which exists and works. So
  the promise is kept and this is dead wiring behind it. No tool catches it -- vulture sees the
  connect() and considers the handler used.

  Either route the menu through the action or remove the registration; leaving both is the trap,
  because the next person to touch that menu will reasonably assume the action is the live path.
  Resolved 2026-09-18: the unreachable move-to-category action and its
  handler are removed; the right-click menu's buttons are the live path.
  **Layman:** There is a leftover menu action wired up in the code that no part of the app can actually trigger.
  Kind: chore.
  Source: review-code 2026-08-31 lane 7 (verified; a maintenance trap, not a defect).
  Lanes: gui.

- ✅ [ROLO-0078] **Two behaviour changes 1.3.1 introduced that no document records.**
  The 1.3.1 move from os.open to mkstemp + os.replace changed two behaviours, neither recorded
  in CHANGELOG.md, vault-format-and-crypto.md or DESIGN.md:

  - A vault path that is a SYMLINK is now REPLACED by a regular file. The old os.open followed
    the link and wrote through it. Anyone keeping contacts.vault as a symlink into a synced
    folder gets a silently different arrangement after their first save.
  - Saving now requires WRITE PERMISSION ON THE DIRECTORY, not just on the vault file. A
    read-only directory holding a writable vault used to work and no longer does.

  Both are narrow, both are defensible, and neither is wrong -- os.replace is the correct
  primitive. They are filed because they are user-visible consequences that shipped unannounced,
  and the second now surfaces as ROLO-0045's "Could Not Save" dialog rather than as silence,
  which makes it likelier someone hits it and asks.

  Separately from the same lane: a user moving from `python3 rolodex.py` to the packaged binary
  gets the create-a-new-vault dialog with their real vault intact but invisible, because the
  frozen build uses GLib.get_user_data_dir()/Rolodex and the source run uses the script
  directory. README.md:49 and CHANGELOG.md:132 document the paths, so this is a missing
  affordance rather than a doc divergence -- offer "import an existing vault" on first frozen
  start with no vault.
  Resolved 2026-09-18 (user decision: follow the link):
  write_private_file resolves the real path; directory write permission
  documented in vault spec INV-16 and CHANGELOG; 'Use an Existing Vault
  File…' on the create screen covers the source-to-frozen move.
  **Layman:** Making saves safer quietly changed how the app behaves for people whose vault is a shortcut, or in a folder they cannot write to.
  Kind: fix.
  Source: review-code 2026-08-31 lane 1 (verified; undocumented consequences of a shipped change).
  Lanes: crypto, docs.

- 🚫 [ROLO-0011] **Follow the system light/dark theme instead of a hardcoded dark theme.**
  Why: CUSTOM_CSS is a fixed dark 'glass' theme that ignores the user's preference and can look wrong in light mode.
  Scope: split the CSS into theme-aware variables via Adw.StyleManager color-scheme, or gate the dark overrides on the active scheme. Purely presentational — no data or logic change.
  **Layman:** Let the app match your desktop's light or dark setting automatically.
  Kind: ux.
  Source: in-session-2026-07-04.
  Folded into ROLO-0015 (user-selectable themes) as the 'Auto' / follow-system option; implement there rather than standalone.
  Scheduled 2026-09-24 into 1.7.0 beside ROLO-0015, which already absorbs
  this work as its 'Auto' (follow-system) option. Candidate for dropping
  as a duplicate; that is the user's call and has been put to them.
  Dropped 2026-09-24 as a duplicate, not abandoned: the work is delivered
  by ROLO-0015 (user-selectable themes) as its 'Auto' option, which
  follows the desktop light/dark setting. The user's ruling: "I want it
  to offer themes". ROLO-0015's body now carries this item's scope.
