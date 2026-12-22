# PyInstaller build recipe for a self-contained, single-file Tinbox binary.
#
# Bundles the Python runtime, the `cryptography` dependency, and the GTK 4 / libadwaita stack
# (libraries + GObject-introspection typelibs, collected by the bundled `gi` hooks) into one
# executable. The same spec is used on Linux, Windows, and macOS via the CI workflow — the only
# per-OS difference is how the GTK runtime gets installed before this runs (see
# .github/workflows/build.yml).
#
# Build locally:  pyinstaller packaging/rolodex.spec --noconfirm

import os
import sys

from PyInstaller.utils.hooks import collect_all

# Console vs windowed. Shipped builds are windowed (no terminal). ROLODEX_CONSOLE=1 builds a
# console exe so --selftest output and tracebacks are visible -- a MANUAL diagnostic switch for
# a Windows build that fails its self-test. Nothing in CI sets it; export it before running
# packaging/windows-build.sh (ROLO-0075).
CONSOLE = os.environ.get("ROLODEX_CONSOLE") == "1"

# collect_all('gi') pulls the GObject-introspection namespace: shared libs, typelibs, and the
# hidden gi.repository.* submodules. The gi runtime hook then points GI_TYPELIB_PATH at them.
datas, binaries, hiddenimports = collect_all("gi")

# The compiled translations (ROLO-0028). rolodex.py looks for them at <bundle>/locale.
datas += [(os.path.join(SPECPATH, "..", "locale"), "locale")]
# The passphrase word list (ROLO-0112). rolodex.py looks for it at <bundle>/data/wordlist.txt.
datas += [(os.path.join(SPECPATH, "..", "data", "wordlist.txt"), "data")]

# On Windows/MSYS2 the automatic typelib collection misses the GTK stack, so `gi.require_version`
# fails at runtime with "Namespace Gtk not available". Explicitly bundle every MSYS2 typelib into
# the `gi_typelibs` dir where the gi runtime hook points GI_TYPELIB_PATH. ROLODEX_MINGW is the
# Windows-form MSYS2 prefix (e.g. D:\...\ucrt64), exported by the CI workflow.
if sys.platform == "win32":
    import glob

    _mingw = os.environ.get("ROLODEX_MINGW", "C:/msys64/ucrt64")
    _typelibs = glob.glob(os.path.join(_mingw, "lib", "girepository-1.0", "*.typelib"))
    # Fail loudly here rather than at runtime: an empty glob (a wrong ROLODEX_MINGW, or the
    # C:/msys64/ucrt64 fallback being wrong) used to print "bundling 0 typelibs", build
    # successfully, and surface only as an opaque self-test timeout with no clue why.
    if not _typelibs:
        raise SystemExit(f"[rolodex.spec] no GObject-introspection typelibs found under {_mingw}")
    datas += [(f, "gi_typelibs") for f in _typelibs]
    print(f"[rolodex.spec] bundling {len(_typelibs)} typelibs from {_mingw}")

a = Analysis(
    # Anchored to this spec's directory explicitly. A bare "../rolodex.py" resolved only because
    # PyInstaller anchors script paths to SPECPATH rather than the CWD the build scripts cd to;
    # this form is correct under either rule (ROLO-0075).
    [os.path.join(SPECPATH, "..", "rolodex.py")],  # SPECPATH is defined by PyInstaller
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports
    + [
        "gi.repository.Gtk",
        "gi.repository.Adw",
        "gi.repository.Gdk",
        "gi.repository.Gio",
        "gi.repository.GLib",
        "gi.repository.Pango",
    ],
    hookspath=[],
    # PyInstaller's gi.repository.Gtk hook collects GTK 3.0 unless told otherwise, so every
    # binary shipped through 1.4.0 bundled Gtk-3.0/Gdk-3.0 typelibs and no GTK 4 at all. It ran
    # only where the host's own GTK 4 typelibs sat where the bundled libgirepository looks --
    # the build distro -- and failed with "Namespace Gtk not available" elsewhere (ROLO-0088).
    hooksconfig={"gi": {"module-versions": {"Gtk": "4.0", "Gdk": "4.0"}}},
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="rolodex",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=CONSOLE,  # windowed by default; console when ROLODEX_CONSOLE=1 (CI diagnostics)
    # A broken bundle should exit non-zero cleanly (so the CI --selftest gate catches it) rather
    # than hang on a traceback dialog in a headless runner.
    disable_windowed_traceback=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
