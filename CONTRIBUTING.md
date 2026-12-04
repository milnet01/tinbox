# Contributing to Tinbox

Genre: instructions
Status: active

Thanks for your interest. Tinbox is a small, deliberately simple project — one Python file,
no build step, no framework beyond GTK 4 / libadwaita. Contributions that keep it that way
are the most welcome.

## Ground rules

- **Never commit real credential data.** `contacts.vault`, `*.vault`, `Backups/`,
  `.rolodex.conf`, and export files are git-ignored (see `.gitignore`). Double-check
  `git status` before every commit. If you need a vault for testing, create a throwaway one with
  a junk password.
- **Keep it one file.** `rolodex.py` is the whole app on purpose. Don't split it into a
  package or add a dependency without a strong reason discussed in an issue first.
- **The pure-logic layer stays GTK-free.** Everything above the `GTK4 / Adwaita GUI` banner
  (encryption, data ops, parsing) must not import `gi`. That boundary is what keeps the core
  testable and reviewable.

## Standards

Before writing code or docs, read the relevant standard in [`docs/`](docs/):

- [`docs/coding-standards.md`](docs/coding-standards.md)
- [`docs/file-naming.md`](docs/file-naming.md)
- [`docs/documentation-standards.md`](docs/documentation-standards.md)
- [`docs/security-standards.md`](docs/security-standards.md)
- [`docs/dependency-management-standards.md`](docs/dependency-management-standards.md)
- [`docs/versioning-standards.md`](docs/versioning-standards.md)

## Development setup

There is nothing to build. Install the runtime dependencies (see the README), then:

```bash
python3 rolodex.py
```

Use a scratch vault, not your real one, while developing.

## Building release binaries

Releases are single self-contained files (Python + GTK + `cryptography` bundled by
PyInstaller) built per-OS. Each OS has a build+self-test script under `packaging/` that mirrors
its GitHub Actions job:

- `packaging/linux-build.sh` — runs on Linux (and the `ubuntu-latest` CI job).
- `packaging/windows-build.sh` — runs in an **MSYS2 UCRT64** shell on Windows (and `windows-latest`).
- `packaging/macos-build.sh` — runs on **macOS / Apple hardware** (and `macos-latest`).

Windows and macOS **cannot** be built on Linux (no MSYS2 GTK under Wine; no macOS build
environment off Apple hardware — see `ROADMAP.md` ROLO-0031). Build those on their native
runners: push a `v*` tag to build + publish all three to a Release, or run the workflow from a
branch without publishing via `gh workflow run "Build binaries"`. (`workflow_dispatch` also
accepts a tag as its ref — a manual run launched against a `v*` tag does sign and publish.)

**Before every push, run the local CI gate** — it runs the test suite and the Linux
build+self-test using the same script CI uses, catching failures before they reach GitHub:

```bash
./CI-local.sh
```

## Making a change

1. Open an issue describing the change first for anything non-trivial — it's cheaper to
   agree on the approach before code exists.
2. Branch from `main`: `git checkout -b <topic>`.
3. Make the change. Keep the diff scoped to one concern.
4. Run the local CI gate (`./CI-local.sh` — tests + Linux build/self-test) and manually
   exercise the affected flow end to end. At minimum, manually: create a vault,
   add/edit/delete an entry, quit and re-unlock.
5. Update `CHANGELOG.md` under an *Unreleased* heading.
6. Open a pull request describing what changed and how you verified it.

## Translations

User-visible text in `rolodex.py` goes inside `_("…")`, or `ngettext("…", "…", n)` for a
count. Put variable parts in named placeholders and fill them after translation:
`_("Deleted {name}").format(name=name)`. Never translate what is saved to the vault, the
config or an export file.

After changing any wrapped text, run `scripts/update-translations.sh` (needs GNU gettext). It
refreshes `po/rolodex.pot`, merges it into each `po/<lang>.po` and recompiles
`locale/<lang>/LC_MESSAGES/rolodex.mo`, which is what the app loads. Then translate any new or
fuzzy entries in each `.po` and run the script again. `tests/test_translations.py` fails
until every catalog covers the template and every `.mo` matches its `.po`.

To add a language:
`msginit --input=po/rolodex.pot --locale=<lang> --output=po/<lang>.po`, translate it, run the
script, and add the code to `LANGUAGES` in `tests/test_translations.py`. A language written
right to left also goes in `RTL_LANGUAGES` in `rolodex.py`, which mirrors the window. A CSS rule
that puts a border on one side needs a `:dir(rtl)` twin moving it to the other side;
`tests/test_themes.py` fails without one.

## Commit messages

- One logical change per commit.
- Imperative present tense: "Add category export", not "Added" / "Adds".
- Explain the *why* in the body when it isn't obvious from the diff.

## Reporting bugs & security issues

- Ordinary bugs: open a GitHub issue with steps to reproduce.
- Security vulnerabilities: **do not** use public issues — follow [`SECURITY.md`](SECURITY.md).
