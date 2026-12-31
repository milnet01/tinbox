# Changelog

Genre: record
Status: active

All notable changes to Tinbox (named Rolodex before 2.3.0) are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.7.0] - 2026-12-31

**Theme:** Check for leaked passwords, offline, and four fixes

### Added

- **Check for leaked passwords, offline.** (ROLO-0125)
  *Password health* can compare your passwords with Have I Been Pwned's list of passwords found
  in data leaks, and marks the ones on it. You download the list yourself; it takes tens of
  gigabytes. The comparison happens on your computer, and nothing is sent. The README says how.

### Fixed

- **A failed export is reported even if you close Tinbox first.** (ROLO-0161)
  An export with its own password now keeps Tinbox running until the file is written. If that
  fails, the reason appears in a window of its own.

- **A picture copied after a password is no longer cleared.** (ROLO-0161)
  This happened on Wayland desktops that have xclip but not wl-clipboard.

- **A long 2FA address shows as a QR code instead of hundreds of large characters.** (ROLO-0161)

- **The Flatpak no longer suggests that it locks when the screen locks.** (ROLO-0161)
  Preferences now says that this version does not notice the screen lock.

## [2.6.0] - 2026-12-30

**Theme:** Attach files to entries

### Added

- **Attach files to an entry.** (ROLO-0121)
  Keep recovery codes or a scan with the login they belong to, encrypted like everything else.
  Choose *Attach file* on the entry. A file can be up to 2 MiB, and a vault holds 10 MiB of them,
  the recycle bin included. Exports with their own password hold them; plain-text and CSV exports
  do not, and now say so.

### Removed

- **Downloads no longer come under their old rolodex-* names.** (ROLO-0110)
  Rolodex 2.2.0 and older can no longer update themselves. Download Tinbox once by hand; your
  vault and settings stay where they are.

## [2.5.1] - 2026-12-30

**Theme:** Updates are checked more strictly, and one title bar on Windows

### Security

- **An update's signature now covers its version and file name.** (ROLO-0037)
  Before, it covered only the file's contents. Someone able to change the release page could
  have offered an old Tinbox, signed at the time, as the newest one, or the build for another
  system. They could not make Tinbox accept a file of their own. This guards updates from this version on; updating to it is
  checked the old way.

### Fixed

- **The unlock window shows one title bar on Windows, not two.** (ROLO-0163)

## [2.5.0] - 2026-12-24

**Theme:** Restoring backups works again, with tags, expiry dates, QR codes and encrypted exports

### Added

- **Export to a file with its own password.** (ROLO-0122)
  The file is encrypted, unlike the other exports, so it can be sent or stored. Open it in any
  Tinbox with *Restore vault from backup*. Earlier versions and the recycle bin are left out.

- **Tinbox can ask for the master password again before it shows a secret.** (ROLO-0123)
  Turn it on in Preferences. It covers showing, copying, editing and exporting what is hidden, so
  someone at your unlocked computer cannot read your passwords. Once typed, it counts for two
  minutes. While it is on, search does not look inside hidden values.

- **Password Health finds passwords that are shown in the clear.** (ROLO-0160)
  Older versions did not know words like *Contraseña* or *Kennwort*, so such a password was saved
  without hiding it. One button hides them all.

- **Tinbox locks on sleep and screen lock on Windows and macOS too.** (ROLO-0144)
  The Flatpak version now locks when the computer has slept.

- **QR codes for your phone.** (ROLO-0138)
  Open a value in large type and choose *Show a QR code*. Scan it to set up a 2FA code in an
  authenticator app, to join a Wi-Fi network (from an entry made with the Wi-Fi template), or
  just to get the text. Nothing leaves your computer but what the camera sees.

- **An emergency sheet to print.** (ROLO-0135)
  It says where your vault and its copies are and how to open them, for you or someone you trust.
  There is a blank line to write your master password on by hand. Tinbox never fills that in.
  It is in the main menu.

- **Tags.** (ROLO-0119)
  Give an entry several tags, separated by commas. A list above your entries shows only those
  with the tag you pick, and search finds tags too.

- **Expiry dates, with a warning.** (ROLO-0120)
  Give an entry an expiry date. From 30 days before, a line above your list says so, and
  *Password health* lists what is running out.

- **Pin entries to the top.** (ROLO-0014)
  Right-click an entry, or press `Ctrl+P`, to keep it above every category.

- **Templates for new entries.** (ROLO-0134)
  Pick Login, Payment card, Wi-Fi, Bank account or ID document, and the right boxes are there.

- **Check that a backup opens.** (ROLO-0136)
  *Check a backup* in the menu tests a backup with its password and says how many entries it
  holds. Your vault is not touched.

- **Tinbox offers to delete the file you imported.** (ROLO-0137)
  That file holds your passwords without protection. Tinbox asks first, says what was not
  imported, and keeps a file that changed in the meantime. The two unencrypted exports now
  remind you to delete the file.

- **Large type for passwords and codes.** (ROLO-0128)
  A button beside each value shows it in big, numbered characters. Digits have a solid line
  under them and symbols a dashed one. A 2FA code stays current while you read it.

- **Duplicate an entry.** (ROLO-0133)
  Press `Ctrl+D`, or right-click it in the list. The copy starts with no earlier versions.

- **Open a web address from its entry.** (ROLO-0131)
  A button beside the address, or `Ctrl+O`, opens it in your browser. Only addresses starting
  with `http://` or `https://` open.

- **More keyboard shortcuts.** (ROLO-0132)
  `Ctrl+B` copies the username, `Ctrl+T` the 2FA code, `Ctrl+U` the web address, and `Ctrl+E`
  edits the entry.

- **Make Tinbox's text bigger.** (ROLO-0129)
  *Text size* in Preferences goes up to 200% of the size your desktop uses, and changes nothing
  outside Tinbox. Every window was checked at the largest size.

- **Choose the auto-lock and clipboard times in Preferences.** (ROLO-0130)
  Pick how soon Tinbox locks and how soon it wipes a copied password, or *Never*. Until now
  this meant editing a settings file. *Never* for the lock also stops Tinbox locking
  when the computer sleeps or its screen locks.

