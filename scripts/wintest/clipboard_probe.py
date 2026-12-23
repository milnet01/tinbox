"""Runs on the Windows test PC, in the signed-in session (ROLO-0143). Started by
scripts/wintest-clipboard-probe.sh, which puts clip_under_test.py, cut from rolodex.py, beside it.
Overwrites the PC's clipboard with made-up text. Prints PASS or FAIL per check."""
import secrets
import subprocess
import sys
import time

import clip_under_test as clip

# Holds the clipboard open for argv[1] seconds, as a badly behaved program would.
HOLD = "import ctypes,sys,time;u=ctypes.windll.user32;print(u.OpenClipboard(None),flush=True);time.sleep(float(sys.argv[1]))"

HISTORY = r"""
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.ApplicationModel.DataTransfer.Clipboard, Windows.ApplicationModel.DataTransfer, ContentType=WindowsRuntime]
$asTask = [WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(); $t.Result }
$r = Await ([Windows.ApplicationModel.DataTransfer.Clipboard]::GetHistoryItemsAsync()) ([Windows.ApplicationModel.DataTransfer.ClipboardHistoryItemsResult])
"status $($r.Status)"
foreach ($i in $r.Items) { "item " + (Await ($i.Content.GetTextAsync()) ([string])) }
"""


def history():
    out = subprocess.run(["powershell", "-NoProfile", "-Command", HISTORY],
                         capture_output=True, timeout=60, check=False)
    return out.stdout.decode("utf-8", "replace") + out.stderr.decode("utf-8", "replace")


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name, "" if ok else ascii(detail), flush=True)


def hold(seconds):
    proc = subprocess.Popen([sys.executable, "-c", HOLD, str(seconds)], stdout=subprocess.PIPE, text=True)
    check("a program is holding the clipboard", proc.stdout.readline().strip() == "1")
    return proc


tag = secrets.token_hex(4)
ordinary, private = f"ordinary-{tag}", f"private-{tag}-p" + chr(0xE4) + chr(0x20AC)
subprocess.run(["clip.exe"], input=ordinary.encode(), check=True)
time.sleep(2)
check("copy", clip.copy_to_clipboard(private) is True)
check("read back exactly", clip.read_clipboard() == private, clip.read_clipboard())
time.sleep(2)
seen = history()
check("history is on and keeps an ordinary copy", ordinary in seen, seen)
check("history leaves out Tinbox's copy", ordinary in seen and f"private-{tag}" not in seen, seen)
clip.clear_clipboard_if_unchanged(private)
check("wiped", clip.read_clipboard() == "", clip.read_clipboard())
clip.copy_to_clipboard(private)
held = hold(3)
clip.clear_clipboard_if_unchanged(private)
held.wait()
check("wiped once a held clipboard is let go", clip.read_clipboard() == "", clip.read_clipboard())
clip.copy_to_clipboard(private)
held = hold(3)
check("a copy fails while the clipboard is held", clip.replace_clipboard("second", private) is False)
held.wait()
check("the secret before a failed copy is wiped", clip.read_clipboard() == "", clip.read_clipboard())
subprocess.run(["clip.exe"], input=ordinary.encode(), check=True)
clip.clear_clipboard_if_unchanged(private)
check("a newer copy is left alone", (clip.read_clipboard() or "").startswith(ordinary), clip.read_clipboard())
