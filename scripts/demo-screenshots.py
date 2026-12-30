#!/usr/bin/env python3
"""Open Tinbox on a throwaway vault of made-up entries, for screenshots.

Never touches contacts.vault or .rolodex.conf: the vault and the config both live in a fresh
temporary directory that is removed on exit. Run it under a private display, e.g.

    demoreel shot -o docs/screenshots/detail.png -s 1280x800 -- \
        python3 scripts/demo-screenshots.py detail

Scenes: detail (an entry with a live 2FA code), health, health-checks (the same report, scrolled
to its end), edit, history, bin, qr (a 2FA seed as a QR code, ROLO-0138), attached (an entry with attached files,
ROLO-0121), unlock, preferences, and narrow and narrow-detail, the list and
the entry page of a phone-width window (ROLO-0024), and select and narrow-select, every entry
selected with the bulk bar showing (ROLO-0025).
Optional second and third arguments pick the theme and the accent (ROLO-0015), e.g.
`detail light teal`.

`demoreel shot` takes the picture as soon as the main window draws, which is before any scene
that opens something on a timer has opened it. For those (health, health-checks, edit, history,
bin, qr, attached, preferences, narrow-detail, select, narrow-select) add `-a 'wait 6'`: at two seconds the
edit dialog was still fading in. The narrow scenes also need a narrow display, `-s 400x800`.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import rolodex
from rolodex import Gio, GLib

DEMO_PASSWORD = "correct horse battery staple"
# A made-up base32 seed. It belongs to no account anywhere.
DEMO_TOTP_SEED = "JBSWY3DPEHPK3PXPJBSWY3DP"


def f(label, value, sensitive=None):
    return {"label": label, "value": value,
            "sensitive": rolodex.is_sensitive_label(label) if sensitive is None else sensitive}


def populate(vault):
    vault["categories"] = ["Email", "Games", "Shopping", "Work"]
    add = rolodex.add_entry
    add(vault, "Fastmail", [
        f("Email", "sam.rivers@example.com"),
        f("Password", "tulip-Harbour-42-quartz"),
        f("2FA seed", DEMO_TOTP_SEED, True),
        f("URL", "https://www.example.com/login"),
    ], notes="Recovery codes are in the fire safe.", category="Email")
    add(vault, "Old webmail", [
        f("Username", "sriver"),
        f("Password", "password1"),
    ], category="Email")
    add(vault, "Steam", [
        f("Username", "samrivers_plays"),
        f("Password", "password1"),
        f("Account ID", "7656119800000000"),
    ], category="Games")
    add(vault, "GOG", [
        f("Email", "sam.rivers@example.com"),
        f("Password", "Lantern!Moss!Cobalt!7"),
    ], category="Games")
    add(vault, "Bookshop", [
        f("Email", "sam.rivers@example.com"),
        f("Password", "shelf2024"),
        f("Card expiry", "2027-08"),
    ], category="Shopping")
    add(vault, "Office VPN", [
        f("Username", "s.rivers"),
        f("Password", "Granite_Otter_Violet_19"),
        f("API token", "tok_demo_4f9a1c7e2b"),
        f("Server", "https://vpn.example.org"),
    ], notes="Ask IT before changing the MFA device.", category="Work")


def scroll_to_end(widget):
    """Scroll the first scrolled window inside *widget* to its end; False, so a timer runs once."""
    if isinstance(widget, rolodex.Gtk.ScrolledWindow):
        adjustment = widget.get_vadjustment()
        adjustment.set_value(adjustment.get_upper())
        return False
    child = widget.get_first_child()
    while child is not None:
        scroll_to_end(child)
        child = child.get_next_sibling()
    return False


def main():
    scene = sys.argv[1] if len(sys.argv) > 1 else "detail"
    theme = sys.argv[2] if len(sys.argv) > 2 else rolodex.DEFAULT_THEME
    accent = sys.argv[3] if len(sys.argv) > 3 else rolodex.DEFAULT_ACCENT
    tmp = tempfile.mkdtemp(prefix="rolodex-demo-")
    rolodex.CONFIG_FILE = os.path.join(tmp, ".rolodex.conf")
    narrow = scene.startswith("narrow")
    rolodex.save_config({"window_width": 400 if narrow else 1280, "window_height": 800,
                         rolodex.UPDATE_ENABLED_KEY: False,
                         rolodex.THEME_KEY: theme, rolodex.ACCENT_KEY: accent})
    vault_path = os.path.join(tmp, "demo.vault")
    vault, salt, key = rolodex.create_vault_with_key(DEMO_PASSWORD, vault_path)
    populate(vault)
    rolodex.save_vault_with_key(vault, key, salt, vault_path)

    class DemoApp(rolodex.RolodexApp):
        # Replaces the normal activate, which shows the unlock screen for the real vault path.
        def do_activate(self):
            if scene == "unlock":
                rolodex.UnlockDialog(self, vault_path, False).present()
                return
            self.open_main(vault, salt, DEMO_PASSWORD, vault_path, key)
            win = self.props.active_window
            first = next(i for i, e in vault["entries"].items() if e["name"] == "Fastmail")
            win._refresh_list(select_id=first)
            if scene == "narrow-detail":
                row = next(r for r in win.listbox
                           if isinstance(r, rolodex.EntryRow) and r.entry_id == first)
                GLib.timeout_add(500, lambda: row.activate() and False)  # once, not repeating
            if scene.endswith("select"):  # select and narrow-select: several entries (ROLO-0025)
                GLib.timeout_add(500, lambda: win.listbox.emit("select-all") and False)
            if scene in ("health", "health-checks"):
                # Give each entry-level check something to find (ROLO-0114).
                for entry in vault["entries"].values():
                    if entry["name"] == "Bookshop":
                        entry["fields"].append(f("URL", "http://shop.example.com"))
                    elif entry["name"] == "Old webmail":
                        entry["modified"] = "2022-03-14T10:00:00+00:00"
                    elif entry["name"] == "Office VPN":  # one row fewer, so all three checks fit
                        entry["fields"] = [x for x in entry["fields"] if x["label"] != "Server"]

                def open_health():
                    dialog = rolodex.PasswordHealthDialog(win)
                    dialog.present(win)
                    if scene == "health-checks":  # scrolled down to those checks
                        GLib.timeout_add(1500, lambda: scroll_to_end(dialog))
                GLib.timeout_add(500, open_health)
            elif scene == "edit":
                GLib.timeout_add(500, lambda: win._on_edit(None, first))
            elif scene == "history":  # the entry's earlier versions, the newest unfolded
                rolodex.update_entry(vault, first, fields=[
                    f("Email", "sam.rivers@example.com"), f("Password", "Lantern!Moss!Cobalt!8")])
                rolodex.update_entry(vault, first, notes="Recovery codes moved to the desk.")
                win._show_detail(first)

                def open_history():
                    dialog = rolodex.HistoryDialog(win, first)
                    dialog.present(win)
                    dialog.box.get_first_child().get_row_at_index(0).set_expanded(True)
                GLib.timeout_add(500, open_history)
            elif scene == "bin":
                rolodex.trash_entries(vault, [i for i, e in vault["entries"].items()
                                              if e["name"] in ("Old webmail", "Bookshop")])
                win._refresh_list(select_id=first)
                GLib.timeout_add(500, lambda: rolodex.RecycleBinDialog(win).present(win))
            elif scene == "qr":
                def open_qr():
                    entry = vault["entries"][first]
                    seed = entry["fields"][2]
                    dialog = rolodex.LargeTypeDialog(seed["label"], seed["value"], None,
                                                     rolodex.qr_payload(entry, seed))
                    dialog.present(win)
                    dialog.qr_button.emit("clicked")
                GLib.timeout_add(500, open_qr)
            elif scene == "attached":
                rolodex.add_attachment(vault, first, "recovery-codes.txt", b"x" * 412)
                rolodex.add_attachment(vault, first, "passport-scan.pdf", b"x" * 734_003)
                win._show_detail(first)
            elif scene == "preferences":
                GLib.timeout_add(500, lambda: win._on_preferences())

    app = DemoApp()
    # Else a Tinbox already running is raised instead, with the real vault.
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.vault_path = vault_path
    try:
        sys.exit(app.run([sys.argv[0]]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