### Fixed

- **Locking could freeze Tinbox on an older desktop.** (ROLO-0159)
  With libadwaita 1.5, as in Ubuntu 24.04, a lock in the instant a window such as *Edit* was
  opening never finished, and left the vault open.

- **Many small faults found by a full review of the code.** (ROLO-0158)
  Search finds "Straße" when you type "strasse". Notes keep the spaces you type at the start. A backup
  or export can no longer be written over the vault you have open. Checking for updates works behind
  a proxy. A long "Move to" menu scrolls.

- **Tinbox says so when it could not save.** (ROLO-0157)
  Several actions said they had worked although the vault had not been written. A backup or export
  to a phone or server that has no folder on this computer now tells you. On Windows, Tinbox
  follows the display language instead of the region.

- **The Linux download starts on Ubuntu 24.04 again.** (ROLO-0159)
  Versions 2.0.0 to 2.4.1 needed a newer system and stopped at once on Ubuntu 24.04 and others
  of its age. If Tinbox no longer opens after an update, download this version by hand; your
  vault is not affected.

- **Updates cope better with a bad connection.** (ROLO-0155)
  A dropped download was reported as a wrongly signed one. Updating also works on Windows from a
  folder with a curly apostrophe in its name.

- **An edit no longer loses data without a word.** (ROLO-0153)
  Values over 65,534 characters were cut short on saving. Entries in the recycle bin now follow
  a renamed category. A settings file with a typing mistake is kept beside the new one.

- **Automatic backups are safer.** (ROLO-0151)
  A computer clock set back no longer makes Tinbox delete its newest copy, and files you named
  yourself in that folder are left alone. A vault on a drive without file locking opens again.

- **A damaged CSV file is refused instead of partly imported.** (ROLO-0150)
  A missing quotation mark could make Tinbox skip the rest of the file without saying so.

- **An update no longer throws away what you are typing.** (ROLO-0149)
  It waits until you have closed the window you are editing in, or saved a file. It also wipes a copied password
  from the clipboard before restarting.

- **`Ctrl+Shift+C` no longer copies the password of an entry you cannot see.** (ROLO-0148)
  After a search it could still copy the entry you had open before. It also skips empty fields.

- **Restoring a backup works again.** (ROLO-0147)
  Since version 1.4.0 every restore stopped at *Decrypting...* and changed nothing. Your backup
  files were never the problem. *Enter* now starts a restore, and a backup Tinbox cannot use says
  why.

- **The Edit window fits a narrow window.** (ROLO-0129)
  Its *Save* button was cut off at the edge. A field's boxes now go one above the other there.

- **Long values no longer push the copy button off the entry page.** (ROLO-0129)
  A long web address now wraps.

- **Preferences shows each choice in full in a narrow window.** (ROLO-0129)
  It could cut one short, such as "Auto…" for *Automatic*.

- **An enormous number in the settings file no longer stops Tinbox opening.** (ROLO-0145)
  A value such as `Infinity` in `.rolodex.conf` left the unlock window stuck, and a huge
  clipboard time meant a copied password was never wiped. Tinbox now uses its default instead.

- **One lock no longer shows two unlock windows.** (ROLO-0127)
  It happened when Tinbox locked while asking about a vault changed elsewhere.

### Security

- **Entry names no longer stay in memory after a lock.** (ROLO-0157)
  Each time the list was redrawn, its old rows were kept until Tinbox closed.

- **Passwords and 2FA secrets that were shown are now hidden.** (ROLO-0154)
  Fields named *password* in Spanish, Chinese, Japanese, Hebrew or Arabic, *Kennwort*, *CVV* or
  *recovery code*, and 2FA addresses Tinbox cannot make a code from, were visible. A text import no
  longer puts a password in the notes when no space follows the colon. A 2FA secret ending in `=` now gives its code.

- **Locking clears more.** (ROLO-0152)
  A mouse pointer resting on the window no longer counts as activity, copying the same password
  twice no longer stops a lock wiping the clipboard, and an open editor is emptied.

- **Tinbox locks when the computer sleeps or its screen locks (Linux).** (ROLO-0127)
  The auto-lock timer stops while a computer is asleep, so a vault left open could still be
  open on waking. The screen lock works on KDE and GNOME; the Flatpak version still relies
  on the timer. A lock drops an edit you have not saved.
  Setting `idle_lock_seconds` to `0` turns this off too.

## [2.4.1] - 2026-12-23

**Theme:** Copied passwords are wiped on Windows and kept out of clipboard history

### Fixed

- **On Windows, a copied password was never wiped from the clipboard.** (ROLO-0143)
  Tinbox checks that the clipboard still holds your password before wiping it, and on
  Windows that check always failed. The wipe now works, also when another program is
  briefly using the clipboard.

### Security

- **Copied passwords stay out of clipboard history on Windows and Macs.** (ROLO-0143)
  On Windows, a copy no longer appears in the Win+V history, and it is marked not to
  sync to your other devices. On a Mac, clipboard managers that follow the usual
  convention for passwords skip it. On older Linux desktops (X11) there is still no way
  to do this, and `SECURITY.md` says so.

## [2.4.0] - 2026-12-23

**Theme:** Recycle bin, earlier versions, automatic backups and safer copying

### Added

- **The password generator can make passwords from words.** (ROLO-0112)
  Switch it to *Words* for a password like `maple-river-cloud-seven`: easier to type and
  remember, and just as hard to guess. Choose how many words, what goes between them, and
  whether to capitalise them or add a number.
- **A strength meter under each password while you edit it.** (ROLO-0113)
  It shows Weak, Fair, Good or Strong as you type or generate. Keys and 2FA seeds get none:
  they are issued to you, not chosen.
- **Password Health checks more.** (ROLO-0114)
  It now also lists web addresses that start with `http://` (not encrypted), entries with a
  password that have not been updated in over three years, and website logins with no 2FA code
  saved.
