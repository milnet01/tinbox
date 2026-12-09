# Tinbox

Genre: instructions
Status: active

**A safe, simple place to keep your passwords, keys, and private notes — on your own computer.**

Tinbox tucks all your logins, API keys, and secret notes inside a single encrypted file. One
master password unlocks it. There's no cloud, no account to sign up for, and no tracking — your
data never leaves your machine. It runs on Linux, Windows, and macOS.

![Tinbox application icon.](rolodex.png)

## What it does

- **Everything stays encrypted.** Your whole vault is scrambled with strong, industry-standard
  encryption and can only be opened with your master password. *(For the technically curious:
  AES via Fernet, with the key derived from your password using Argon2id (256 MiB) and a
  random per-vault salt.)*
- **Organise into categories.** Group entries (Email, Banking, Games…), collapse the sections
  you're not using, and drag entries from one category to another. Ctrl-click or Shift-click
  several entries to move or delete them together.
- **Find anything fast.** Search as you type across names, fields, and notes.
- **Secrets stay hidden.** Passwords and keys are masked behind dots and reveal only when you
  ask. Tinbox recognises sensitive-looking fields on its own.
- **Built-in password generator.** Create a strong random password in a click, with control
  over its length and which kinds of characters to include. Or make one from words, like
  `maple-river-cloud-seven`, which is easier to type and remember.
- **Live 2FA codes.** Store an authenticator secret (a `otpauth://` link or the plain setup
  key) and Tinbox shows the rotating 6-digit login code right on the card, with a countdown
  ring and one-click copy — no separate phone app needed.
- **Safer copying.** Copy a password with one click — and Tinbox wipes it from the clipboard a
  few seconds later, so it doesn't sit there for other apps to read.
- **Auto-locks when you step away.** After a stretch of inactivity (or instantly with the Lock
  button or `Ctrl+L`), Tinbox re-locks and forgets your master password until you unlock again.
- **Import your existing list** from a plain text file, or from a CSV file that Bitwarden,
  KeePassXC, Chrome, Edge, Brave, Firefox or 1Password exported — with a preview and a
  skip-duplicates step.
- **Backup & restore**, plus a plain-text or CSV export if you ever want to move your data
  elsewhere. Tinbox reads its own CSV export back with nothing lost.
- **Automatic backups.** Each time you unlock and make a change, Tinbox first copies your
  vault into an `auto-backups` folder beside it, keeping the five newest. Each copy opens with
  the master password the vault had when it was copied.
- **Change your master password** whenever you like.
- **Easy to scan.** Different kinds of fields — logins, keys, web addresses, dates — each get
  their own colour accent and icon so a card reads at a glance. The colours stay tellable apart
  for the common kinds of colourblindness.
- **Your choice of look.** *Preferences* (`Ctrl+,`) offers Automatic (follows your desktop's
  light or dark setting), Dark, Light and High contrast themes. The accent colour follows your
  desktop, or you can pick Blue, Teal, Green, Orange, Pink, Purple or Slate.

## Download & run

