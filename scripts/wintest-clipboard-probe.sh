#!/usr/bin/env bash
# Check on the Windows test PC that a copy stays out of the Win+V history and is wiped
# (ROLO-0143; docs/specs/clipboard-auto-clear.md INV-7, INV-16). Run it after any change to
# _windows_clipboard() or clear_clipboard_if_unchanged() in rolodex.py. No gate runs it.
#
#   scripts/wintest-clipboard-probe.sh
#
# Needs `ssh wintest` with the desktop signed in and Python on that PC. Turns clipboard history
# on for the run, then puts the setting back. Overwrites that PC's clipboard with made-up text.
# Exits 0 only when every check passes.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2
SCRATCH="$(mktemp -d /mnt/Emulators/.claude/Scratchpad/TinBox/clip-probe.XXXXXX)" || exit 2
TASK="TinboxClipboardProbe"
KEY='HKCU\Software\Microsoft\Clipboard'
wssh() { ssh -o BatchMode=yes wintest "$@"; }
wssh ver >/dev/null || { echo "BLOCKED: ssh wintest does not answer"; exit 2; }
WIN="$(wssh 'echo %USERPROFILE%' | tr -d '\r')\\tinbox-clip"
WAS="$(wssh "reg query $KEY /v EnableClipboardHistory 2>nul" | tr -d '\r' | awk '/REG_DWORD/ {print $3}')"

# shellcheck disable=SC2329  # runs from the EXIT trap
cleanup() {
    wssh "schtasks /delete /tn $TASK /f" >/dev/null 2>&1
    if [ -n "$WAS" ]; then
        wssh "reg add $KEY /v EnableClipboardHistory /t REG_DWORD /d $WAS /f" >/dev/null
    else
        wssh "reg delete $KEY /v EnableClipboardHistory /f" >/dev/null
    fi
    wssh "rmdir /s /q \"$WIN\"" >/dev/null 2>&1
    rm -rf "$SCRATCH"
}
trap cleanup EXIT

python3 - "$SCRATCH/clip_under_test.py" <<'EOF' || exit 2
import inspect, os, sys
sys.path.insert(0, os.getcwd())
import rolodex
parts = ["import os, shutil, subprocess, sys, time",
         "from typing import Any",
         f"WINDOWS_PRIVATE_FORMATS = {rolodex.WINDOWS_PRIVATE_FORMATS!r}",
         f"MACOS_PRIVATE_COPY = {rolodex.MACOS_PRIVATE_COPY!r}"]
parts += [inspect.getsource(f) for f in (rolodex._windows_clipboard, rolodex._clipboard_env,
          rolodex.read_clipboard, rolodex.copy_to_clipboard, rolodex.clear_clipboard_if_unchanged,
          rolodex.replace_clipboard)]
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    fh.write("\n\n".join(parts))
EOF
cp scripts/wintest/{clipboard_probe.py,runner.ps1} "$SCRATCH/"
# shellcheck disable=SC2016  # PowerShell expands these, not bash
echo '& python (Join-Path $base "clipboard_probe.py")' > "$SCRATCH/job.ps1"
wssh "if exist \"$WIN\" rmdir /s /q \"$WIN\"& mkdir \"$WIN\"" || exit 2
scp -q "$SCRATCH"/* "wintest:${WIN//\\//}/" || exit 2
wssh "reg add $KEY /v EnableClipboardHistory /t REG_DWORD /d 1 /f" >/dev/null || exit 2
sleep 3
wssh "schtasks /create /tn $TASK /tr \"powershell -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $WIN\\runner.ps1\" /sc once /st 23:59 /it /f" >/dev/null || exit 2
wssh "schtasks /run /tn $TASK" >/dev/null || exit 2
for _ in $(seq 45); do
    sleep 2
    LOG="$(wssh "type \"$WIN\\job.log\" 2>nul" | tr -d '\r')"
    LOG="${LOG#$'\xef\xbb\xbf'}"  # PowerShell's byte-order mark hid a FAIL on the first line
    case "$LOG" in *DONE*) break ;; esac
done
printf '%s\n' "$LOG"
case "$LOG" in *DONE*) ;; *) echo "FAIL: the probe never finished"; exit 1 ;; esac
grep -q '^PASS a newer copy' <<<"$LOG" && ! grep -q -E '^(FAIL|runner:)|Traceback' <<<"$LOG"