- **Automatic backups.** (ROLO-0115)
  Before the first change after you unlock, and once a day while Tinbox stays open, it copies
  your vault into an `auto-backups` folder beside it. It keeps the five newest copies. It also
  copies before a restore, a master-password change, or overwriting a vault changed elsewhere.
  *Restore from backup* opens that folder. After a password change, Tinbox tells you that the
  older copies still open with the old password.
- **A recycle bin for deleted entries.** (ROLO-0117)
  Deleting an entry now moves it to the bin instead of erasing it. Open *Recycle bin…* from
  the menu to put an entry back, delete it for good, or empty the bin. Entries stay in the bin
  until you empty it.
- **Earlier versions of an entry.** (ROLO-0118)
  When you change an entry's name, fields or notes, Tinbox keeps what was there before, up to
  ten versions. Open them from the *earlier versions* button under the entry to see or copy an
  old password, or to restore a version. Restoring keeps the replaced values too, so you can go
  back again. *Clear History* deletes them for good. Old passwords stay inside the encrypted
  vault until you clear them or ten newer changes push them out.
- **Undo after deleting.** (ROLO-0013)
  Deleting entries or a category shows an *Undo* button for a few seconds, which puts
  everything back as it was.

### Changed

- **Tinbox has a new icon and logo: a gold tin with a keyhole.** It replaces the Rolodex card file.
- **The vault file gets a new inside layout, ready for pins, a recycle bin, history, tags,
  expiry dates and attachments.** (ROLO-0116)
  The first save after updating converts it. Older Tinbox versions cannot open it after
  that. Tinbox keeps a permanent copy of the old file in the `auto-backups` folder, named
  `<vault name>_pre_v3.vault`, which older versions can open. If that copy cannot be
  written, Tinbox does not save and tells you why.
- **Long passwords rate higher.** (ROLO-0113)
  A password of 20 characters or more, with two kinds of character and no long run of one
  character, now rates Strong, so a word password no longer shows as Fair. Password Health uses
  the same rating, so it may flag fewer passwords as weak.

### Fixed

- **Copied passwords are now wiped on Linux.** (ROLO-0142)
  With the usual Linux clipboard tools, `wl-copy` and `xclip`, a copy worked but Tinbox took
  it for a failure: after five seconds it said *Clipboard not available*, and it then never
  wiped the password. Copying is now instant, and the wipe runs after the delay and on lock.
- **Copied passwords stay out of KDE's clipboard history.** (ROLO-0126)
  On Wayland, Tinbox now marks what it copies as sensitive, so KDE does not record it. Before,
  a password stayed in the history even after it was wiped.
- **The drag handles on fields and categories show on KDE.** With KDE's Breeze icons they drew
  as a red "missing icon" sign; they now use Breeze's own handle there.
- **Reveal and Hide no longer select the entry's name.** Clicking either button highlighted
  the name as selected text, and a keyboard user lost their place; focus now stays on the button.

## [2.3.0] - 2026-12-04

**Theme:** Rolodex is now Tinbox

### Changed

- **Rolodex is now Tinbox.** (ROLO-0106)
  If update checks are on, this update arrives like any other, and the app restarts as Tinbox.
  Your vault and settings stay where they are. Downloads are now named `tinbox-*`, and the
  project lives at github.com/milnet01/tinbox; the old address still leads there.
- **The Flatpak is a new app, io.github.milnet01.Tinbox.** (ROLO-0106)
  Install `tinbox.flatpak`, then move your vault across: *Backup vault…* in Rolodex, then
  *Use an Existing Vault File…* when Tinbox first opens.

### Fixed

- **On Wayland, the window is now recognised as Tinbox** rather than as "python3", so its
  taskbar icon and remembered size are its own. (ROLO-0106)

## [2.2.0] - 2026-11-18

**Theme:** Chinese, Japanese, Hebrew and Arabic

### Added

- **Simplified Chinese and Japanese.** (ROLO-0100)
  Rolodex shows them when the system language is set to either. On macOS, a system language
  written with a script, such as `zh-Hans`, now finds its translation too.
- **Hebrew and Arabic, with the window laid out right to left.** (ROLO-0101)
  In either language the sidebar moves to the right, and the colour bars on each field and the
  notes sit on the right-hand edge. The layout follows the language Rolodex shows, so it
  mirrors on Windows and macOS too.

## [2.1.0] - 2026-11-18

**Theme:** Windows updates, Flatpak, languages

### Added

- **A Flatpak download.** (ROLO-0010)
  Each release carries `rolodex.flatpak`, installable on any Linux
  distribution with `flatpak install --user rolodex.flatpak`. It keeps the vault in
  `~/.var/app/com.rolodex.Contacts/data/Rolodex`. It is not on Flathub.

- **Software-centre listing.** (ROLO-0027)
  The Flatpak carries a description, screenshots and release history, so
  GNOME Software and Discover show Rolodex properly.

- **German, French and Spanish.** (ROLO-0028)
  Rolodex now follows the system language. Other languages show English.
  Contributors can add a language; see "Translations" in `CONTRIBUTING.md`.

- **In-app updates on Windows.** (ROLO-0042)
  On 64-bit Windows, "Update Now" installs the new version and reopens Rolodex, as it already
  does on Linux and macOS. Your vault and settings are not touched. Windows builds 2.0.0 and
  older cannot update themselves, so install this release by hand once.

### Changed

- **Password Health with one password** now reads "The 1 password looks strong.", not "All 1 passwords look strong." (ROLO-0028)

## [2.0.0] - 2026-11-08

**Theme:** Accessibility, layout and Argon2id

### Added

- **Import from CSV, and export as CSV.** (ROLO-0012)
  "Import from CSV file..." reads the CSV export of Bitwarden,
  KeePassXC, Chrome, Edge, Brave, Firefox or 1Password. Any other
  CSV opens a step where you say which column is which; that step hides
  the example value of a password-like column. Entries keep
  their categories from the file. "Export as CSV (decrypted)..."
  writes every entry with its hidden flags and dates, and Rolodex
  reads that file back with nothing lost.