Ready-to-run downloads for **Linux, Windows, and macOS** are on the
[**Releases page**](https://github.com/milnet01/tinbox/releases). Each is a **single file**
with everything bundled inside — there's nothing else to install.

| Your system | Download | How to start it |
|-------------|----------|-----------------|
| **Linux** (x86-64) | [`tinbox-linux-x86_64`](https://github.com/milnet01/tinbox/releases/latest/download/tinbox-linux-x86_64) | Make it runnable — `chmod +x tinbox-linux-x86_64` — then run it. Works on most current Linux systems. |
| **Windows** (64-bit) | [`tinbox-windows-x86_64.exe`](https://github.com/milnet01/tinbox/releases/latest/download/tinbox-windows-x86_64.exe) | Double-click it. It isn't signed yet, so Windows may show a blue "protected your PC" box — click **More info → Run anyway**. |
| **macOS** (Apple Silicon) | [`tinbox-macos-arm64`](https://github.com/milnet01/tinbox/releases/latest/download/tinbox-macos-arm64) | It isn't signed yet, so the first time **right-click → Open**, then confirm. After that it opens normally. |

Your vault is saved in your personal data folder (`~/.local/share/Rolodex` on Linux,
`~/Library/Application Support/Rolodex` on macOS, `%LOCALAPPDATA%\Rolodex` on Windows), not next to
the download. The folder keeps the app's old name, Rolodex.

### Coming from Rolodex

Tinbox is Rolodex under a new name, from version 2.3.0. Your vault and settings stay where they
are.

- **Update checks on:** Rolodex offers the update like any other. After it, the app is Tinbox.
- **Update checks off,** or a version older than 1.4.0: download Tinbox from the table above.
  The same applies if you skip the first three Tinbox releases: Rolodex stops finding updates
  after those.
- **Flatpak:** install `tinbox.flatpak` from the Releases page. It is a separate app, so move your
  vault across: *Backup vault…* in Rolodex, then *Use an Existing Vault File…* when Tinbox
  first opens.

## First launch

The first time you open Tinbox, you'll create your **master password** (at least 12
characters). This one password protects everything.

> ⚠️ **There is no way to recover a forgotten master password.** It is never saved anywhere —
> it's the only key to your data. If you lose it, the data is gone for good. Make a backup you
> can restore from (menu → *Backup vault…*) and keep your master password somewhere safe.

## Run from source instead (optional)

Prefer to run the code directly? You'll need a few things first:

- Python 3.10 or newer
- GTK 4.12 or newer and libadwaita 1.5 or newer — the desktop toolkit Tinbox is built with —
  via PyGObject. Older releases (Debian 12's, for example) are too old; Tinbox says so and exits.
- The Python [`cryptography`](https://pypi.org/project/cryptography/) package

Install the toolkit from your system's package manager:

```bash
# openSUSE
sudo zypper install python3-gobject gtk4 libadwaita python3-cryptography

# Debian / Ubuntu
sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cryptography

# Fedora
sudo dnf install python3-gobject gtk4 libadwaita python3-cryptography
```

The desktop toolkit has to come from your system (it isn't on PyPI). The one remaining piece,
`cryptography`, can also be installed with pip — always the latest version:

```bash
pip install -U -r requirements.txt
```

Then start it:

```bash
python3 rolodex.py
```

## Add it to your app menu (Linux)

A `rolodex.desktop` launcher is included. Point it at your copy of the repo and install it:

```bash
# from the folder where you cloned this repo:
sed -i "s|/path/to/tinbox|$PWD|g" rolodex.desktop   # point it at this copy
cp rolodex.desktop ~/.local/share/applications/
```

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
entries per file.

**Import from CSV file** (in the app menu) reads the CSV export of Bitwarden, KeePassXC,
Chrome, Edge, Brave, Firefox or 1Password, and Tinbox's own CSV export. The file must use
commas and be saved as UTF-8. A file Tinbox does not recognise opens a step where you say
which column is the name, the category, the notes, a field, or nothing. Entries keep the
category the file gives them, unless you pick another in the preview.

**Export as CSV (decrypted)** writes every entry, one per row, with each field's hidden
setting and the entry's dates. The file is not encrypted: anyone who can read it can read
every password. Tinbox warns you first, and warns again if the file will be too big to
import back in one go.

## Where your things are kept

| File | What it is |
|------|------------|
| `rolodex.py` | The whole application (it's a single file). |
| `contacts.vault` | Your encrypted vault — created on first run. Never shared or committed. |
| `.rolodex.conf` | Window size plus a few non-secret settings (see below), including the update check. Plain text, no secrets. |
| `Backups/`, `rolodex_export_*.txt`, `rolodex_export_*.csv` | Backups and exports you create. |
| `requirements.txt` | The single pip dependency (`cryptography`). |
| `scripts/` | Maintainer tooling — currently just the release-signing keygen. |
| `rolodex.desktop` | The app-menu launcher (edit its paths — see above). |
| `rolodex.png` | The app icon. |

## Security & privacy

- Your vault is protected with well-established encryption, but its real strength is **your
  master password** — pick a strong one.
- The vault file can be read only by your own user account, and your master password is never
  written to disk.
- Two safety timers can be tuned in `.rolodex.conf` (plain text, no secrets): how long before it
  auto-locks (`idle_lock_seconds`, default 300 seconds; set `0` to turn off) and how soon a
  copied password is wiped from the clipboard (`clipboard_clear_seconds`, default 20; `0` to
  turn off). The theme and accent chosen in *Preferences* are stored there too (`theme`,
  `accent`).
- **Tinbox works offline, with one optional exception.** It can check GitHub for a newer
  version, and it **never does so on its own unless you turn it on** — tick *Check for updates
  automatically* in the app menu, or set `check_for_updates` to `true` in `.rolodex.conf`.
  You can also check once, any time, with *Check for updates...*; that contacts GitHub whether
  or not automatic checking is on, because choosing it is itself the consent. The check sends nothing about you and
  nothing from your vault, and it will only install a download that carries a valid signature
  from the Tinbox release key. You are always shown what changed and asked first — it never
  installs on its own. In-app updating applies to the downloadable builds; if you run from
  source, use `git pull`. On Windows it works from the first release after 2.0.0, so if you
  have 2.0.0 or older, download that release by hand once.
- This is a personal-use tool, not audited security software. It's one readable file — feel free
  to look before trusting it with anything critical. The nuts-and-bolts of the vault format are
  documented in [`docs/specs/vault-format-and-crypto.md`](docs/specs/vault-format-and-crypto.md).

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) for the ground rules
(one-file app, minimal dependencies) and [SECURITY.md](SECURITY.md) for reporting security
issues privately.

## License

[MIT](LICENSE) © 2026 Anthony Schemel

The passphrase word list (`data/wordlist.txt`) is the
[EFF large word list](https://www.eff.org/dice) by the Electronic Frontier Foundation, under
[CC BY 3.0 US](https://creativecommons.org/licenses/by/3.0/us/).
