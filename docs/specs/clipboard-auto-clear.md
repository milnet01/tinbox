# Spec: Clipboard Auto-Clear

Genre: spec
Status: active
Describes: current

Retroactive spec for ROLO-0003 — copying a secret to the system clipboard and wiping it again.
Pure layer: `copy_to_clipboard`, `read_clipboard`, `_windows_clipboard`,
`clear_clipboard_if_unchanged`, `replace_clipboard`. GUI layer: `_copy_value`,
`_clear_clipboard_if_unchanged`, `_cancel_clipboard_timer`, `_clear_clipboard_on_lock`.

## Behaviour

### Configuration

- **INV-1** The delay is `clipboard_clear_seconds` in `.rolodex.conf`, defaulting to
  `DEFAULT_CLIPBOARD_CLEAR_SECONDS` (20 seconds), read through `config_int` (see
  `auto-lock.md` INV-2). *Preferences* offers the times in `CLIPBOARD_CLEAR_CHOICES`, on the
  terms of `auto-lock.md` INV-1, except that a choice applies from the next copy: a wipe already
  counting down keeps its time (ROLO-0130).
  Test: `test_ROLO0130_a_chosen_clipboard_time_is_used_by_the_next_copy`.
- **INV-2** A value of **0 or less disables the timer** but does not disable the feature: the
  copied value is still remembered, so a lock can still wipe it.

### Copying

- **INV-3** On Windows, `copy_to_clipboard` calls the system's own clipboard functions through
  `_windows_clipboard`; if they refuse, the copy fails and no tool is tried, because `clip.exe`
  cannot mark a copy private. Elsewhere it tries `osascript`, `pbcopy`,
  `wl-copy --sensitive --trim-newline`, `wl-copy --trim-newline`, `xclip`, `xsel` and `clip.exe`
  (for WSL) in that order, skipping any tool not on `PATH`. A tool is given the secret on
  **stdin**, never as an argument, with a 5-second timeout and no shell. The tool's output is **discarded, never captured**: `wl-copy` and `xclip` leave a
  process behind that holds a captured stderr open, so the call would time out and report a copy
  that worked as failed (ROLO-0142). Test: `test_ROLO0142_copy_succeeds_when_the_tool_leaves_a_process_behind`,
  `test_ROLO0143_windows_uses_the_native_clipboard_and_never_an_unmarked_tool`.
- **INV-4** A tool that exits non-zero **falls through to the next one**. Returning on first
  invocation meant that merely having wl-clipboard installed under an X11 session — which
  several distributions arrange by default — made every copy fail, because `wl-copy` exits
  non-zero with no Wayland display while a working `xclip` sat untried.
- **INV-5** If no tool succeeds, the user is told "Clipboard not available", no timer is armed
  and no value is remembered. A failed copy must not schedule a wipe. The secret copied before it,
  whose timer this copy cancelled, is wiped at once under INV-7 to INV-10 (ROLO-0143).
  Test: `test_ROLO0143_failed_copy_wipes_the_secret_before_it`.
- **INV-6** On success the copied value is recorded as pending **whatever the delay**, any
  previous timer is cancelled first, and a toast confirms. The toast names the delay when there
  is one.

- **INV-16** A copy is marked private wherever the platform has a mark a clipboard history obeys:
  - **Wayland:** `wl-copy --sensitive`, which KDE's clipboard history skips. A `wl-copy` that
    refuses the option is run again without it (ROLO-0126).
    Test: `test_ROLO0126_copy_is_marked_sensitive_where_wl_copy_can`.
  - **Windows:** the formats in `WINDOWS_PRIVATE_FORMATS`, which keep the copy out of the Win+V
    history and off the user's other devices. A copy that cannot be marked fails (ROLO-0143).
    Check: `scripts/wintest-clipboard-probe.sh`, run by hand against the Windows test PC.
  - **macOS:** `org.nspasteboard.ConcealedType`, added through `osascript`. It is a convention
    between clipboard managers, so one that ignores it still records the copy. The history built
    into macOS 26 is reported to obey it, which has not been checked here. If `osascript`
    fails, `pbcopy` copies without the mark (ROLO-0143).
    Test: `test_ROLO0143_macos_copy_is_marked_and_falls_back_to_pbcopy`.
  - **X11 and WSL: no mark.** KDE's history would obey one on X11, but `xclip` and `xsel` offer
    one type at a time, and GTK delivers no type whose name lacks a `/`, as KDE's does. Under WSL
    nothing here has been run.

  `pbcopy` and `pbpaste` run with a UTF-8 locale, since an app opened from Finder has none and an
  accented value would otherwise come back changed.