- **Select several entries to move or delete them together.** (ROLO-0025)
  Ctrl-click, Shift-click, or Ctrl+A in the list selects more than one
  entry. A bar under the list then offers Move to…,
  Delete (asked once for all of them) and Clear.

- **The window works when it is narrow** (ROLO-0024)
  Below about 560 pixels wide, the list and the entry become two pages.
  Click an entry to open it; the back arrow returns to the list. The
  window can now be made as narrow as 360 pixels.

- **Themes and accent colours, chosen in a new Preferences window (Ctrl+,).** (ROLO-0015)
  Automatic (the default) follows the desktop's light or dark setting as it
  changes. Dark is the familiar glass look; Light is the same look in
  daylight colours; High contrast is white on black with solid borders.
  The accent follows the desktop's, or a preset: Blue, Teal, Green,
  Orange, Pink, Purple or Slate. Field colours
  stay distinguishable under protanopia, deuteranopia and tritanopia
  simulations in every theme, and any accent is lightened or darkened
  until text drawn in it is readable.

- **Screen readers now name the controls they used to skip.** (ROLO-0017)
  The search box, the edit dialog's field and notes boxes and the
  new-category box are announced by name. Hidden values are read as
  "Hidden value" rather than a string of bullets, and category headers
  say whether they are expanded or collapsed. The edit dialog's
  show-value eye is now a button beside the value box: Tab reaches it,
  and it is read as "Show value" or "Hide value" (ROLO-0091).

### Changed

- **Your vault is protected by a stronger, slower-to-crack password scramble.** (ROLO-0005)
  The key is now made with Argon2id, which needs 256 MB of memory per guess, so guessing
  passwords on graphics cards is far costlier. An existing vault converts the first time you
  unlock it; nothing else changes for you. **Once Rolodex 2.0.0 has opened a vault, Rolodex
  1.6 and older cannot open it** — keep an old backup if you might go back. A vault from a
  newer Rolodex now says "Update Rolodex" instead of "Not a valid vault file".

- **Seed phrases are always hidden.** (ROLO-0097)
  A field whose name contains "seed" or "mnemonic" — a crypto wallet's
  recovery words — is masked like a password, including fields saved
  before this release. The Reveal button still shows it.

- **Password Health rates common passwords as Weak.** (ROLO-0093)
  "password1", "Qwerty123!" and the rest of the thousand most-guessed
  passwords, with or without digits and symbols on the end, used to rate
  Fair or better on length and variety alone.

- **Fields named for two-factor codes now get the key colour and icon.** (ROLO-0094)
  A label containing "seed", "2FA", "TOTP" or "OTP" was drawn as an
  uncategorised field; it is now drawn as a key.

- **Dark theme: timestamps, category headings and masked values are brighter.** (ROLO-0015)
  They sat between about 2:1 and 4:1 against the background; they now meet the 4.5:1
  readability guideline. The field border colours are now solid and were
  retuned so no two merge for colourblind readers.

### Fixed

- **Clicking a second entry in the list selects it instead of both.** Since ROLO-0025 a plain
  click only added the clicked entry to the selection, so the earlier one stayed highlighted
  and the detail pane went blank. A plain click now selects just that entry, Ctrl-click
  toggles one, and Shift-click selects a range.
- **Enter on an entry opens it, even after a drag that started there.** Pressing on an entry
  with Ctrl or Shift held and dragging off it left those keys remembered, so a later Enter
  on that entry deselected it or selected a range instead of opening it. (ROLO-0099)
- **A change synced in while Rolodex unlocks is no longer saved over.** If a sync tool
  replaced the vault file during the second or so of unlocking, Rolodex treated the new file
  as already seen, and the first save overwrote it without asking. That save now asks
  whether to reload or overwrite, as it does for any other outside change. (ROLO-0098)
- **A plaintext export that cannot be written now says so.** A read-only folder or a full disk
  made the export fail silently, with no file and no message.
- **Password Health shows entries whose name contains `&` or `<`.** Such a name, like
  "AT&T", was read as markup and its row was drawn with no title.

## [1.6.0] - 2026-09-24

### Added

- **Field types now show an icon, not just a colour** (ROLO-0016)
  Each field in the detail view carries a small icon before its label — a
  padlock for passwords, a cog for keys and tokens, a face for usernames
  and email, a network symbol for web addresses, a clock for dates, a
  document for anything else. The coloured bar down the left is still
  there; the icon says the same thing in a form that survives greyscale,
  colourblindness and a screen reader, which colour alone cannot.

### Security

- **Releases are now signed, so in-app updates can actually install** (ROLO-0041)
  The app has always checked the signature on a downloaded update before
  installing it, but the key it checked against was a deliberate blank —
  so no update could ever pass, and "Update now" was a button that could
  only fail. The real signing key is now in place. Nothing changes for
  anyone until the first signed release exists; from then on the app can
  install an update and will still refuse one that was tampered with or
  signed by anybody else.

## [1.5.0] - 2026-09-18

### Added

- **Show one category at a time, and search by several words** (ROLO-0009)
  A drop-down above the list shows all entries, one category, or the
  uncategorised ones. Search now finds entries containing every word you
  type, in any order and in any field, so "gmail work" finds "Work Gmail".

### Fixed

- **The Linux download starts on every distribution, not just Ubuntu-like ones** (ROLO-0088)
  The downloadable Linux binary was missing part of the GTK 4 toolkit and
  only worked where the system happened to supply it; elsewhere, such as
  openSUSE, it closed at once with "Namespace Gtk not available". It now
  carries everything it needs, and its built-in self-test checks that it does.

## [1.4.0] - 2026-09-18

### Added

- **Rolodex reopens on the entry you last had open** (ROLO-0026)
  After an unlock, the entry you were viewing when you locked or closed
  the app is selected again. Only the entry's random ID is kept in the
  settings file, never its name or contents.

