---
paths:
  - "rolodex.py"
  - "tests/test_update.py"
  - "tests/test_packaging.py"
  - "packaging/**"
  - ".claude/bump.json"
  - "CHANGELOG.md"
  - "scripts/wintest-*"
  - "scripts/gen-signing-key.py"
  - ".github/workflows/**"
---

# Release, packaging and auto-updater

- **`__version__` in `rolodex.py` is version-bearing.** The updater compares against it, so
  `.claude/bump.json` rewrites it *and* its `post_check` asserts it matches the topmost dated
  CHANGELOG heading. Both halves are needed: `post_check` is a fixed shell string, so adding a
  `files[]` entry alone does not extend it, and a `__version__` that failed to rewrite would
  pass the bump silently.
- **Every release needs a `<release>` in `packaging/io.github.milnet01.Tinbox.metainfo.xml`.**
  `tests/test_packaging.py` fails until its versions and dates match the CHANGELOG headings
  and the newest equals `__version__`, so a version bump turns it red by design.
  Build the Flatpak with `packaging/flatpak/build.sh <out dir>`; it is self-hosted, never
  Flathub. With `FLATPAK_ID` set, `APP_DIR` is the user data dir, as in a frozen build.
- **`urllib.request` is imported lazily, inside the update fetch helpers only.** Never at
  module scope — `tests/test_update.py` asserts `import rolodex` leaves it out of
  `sys.modules`. The module-scope `import urllib.parse` near the top is a *different* module,
  is required for TOTP `otpauth://` parsing, and must stay. Scan for `urllib.request` and
  never for bare `urllib`: the wider scan fails on that correct pre-existing import, and the
  cheapest way to make it pass is deleting it, which breaks TOTP. `urllib`, `socket` and `ssl`
  are all in `sys.modules` after import anyway, via that import and via GTK and cryptography.
- **Auto-update asset matching is EQUALITY, never a prefix or suffix.** A release's required
  `<asset>.sig2` is a prefix match of the asset name, so a `startswith` predicate finds two
  matches on every well-formed release, the ambiguity guard fires, and no update is ever
  offered — while a synthetic duplicate-asset test still passes. `PLATFORM_ASSETS` is keyed on
  `(sys.platform, platform.machine())`, not on platform alone: an Intel Mac must not be offered
  the arm64 binary. Windows has one row, `("win32", "AMD64")`; native ARM64 Windows has none
  (ROLO-0042).
- **A release carries two signatures per file: `.sig2` for the app, `.sig` for builds up to
  2.5.0.** Dropping `.sig` strands those builds. The text `.sig2` signs is written in
  `build.yml`, `scripts/verify-release-sigs.py` and `update_statement()`; change none of them
  (spec ROLO-0037 D3, INV-18).
- **Until ROLO-0110, every release also carries each binary under its old `rolodex-*` name.**
  Builds up to 2.2.0 find their update only by those names (spec ROLO-0037 D11, INV-16), so
  `build.yml`'s copy step stays until three Tinbox releases have shipped.
- **The Windows update helper never uses `Move-Item -Force`.** Measured on the test PC, it
  deletes the destination before moving, so a failed move leaves no `.exe`. The helper renames
  the old `.exe` aside, then the new one in, and its wait is capped by the clock, not a poll
  count (spec `docs/specs/ROLO-0042-windows-auto-update.md` § 4.3). Re-run
  `scripts/wintest-helper-probe.sh` after any change to `_windows_helper_command()`. Run
  `scripts/wintest-update-e2e.sh` before the first release with the Windows updater, and before
  any release that changes the Windows apply path, the helper, its environment or
  `PLATFORM_ASSETS`. Both drive the Windows test PC over `ssh wintest`; never ask the user to
  run anything there. No gate runs either.
- **The release-signing public key in `rolodex.py` is not a routine thing to change.** Every
  binary already shipped trusts this key and nothing else, so replacing it makes those
  installs refuse every later update, and losing the private half does the same with no
  recovery. The private half lives only as the GitHub Actions secret `ROLODEX_SIGNING_KEY` and
  in the maintainer's backup — never commit it, and generate a pair only with
  `scripts/gen-signing-key.py`. `test_INV11_shipped_key_is_a_real_key_and_not_the_placeholder`
  pins the constant.
