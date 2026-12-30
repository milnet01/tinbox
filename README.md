# Tinbox

**A safe, simple place to keep your passwords, keys, and private notes — on your own computer.**

Tinbox is a free password manager for one person. It keeps all your logins, keys and secret
notes inside a single encrypted file: a file that is scrambled until you type your one master
password. There's no cloud, no account to sign up for, and no tracking — your data never leaves
your machine. It runs on Linux, Windows, and macOS.

**[Download it](#download--run)** — one file, nothing else to install.

![Tinbox showing a made-up email entry: a hidden password, a live two-factor code with a countdown ring, and a web address.](docs/screenshots/detail.png)

## What it does

- **Everything stays encrypted.** Your whole vault is scrambled with strong, industry-standard
  encryption and can only be opened with your master password. *(For the technically curious:
  AES via Fernet, with the key derived from your password using Argon2id (256 MiB) and a
  random per-vault salt.)*
- **Organise into categories.** Group entries (Email, Banking, Games…), collapse the sections
  you're not using, and drag entries from one category to another. Pin the ones you use most to
  the top with a right-click or `Ctrl+P`. Ctrl-click or Shift-click
  several entries to move or delete them together.
- **Tags.** Give an entry several tags, such as Work and Banking, and list everything with one
  of them.
- **Attached files.** Keep recovery codes or a scan with the login they belong to, encrypted like
  everything else. A file can be up to 2 MiB, and a vault holds 10 MiB of them.
- **Find anything fast.** Search as you type across names, fields, tags and notes.
- **Secrets stay hidden.** Passwords and keys are masked behind dots and reveal only when you
  ask. Tinbox recognises sensitive-looking fields on its own.
- **Built-in password generator.** Create a strong random password in a click, with control
  over its length and which kinds of characters to include. Or make one from words, like
  `maple-river-cloud-seven`, which is easier to type and remember.
- **Password health check.** See your passwords listed from weakest to strongest, with any you
  have used more than once marked. It can also mark passwords known from data leaks, using a
  [list you download](#check-for-leaked-passwords).
- **Expiry dates.** Give a card, password or document an expiry date, and Tinbox shows a warning
  above your list from 30 days before.
- **Live two-factor (2FA) codes.** These are the short login codes that change every 30 seconds
  or so. Give Tinbox the setup key a website shows you (or its `otpauth://` link) and the
  current code appears right on the card, with a countdown ring and one-click copy — no
  separate phone app needed.
- **Safer copying.** Copy a password with one click — and Tinbox wipes it from the clipboard
  20 seconds later, so it doesn't sit there for other apps to read.
- **Auto-locks when you step away.** After a stretch of inactivity (or instantly with the Lock
  button or `Ctrl+L`), Tinbox re-locks and forgets your master password until you unlock again.
  It also locks when the computer sleeps, and on Windows, macOS, KDE and GNOME when the screen locks
  (not in the Flatpak version). Save an entry you are editing first: a lock drops unsaved typing.
- **Templates.** Start a new entry as a login, payment card, Wi-Fi network, bank account or ID
  document, with the right boxes already there.
- **Quick to use.** Open a web address in your browser with the button beside it. Common jobs
  have shortcuts, such as `Ctrl+B` to copy the username, `Ctrl+T` for the 2FA code and
  `Ctrl+E` to edit; `Ctrl+?` lists them all. `Ctrl+D`, or a right-click, duplicates an entry.
- **Large type.** Show a password or code in big, numbered characters, with digits and symbols
  underlined differently, so it is easy to read or type on another device. The same window can
  show it as a **QR code** for a phone to scan. For a 2FA secret that sets up the code in the
  phone's authenticator app. For the password of a Wi-Fi entry, it joins the
  phone to that Wi-Fi network.
- **Import your existing list** from a plain text file, or from a CSV file that Bitwarden,
  KeePassXC, Chrome, Edge, Brave, Firefox or 1Password exported — with a preview and a
  skip-duplicates step.
- **Backup & restore**, plus a plain-text or CSV export if you ever want to move your data
  elsewhere. Tinbox reads its own CSV export back. Pins, tags, expiry dates, earlier versions and
  attached files are not in either export.
- **Automatic backups.** Each time you unlock and make a change, Tinbox first copies your
  vault into an `auto-backups` folder beside it, keeping the five newest. Each copy opens with
  the master password the vault had when it was copied.
- **Mistakes can be undone.** Deleted entries wait in a recycle bin until you empty it. When you
  change an entry, Tinbox keeps up to ten earlier versions that you can look at or bring back.
- **Change your master password** whenever you like.
- **Easy to scan.** Different kinds of fields — logins, keys, web addresses, dates — each get
  their own colour accent and icon so a card reads at a glance. The colours stay tellable apart
  for the common kinds of colourblindness.
- **Your choice of look.** *Preferences* (`Ctrl+,`) offers Automatic (follows your desktop's
  light or dark setting), Dark, Light and High contrast themes. The accent colour follows your
  desktop, or you can pick Blue, Teal, Green, Orange, Pink, Purple or Slate. *Text size* makes
  Tinbox's text up to twice as big without changing the rest of your desktop.
- **Your language.** Tinbox follows your system's language in German, French, Spanish, Simplified
  Chinese, Japanese, Hebrew and Arabic, and shows English otherwise.

## Download & run

Ready-to-run downloads for **Linux, Windows, and macOS** are on the
[**Releases page**](https://github.com/milnet01/tinbox/releases). Each is a **single file**
with everything bundled inside — there's nothing else to install.

| Your system | Download | How to start it |
|-------------|----------|-----------------|
| **Linux** (x86-64) | [`tinbox-linux-x86_64`](https://github.com/milnet01/tinbox/releases/latest/download/tinbox-linux-x86_64) | Make it runnable — `chmod +x tinbox-linux-x86_64` — then run it. Works on most current Linux systems. |
| **Windows** (64-bit) | [`tinbox-windows-x86_64.exe`](https://github.com/milnet01/tinbox/releases/latest/download/tinbox-windows-x86_64.exe) | Double-click it. It isn't signed yet, so Windows may show a blue "protected your PC" box — click **More info → Run anyway**. |
| **macOS** (Apple Silicon) | [`tinbox-macos-arm64`](https://github.com/milnet01/tinbox/releases/latest/download/tinbox-macos-arm64) | In Terminal, go to the folder it is in and run `chmod +x tinbox-macos-arm64`, then `./tinbox-macos-arm64`. It isn't signed yet, so macOS may block it: open **System Settings → Privacy & Security**, choose **Open Anyway**, then start it again. |
| **Linux**, as a Flatpak | [`tinbox.flatpak`](https://github.com/milnet01/tinbox/releases/latest/download/tinbox.flatpak) | In a terminal, run `flatpak install --user tinbox.flatpak`. Tinbox then appears in your app menu. |

Your vault is saved in your personal data folder (`~/.local/share/Rolodex` on Linux,
`~/Library/Application Support/Rolodex` on macOS, `%LOCALAPPDATA%\Rolodex` on Windows), not next to
the download. The folder keeps the app's old name, Rolodex.

### Coming from Rolodex

Tinbox is Rolodex under a new name, from version 2.3.0. Your vault and settings stay where they
are.

- **Download Tinbox** from the table above. Rolodex no longer finds updates by itself.
- **Flatpak:** install `tinbox.flatpak` from the Releases page. It is a separate app, so move your
  vault across: *Backup vault…* in Rolodex, then *Use an Existing Vault File…* when Tinbox
  first opens.

## First launch

The first time you open Tinbox, you'll create your **master password** (at least 12
characters). This one password protects everything.

> ⚠️ **There is no way to recover a forgotten master password.** It is never saved anywhere —
> it's the only key to your data. If you lose it, the data is gone for good. Make a backup you
> can restore from (menu → *Backup vault…*) and keep your master password somewhere safe.
> *Check a backup…* tells you whether a backup opens, without changing your vault.
> *Emergency sheet…* makes a page to print, with a line to write the master password on by hand.

## Importing a list

**Import** (in the app menu) reads a plain text file. [`examples/sample-import.txt`](examples/sample-import.txt)
is a ready-made example to copy. The format:

- Entries are separated by a blank line.
- An entry's first line is its name. A trailing colon is dropped, so `Email:` becomes `Email`.
- Every other line of the form `Label: value` becomes a field. The label stops at the first
  colon, and at least one space must follow it.
- Any other line becomes part of the entry's notes.
- Fields whose label mentions a password, PIN, key, secret, token or authenticator are hidden
  automatically, and so is a two-factor seed.

Before anything is saved, a preview lists every entry. Entries whose name you already have start
unticked, and you can file the whole import under one category. The limits are 10 MB and 2000
entries per file. Afterwards Tinbox offers to delete the file you imported, because it is not
protected.

**Import from CSV file** (in the app menu) reads the CSV export of Bitwarden, KeePassXC,
Chrome, Edge, Brave, Firefox or 1Password, and Tinbox's own CSV export. The file must use
commas and be saved as UTF-8. A file Tinbox does not recognise opens a step where you say
which column is the name, the category, the notes, a field, or nothing. Entries keep the
category the file gives them, unless you pick another in the preview.

**Export as CSV (decrypted)** writes every entry, one per row, with each field's hidden
setting and the entry's dates. The file is not encrypted: anyone who can read it can read
every password. Tinbox warns you first, and warns again if the file will be too big to
import back in one go.

## Check for leaked passwords

*Password health* can compare your passwords with Have I Been Pwned's list of passwords found in
data leaks. The comparison happens on your computer. Tinbox sends nothing, and does not download
the list for you.

1. Make sure you have tens of gigabytes free.
2. Install Microsoft's [.NET SDK](https://dotnet.microsoft.com/download), which the list's
   [download tool](https://github.com/HaveIBeenPwned/PwnedPasswordsDownloader) needs.
3. In a terminal, run `dotnet tool install --global haveibeenpwned-downloader`.
4. Go to the folder that should hold the list, and run
   `haveibeenpwned-downloader pwnedpasswords --single`.
5. In Tinbox, open *Password health...*, choose *Choose the list…* and pick `pwnedpasswords.txt`.

From then on the check runs each time you open *Password health...*. A password that is not on the
list can still be a weak one. New leaks reach you only when you download the list again.

## Where your things are kept

| File | What it is |
|------|------------|
| `rolodex.py` | The whole application (it's a single file). |
| `contacts.vault` | Your encrypted vault — created on first run. Never shared or committed. |
| `.rolodex.conf` | Window size plus a few non-secret settings (see below), including the update check. Plain text, no secrets. |
| `auto-backups/` | The automatic copies of your vault. |
| `Backups/`, `rolodex_export_*.txt`, `rolodex_export_*.csv`, `tinbox_export_*.vault`, `tinbox-emergency-sheet.html` | Backups, exports and the emergency sheet you create. |
| `requirements.txt` | The single pip dependency (`cryptography`). |
| `scripts/` | Tools for the maintainer: release signing, translations, screenshots and update tests. |
| `rolodex.desktop` | The app-menu launcher (edit its paths — see below). |
| `rolodex.png` | The app icon. |

## Security & privacy

- Your vault is protected with well-established encryption, but its real strength is **your
  master password** — pick a strong one.
- The vault file can be read only by your own user account, and your master password is never
  written to disk.
- *Preferences* (`Ctrl+,`) sets two safety timers: how long before Tinbox auto-locks (5 minutes
  unless you change it; *Never* also stops it locking on sleep or screen lock) and how soon a
  copied password is wiped from the clipboard (20 seconds unless you change it). It can also ask
  for your master password again before it shows, copies or exports a secret. The timers are stored
  in `.rolodex.conf` (plain text, no secrets) as `idle_lock_seconds` and
  `clipboard_clear_seconds`, where you can set any other number of seconds. The theme, accent
  and text size are stored there too (`theme`, `accent`, `text_size`), and so is where your list
  of leaked passwords is (`leaked_passwords_file`).
- **Tinbox works offline, with one optional exception.** It can check GitHub for a newer
  version, and it **never does so on its own unless you turn it on** — tick *Check for updates
  automatically* in the app menu, or set `check_for_updates` to `true` in `.rolodex.conf`.
  You can also check once, any time, with *Check for updates...*; that contacts GitHub whether
  or not automatic checking is on, because choosing it is itself the consent. The check sends nothing about you and
  nothing from your vault, and it will only install a download that carries a valid signature
  from the Tinbox release key. You are always shown what changed and asked first — it never
  installs on its own. In-app updating applies to the downloadable builds; if you run from
  source, use `git pull`. On Windows it works from version 2.1.0, so if you
  have an older one, download the latest release by hand once.
- This is a personal-use tool, not audited security software. It's one readable file — feel free
  to look before trusting it with anything critical. The nuts-and-bolts of the vault format are
  documented in [`docs/specs/vault-format-and-crypto.md`](docs/specs/vault-format-and-crypto.md).

## Run from source instead (optional)

Prefer to run the code directly? You'll need a few things first:

- Python 3.10 or newer
- GTK 4.12 or newer and libadwaita 1.5 or newer — the desktop toolkit Tinbox is built with —
  via PyGObject. Older releases (Debian 12's, for example) are too old; Tinbox says so and exits.
- The Python [`cryptography`](https://pypi.org/project/cryptography/) package, version 44 or newer

Install the toolkit from your system's package manager:

```bash
# openSUSE
sudo zypper install python3-gobject typelib-1_0-Gtk-4_0 typelib-1_0-Adw-1 python3-cryptography

# Debian / Ubuntu
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cryptography

# Fedora
sudo dnf install python3-gobject gtk4 libadwaita python3-cryptography
```

Then, from the folder where you cloned this repo, start it:

```bash
python3 rolodex.py
```

**On Debian 13 and Ubuntu 24.04** the packaged `cryptography` is older than version 44, so
Tinbox will not start with it. Install a newer one with pip, in a private Python environment that
can still see your system's desktop toolkit (it needs the `python3-venv` package):

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/pip install -U -r requirements.txt
.venv/bin/python rolodex.py
```

## Add it to your app menu (Linux)

A `rolodex.desktop` launcher is included. Point it at your copy of the repo and install it:

```bash
# from the folder where you cloned this repo:
sed -i "s|/path/to/tinbox|$PWD|g" rolodex.desktop   # point it at this copy
cp rolodex.desktop ~/.local/share/applications/
```

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for the ground rules
(one-file app, minimal dependencies) and [SECURITY.md](SECURITY.md) for reporting security
issues privately.

## License

[MIT](LICENSE) © 2026 Anthony Schemel

The word list for passwords made from words (`data/wordlist.txt`) is the
[EFF large word list](https://www.eff.org/dice) by the Electronic Frontier Foundation, under
[CC BY 3.0 US](https://creativecommons.org/licenses/by/3.0/us/).