- **A sample import file and a description of the import format** (ROLO-0029)
  `examples/sample-import.txt` is a ready-made example, and the README's
  "Importing a list" section explains the format.

- **Release downloads carry build provenance** (ROLO-0076)
  Each binary comes with a signed record of the workflow run and commit
  that built it. Check one with
  `gh attestation verify <file> --repo milnet01/rolodex`.

- **Reorder fields and categories from the keyboard** (ROLO-0053)
  Ctrl+Up and Ctrl+Down move the focused field or category. Screen
  readers now announce the icon-only buttons by name, and the category
  count badge reads as "3 entries" instead of a bare number.

- **Warning when your clock may make two-factor codes wrong** (ROLO-0068)
  If your computer's clock is not synchronised, each two-factor code shows
  a note saying the code may be rejected.

- **Restore from a backup when your vault will not open** (ROLO-0045)
  If the vault file is damaged (not a wrong password), the unlock screen
  offers "Restore from Backup…" and "Start a New Vault…". The damaged
  file is never deleted: it is kept beside the original with
  ".unreadable-" and the date added.

- **Use an existing vault file when setting up** (ROLO-0078)
  The create-a-vault screen has "Use an Existing Vault File…". This helps
  if you move from running Rolodex from source to the downloadable app,
  which keeps its vault in a different folder.

- **Choose a category for imported entries** (ROLO-0067)
  The import preview has an "Add to category" picker. Every imported entry
  is filed there. It defaults to "No category", as before.

- **Regression tests for every fix above that can be tested without a display**
  31 new tests covering the vault, config, import, clipboard, two-factor and updater fixes. Verified by mutation testing: reintroducing each defect makes the suite fail.

- **Opt-in update check that only ever installs a signed release** (ROLO-0037)
  Rolodex can now tell you when a newer version is out and install it for you.
  It **never checks on its own until you turn it on** — tick "Check for updates
  automatically" in the app menu. You can also check once at any time with
  "Check for updates...", which contacts GitHub whether or not automatic
  checking is on, because choosing it is itself the consent.

  When an update is found you are shown what changed and choose Later, Skip
  This Version, or Update Now. Nothing installs on its own.

  An update is only ever installed if it carries a valid signature from the
  Rolodex release key, checked over the exact bytes downloaded. A tampered
  download, a wrong signature, or a missing one all mean nothing is installed
  and your current version is untouched. The check sends nothing about you and
  nothing from your vault, needs no unlock, and is the app's only network
  access — see DESIGN.md and SECURITY.md.

  In-app updating applies to the downloadable builds. Running from source,
  updating is `git pull` as before.

  Note for maintainers: until `scripts/gen-signing-key.py` has been run and the
  signing key added to the repository, the built-in key is a placeholder that
  verifies nothing, so the feature offers updates it will refuse to install.
  That is deliberate — it fails closed rather than open.

### Changed

- **Rolodex states the toolkit versions it needs** (ROLO-0049)
  It needs GTK 4.12 or newer and libadwaita 1.5 or newer. On an older
  system it now says so and exits, instead of failing with a technical
  error. The README lists both.

- **New master passwords must be at least 12 characters, up from 8** (ROLO-0079)
  Your existing vault is unaffected and still opens exactly as before —
  unlocking never checks the length. The new minimum applies when you
  create a vault or change your master password. Eight characters is
  weak against the offline guessing that SECURITY.md names as the main
  threat this app faces.

- **Password health no longer calls two fields in the same entry "reused"** (ROLO-0066)
  The reuse warning is there to tell you one password is protecting two
  different accounts. It used to fire on any repeat at all, so an entry
  with a "Password" and a matching "Backup password" was flagged even
  though that is a single account. It now counts across entries only.

- **Saving is no longer slowed by re-scrambling your master password on every edit** (ROLO-0043)
  Rolodex turns your master password into an encryption key using a
  deliberately slow calculation, so that guessing it is expensive. That
  calculation used to run again every single time anything changed — adding
  an entry, renaming one, dragging it to a category, reordering a field.
  It now runs once when you unlock, and again only if the password itself
  changes or you restore a backup. Measured on a mid-range desktop, a save
  went from about 81 milliseconds to under a tenth of one.

- **Build and CI hardening**
  All GitHub Actions are pinned to a specific commit rather than a moving tag, so a re-pointed tag cannot introduce new code into a release build. Checkout no longer leaves credentials in the workspace. The Linux and macOS build self-tests have the same timeout the Windows one already had, so a hang fails the build instead of blocking a runner for six hours. certifi is now named in the build scripts' prerequisites and asserted by the local CI gate, since the release binaries are built with it. A missing typelib now fails the Windows build immediately rather than producing a binary that fails mysteriously at runtime.

### Fixed

- **The macOS download builds again** (ROLO-0087)
  A build-script change after 1.3.1 used a tool macOS does not have, so
  the Mac binary could not be built. Releases include it again.

- **Release pages show what changed** (ROLO-0039)
  A release's notes are now its section of this changelog. 1.3.1 was
  published with a blank page.

- **Copying a password can no longer freeze the window** (ROLO-0046)
  Clipboard helpers now run in the background. A helper that hangs no
  longer locks up the app for several seconds.

- **Closing the window now clears a copied secret from the clipboard** (ROLO-0034)
  Locking already did this; closing now does too.

- **Actions that did nothing now say why** (ROLO-0070)
  Saving an entry with no name highlights the name. Importing with nothing
  ticked, and adding or renaming a category to a name that already
  exists, show a message. Creating a vault no longer freezes the window.
  Enter now works in the Change Password dialog. An import file with more
  than 2000 entries is refused with a message instead of freezing.

- **Dragging a field down by one place now works** (ROLO-0053)
  It used to land back where it started.

- **Two copies of Rolodex can no longer overwrite each other's changes** (ROLO-0044)
  While one copy has the vault unlocked, another copy refuses to unlock
  it. If the file is changed by anything else (a sync tool, say), your
  next save asks whether to reload it or overwrite it, instead of
  silently replacing it. Creating a vault no longer replaces one that
  appeared in the meantime.