### Clearing

- **INV-7** The timer is one-shot. When it fires it clears the clipboard **only if the
  clipboard still holds what we put there.**
- **INV-8** The comparison reads the clipboard back with `read_clipboard`, which mirrors the
  writer's tool priority so a read pairs with the tool used for the copy. The current contents
  match if they equal the copied value **or** that value with trailing newlines stripped —
  `wl-copy --trim-newline` stores such a value trimmed, and without the second comparison a
  value ending in a newline would never match and the secret would stay on the clipboard
  permanently. The line break PowerShell adds to `Get-Clipboard`'s output is removed for the same
  reason (ROLO-0143). Test: `test_ROLO0143_powershell_line_ending_does_not_stop_the_wipe`.
- **INV-9** If the clipboard has moved on, it is left alone and the pending value is dropped.
  The user's newer copy is not destroyed. An empty copied value is never wiped, because a
  clipboard holding an image also reads as empty. On X11, and on Wayland without `wl-copy`, `xclip`
  made the copy, so its failed read means the clipboard holds no text. Tests:
  `test_ROLO0143_empty_copy_never_arms_a_wipe`, `test_ROLO0157_a_picture_on_x11_is_not_wiped`,
  `test_ROLO0161_a_picture_on_wayland_with_only_xclip_is_not_wiped`.
- **INV-10** If **no reader is available at all**, the wipe proceeds anyway. For a credential
  manager, clearing a clipboard that cannot be inspected is the safe direction. On Windows a
  reader always exists, so a refused read means another program holds the clipboard: the check and
  the wipe are tried again for about ten seconds, and never made blind (ROLO-0143).
  Test: `test_ROLO0143_windows_wipe_waits_for_a_held_clipboard`.
- **INV-11** Wiping means writing an empty string by the same route; on Windows that empties the
  clipboard.

### Locking

- **INV-12** A lock clears the clipboard before discarding the vault: the pending timer is
  cancelled and the same still-unchanged check of INV-7 to INV-10 is applied immediately.
- **INV-13** The timer alone cannot cover this. It may still be pending, and under INV-2 there
  is no timer at all — so without an explicit clear at lock the secret would sit on the
  clipboard indefinitely.
- **INV-14** Closing the window applies the same clear as a lock (ROLO-0034).
- **INV-15** Every clipboard helper call — the copy, the timer's wipe, the lock's wipe — runs on
  one per-window worker thread, never the GTK main thread, so a hung helper cannot freeze the
  window. One worker, so a copy and the wipe after it run in order. Its thread is not a daemon:
  a wipe queued as the app quits still runs before the process exits (ROLO-0046).

## Notes

- The clipboard is outside the app's trust boundary, and `SECURITY.md` lists clipboard exposure
  as something Rolodex does **not** protect against: another application can read the clipboard
  while the secret is on it, and a desktop environment may sync it. Auto-clear shortens the
  window; it does not close it.
- INV-9's leave-it-alone rule is why the pending value is compared rather than the clipboard
  simply being blanked on a schedule. Blanking unconditionally would destroy whatever the user
  copied next.
- The live 2FA code copies through this same path (`totp-codes.md` INV-20), so a copied code is
  cleared on the same terms as any other secret.