- **A vault kept as a symlink stays a symlink** (ROLO-0078)
  Since 1.3.1, saving replaced the link with a regular file. It now
  writes to the file the link points at. Note that saving needs
  permission to create files in the vault's folder; a read-only folder
  holding a writable vault cannot be saved to.

- **Auto-lock with a dialog open now actually hides your entries** (ROLO-0085)
  If auto-lock fired while an editor or another dialog was open, only
  the dialog closed. The main window stayed on screen behind the unlock
  screen. Locking now closes every dialog and the window.

- **Clicking "Check for updates" repeatedly no longer starts several checks** (ROLO-0051)
  Only one check, offer or download runs at a time, and the menu item
  is greyed out while it does.

- **Turning on update checks says so when the setting could not be saved** (ROLO-0063)
  Before, it reported success even when the settings file was not
  writable, and the setting was silently lost.

- **Ticking a duplicate in the import preview now imports it** (ROLO-0047)
  A duplicate starts unticked. Before, ticking it did nothing: it was
  thrown away at import. It now lands as a second entry with the same
  name. Two same-named entries within one file are now marked too.

- **Duplicate-name checks agree on surrounding spaces** (ROLO-0065)
  The editor's warning and the importer now use one rule, so " GitHub "
  and "github" count as the same name in both.

- **Saved-at times now record their timezone** (ROLO-0048)
  New and edited entries store the UTC offset, so edits keep their order
  across a clock change. Times already in your vault are left as they were.

- **Importing a huge file shows a message instead of crashing** (ROLO-0050)
  Files over 10 MB are refused with "That file is too large to import".

- **Generated passwords no longer over-use digits and symbols** (ROLO-0069)
  Every character is now drawn evenly. Each chosen character type is
  still guaranteed to appear.

- **A damaged or very old vault entry opens instead of failing** (ROLO-0071)
  Missing names, labels or values are filled with blanks when the vault
  loads. The Edit button, search and Password Health no longer fail on them.

- **Two-factor code generation rejects impossible settings with a clear error** (ROLO-0068)
  An unknown algorithm, a bad digit count or period, or a clock set before
  1970 now raise a readable error.

- **An interrupted save no longer leaves a stray copy of your vault behind** (ROLO-0060)
  Saving works by writing to a temporary file first and then swapping it into
  place, so a failed save can never damage your real vault. If the app was
  killed at exactly the wrong moment — a Ctrl-C in a terminal, or a shutdown
  asking it to quit — that temporary file could be left sitting next to the
  vault, holding a complete encrypted copy of everything in it. It is now
  cleaned up in those cases too. A hard power cut or a force-kill still cannot
  be cleaned up, because nothing gets the chance to run; any leftover file is
  readable only by you, and the design document now says so plainly instead of
  promising more than the code can deliver.

- **Several smaller correctness fixes**
  A failed update download now reports itself instead of ending silently. A vault written by a future version of Rolodex is refused rather than relabelled. "Hide" no longer re-ticks itself after you un-tick it and then edit the label. Secret fields tell the system not to keep them in input-method history or spellcheck. Generating a password while peeking no longer leaves it on screen. Short generated passwords can now contain digits and symbols. A malformed otpauth:// link no longer makes an entry unopenable. Two-factor settings outside the standard ranges are rejected. A base32 seed containing characters that look like base32 after case-folding is rejected rather than silently decoded to the wrong secret. Toast messages escape field labels, so a label containing "&" or "<" displays correctly. Release notes from GitHub are stripped of control and text-direction characters before being shown.

- **Dragging a category to the bottom of the list now works**
  A dragged category always landed just above the one you dropped it on, so the last position was unreachable and there was no other way to get there.

- **Backups are created private, and an interrupted backup cannot destroy the previous one**
  The backup was created readable by other users and only made private afterwards, leaving a window during which the whole encrypted vault was exposed. It also overwrote the destination in place, so a backup interrupted over a previous good one destroyed it.

- **Importing an empty file no longer creates a nameless entry**
  An empty or blank file produced one entry with no name instead of the "No entries found in file." message.

- **Clearing the search box brings back the entry you had selected**
  Typing until the selected entry dropped out of the results discarded the selection for good; clearing the search then showed nothing. Collapsing a category did the same.

- **A hand-edited settings file can no longer stop the app opening**
  A stray value in .rolodex.conf — which the README invites you to edit — crashed during startup and left the unlock window stuck on "Unlocking..." forever. Bad values now fall back to their defaults, the settings file is written atomically so an interrupted save cannot blank it, and any failure after a successful unlock is now shown rather than freezing the dialog.

- **A corrupt vault now says so instead of reporting a wrong password**
  A truncated or damaged vault file failed to decrypt and was reported as "Wrong password." — which, for an app with no password recovery, invites you to delete the file and start again, destroying something a backup restore could have salvaged.

- **Passwords with a leading or trailing space are stored exactly as typed**
  Saving an entry trimmed spaces off every value, silently altering any secret that deliberately had one, with no way to express it.

- **Copying works on macOS and Windows, and no longer fails on Linux when wl-clipboard is installed under X11**
  Copying only ever tried the three Linux clipboard tools, so it did nothing at all on macOS and Windows. Separately, it gave up on the first tool it found even when that tool failed — so merely having wl-clipboard installed on an X11 desktop broke every copy, while a working alternative sat untried.

- **Typing now counts as activity for the auto-lock**
  Only mouse movement reset the idle timer, so writing a long note without touching the mouse got you locked out mid-edit, losing the open dialog. The comment in the code had claimed key presses counted; now they do.

- **Cancelling a restore now actually cancels it**
  Pressing Cancel or Escape while a backup was being unlocked closed the dialog but did not stop the work, so a cancelled restore still went on to overwrite your live vault.

- **Opening Rolodex a second time no longer creates a second window that overwrites the first**
  Launching Rolodex while it was already running put a fresh unlock screen over the live window, and unlocking made a second, independent copy of your vault in memory. Whichever window saved last wiped out the other's changes with no warning. A second launch now just brings the existing window forward.

- **Changing your master password can no longer leave you locked out**
  The new password was adopted before the re-encrypted vault was known to have been written. If that write failed, the app looked like the change had not taken while actually holding the new password — and the next edit would quietly re-encrypt your vault with a password you may never have written down. The vault is now written first and the new password adopted only once it has landed. Restoring from a backup had the same flaw and is fixed the same way.

- **A failed save is now reported instead of silently pretending to work**
  If the vault could not be written — a full disk, a read-only folder — the app carried on as though it had saved. You would only find out at the next unlock, with the change gone. It now tells you.

- **An update that finishes after you lock the app no longer installs itself**
  If a download completed after you locked or closed Rolodex, it went ahead and replaced the program and restarted it — potentially while you were typing your master password into the lock screen. It now discards the download instead. Leftover part-downloaded files, which nothing previously removed, are also cleaned up at startup.

### Security

- **Backup errors no longer show the file's full location on screen** (ROLO-0072)

- **The updater only connects to GitHub, and a download has a time limit** (ROLO-0058)
  A download link pointing anywhere but GitHub is refused, including
  after a redirect. A server that sends data very slowly is cut off after
  15 minutes instead of holding the download open forever.

- **The updater cannot make an insecure connection even by mistake** (ROLO-0080)
  Its network code has no way to open a plain http:// address at all,
  rather than relying on a check. The secure-connection setup is also
  built once instead of on every request.

- **Clear the master password and secret field values out of their widgets** (ROLO-0059)
  The unlock and restore dialogs left the password sitting in the box that
  took it, and closing an entry editor left every secret it had loaded in the
  field rows. Each is now cleared once the value has been handed over. A
  failed unlock still keeps what you typed, so you can correct it.

- **Locking now clears the clipboard and the on-screen entry**
  Locking the vault left a copied password on the clipboard until its timer ran out — and forever if you had turned the clipboard timer off. It also left the last-viewed entry's values in the window. Both are now cleared when you lock.

- **Two-factor seeds are now hidden like any other secret**
  A field holding a 2FA seed was shown in plain text unless its label happened to contain one of the general secret keywords — so a field named "2FA" or "TOTP" displayed the long-term secret openly, right next to the code generated from it. Recognised seeds are now always hidden, including an otpauth:// link pasted under any label at all. This applies to entries already in your vault, not only newly saved ones.

- **The release-signing key no longer sits in a job that has already run third-party code**
  The workflow that builds Rolodex is now split in two. Building happens with no signing key present and read-only permissions; a separate step downloads the finished binaries onto one clean machine, installs a fixed version of its one dependency, and only then signs them. The key is also read straight from its secret store rather than being written to a file, so it can no longer be left behind on disk when a step fails partway.

## [1.3.1] - 2026-08-27

### Fixed

- **Vault saves are now atomic — an interrupted save can no longer corrupt your vault**
  save_vault (and the plaintext export) now write to a temporary file in the
  same folder, flush it to disk, then atomically rename it into place. An
  interrupted write — a crash, a full disk, or a power cut mid-save — leaves the
  previous vault intact instead of truncating your only copy of your credentials.

## [1.3.0] - 2026-07-17

### Added

- **Generate TOTP 2FA codes from stored authenticator secrets.** (ROLO-0006)
  Store an otpauth:// URI or a 2FA-labelled base32 setup key and Rolodex renders the rotating RFC 6238 code inline with a countdown ring and one-click copy. Pure-stdlib TOTP — no new dependency.

- **Password health checkup: flag weak and reused secrets** (ROLO-0008)
  A new "Password health..." menu item opens a read-only report that scores every stored secret on length and character-class variety (Weak/Fair/Good/Strong) and flags any secret reused across entries, worst first. All analysis runs in-process over the decrypted vault — nothing leaves the app.

- **GitHub Actions CI: ruff lint + pytest on every push/PR** (ROLO-0020)
  New .github/workflows/ci.yml runs ruff and the pytest suite on push and PR to main, installing the system GTK stack from apt so `import rolodex` resolves. Pinned actions/checkout@v7.

- **Keyboard shortcuts for common actions (ROLO-0007)**
  Ctrl+F focuses search, Ctrl+N adds an entry, Ctrl+Shift+C copies
  the selected entry's password/secret (plain Ctrl+C still copies
  selected text), Ctrl+L locks the vault, Escape clears the search
  box, and Ctrl+? opens a keyboard-shortcuts reference.

- **Unsaved-changes guard (ROLO-0022) — closing the add/edit dialog with edits in flight now confirms before discarding them.**

- **Duplicate-name warning (ROLO-0023) — saving an entry whose name matches another (case-insensitive) now asks for confirmation first.**

- **Show/hide (eye) toggle on sensitive fields in the add/edit editor (ROLO-0021) — peek at a masked value while editing, view-only so it never changes whether the field is stored as a secret.**

### Changed

- **Extract shared helpers: single 0600 file-write, container-clear, dialog scaffold** (ROLO-0019)
  Internal refactor, no behaviour change. The owner-only (0600) write now lives in one write_private_file() used by both the vault save and the plaintext export; a clear_container() replaces three hand-rolled "remove all rows" loops; and make_dialog_scaffold() collapses the ToolbarView+HeaderBar+Clamp boilerplate repeated across all six dialogs. Net 53 fewer lines.

- **Debounced sidebar search (ROLO-0018) — the list rebuilds once typing pauses (~150ms) instead of on every keystroke.**

## [1.2.0] - 2026-07-16

### Added

- **Prebuilt Windows binary (`rolodex-windows-x86_64.exe`) is now available (ROLO-0031) — the GTK-bundling issue that withheld it from v1.1.0 is resolved, so all three platforms now ship self-contained single-file binaries.**

- **Built-in password generator (ROLO-0004) — a button on sensitive fields in the add/edit editor opens a popover to generate a strong random password, with length and character-class options.**
  Uses Python's `secrets` module and guarantees at least one character from each selected class.

### Changed

- **New application icon — a glossy Rolodex card-file design (`rolodex.png`), replacing the flat `rolodex.svg`.**
  Corners are transparent (rounded-square silhouette), so the icon renders
  cleanly on any desktop background. `rolodex.desktop`, the README, and the
  file-naming doc now reference the PNG.

### Security

- **Automatic clipboard clearing (ROLO-0003) — a copied secret is wiped from the clipboard a few seconds later, but only if you haven't copied something else in the meantime.**
  Delay is configurable via `clipboard_clear_seconds` in `.rolodex.conf` (default 20s; 0 disables).

- **Automatic vault lock on idle (ROLO-0002) — after a period of inactivity the vault re-locks, wiping the decrypted data and master password from memory. Adds a Lock button (Ctrl+L) for locking on demand.**
  Idle timeout is configurable via `idle_lock_seconds` in `.rolodex.conf` (default 300s; 0 disables).

## [1.1.0] - 2026-07-04

First public release with prebuilt, self-contained binaries for **Linux and macOS** (a Windows
build is in progress — see below), plus the full open-source documentation set and a round of
review-driven bug fixes.

### Added
- Public open-source release: MIT `LICENSE`, `README.md`, `SECURITY.md`, `CONTRIBUTING.md`,
  a `docs/` standards set, a `DESIGN.md`, retroactive feature specs under `docs/specs/`, and a
  project `ROADMAP.md`.
- Dependency management standard (`docs/dependency-management-standards.md`) with a
  known-incompatible-versions ledger, plus a `requirements.txt` (`cryptography>=44.0.0`, latest
  preferred; 44.0.0 is the security floor).
- Expanded roadmap covering UI, UX, performance, refactoring, accessibility, theming,
  packaging (incl. self-contained Linux/Windows/macOS builds), and tooling
  (ROLO-0001 … ROLO-0032), not just security.
- Seed automated test suite (`tests/test_vault.py`, pytest) covering the encryption round-trip,
  wrong-password handling, `0600` permissions, migration idempotency, and the write-error
  regression. Broader coverage is tracked as ROLO-0001.
- Cross-platform packaging: a PyInstaller spec (`packaging/rolodex.spec`) and a GitHub Actions
  workflow (`.github/workflows/build.yml`) that build a single-file, self-contained binary and
  publish it to a Release on `v*` tags. Each build runs a `--selftest` gate on its native runner,
  so only binaries that actually load the GTK stack are published. Linux and macOS pass and ship;
  the Windows build currently fails its self-test (GTK bundle) and is withheld (ROLO-0031).

### Changed
- Import file picker now opens in the user's home directory instead of a hardcoded personal path.
- `rolodex.desktop` ships with a placeholder install path and a `Security` category.
- Entry count label now singularises ("1 entry" instead of "1 entries").
- Packaged (frozen) builds store the vault and config in a per-user data directory
  (`~/.local/share/Rolodex` etc.) instead of next to the executable, so data survives across
  runs. Running from source is unchanged (data stays next to `rolodex.py`).

### Fixed
- Vault save and plaintext export no longer double-close the file descriptor on a write error,
  which previously raised `OSError(EBADF)` and masked the original error. Regression-tested.
- The Add/Edit field editor no longer shows a value in cleartext while it will be saved as
  sensitive: value visibility now tracks the "Hide" checkbox.

## [1.0.0] - 2026-02-27

Initial versioned release of the app as it existed before open-sourcing. (This version
predates the public repository, so no `v1.0.0` git tag exists yet; the date reflects when the
app reached this state, not a tagged release.)

### Added
- Encrypted vault: PBKDF2-HMAC-SHA256 (600k iterations) + Fernet, `0600` file permissions.
- GTK 4 / libadwaita UI: unlock/create flow, searchable sidebar, detail pane.
- Categories with collapse/expand, drag-and-drop between categories, and management dialog.
- Sensitive-field masking with auto-detection, per-entry reveal, and colour-coded field types.
- One-click clipboard copy (`wl-copy` / `xclip` / `xsel`).
- Text-file import with preview and duplicate detection.
- Encrypted backup & restore, plaintext export, and master-password change.
- Vault schema migration (v1 → v2) applied on load.

[Unreleased]: https://github.com/milnet01/tinbox/compare/v2.7.0...HEAD
[2.7.0]: https://github.com/milnet01/tinbox/releases/tag/v2.7.0
[2.6.0]: https://github.com/milnet01/tinbox/releases/tag/v2.6.0
[2.5.1]: https://github.com/milnet01/tinbox/releases/tag/v2.5.1
[2.5.0]: https://github.com/milnet01/tinbox/releases/tag/v2.5.0
[2.4.1]: https://github.com/milnet01/tinbox/releases/tag/v2.4.1
[2.4.0]: https://github.com/milnet01/tinbox/releases/tag/v2.4.0
[2.3.0]: https://github.com/milnet01/tinbox/releases/tag/v2.3.0
[2.2.0]: https://github.com/milnet01/rolodex/releases/tag/v2.2.0
[2.1.0]: https://github.com/milnet01/rolodex/releases/tag/v2.1.0
[2.0.0]: https://github.com/milnet01/rolodex/releases/tag/v2.0.0
[1.6.0]: https://github.com/milnet01/rolodex/releases/tag/v1.6.0
[1.5.0]: https://github.com/milnet01/rolodex/releases/tag/v1.5.0
[1.4.0]: https://github.com/milnet01/rolodex/releases/tag/v1.4.0
[1.3.1]: https://github.com/milnet01/rolodex/releases/tag/v1.3.1
[1.3.0]: https://github.com/milnet01/rolodex/releases/tag/v1.3.0
[1.2.0]: https://github.com/milnet01/rolodex/releases/tag/v1.2.0
[1.1.0]: https://github.com/milnet01/rolodex/releases/tag/v1.1.0
<!-- 1.0.0 predates the public repo and was never tagged; link points at the history. -->
[1.0.0]: https://github.com/milnet01/rolodex/commits/main
