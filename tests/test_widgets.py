"""GUI-layer regression tests for ROLO-0059 — secrets left behind in widget buffers.

Unlike tests/test_regressions.py, which is deliberately GTK-free, these construct real
widgets. Each dialog is built and its handlers called directly, so nothing is presented and no
main loop runs -- but GTK still needs a display to build them on. A desktop session always has
one (GTK falls back to the session's Wayland socket even with DISPLAY unset); CI has none and
runs this suite under xvfb-run. Run with: pytest tests/
"""

import base64
import copy
import hashlib
import os
import shutil
import subprocess
import time
import types

import pytest
from cryptography.fernet import Fernet

import rolodex

from gi.repository import Adw, Gio, GLib


PW = "correct horse battery staple"


@pytest.fixture(scope="module")
def app():
    """One Adw.Application to satisfy Gtk.Window's `application` property. It is never
    started; UnlockDialog's own `self.app` is replaced per-test with a recording stub."""
    return Adw.Application(application_id="org.rolodex.Tests")


class FakeApp:
    """Stands in for RolodexApp so a success path stops before MainWindow is built."""

    def __init__(self):
        self.opened = None

    def open_main(self, vault, salt, password, path, key, lock=None, fingerprint=None,
                  read_version=None):
        self.opened = (vault, salt, password, path, key)
        self.read_version = read_version
        self.lock = lock
        self.fingerprint = fingerprint


class FakeMainWindow:
    """Stands in for MainWindow for the dialogs that write back through it."""

    def __init__(self, vault=None):
        self.vault = vault or {"version": 2, "categories": [], "entries": {}}
        self._restore_path = "/nonexistent/backup.vault"
        self.added = None
        self.edited = None
        self.restored = None

    def _finish_add(self, name, fields, notes, category, expires, tags):
        self.added = (name, fields, notes, category, tags, expires)

    def _finish_edit(self, entry_id, name, fields, notes, category, expires, tags):
        self.edited = (entry_id, name, fields, notes, category, tags, expires)

    def _finish_restore(self, vault, salt, password, key):
        self.restored = (vault, salt, password, key)


# --- UnlockDialog -------------------------------------------------------------------------


def test_ROLO0059_unlock_dialog_wipes_the_password_after_a_successful_unlock(app, tmp_path):
    """The entry buffer held the master password for as long as the dialog lived, so
    MainWindow._lock's "Wipe secrets from memory" was an overstatement -- the same plaintext
    was still reachable through the widget that took it."""
    dlg = rolodex.UnlockDialog(app, str(tmp_path / "v.vault"), is_new=False)
    dlg.app = FakeApp()
    dlg.pw_entry.set_text(PW)

    dlg._unlock_ok({"version": 2, "categories": [], "entries": {}}, b"\x00" * 16, PW, b"k")

    assert dlg.app.opened is not None, "the unlock must still have handed the vault over"
    assert dlg.pw_entry.get_text() == ""


def test_ROLO0098_unlock_hands_the_fingerprint_it_read_to_the_main_window(app, tmp_path):
    """MainWindow fingerprinted the file itself, after the read, so a change landing during
    the unlock became the baseline and the first save overwrote it."""
    dlg = rolodex.UnlockDialog(app, str(tmp_path / "v.vault"), is_new=False)
    dlg.app = FakeApp()
    read_at_unlock = (1, 2, 3)

    dlg._unlock_ok({"version": 2, "categories": [], "entries": {}}, b"\x00" * 16, PW, b"k",
                   read_at_unlock)

    assert dlg.app.fingerprint == read_at_unlock


def test_ROLO0116_unlock_hands_the_version_read_before_migration(app, tmp_path):
    """Unlock migrates before MainWindow exists, so the window cannot see the file's layout
    itself; without this, a v2 vault's first save would keep no pre-v3 copy."""
    dlg = rolodex.UnlockDialog(app, str(tmp_path / "v.vault"), is_new=False)
    dlg.app = FakeApp()
    dlg._unlock_ok({"version": 2, "categories": [], "entries": {}}, b"\x00" * 16, PW, b"k")
    assert dlg.app.read_version == 2
    assert dlg.app.opened[0]["version"] == rolodex.VAULT_VERSION
    # A hand-edited null version is an old layout too, so its first save keeps the copy.
    dlg._unlock_ok({"version": None, "categories": [], "entries": {}}, b"\x00" * 16, PW, b"k")
    assert dlg.app.read_version == 1


def test_ROLO0059_unlock_dialog_wipes_both_entries_after_creating_a_vault(app, tmp_path,
                                                                         monkeypatch):
    """The create path holds the master password twice -- pw_entry and pw_confirm."""
    created = {}

    def fake_create(pw, path):
        created["pw"] = pw
        return {"version": 2, "categories": [], "entries": {}}, b"\x00" * 16, b"k"

    monkeypatch.setattr(rolodex, "create_vault_with_key", fake_create)
    # Creation runs on a worker thread since ROLO-0070; run it and its idle callback inline.
    import threading

    class InlineThread:
        def __init__(self, target, args=(), **_):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(threading, "Thread", InlineThread)
    monkeypatch.setattr(rolodex.GLib, "idle_add", lambda fn, *a: fn(*a))

    dlg = rolodex.UnlockDialog(app, str(tmp_path / "new.vault"), is_new=True)
    dlg.app = FakeApp()
    dlg.pw_entry.set_text(PW)
    dlg.pw_confirm.set_text(PW)

    dlg._on_activate()

    assert created["pw"] == PW, "the password must still have reached create_vault_with_key"
    assert dlg.pw_entry.get_text() == ""
    assert dlg.pw_confirm.get_text() == ""


def test_ROLO0059_unlock_dialog_keeps_the_password_after_a_failed_unlock(app, tmp_path):
    """master-password.md INV-7: a wrong password refocuses the field. Wiping on failure
    would hand the user an empty box to "correct", so the wipe is a success-path action."""
    dlg = rolodex.UnlockDialog(app, str(tmp_path / "v.vault"), is_new=False)
    dlg.pw_entry.set_text(PW)

    dlg._unlock_fail("Wrong password.")

    assert dlg.pw_entry.get_text() == PW


def test_ROLO0163_unlock_window_has_one_title_bar(app, tmp_path):
    """The header sat inside the content, so where GTK draws the window frame itself (Windows)
    it added a second title bar above it."""
    dlg = rolodex.UnlockDialog(app, str(tmp_path / "v.vault"), is_new=True)
    assert isinstance(dlg.get_titlebar(), Adw.HeaderBar)

    def headers(widget):
        found = [widget] if isinstance(widget, Adw.HeaderBar) else []
        child = widget.get_first_child()
        while child:
            found += headers(child)
            child = child.get_next_sibling()
        return found
    assert headers(dlg.get_child()) == []


# --- RestorePasswordDialog ----------------------------------------------------------------


def test_ROLO0059_restore_dialog_wipes_the_backup_password_on_success():
    win = FakeMainWindow()
    dlg = rolodex.RestorePasswordDialog(win)
    dlg.pw_entry.set_text(PW)

    dlg._unlock_ok({"version": 2, "categories": [], "entries": {}}, b"\x00" * 16, PW, b"k")

    assert win.restored is not None, "the restore must still have been handed over"
    assert dlg.pw_entry.get_text() == ""


# --- AddEditDialog ------------------------------------------------------------------------


def test_ROLO0059_add_edit_dialog_wipes_field_values_on_save():
    """The wipe must land after the values have been read, or it would silently drop the
    secret being saved -- entries-and-fields.md INV-5 keeps a field on a non-empty value."""
    win = FakeMainWindow()
    dlg = rolodex.AddEditDialog(win, "Add")
    dlg.name_entry.set_text("Example")
    rows = dlg._get_field_rows()
    rows[0].value_entry.set_text("alice")
    rows[1].value_entry.set_text("s3cr3t-value")

    dlg._on_save(None)

    assert win.added is not None, "the entry must still have been saved"
    saved = {f["label"]: f["value"] for f in win.added[1]}
    assert saved["Password"] == "s3cr3t-value", "the wipe must not precede the read"
    assert [r.value_entry.get_text() for r in dlg._get_field_rows()] == ["", ""]


def test_ROLO0097_the_editor_stores_a_seed_phrase_hidden_even_when_unticked():
    win = FakeMainWindow()
    dlg = rolodex.AddEditDialog(win, "Add")
    dlg.name_entry.set_text("Wallet")
    row = dlg._get_field_rows()[0]
    row.label_entry.set_text("Seed phrase")
    row.value_entry.set_text("abandon ability able about")
    row.sens_check.set_active(False)
    dlg._on_save(None)
    assert win.added[1][0] == {"label": "Seed phrase", "value": "abandon ability able about",
                               "sensitive": True}


def test_ROLO0059_add_edit_dialog_wipes_field_values_when_closed_without_saving():
    """Closing an editor over an existing entry left every secret it had loaded sitting in
    the row buffers. This is the not-dirty close; the discard-confirm path closes through
    the same wrapper."""
    entry = {
        "name": "Example",
        "category": "",
        "fields": [{"label": "Password", "value": "s3cr3t-value", "sensitive": True}],
        "notes": "",
        "expires": "",
        "tags": [],
    }
    win = FakeMainWindow({"version": 2, "categories": [], "entries": {"id1": entry}})
    dlg = rolodex.AddEditDialog(win, "Edit", entry_id="id1", entry=entry)
    assert [r.value_entry.get_text() for r in dlg._get_field_rows()] == ["s3cr3t-value"]

    dlg._on_close_attempt(None)

    assert win.added is None and win.edited is None, "an unsaved close must not commit"
    assert [r.value_entry.get_text() for r in dlg._get_field_rows()] == [""]


# --- ImportPreviewDialog (ROLO-0047, ROLO-0067) -------------------------------------------


class ImportRecorder(FakeMainWindow):
    def __init__(self, vault):
        super().__init__(vault)
        self.imported = None

    def _finish_import(self, parsed, category=""):
        self.imported = (parsed, category)


def test_ROLO0047_preview_marks_in_file_duplicates_and_a_ticked_one_is_handed_over():
    vault = {"version": 2, "categories": ["Games"], "entries": {}}
    rolodex.add_entry(vault, "Bank", [])
    win = ImportRecorder(vault)
    parsed = [{"name": n, "fields": [], "notes": ""} for n in ("Mail", "bank", "mail")]
    dlg = rolodex.ImportPreviewDialog(win, parsed, "/x.txt")
    assert [c.get_active() for c, _ in dlg.checks] == [True, False, False]
    dlg.checks[1][0].set_active(True)  # the user ticks the duplicate on purpose
    dlg._on_import(None)
    assert [e["name"] for e in win.imported[0]] == ["Mail", "bank"]
    assert win.imported[1] == ""


def test_ROLO0067_preview_passes_the_chosen_category():
    vault = {"version": 2, "categories": ["Email", "Games"], "entries": {}}
    win = ImportRecorder(vault)
    dlg = rolodex.ImportPreviewDialog(win, [{"name": "Steam", "fields": [], "notes": ""}], "/x")
    dlg.cat_row.set_selected(2)
    dlg._on_import(None)
    assert win.imported[1] == "Games"


# --- UnlockDialog: vault lock and recovery routes (ROLO-0044, ROLO-0045) -------------------


def test_ROLO0044_second_unlock_screen_is_refused_while_the_vault_is_open(app, tmp_path, monkeypatch):
    path = str(tmp_path / "v.vault")
    rolodex.create_vault(PW, path)
    holder = rolodex.VaultLock(path)
    holder.acquire()
    started = []
    import threading
    monkeypatch.setattr(threading, "Thread", lambda **k: started.append(k) or pytest.fail("ran"))
    dlg = rolodex.UnlockDialog(app, path, is_new=False)
    dlg.pw_entry.set_text(PW)
    dlg._on_activate()
    assert "already open" in dlg.status.get_text()
    assert started == []
    holder.release()


def _run_try_unlock(dlg, pw, monkeypatch):
    calls = []
    monkeypatch.setattr(rolodex.GLib, "idle_add", lambda fn, *a: calls.append((fn, a)))
    dlg._try_unlock(pw)
    fn, args = calls[0]
    fn(*args)


def test_ROLO0045_an_unreadable_vault_offers_restore_and_new(app, tmp_path, monkeypatch):
    path = tmp_path / "v.vault"
    path.write_bytes(b"not a vault at all")
    dlg = rolodex.UnlockDialog(app, str(path), is_new=False)
    assert not dlg.recover_box.get_visible()
    _run_try_unlock(dlg, PW, monkeypatch)
    assert dlg.recover_box.get_visible()
    assert not dlg.lock.held


def test_INV21_a_vault_too_new_offers_no_recovery(app, tmp_path, monkeypatch):
    """VaultTooNewError is a ValueError, but the file is not damaged: offering to set it aside
    and start fresh would invite discarding a good vault (vault-format-and-crypto.md INV-21)."""
    path = tmp_path / "v.vault"
    path.write_bytes(b"VLT9" + b"\x00" * 64)
    dlg = rolodex.UnlockDialog(app, str(path), is_new=False)
    _run_try_unlock(dlg, PW, monkeypatch)
    assert "newer version of Tinbox" in dlg.status.get_text()
    assert not dlg.recover_box.get_visible()
    assert not dlg.lock.held


def test_INV25_the_unlock_screen_upgrades_a_vlt1_vault(app, tmp_path, monkeypatch):
    path = tmp_path / "v.vault"
    salt = os.urandom(16)
    raw = hashlib.pbkdf2_hmac("sha256", PW.encode(), salt, 600_000, dklen=32)
    token = Fernet(base64.urlsafe_b64encode(raw)).encrypt(
        b'{"version": 2, "categories": [], "entries": {}}')
    path.write_bytes(b"VLT1" + salt + token)
    dlg = rolodex.UnlockDialog(app, str(path), is_new=False)
    dlg.app = FakeApp()
    _run_try_unlock(dlg, PW, monkeypatch)
    assert path.read_bytes()[:4] == b"VLT2"
    assert dlg.app.opened[1] == path.read_bytes()[16:32]
    dlg.lock.release()


def test_ROLO0045_a_wrong_password_offers_nothing(app, tmp_path, monkeypatch):
    path = str(tmp_path / "v.vault")
    rolodex.create_vault(PW, path)
    dlg = rolodex.UnlockDialog(app, path, is_new=False)
    _run_try_unlock(dlg, "wrong password!!", monkeypatch)
    assert dlg.status.get_text() == "Wrong password."
    assert not dlg.recover_box.get_visible()


# --- MainWindow._write_vault: the change check (ROLO-0044) ---------------------------------


class _WriterWin:
    def __init__(self, path):
        self.vault_path = path
        self._disk_fingerprint = rolodex.vault_fingerprint(path)
        self._last_auto_backup = None  # MainWindow.__init__ sets the same (ROLO-0115)
        self._disk_version = rolodex.VAULT_VERSION  # and this (ROLO-0116)


def test_ROLO0044_write_vault_refuses_when_the_file_changed_underneath(tmp_path):
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)
    win = _WriterWin(path)
    rolodex.MainWindow._write_vault(win, vault, key, salt)  # our own write: fine
    rolodex.MainWindow._write_vault(win, vault, key, salt)  # and again
    other = rolodex.load_vault_with_key(PW, path)
    rolodex.add_entry(other[0], "Written elsewhere", [])
    rolodex.save_vault_with_key(other[0], other[2], other[1], path)
    with pytest.raises(rolodex.VaultChangedError):
        rolodex.MainWindow._write_vault(win, vault, key, salt)
    loaded, _ = rolodex.load_vault(PW, path)
    assert [e["name"] for e in loaded["entries"].values()] == ["Written elsewhere"]


def test_ROLO0044_save_asks_instead_of_overwriting(tmp_path):
    asked = []

    class Win(_WriterWin):
        _key = b""
        salt = b""

        def __init__(self, path):
            super().__init__(path)
            self.vault = {"version": 2, "categories": [], "entries": {}}

        def _write_vault(self, *a):
            raise rolodex.VaultChangedError()

        def _confirm_overwrite_changed_vault(self):
            asked.append(True)

    assert rolodex.MainWindow._save(Win(str(tmp_path / "v"))) is False
    assert asked == [True]


# --- ROLO-0070: no silent no-ops -------------------------------------------------------------


def test_ROLO0070_saving_a_nameless_entry_highlights_the_name():
    win = FakeMainWindow()
    dlg = rolodex.AddEditDialog(win, "Add Entry")
    dlg._on_save(None)
    assert dlg.name_entry.has_css_class("error")
    assert win.added is None
    dlg.name_entry.set_text("x")
    assert not dlg.name_entry.has_css_class("error")


def test_ROLO0070_import_with_nothing_ticked_says_so():
    win = FakeMainWindow()
    win._finish_import = lambda *a: pytest.fail("imported")
    dlg = rolodex.ImportPreviewDialog(win, [{"name": "A", "fields": [], "notes": ""}], "/x")
    dlg._set_all(False)
    dlg._on_import(None)
    assert dlg.status.get_visible() and "at least one" in dlg.status.get_text()


class CategoryWin(FakeMainWindow):
    def __init__(self, vault=None):
        super().__init__(vault)
        self._collapsed_categories = set()

    def _save(self):
        return True

    def _refresh_list(self):
        pass


def test_ROLO0070_adding_a_duplicate_category_says_so():
    win = CategoryWin({"version": 2, "categories": ["Games"], "entries": {}})
    dlg = rolodex.ManageCategoriesDialog(win)
    dlg.new_cat_entry.set_text("Games")
    dlg._add_category()
    assert "already exists" in dlg.status.get_text()
    dlg.new_cat_entry.set_text("Email")
    dlg._add_category()
    assert not dlg.status.get_visible()
    assert win.vault["categories"] == ["Games", "Email"]


def test_ROLO0070_enter_submits_the_change_password_dialog():
    win = FakeMainWindow()
    win.password = PW
    dlg = rolodex.ChangePasswordDialog(win)
    dlg.current_pw.set_text("wrong")
    dlg.new_pw.emit("entry-activated")
    assert dlg.status.get_text() == "Incorrect current password."


# --- ROLO-0072: no file path in the restore error --------------------------------------------


def test_ROLO0072_restore_read_error_shows_no_path(monkeypatch):
    win = FakeMainWindow()
    win._restore_path = "/home/someone/secret-place/backup.vault"
    dlg = rolodex.RestorePasswordDialog(win)
    monkeypatch.setattr(rolodex.GLib, "idle_add", lambda fn, *a: fn(*a))
    dlg._try_unlock(PW)
    assert dlg.status.get_text() == "Could not read that backup file."
    assert "secret-place" not in dlg.status.get_text()


# --- ROLO-0053: keyboard reordering and spoken names -----------------------------------------


def _key_controller(row):
    from gi.repository import Gtk

    return [c for c in row.observe_controllers() if isinstance(c, Gtk.EventControllerKey)][0]


def test_ROLO0112_the_generator_makes_a_word_passphrase_in_words_mode():
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Add Entry")
    row = rolodex.FieldRow(dlg, "Password", "")
    row._gen_stack.set_visible_child_name("words")
    row._gen_button.emit("clicked")
    parts = row.value_entry.get_text().split("-")
    assert len(parts) == rolodex.PASSPHRASE_WORDS
    assert all(p in set(rolodex.load_wordlist()) for p in parts)
    assert row.sens_check.get_active(), "a generated passphrase is a secret and saves masked"


def test_ROLO0113_the_strength_meter_follows_the_value_of_a_hidden_field():
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Add Entry")
    row = rolodex.FieldRow(dlg, "Password", "")
    assert not row.strength_box.get_visible(), "nothing to rate in an empty field"
    row.value_entry.set_text("abc")
    assert row.strength_box.get_visible()
    assert row.strength_label.get_text() == rolodex.STRENGTH_LABELS[1]
    row.value_entry.set_text("maple-river-cloud-seven")
    assert row.strength_label.get_text() == rolodex.STRENGTH_LABELS[4]
    assert row.strength_bar.get_value() == 4
    row.sens_check.set_active(False)
    assert not row.strength_box.get_visible(), "a field that is not a secret gets no meter"


def test_ROLO0113_a_key_field_gets_no_strength_meter():
    """A 2FA seed or API key is issued, not chosen; rating it tells the user nothing."""
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Add Entry")
    row = rolodex.FieldRow(dlg, "2FA seed", "JBSWY3DPEHPK3PXP", sensitive=True)
    assert not row.strength_box.get_visible()
    row.label_entry.set_text("Password")
    assert row.strength_box.get_visible(), "relabelling it a password rates it"


def test_ROLO0053_ctrl_down_moves_a_field_one_place(monkeypatch):
    from gi.repository import Gdk

    monkeypatch.setattr(rolodex.GLib, "idle_add", lambda fn, *a: None)
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Add Entry")
    for lbl in ("one", "two", "three"):
        dlg.fields_listbox.append(rolodex.FieldRow(dlg, lbl, "v"))
    rows = dlg._get_field_rows()
    first = [r for r in rows if r.label_entry.get_text() == "one"][0]
    _key_controller(first).emit("key-pressed", Gdk.KEY_Down, 0, Gdk.ModifierType.CONTROL_MASK)
    ours = ("one", "two", "three")  # a new entry also starts with default fields
    labels = [r.label_entry.get_text() for r in dlg._get_field_rows()
              if r.label_entry.get_text() in ours]
    assert labels == ["two", "one", "three"]


def test_ROLO0053_ctrl_up_moves_a_category_and_saves(monkeypatch):
    from gi.repository import Gdk

    monkeypatch.setattr(rolodex.GLib, "idle_add", lambda fn, *a: None)
    win = CategoryWin({"version": 2, "categories": ["A", "B", "C"], "entries": {}})
    dlg = rolodex.ManageCategoriesDialog(win)
    row_c = [r for r in dlg.cat_listbox if r.cat_name == "C"][0]
    _key_controller(row_c).emit("key-pressed", Gdk.KEY_Up, 0, Gdk.ModifierType.CONTROL_MASK)
    assert win.vault["categories"] == ["A", "C", "B"]


def test_ROLO0053_icon_buttons_carry_an_accessible_label():
    from gi.repository import Gtk

    win = CategoryWin({"version": 2, "categories": ["Games"], "entries": {}})
    dlg = rolodex.ManageCategoriesDialog(win)
    row = [r for r in dlg.cat_listbox if isinstance(r, rolodex.CategoryRow)][0]
    labelled = []

    def walk(w):
        if isinstance(w, Gtk.Button) and w.get_icon_name():
            labelled.append(w)
        child = w.get_first_child()
        while child is not None:
            walk(child)
            child = child.get_next_sibling()

    walk(row)
    assert len(labelled) == 2
    # Gtk exposes no getter for an accessible property, so assert through the helper's call.
    seen = []
    orig = rolodex.a11y_label
    rolodex.a11y_label = lambda w, t: seen.append(t) or orig(w, t)
    try:
        rolodex.CategoryRow(dlg, "Games", 3)
    finally:
        rolodex.a11y_label = orig
    assert seen == ["3 entries", "Rename category Games", "Delete category Games"]


# --- ROLO-0026: reopen on the entry that was open last ------------------------------------


def test_ROLO0026_main_window_reopens_the_remembered_entry(app, tmp_path, monkeypatch):
    conf = tmp_path / "conf"
    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(conf))
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)
    rolodex.add_entry(vault, "Alpha", [])
    beta = rolodex.add_entry(vault, "Beta", [])
    rolodex.save_config({rolodex.LAST_ENTRY_KEY: beta})
    win = rolodex.MainWindow(app, vault, salt, PW, path, key)
    assert win._current_entry_id == beta
    # An id the vault no longer holds is ignored rather than raising.
    rolodex.save_config({rolodex.LAST_ENTRY_KEY: "gone"})
    win2 = rolodex.MainWindow(app, vault, salt, PW, path, key)
    assert win2._current_entry_id is None


# --- ROLO-0101: a mirrored window keeps numbers in order ----------------------------------


def _labels(widget):
    from gi.repository import Gtk

    child = widget.get_first_child()
    while child is not None:
        if isinstance(child, Gtk.Label):
            yield child
        yield from _labels(child)
        child = child.get_next_sibling()


def _reads_left_to_right(label):
    text = label.get_text()
    layout = label.get_layout().copy()
    layout.set_width(-1)  # a wrapping label has no width until its window is shown
    return layout.index_to_pos(0).x < layout.index_to_pos(len(text.encode()) - 1).x


def test_ROLO0101_values_and_codes_keep_their_digit_order_right_to_left(app, tmp_path,
                                                                        monkeypatch):
    # In a right-to-left paragraph the bidi rules reverse groups of digits split by spaces, so
    # a 2FA code "123 456" read "456 123" and a phone number ran backwards.
    from gi.repository import Gtk

    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(tmp_path / "conf"))
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)
    phone = "+27 82 555 1234"
    eid = rolodex.add_entry(vault, "Bank", [
        {"label": "Phone", "value": phone, "sensitive": False},
        {"label": "TOTP", "value": "otpauth://totp/x?secret=JBSWY3DPEHPK3PXP",
         "sensitive": True}])
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
    try:
        win = rolodex.MainWindow(app, vault, salt, PW, path, key)
        win._show_detail(eid)
        labels = list(_labels(win.detail_box))
        value = [lb for lb in labels if lb.get_text() == phone]
        code = [lb for lb in labels if lb.has_css_class("totp-code")]
        assert value and code
        assert all(_reads_left_to_right(lb) for lb in value + code)
        win._cancel_totp_tick()
        # The editor's box draws through its inner Gtk.Text, which ignores the box's own
        # direction: only the inner widget's setting kept "123 456" in order on screen.
        row = rolodex.FieldRow(rolodex.AddEditDialog(FakeMainWindow(), "Add Entry"),
                               "Phone", phone)
        assert row.value_entry.get_delegate().get_direction() == Gtk.TextDirection.LTR
    finally:
        Gtk.Widget.set_default_direction(Gtk.TextDirection.LTR)


# --- ROLO-0009: the sidebar category filter -----------------------------------------------


def _window_with(app, tmp_path, monkeypatch, categories):
    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(tmp_path / "conf"))
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)
    vault["categories"] = list(categories)
    rolodex.add_entry(vault, "Steam", [], category="Games" if categories else "")
    rolodex.add_entry(vault, "Wi-Fi", [])
    return rolodex.MainWindow(app, vault, salt, PW, path, key)


def _listed(win):
    return [r.entry_id for r in win.listbox if isinstance(r, rolodex.EntryRow)]


def test_ROLO0009_filter_shows_one_category_and_hides_without_categories(app, tmp_path,
                                                                          monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    assert win.category_filter.get_visible()
    win.category_filter.set_selected(1)  # "Games"
    names = [win.vault["entries"][e]["name"] for e in _listed(win)]
    assert names == ["Steam"]
    assert win.count_label.get_text() == "1 of 2 entries"
    win.category_filter.set_selected(2)  # "Uncategorised"
    assert [win.vault["entries"][e]["name"] for e in _listed(win)] == ["Wi-Fi"]
    # Deleting the filtered category falls back to all entries.
    win.category_filter.set_selected(1)
    rolodex.delete_category(win.vault, "Games")
    win._refresh_list()
    assert not win.category_filter.get_visible()
    assert len(_listed(win)) == 2

    other = tmp_path / "plain"
    other.mkdir()
    plain = _window_with(app, other, monkeypatch, [])
    assert not plain.category_filter.get_visible()


# --- ROLO-0016: field type is legible without colour ---------------------------------------


def _entry_with_one_field_per_category(app, tmp_path, monkeypatch):
    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(tmp_path / "conf"))
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)
    labels = ["Password", "API Key", "Email", "Website", "Expiry Date", "Colour"]
    entry_id = rolodex.add_entry(
        vault, "Steam",
        [{"label": lbl, "value": "x", "sensitive": False} for lbl in labels])
    return rolodex.MainWindow(app, vault, salt, PW, path, key), entry_id, labels


def _icon_names(widget):
    from gi.repository import Gtk

    found = []

    def walk(w):
        if isinstance(w, Gtk.Image) and w.get_icon_name():
            found.append(w.get_icon_name())
        child = w.get_first_child()
        while child is not None:
            walk(child)
            child = child.get_next_sibling()

    walk(widget)
    return found


def test_ROLO0016_every_field_row_shows_its_category_icon(app, tmp_path, monkeypatch):
    win, entry_id, labels = _entry_with_one_field_per_category(app, tmp_path, monkeypatch)
    win._show_detail(entry_id)
    expected = [rolodex.FIELD_CATEGORY_CUES[rolodex.field_category(lbl)][0] for lbl in labels]
    # The rows also carry copy-button icons, so match on the cue set in field order.
    assert [i for i in _icon_names(win.detail_box) if i in expected] == expected


def test_ROLO0016_the_category_icon_is_named_for_a_screen_reader(app, tmp_path, monkeypatch):
    win, entry_id, _ = _entry_with_one_field_per_category(app, tmp_path, monkeypatch)
    seen = []
    orig = rolodex.a11y_label
    # Gtk exposes no getter for an accessible property, so assert through the helper's call.
    monkeypatch.setattr(rolodex, "a11y_label", lambda w, t: seen.append(t) or orig(w, t))
    win._show_detail(entry_id)
    for _icon, name in rolodex.FIELD_CATEGORY_CUES.values():
        assert name in seen


def _unnamed(root):
    """Every control under `root` a screen reader would announce with no name.

    Uses GTK's own test probes rather than AT-SPI, so it runs under plain Xvfb with no
    accessibility bus. The rules mirror what AT-SPI was measured to report on 2026-09-25:
    an explicit label, a labelled-by relation, a tooltip on an image, or text inside a
    button all yield a name. libadwaita's entry rows and the window controls name their own
    parts and are not walked. A Gtk.Entry is walked, so an entry icon, which GTK gives no way
    to name, fails here (ROLO-0091). An Adw.ActionRow IS walked: its prefixes and suffixes are ours.
    """
    from gi.repository import Gtk

    R = Gtk.AccessibleRole
    interactive = {R.BUTTON, R.TOGGLE_BUTTON, R.CHECKBOX, R.SWITCH, R.TEXT_BOX, R.SEARCH_BOX,
                   R.SPIN_BUTTON, R.COMBO_BOX, R.SLIDER, R.LINK, R.RADIO, R.IMG}
    from_content = {R.BUTTON, R.TOGGLE_BUTTON, R.CHECKBOX, R.LINK, R.RADIO}

    def has_text(w):
        c = w.get_first_child()
        while c is not None:
            if (isinstance(c, Gtk.Label) and c.get_text().strip()) or has_text(c):
                return True
            c = c.get_next_sibling()
        return False

    def named(w):
        if (Gtk.test_accessible_has_property(w, Gtk.AccessibleProperty.LABEL)
                or Gtk.test_accessible_has_relation(w, Gtk.AccessibleRelation.LABELLED_BY)):
            return True
        if w.get_accessible_role() == R.IMG and w.get_tooltip_text():
            return True
        if isinstance(w.get_parent(), (Gtk.MenuButton, Gtk.DropDown)):
            return named(w.get_parent()) or has_text(w)
        return w.get_accessible_role() in from_content and has_text(w)

    found = []

    def walk(w):
        # get_child_visible is how a Gtk.Stack hides the pages it is not showing, e.g. the
        # search box behind an Adw.PreferencesDialog's title while search is off (ROLO-0015).
        if w is not root and not (w.get_visible() and w.get_child_visible()):
            return
        if isinstance(w, (Adw.EntryRow, Gtk.WindowControls)) and w is not root:
            return
        if w.get_accessible_role() in interactive and not named(w):
            parent = w.get_parent()
            found.append(f"{type(w).__name__} in {type(parent).__name__ if parent else '-'}")
        c = w.get_first_child()
        while c is not None:
            walk(c)
            c = c.get_next_sibling()

    walk(root.get_child() if isinstance(root, Adw.Dialog) else root)
    return found


def _a11y_window(app, tmp_path, monkeypatch):
    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(tmp_path / "conf"))
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)
    vault["categories"] = ["Games"]
    entry_id = rolodex.add_entry(vault, "Steam", [
        {"label": "Username", "value": "bob", "sensitive": False},
        {"label": "Password", "value": "hunter2", "sensitive": True},
        {"label": "TOTP", "value": "otpauth://totp/x?secret=JBSWY3DPEHPK3PXP",
         "sensitive": True},
    ], category="Games", notes="a note")
    rolodex.add_entry(vault, "Wi-Fi", [])
    win = rolodex.MainWindow(app, vault, salt, PW, path, key)
    win._show_detail(entry_id)
    return win, entry_id


def test_ROLO0017_every_control_in_every_window_has_a_spoken_name(app, tmp_path, monkeypatch):
    win, entry_id = _a11y_window(app, tmp_path, monkeypatch)
    views = {
        "main window": win,
        "edit dialog": rolodex.AddEditDialog(win, "Edit", entry_id,
                                             win.vault["entries"][entry_id]),
        "add dialog": rolodex.AddEditDialog(win, "Add"),
        "categories": rolodex.ManageCategoriesDialog(win),
        "change password": rolodex.ChangePasswordDialog(win),
        "restore": rolodex.RestorePasswordDialog(win),
        "health": rolodex.PasswordHealthDialog(win),
        "import": rolodex.ImportPreviewDialog(win, [{"name": "A", "fields": [], "notes": ""}],
                                              "/x.txt"),
        "csv mapping": rolodex.CsvMappingDialog(win, ["Site", "Login"], [["a", "b"]], "/x.csv"),
        "unlock": rolodex.UnlockDialog(app, str(tmp_path / "v.vault"), False),
        "create": rolodex.UnlockDialog(app, str(tmp_path / "new.vault"), True),
    }
    gaps = {name: _unnamed(view) for name, view in views.items()}
    assert {name: g for name, g in gaps.items() if g} == {}


def test_ROLO0017_a_masked_value_is_not_read_out_as_dots(app, tmp_path, monkeypatch):
    from gi.repository import Gtk

    win, entry_id = _a11y_window(app, tmp_path, monkeypatch)
    seen = []
    orig = rolodex.a11y_label
    monkeypatch.setattr(rolodex, "a11y_label", lambda w, t: seen.append(t) or orig(w, t))
    win._show_detail(entry_id)
    # Password and TOTP are masked; Username is not.
    assert seen.count("Hidden value") == 2
    masked = [w for w in _labels(win.detail_box) if w.get_text() == rolodex.MASK]
    assert masked and all(
        Gtk.test_accessible_has_property(w, Gtk.AccessibleProperty.LABEL) for w in masked)

    seen.clear()
    win._revealed = True
    win._show_detail(entry_id)
    assert "Hidden value" not in seen


def test_ROLO0091_the_show_value_eye_is_a_named_focusable_button(monkeypatch):
    names = {}
    orig = rolodex.a11y_label
    monkeypatch.setattr(rolodex, "a11y_label",
                        lambda w, t: names.__setitem__(w, t) or orig(w, t))
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Add Entry")
    row = rolodex.FieldRow(dlg, "Password", "hunter2")
    btn = row.peek_btn
    assert btn.get_visible() and btn.get_focusable()
    assert not row.value_entry.get_visibility()
    assert names[btn] == "Show value"

    btn.emit("clicked")
    assert row.value_entry.get_visibility()
    assert names[btn] == "Hide value"
    assert row.sens_check.get_active()  # peeking never changes the Hide flag (INV-9)

    row.sens_check.set_active(False)  # toggling Hide resets the peek and hides the eye
    assert not btn.get_visible()
    row.sens_check.set_active(True)
    assert not row.value_entry.get_visibility()
    assert names[btn] == "Show value"

    plain = rolodex.FieldRow(dlg, "Username", "bob")
    assert not plain.peek_btn.get_visible()


def _labels(widget):
    from gi.repository import Gtk

    out = []

    def walk(w):
        if isinstance(w, Gtk.Label):
            out.append(w)
        c = w.get_first_child()
        while c is not None:
            walk(c)
            c = c.get_next_sibling()

    walk(widget)
    return out


def test_ROLO0017_category_header_says_whether_it_is_open(app, tmp_path, monkeypatch):
    from gi.repository import Gtk

    for collapsed in (False, True):
        row = rolodex.CategoryHeaderRow("Games", 1, collapsed)
        assert Gtk.test_accessible_has_state(row, Gtk.AccessibleState.EXPANDED)
        assert Gtk.test_accessible_has_property(row, Gtk.AccessibleProperty.LABEL)
        # The arrow repeats the row's state as a picture, so it is hidden from the reader.
        assert row.arrow.get_accessible_role() == Gtk.AccessibleRole.PRESENTATION


def test_ROLO0016_every_cue_icon_resolves_on_this_theme(app, tmp_path, monkeypatch):
    from gi.repository import Gdk, Gtk

    # The desktop supplies the icon theme, and it need not be Adwaita: a KDE session hands GTK
    # breeze-dark, which has no x-office-calendar-symbolic, so that name draws a broken-image
    # square. Every cue name must be one GTK carries internally, which this asserts for real
    # against whatever theme the run happens to have.
    win, entry_id, _ = _entry_with_one_field_per_category(app, tmp_path, monkeypatch)
    theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    for icon, _name in rolodex.FIELD_CATEGORY_CUES.values():
        assert theme.has_icon(icon), icon
    win._show_detail(entry_id)


# --- Themes and accent colours (ROLO-0015) ------------------------------------------------


@pytest.fixture
def make_themes(tmp_path, monkeypatch, request):
    """Build a ThemeManager on a throwaway config, detached again afterwards: the StyleManager
    it drives is process-wide, so a forced scheme would otherwise leak into later tests."""
    from gi.repository import Gdk, Gtk

    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(tmp_path / "conf"))
    Adw.init()

    def build(**conf):
        if conf:
            rolodex.save_config(conf)
        tm = rolodex.ThemeManager(Gdk.Display.get_default())

        def detach():
            for h in tm.handlers:
                tm.style.disconnect(h)
            Gtk.StyleContext.remove_provider_for_display(Gdk.Display.get_default(), tm.provider)
            Gtk.Settings.get_default().reset_property("gtk-xft-dpi")
            tm.style.set_color_scheme(Adw.ColorScheme.DEFAULT)
        request.addfinalizer(detach)
        return tm
    return build


class PreferencesWin:
    """The part of MainWindow that Preferences uses."""
    idle_lock_seconds = 300
    clipboard_clear_seconds = 20
    ask_again = False
    set_idle_lock_seconds = set_clipboard_clear_seconds = staticmethod(lambda _seconds: True)


def test_ROLO0015_preferences_controls_have_a_spoken_name(make_themes):
    assert _unnamed(rolodex.PreferencesDialog(make_themes(), PreferencesWin())) == []


@pytest.mark.parametrize("flatpak,subtitle", [
    (False, '"Never" also stops Tinbox locking when the computer sleeps or its screen locks'),
    (True, '"Never" also stops Tinbox locking when the computer sleeps. '
           'This Flatpak version does not notice when the screen locks.'),
])
def test_ROLO0161_preferences_describe_screen_lock_support(monkeypatch, make_themes,
                                                         flatpak, subtitle):
    if flatpak:
        monkeypatch.setenv("FLATPAK_ID", "io.github.milnet01.Tinbox")
    else:
        monkeypatch.delenv("FLATPAK_ID", raising=False)
    dialog = rolodex.PreferencesDialog(make_themes(), PreferencesWin())
    assert dialog.idle_row.get_subtitle() == subtitle


def test_ROLO0015_automatic_is_the_default_and_follows_the_desktop(make_themes):
    tm = make_themes()
    assert tm.theme == "auto" and tm.accent == "system"
    assert tm.style.get_color_scheme() == Adw.ColorScheme.DEFAULT
    assert tm.palette == ("dark" if tm.style.get_dark() else "light")


@pytest.mark.parametrize("theme,scheme,palette", [
    ("light", Adw.ColorScheme.FORCE_LIGHT, "light"),
    ("dark", Adw.ColorScheme.FORCE_DARK, "dark"),
    ("high-contrast", Adw.ColorScheme.FORCE_DARK, "high-contrast"),
])
def test_ROLO0015_choosing_a_theme_applies_it_and_remembers_it(make_themes, theme, scheme,
                                                                palette):
    tm = make_themes()
    dlg = rolodex.PreferencesDialog(tm, PreferencesWin())
    dlg.theme_row.set_selected(list(rolodex.THEMES).index(theme))
    assert tm.style.get_color_scheme() == scheme
    assert tm.palette == palette
    assert rolodex.load_config()[rolodex.THEME_KEY] == theme


def test_ROLO0015_choosing_an_accent_applies_it_and_remembers_it(make_themes):
    tm = make_themes()
    dlg = rolodex.PreferencesDialog(tm, PreferencesWin())
    keys = [k for k, _ in rolodex.PreferencesDialog.ACCENT_CHOICES]
    dlg.accent_row.set_selected(keys.index("teal"))
    assert tm.accent_hex() == rolodex.ACCENT_PRESETS["teal"]
    assert rolodex.load_config()[rolodex.ACCENT_KEY] == "teal"


def test_ROLO0015_the_dialog_opens_on_the_saved_choices(make_themes):
    tm = make_themes(theme="high-contrast", accent="pink")
    dlg = rolodex.PreferencesDialog(tm, PreferencesWin())
    assert rolodex.THEMES[list(rolodex.THEMES)[dlg.theme_row.get_selected()]] == "High contrast"
    assert rolodex.PreferencesDialog.ACCENT_CHOICES[dlg.accent_row.get_selected()][0] == "pink"


def test_ROLO0015_a_hand_edited_bad_setting_falls_back(make_themes):
    tm = make_themes(theme="neon", accent="red")
    assert (tm.theme, tm.accent) == ("auto", "system")


# --- ROLO-0024: the list and the detail collapse into pages on a narrow window -------------


def test_ROLO0024_narrow_window_collapses_into_pages(app, tmp_path, monkeypatch):
    from gi.repository import Adw

    win = _window_with(app, tmp_path, monkeypatch, [])
    assert isinstance(win.split_view, Adw.NavigationSplitView)
    # The window may be made narrow enough for the breakpoint to matter.
    assert 0 < win.get_size_request()[0] <= 360
    assert win.split_view.get_min_sidebar_width() <= win.get_size_request()[0]
    win.split_view.set_collapsed(True)  # what the breakpoint does below its width

    # Activating an entry (click or Enter) opens its page; arrow-key selection alone does not,
    # and neither does the re-select a save or a search does after rebuilding the list.
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    win.listbox.select_row(row)
    assert not win.split_view.get_show_content()
    win._refresh_list()
    assert not win.split_view.get_show_content()
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    row.activate()
    assert win.split_view.get_show_content()

    # An empty detail pane (entry deleted, filtered out, locked) returns to the list.
    win.listbox.unselect_all()
    assert not win.split_view.get_show_content()

    # Ctrl+F goes back to the list, where the search box is.
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    row.activate()
    win._focus_search()
    assert not win.split_view.get_show_content()


def test_ROLO0024_a_breakpoint_collapses_the_split_view(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    bp = win._narrow_breakpoint
    assert "max-width" in bp.get_condition().to_string()
    # Applying the breakpoint is what collapses it; GTK does this when the width crosses.
    assert not win.split_view.get_collapsed()
    bp.emit("apply")
    assert win.split_view.get_collapsed()


# --- ROLO-0025: select several entries to delete or re-file them together -----------------


def _select_all_entries(win):
    win.listbox.emit("select-all")  # what Ctrl+A does in the list
    return win._selected_entry_ids()


def test_ROLO0025_selecting_several_shows_the_bulk_bar(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    assert not win.bulk_bar.get_visible()
    # Ctrl+A selects the entries and never the category headers.
    assert len(_select_all_entries(win)) == 2
    assert win.bulk_bar.get_visible()
    assert win.bulk_label.get_text() == "2 selected"
    assert win.detail_stack.get_visible_child_name() == "empty"
    assert win.placeholder.get_title() == "2 entries selected"
    assert _unnamed(win.bulk_bar) == []
    # Ctrl-clicking adds to a selection and activates the row too; that must not open one
    # entry's page on a narrow window.
    win.split_view.set_collapsed(True)
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    win._note_click(row, rolodex.Gdk.ModifierType.CONTROL_MASK)
    win.listbox.unselect_row(row)  # what the list does to a Ctrl-clicked selected row ...
    row.activate()  # ... before activating it, which re-adds it
    assert len(win._selected_entry_ids()) == 1  # the Ctrl-click toggled it off
    assert not win.split_view.get_show_content()
    # Select several again, or the bar is already hidden and the check below proves nothing.
    assert len(_select_all_entries(win)) == 2
    assert win.bulk_bar.get_visible()
    win.listbox.unselect_all()
    assert not win.bulk_bar.get_visible()
    assert win.placeholder.get_title() == "Select an entry"


def test_ROLO0025_a_plain_click_on_a_second_entry_replaces_the_selection(app, tmp_path,
                                                                        monkeypatch):
    # GtkListBox's single-click activation only ADDS in MULTIPLE mode, so clicking one entry
    # and then another left both selected and the detail pane blank.
    win = _window_with(app, tmp_path, monkeypatch, [])
    first, second = [r for r in win.listbox if isinstance(r, rolodex.EntryRow)][:2]
    for row in (first, second):
        win._note_click(row, rolodex.Gdk.ModifierType(0))
        row.activate()  # what a plain click does
        assert win._selected_entry_ids() == [row.entry_id]
        assert win._current_entry_id == row.entry_id
        assert win.detail_stack.get_visible_child_name() == "detail"
    # Shift-click selects the range from the last plain click.
    win._note_click(first, rolodex.Gdk.ModifierType.SHIFT_MASK)
    first.activate()
    assert sorted(win._selected_entry_ids()) == sorted([first.entry_id, second.entry_id])


def test_ROLO0099_a_press_dragged_off_its_row_is_forgotten(app, tmp_path, monkeypatch):
    # Dragging past GTK's threshold stops the click gesture before the release, and the row
    # never activates. The noted Ctrl must not then turn a later Enter on that row into a
    # Ctrl-toggle that deselects it.
    win = _window_with(app, tmp_path, monkeypatch, [])
    win.split_view.set_collapsed(True)
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    win.listbox.select_row(row)
    win._note_click(row, rolodex.Gdk.ModifierType.CONTROL_MASK)
    gesture = next(c for c in win.listbox.observe_controllers()
                   if isinstance(c, rolodex.Gtk.GestureClick)
                   and c.get_propagation_phase() == rolodex.Gtk.PropagationPhase.CAPTURE)
    gesture.emit("stopped")  # what a drag off the row does
    row.activate()  # Enter
    assert win._selected_entry_ids() == [row.entry_id]
    assert win.split_view.get_show_content()


def test_ROLO0025_one_selected_entry_still_shows_its_detail(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    win.listbox.select_row(row)
    assert win._current_entry_id == row.entry_id
    assert win.detail_stack.get_visible_child_name() == "detail"
    assert not win.bulk_bar.get_visible()


def test_ROLO0025_bulk_delete_removes_every_selected_entry_and_saves(app, tmp_path,
                                                                     monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    ids = _select_all_entries(win)
    win._on_bulk_delete_response(None, "cancel", ids)
    assert len(win.vault["entries"]) == 2
    win._on_bulk_delete_response(None, "delete", ids)
    assert win.vault["entries"] == {}
    assert not win.bulk_bar.get_visible()
    on_disk, _salt = rolodex.load_vault(PW, win.vault_path)
    assert on_disk["entries"] == {}


def test_ROLO0025_bulk_move_files_every_selected_entry_and_saves(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    ids = _select_all_entries(win)
    win._bulk_move_to(ids, "Games")
    assert {win.vault["entries"][e]["category"] for e in ids} == {"Games"}
    on_disk, _salt = rolodex.load_vault(PW, win.vault_path)
    assert {on_disk["entries"][e]["category"] for e in ids} == {"Games"}
    # The menu offers Uncategorised and every category when moving a mixed selection.
    menu = win._category_menu(win.bulk_move_btn, None, lambda _c: None)
    labels = [w.get_label() for w in _walk(menu.get_child()) if isinstance(w, rolodex.Gtk.Button)]
    assert labels == ["Uncategorised", "Games"]
    menu.unparent()


def test_password_health_escapes_markup_in_entry_names(app, tmp_path, monkeypatch):
    # Adw.ActionRow titles are Pango markup: an unescaped "AT&T" failed to parse and the row
    # showed no title at all.
    win = _window_with(app, tmp_path, monkeypatch, [])
    rolodex.add_entry(win.vault, "AT&T <work>",
                      [{"label": "PIN & code", "value": "1234", "sensitive": True}])
    dialog = rolodex.PasswordHealthDialog(win)

    def rows(w):
        child = w.get_first_child()
        while child is not None:
            if isinstance(child, rolodex.Adw.ActionRow):
                yield child
            yield from rows(child)
            child = child.get_next_sibling()

    row = next(r for r in rows(dialog.get_child()) if "AT" in r.get_title())
    assert row.get_title() == "AT&amp;T &lt;work&gt;"
    # libadwaita 1.5 hands back the subtitle as rendered, later versions as stored.
    assert row.get_subtitle() in ("PIN & code", "PIN &amp; code")


def test_ROLO0013_undo_brings_a_deleted_entry_back_and_saves(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    steam = next(e for e, v in win.vault["entries"].items() if v["name"] == "Steam")
    win._on_delete_response(None, "delete", steam)
    assert steam not in win.vault["entries"]
    win._last_undo_toast.emit("button-clicked")
    assert win.vault["entries"][steam]["name"] == "Steam"
    on_disk, _salt = rolodex.load_vault(PW, str(tmp_path / "v.vault"))
    assert steam in on_disk["entries"], "the undo is saved, not only shown"


def test_ROLO0117_delete_goes_to_the_bin_and_the_bin_restores_and_purges(
        app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    steam, wifi = (next(e for e, v in win.vault["entries"].items() if v["name"] == n)
                   for n in ("Steam", "Wi-Fi"))
    win._on_bulk_delete_response(None, "delete", [steam, wifi])
    on_disk, _salt = rolodex.load_vault(PW, str(tmp_path / "v.vault"))
    assert set(on_disk["trash"]) == {steam, wifi} and on_disk["entries"] == {}

    dlg = rolodex.RecycleBinDialog(win)
    assert dlg.empty_btn.get_sensitive()
    dlg._restore(steam)
    assert steam in win.vault["entries"] and steam in [r.entry_id for r in win.listbox
                                                       if isinstance(r, rolodex.EntryRow)]
    dlg._on_purge_response(None, "cancel", [wifi])
    assert wifi in win.vault["trash"], "Cancel deletes nothing"
    dlg._on_purge_response(None, "purge", None)          # Empty Bin
    assert win.vault["trash"] == {} and not dlg.empty_btn.get_sensitive()
    on_disk, _salt = rolodex.load_vault(PW, str(tmp_path / "v.vault"))
    assert on_disk["trash"] == {} and steam in on_disk["entries"]


def test_ROLO0117_a_malformed_bin_entry_does_not_stop_the_bin_opening(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    win.vault["trash"]["bad"] = {"name": 42, "deleted": None}
    rolodex.trash_entries(win.vault, list(win.vault["entries"]))
    dlg = rolodex.RecycleBinDialog(win)
    assert dlg.empty_btn.get_sensitive()


def test_ROLO0117_a_restore_dismisses_every_pending_undo(app, tmp_path, monkeypatch):
    """Two deletes inside the toast's lifetime queue two Undo toasts; a restore must dismiss
    both, or the first keeps the replaced vault reachable (entries-and-fields INV-20)."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    dismissed = []
    for eid in list(win.vault["entries"]):
        win._on_delete_response(None, "delete", eid)
        win._last_undo_toast.connect("dismissed", lambda t: dismissed.append(t))
    win._finish_restore({"version": 2, "categories": [], "entries": {}}, win.salt, PW, win._key)
    assert len(dismissed) == 2


def test_ROLO0013_undo_does_nothing_once_the_vault_was_replaced(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    ids = list(win.vault["entries"])
    win._on_bulk_delete_response(None, "delete", ids)
    toast = win._last_undo_toast
    win.vault = {"version": 2, "categories": [], "entries": {}}   # as a restore leaves it
    toast.emit("button-clicked")
    assert win.vault["entries"] == {}


def test_ROLO0013_undo_brings_a_deleted_category_back(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    dlg = rolodex.ManageCategoriesDialog(win)
    dlg._finish_delete_category("Games")
    assert win.vault["categories"] == []
    dlg._last_undo_toast.emit("button-clicked")
    assert win.vault["categories"] == ["Games"]
    steam = next(v for v in win.vault["entries"].values() if v["name"] == "Steam")
    assert steam["category"] == "Games"


def test_ROLO0115_overwriting_a_vault_changed_elsewhere_backs_it_up_first(
        app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    assert win._save()                                   # this session's one backup
    path = tmp_path / "v.vault"
    elsewhere = path.read_bytes() + b""                  # stands in for another writer's file
    rolodex.write_private_file(str(path), elsewhere)
    win._on_changed_vault_response(None, "overwrite")
    copies = sorted((tmp_path / "auto-backups").iterdir())
    assert len(copies) == 2 and copies[-1].read_bytes() == elsewhere


def test_ROLO0013_a_restore_drops_the_pending_undo(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    win._on_bulk_delete_response(None, "delete", list(win.vault["entries"]))
    assert win._last_undo_toast is not None
    win._finish_restore({"version": 2, "categories": [], "entries": {}}, win.salt, PW, win._key)
    assert win._last_undo_toast is None, "the toast's closure held the replaced vault"


def test_ROLO0112_an_empty_word_list_switches_words_mode_off(monkeypatch):
    monkeypatch.setattr(rolodex, "_wordlist_cache", [])
    row = rolodex.FieldRow(rolodex.AddEditDialog(FakeMainWindow(), "Add Entry"), "Password", "")
    assert not row._gen_words_mode.get_sensitive()


def test_ROLO0112_an_unreadable_word_list_does_not_stop_the_editor(monkeypatch):
    def broken():
        raise UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
    monkeypatch.setattr(rolodex, "load_wordlist", broken)
    row = rolodex.FieldRow(rolodex.AddEditDialog(FakeMainWindow(), "Add Entry"), "Password", "")
    assert not row._gen_words_mode.get_sensitive()


def test_ROLO0115_a_password_change_says_older_backups_keep_the_old_password(
        app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    shown = []
    monkeypatch.setattr(win, "_show_message", lambda title, body: shown.append(body))
    monkeypatch.setattr(rolodex, "derive_key", lambda pw, salt: win._key)  # skip Argon2id
    win._finish_change_password("a brand new master password")
    assert shown and "old" in shown[0]


def test_ROLO0115_the_first_save_of_a_session_backs_up_and_later_ones_do_not(
        app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    before = (tmp_path / "v.vault").read_bytes()
    assert win._save() and win._save()
    folder = tmp_path / "auto-backups"
    assert [p.read_bytes() for p in folder.iterdir()] == [before]
    # A day later in the same session, the next save backs up again.
    win._last_auto_backup -= 25 * 3600
    monkeypatch.setattr(rolodex, "datetime", _LaterDatetime)
    assert win._save()
    assert len(list(folder.iterdir())) == 2


class _LaterDatetime(rolodex.datetime):
    @classmethod
    def now(cls, tz=None):
        return rolodex.datetime(2099, 1, 1, 0, 0, 0, tzinfo=tz)


def test_ROLO0114_health_lists_an_insecure_address_in_its_own_section(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    rolodex.add_entry(win.vault, "Router",
                      [{"label": "URL", "value": "http://192.168.1.1", "sensitive": False}])
    dialog = rolodex.PasswordHealthDialog(win)

    def walk(w):
        child = w.get_first_child()
        while child is not None:
            yield child
            yield from walk(child)
            child = child.get_next_sibling()

    widgets = list(walk(dialog.get_child()))
    headings = [w.get_label() for w in widgets if isinstance(w, rolodex.Gtk.Label)]
    assert "Insecure web addresses" in headings
    rows = [(r.get_title(), r.get_subtitle()) for r in widgets
            if isinstance(r, rolodex.Adw.ActionRow)]
    assert ("Router", "http://192.168.1.1") in rows


# --- CSV import and export (ROLO-0012) ----------------------------------------------------


def test_INV9_csv_preview_category_option():
    vault = {"version": 2, "categories": ["Games"], "entries": {}}
    win = ImportRecorder(vault)
    from_csv = [{"name": "A", "fields": [], "notes": "", "category": "Work"},
                {"name": "B", "fields": [], "notes": "", "category": ""}]
    dlg = rolodex.ImportPreviewDialog(win, from_csv, "/x.csv")
    model = dlg.cat_row.get_model()
    assert [model.get_string(i) for i in range(model.get_n_items())] == [
        "Categories from file", "No category", "Games"]
    assert dlg.cat_row.get_selected() == 0
    dlg._on_import(None)
    assert win.imported[1] is None

    # A text-file import (no entry carries a category) does not offer it.
    plain = rolodex.ImportPreviewDialog(win, [{"name": "A", "fields": [], "notes": ""}], "/x")
    model = plain.cat_row.get_model()
    assert [model.get_string(i) for i in range(model.get_n_items())] == ["No category", "Games"]
    plain.cat_row.set_selected(1)
    plain._on_import(None)
    assert win.imported[1] == "Games"


def test_INV10_mapping_dialog_gates_continue():
    win = ImportRecorder({"version": 2, "categories": [], "entries": {}})
    header = ["Title", "Folder", "Comments", "Login", "Site"]
    dlg = rolodex.CsvMappingDialog(win, header, [["a", "b", "c", "d", "e"]], "/x.csv")
    assert dlg.mapping() == ["name", "category", "notes", "field", "field"]
    assert dlg.continue_btn.get_sensitive()

    targets = list(rolodex.CSV_MAPPING_TARGETS)
    dlg.combos[4].set_selected(targets.index("name"))  # two Name columns
    assert not dlg.continue_btn.get_sensitive() and dlg.status.get_visible()
    dlg.combos[0].set_selected(targets.index("skip"))  # back to one
    assert dlg.continue_btn.get_sensitive() and not dlg.status.get_visible()
    dlg.combos[4].set_selected(targets.index("field"))  # none
    assert not dlg.continue_btn.get_sensitive()
    dlg.combos[0].set_selected(targets.index("name"))
    dlg.combos[3].set_selected(targets.index("notes"))  # two Notes columns
    assert not dlg.continue_btn.get_sensitive()
    dlg.combos[3].set_selected(targets.index("category"))  # two Category columns
    assert not dlg.continue_btn.get_sensitive()


def test_INV14_mapping_dialog_masks_sensitive_samples():
    win = ImportRecorder({"version": 2, "categories": [], "entries": {}})
    header = ["Title", "Password", "TOTP", "Seed", "PIN", "Site"]
    rows = [["a", "hunter2", "not-a-seed", "otpauth://totp/x?secret=JBSWY3DPEHPK3PXP", "",
             "example.com"]]
    dlg = rolodex.CsvMappingDialog(win, header, rows, "/x.csv")
    assert [c.get_subtitle() for c in dlg.combos] == [
        "a", rolodex.MASK, rolodex.MASK, rolodex.MASK, "", "example.com"]


class FakeChooser:
    def __init__(self, path):
        from gi.repository import Gio
        self.file = Gio.File.new_for_path(path)

    def open_finish(self, _result):
        return self.file

    save_finish = open_finish


def _csv_window(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    shown = []
    monkeypatch.setattr(win, "_show_message", lambda *a: shown.append(a))
    return win, shown


def test_INV11_csv_entry_cap(app, tmp_path, monkeypatch):
    win, shown = _csv_window(app, tmp_path, monkeypatch)

    def no_dialog(*_a):
        raise AssertionError("a dialog was built for a file over the entry cap")

    monkeypatch.setattr(rolodex, "ImportPreviewDialog", no_dialog)
    monkeypatch.setattr(rolodex, "CsvMappingDialog", no_dialog)
    path = tmp_path / "big.csv"
    path.write_text("name,url,username,password\n"
                    + "".join(f"e{i},,u,p\n" for i in range(rolodex.MAX_IMPORT_ENTRIES + 1)))
    win._on_import_csv_file_chosen(FakeChooser(str(path)), None)
    assert len(shown) == 1 and str(rolodex.MAX_IMPORT_ENTRIES + 1) in shown[0][1]


def test_csv_import_routes_by_whether_the_format_is_known(app, tmp_path, monkeypatch):
    win, shown = _csv_window(app, tmp_path, monkeypatch)
    built = []
    for name in ("ImportPreviewDialog", "CsvMappingDialog"):
        cls = getattr(rolodex, name)
        monkeypatch.setattr(cls, "present", lambda self, *_a, n=name: built.append(n))
    known = tmp_path / "known.csv"
    known.write_text("name,url,username,password\nMail,,bob,pw\n")
    unknown = tmp_path / "unknown.csv"
    unknown.write_text("site,login\nMail,bob\n")
    win._on_import_csv_file_chosen(FakeChooser(str(known)), None)
    win._on_import_csv_file_chosen(FakeChooser(str(unknown)), None)
    assert built == ["ImportPreviewDialog", "CsvMappingDialog"] and shown == []


def test_INV11_csv_markup_shown_as_text():
    from gi.repository import GLib

    markup = "<b>x</b>"
    escaped = GLib.markup_escape_text(markup)
    win = ImportRecorder({"version": 2, "categories": [], "entries": {}})
    preview = rolodex.ImportPreviewDialog(
        win, [{"name": markup, "fields": [], "notes": "", "category": markup}], "/x.csv")
    rows = [r for r in _walk(preview.get_child()) if isinstance(r, Adw.ActionRow)
            and not isinstance(r, Adw.ComboRow)]
    assert [r.get_title() for r in rows] == [escaped]

    mapping = rolodex.CsvMappingDialog(win, [markup, "Title"], [[markup, "a"]], "/x.csv")
    assert mapping.combos[0].get_title() == escaped
    assert mapping.combos[0].get_subtitle() == escaped


def _walk(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from _walk(child)
        child = child.get_next_sibling()


def test_INV12_csv_export_is_private(app, tmp_path, monkeypatch):
    win, shown = _csv_window(app, tmp_path, monkeypatch)
    path = tmp_path / "out.csv"
    old_umask = os.umask(0o022)
    try:
        win._on_export_csv_file_chosen(FakeChooser(str(path)), None)
        assert os.stat(path).st_mode & 0o777 == 0o600
        os.chmod(path, 0o644)
        win._on_export_csv_file_chosen(FakeChooser(str(path)), None)
        assert os.stat(path).st_mode & 0o777 == 0o600
    finally:
        os.umask(old_umask)
    assert shown == []
    header, rows = rolodex.read_csv_file(str(path))
    assert rolodex.detect_csv_format(header) == "rolodex"
    assert sorted(r[0] for r in rows) == ["Steam", "Wi-Fi"]


def test_csv_export_warns_when_the_file_will_be_too_big_to_reimport(app, tmp_path, monkeypatch):
    win, _shown = _csv_window(app, tmp_path, monkeypatch)
    bodies = []
    monkeypatch.setattr(win, "_confirm_destructive", lambda h, body, *a: bodies.append(body))
    win._on_export_csv()
    monkeypatch.setattr(rolodex, "MAX_IMPORT_ENTRIES", 1)
    win._on_export_csv()
    assert "unencrypted" in bodies[0] and "too large" not in bodies[0]
    assert "too large for Tinbox to import" in bodies[1]


# --- Reveal keeps focus on its button -----------------------------------------------------

def _reveal_button(win):
    stack = [win]
    while stack:
        w = stack.pop()
        if w.has_css_class("reveal-btn") and w.get_mapped():
            return w
        c = w.get_first_child()
        while c:
            stack.append(c)
            c = c.get_next_sibling()
    return None


def test_reveal_and_hide_keep_focus_on_the_button(app, tmp_path, monkeypatch):
    """Clicking Reveal rebuilds the entry pane. The focused button went with it, so focus
    fell to the entry's selectable name, which selected its text and lost a keyboard user's
    place."""
    from gi.repository import GLib
    win = _window_with(app, tmp_path, monkeypatch, [])
    entry_id = next(iter(win.vault["entries"]))
    win.present()
    win._refresh_list(select_id=entry_id)
    ctx = GLib.MainContext.default()
    for label in ("Hide sensitive", "Reveal sensitive"):
        btn = _reveal_button(win)
        btn.grab_focus()
        btn.emit("clicked")
        while ctx.pending():
            ctx.iteration(False)
        focus = win.get_focus()
        assert focus is _reveal_button(win), f"focus went to {focus!r}"
        assert focus.get_label() == label
    win.destroy()


# --- ROLO-0116: the first save writes v3, keeping the old layout --------------------------


def _v2_window(app, tmp_path, monkeypatch):
    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(tmp_path / "conf"))
    path = str(tmp_path / "v.vault")
    salt = os.urandom(16)
    key = rolodex.derive_key(PW, salt)
    vault = {"version": 2, "categories": [], "entries": {
        "a": {"name": "Steam", "category": "", "fields": [], "notes": "",
              "created": "2026-01-01T00:00:00+00:00", "modified": "2026-01-01T00:00:00+00:00"}}}
    rolodex.save_vault_with_key(vault, key, salt, path)
    return rolodex.MainWindow(app, vault, salt, PW, path, key), path


def test_ROLO0116_first_save_writes_v3_and_backs_up_v2(app, tmp_path, monkeypatch):
    win, path = _v2_window(app, tmp_path, monkeypatch)
    assert win._save()
    assert rolodex.load_vault_with_key(PW, path)[0]["version"] == 3
    rotated = [p for p in (tmp_path / "auto-backups").iterdir() if "_auto_" in p.name]
    assert len(rotated) == 1
    assert rolodex.load_vault_with_key(PW, str(rotated[0]))[0]["version"] == 2
    pre_v3 = tmp_path / "auto-backups" / "v_pre_v3.vault"
    assert rolodex.load_vault_with_key(PW, str(pre_v3))[0]["version"] == 2


def test_ROLO0116_no_save_without_the_pre_v3_copy(app, tmp_path, monkeypatch):
    win, path = _v2_window(app, tmp_path, monkeypatch)
    shown = []
    monkeypatch.setattr(win, "_show_message", lambda *a: shown.append(a))
    monkeypatch.setattr(win, "_toast", lambda *a: None)
    before = open(path, "rb").read()
    folder = tmp_path / "auto-backups"
    folder.mkdir(mode=0o500)
    try:
        assert not win._save()
    finally:
        folder.chmod(0o700)
    assert open(path, "rb").read() == before
    assert shown and "old layout" in shown[0][1]
    # Once the copy can be written, the save goes through.
    assert win._save()
    assert (folder / "v_pre_v3.vault").exists()


# --- ROLO-0118: the Earlier Versions window -----------------------------------------------


def _walk(widget):
    child = widget.get_first_child()
    while child is not None:
        yield child
        yield from _walk(child)
        child = child.get_next_sibling()


def _texts(widget):
    from gi.repository import Gtk
    return [w.get_text() for w in _walk(widget) if isinstance(w, Gtk.Label)]


def _edited_window(app, tmp_path, monkeypatch):
    """A window on "Steam", whose password went from "old-secret" to "new-secret"."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    steam = next(e for e, v in win.vault["entries"].items() if v["name"] == "Steam")
    for value in ("old-secret", "new-secret"):
        win._finish_edit(steam, "Steam", [{"label": "Password", "value": value,
                                           "sensitive": True}], "")
    return win, steam


def test_ROLO0118_history_restores_a_version_and_saves(app, tmp_path, monkeypatch):
    win, steam = _edited_window(app, tmp_path, monkeypatch)
    assert "2 earlier versions" in _texts(win.detail_box)
    dlg = rolodex.HistoryDialog(win, steam)
    dlg._restore(1)
    assert win.vault["entries"][steam]["fields"][0]["value"] == "old-secret"
    on_disk, _salt = rolodex.load_vault(PW, str(tmp_path / "v.vault"))
    assert on_disk["entries"][steam]["fields"][0]["value"] == "old-secret"
    assert on_disk["entries"][steam]["history"][-1]["fields"][0]["value"] == "new-secret"
    assert "3 earlier versions" in _texts(win.detail_box), "the entry pane follows"


def test_ROLO0118_history_masks_old_secrets_until_revealed(app, tmp_path, monkeypatch):
    win, steam = _edited_window(app, tmp_path, monkeypatch)
    dlg = rolodex.HistoryDialog(win, steam)
    assert "old-secret" not in _texts(dlg.box) and rolodex.MASK in _texts(dlg.box)
    dlg.reveal_btn.emit("clicked")
    assert "old-secret" in _texts(dlg.box)
    dlg.reveal_btn.emit("clicked")
    assert "old-secret" not in _texts(dlg.box)
    dlg.reveal_btn.emit("clicked")
    dlg._on_closed()
    assert _texts(dlg.box) == [] and dlg._secrets == [], "closing drops the old values"


def test_ROLO0118_clearing_history_asks_first_and_saves(app, tmp_path, monkeypatch):
    win, steam = _edited_window(app, tmp_path, monkeypatch)
    dlg = rolodex.HistoryDialog(win, steam)
    dlg._on_clear_response(None, "cancel")
    assert len(win.vault["entries"][steam]["history"]) == 2
    dlg._on_clear_response(None, "clear")
    on_disk, _salt = rolodex.load_vault(PW, str(tmp_path / "v.vault"))
    assert on_disk["entries"][steam]["history"] == []
    assert not any("earlier version" in t for t in _texts(win.detail_box))


def test_ROLO0118_a_lock_drops_the_old_values_from_an_open_history(app, tmp_path, monkeypatch):
    """The lock closes the window straight after the dialog, so the dialog's own close must have
    dropped the old values by then (entries-and-fields INV-21)."""
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: None)
    win, steam = _edited_window(app, tmp_path, monkeypatch)
    win.present()
    dlg = rolodex.HistoryDialog(win, steam)
    dlg.present(win)
    dlg.reveal_btn.emit("clicked")
    assert "old-secret" in _texts(dlg.box)
    win._lock()
    assert _texts(dlg.box) == [] and dlg._secrets == []


def test_ROLO0118_versions_a_second_apart_or_undated_are_told_apart(app, tmp_path, monkeypatch):
    win, steam = _edited_window(app, tmp_path, monkeypatch)
    history = win.vault["entries"][steam]["history"]
    history[0]["modified"], history[1]["modified"] = "2026-12-22T10:00:01", "2026-12-22T10:00:02"
    shown = [t for t in _texts(rolodex.HistoryDialog(win, steam).box) if "2026" in t]
    assert len(set(shown)) == 2
    history[0]["modified"] = ""
    toasts = []
    dlg = rolodex.HistoryDialog(win, steam)
    monkeypatch.setattr(dlg, "_toast", toasts.append)
    dlg._restore(0)
    assert toasts == ['Restored "Steam"']


# --- ROLO-0127: lock on sleep and on screen lock ------------------------------------------


LOGIN1 = ("org.freedesktop.login1", "/org/freedesktop/login1", "org.freedesktop.login1.Manager",
          "PrepareForSleep")
KDE_SAVER = ("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver",
             "ActiveChanged")
GNOME_SAVER = ("org.gnome.ScreenSaver", "/org/gnome/ScreenSaver", "org.gnome.ScreenSaver",
               "ActiveChanged")


@pytest.fixture
def desktop(monkeypatch):
    """A private message bus that stands in for the real system and session buses, and a sender
    on it. Yields send(service, path, interface, signal, value, own=True), which returns once
    the app's side has handled the signal."""
    if shutil.which("dbus-daemon") is None:
        pytest.skip("needs dbus-daemon")
    daemon = subprocess.Popen(
        ["dbus-daemon", "--session", "--nofork", "--print-address"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    address = daemon.stdout.readline().strip()

    def connect():
        return Gio.DBusConnection.new_for_address_sync(
            address, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT
            | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)

    def ask_bus(conn, method, args=None):
        conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                       method, args, None, Gio.DBusCallFlags.NONE, 5000, None)

    app_side, sender = connect(), connect()
    monkeypatch.setattr(Gio, "bus_get", lambda bus, cancel, done, *data: done(None, None, *data))
    monkeypatch.setattr(Gio, "bus_get_finish", lambda _result: app_side)
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: None)

    def send(service, path, interface, signal, value, own=True):
        if own:
            ask_bus(sender, "RequestName", GLib.Variant("(su)", (service, 0)))
        sender.emit_signal(None, path, interface, signal, GLib.Variant("(b)", (value,)))
        sender.flush_sync(None)
        ask_bus(sender, "GetId")  # the bus has now passed the signal on
        ask_bus(app_side, "GetId")  # and the app's side has received it
        while GLib.MainContext.default().iteration(False):
            pass

    yield send
    app_side.close_sync(None)
    sender.close_sync(None)
    daemon.kill()
    daemon.wait()


@pytest.mark.parametrize("signal", [LOGIN1, KDE_SAVER, GNOME_SAVER], ids=lambda s: s[0])
def test_ROLO0127_sleep_or_a_screen_lock_locks_the_vault(app, tmp_path, monkeypatch, desktop,
                                                         signal):
    """The idle clock stops while the computer sleeps, so a vault left open was still open on
    waking (auto-lock INV-16)."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    desktop(*signal, False)
    assert win.vault is not None, "waking up or unlocking the screen is not a reason to lock"
    desktop(*signal, True)
    assert win.vault is None and win._key is None
    desktop(*signal, True)  # a second signal finds it locked already


def test_ROLO0127_another_program_cannot_lock_the_vault(app, tmp_path, monkeypatch, desktop):
    win = _window_with(app, tmp_path, monkeypatch, [])
    desktop(*LOGIN1, True, own=False)
    assert win.vault is not None


def test_ROLO0127_a_closed_window_stops_listening(app, tmp_path, monkeypatch, desktop):
    win = _window_with(app, tmp_path, monkeypatch, [])
    locks = []
    monkeypatch.setattr(win, "_lock", lambda: locks.append(1))
    desktop(*LOGIN1, True)
    assert locks == [1]
    win._on_close_request()
    desktop(*LOGIN1, True)
    assert locks == [1]


def test_ROLO0127_auto_lock_off_also_ignores_sleep(app, tmp_path, monkeypatch, desktop):
    (tmp_path / "conf").write_text('{"idle_lock_seconds": 0}')
    win = _window_with(app, tmp_path, monkeypatch, [])
    desktop(*LOGIN1, True)
    assert win.vault is not None


def test_ROLO0127_no_message_bus_is_not_an_error(app, tmp_path, monkeypatch):
    """Flatpak's sandbox, or a system without the services."""
    tried = []

    def refuse(_result):
        tried.append(1)
        raise GLib.Error("no bus")

    monkeypatch.setattr(Gio, "bus_get", lambda bus, cancel, done, *data: done(None, None, *data))
    monkeypatch.setattr(Gio, "bus_get_finish", refuse)
    win = _window_with(app, tmp_path, monkeypatch, [])
    assert len(tried) == 2 and win.vault is not None
    win._on_close_request()


def test_ROLO0127_a_lock_during_the_changed_vault_question_runs_once(app, tmp_path, monkeypatch):
    """Closing that question answers "reload", which locks: the lock ran again inside itself,
    showed two unlock screens and forgot the last entry."""
    shown = []
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: shown.append(self))
    win = _window_with(app, tmp_path, monkeypatch, [])
    entry = next(iter(win.vault["entries"]))
    win._current_entry_id = entry
    win.present()
    win._confirm_overwrite_changed_vault()
    win._lock()
    assert len(shown) == 1
    assert rolodex.load_config()[rolodex.LAST_ENTRY_KEY] == entry


# --- Open a web address (ROLO-0131), and shortcuts for common actions (ROLO-0132) ----------


@pytest.mark.parametrize("value,opens", [
    ("https://example.com/login", True), ("http://example.com", True), ("HTTPS://EXAMPLE.COM", True),
    ("  https://example.com  ", True), ("example.com", False), ("", False), ("https://", False),
    ("file:///etc/passwd", False), ("javascript:alert(1)", False), ("steam://run/1", False),
    ("mailto:a@example.com", False), ("//example.com", False), ("https://exa\nmple.com", False),
    ("ht\ttps://example.com", False), ("https://[::1", False), ("see https://example.com", False),
])
def test_ROLO0131_only_a_web_address_may_be_opened(value, opens):
    assert rolodex.web_url(value) == (value.strip() if opens else None)


def _entry_window(app, tmp_path, monkeypatch, fields):
    """A window open on one entry, with what it copied, opened and said in place of doing so."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = rolodex.add_entry(win.vault, "Shop", [
        {"label": label, "value": value, "sensitive": hidden} for label, value, hidden in fields])
    win._refresh_list(select_id=eid)
    did = []
    monkeypatch.setattr(win, "_copy_value", lambda value, label: did.append(("copy", value, label)))
    monkeypatch.setattr(win, "_open_url", lambda url: did.append(("open", url)))
    monkeypatch.setattr(win, "_toast", lambda text: did.append(("say", text)))
    return win, did


SHOP = [("Email", "sam@example.com", False), ("Username", "sam", False), ("Password", "pw", True),
        ("TOTP", "JBSWY3DPEHPK3PXP", True), ("Admin link", "https://hidden.example.com", True),
        ("Files", "file:///etc/passwd", False), ("Site", "https://example.com/login", False)]


def test_ROLO0131_the_open_button_stands_beside_web_addresses_only(app, tmp_path, monkeypatch):
    from gi.repository import Gtk
    win, did = _entry_window(app, tmp_path, monkeypatch, SHOP)
    buttons = []

    def collect(widget):
        if isinstance(widget, Gtk.Button) and widget.get_icon_name() == "adw-external-link-symbolic":
            buttons.append(widget)
        child = widget.get_first_child()
        while child is not None:
            collect(child)
            child = child.get_next_sibling()
    collect(win.detail_box)
    assert [b.get_tooltip_text() for b in buttons] == ["Open Site in the browser"]
    Adw.init()  # adds libadwaita's own icons, as starting the app does
    theme = Gtk.IconTheme.get_for_display(win.get_display())
    assert theme.has_icon("adw-external-link-symbolic")
    buttons[0].emit("clicked")
    assert did == [("open", "https://example.com/login")]


def test_ROLO0131_the_browser_gets_the_address_and_a_failure_is_said(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    said, sent = [], []
    monkeypatch.setattr(win, "_toast", said.append)
    monkeypatch.setattr(rolodex.sys, "frozen", True, raising=False)
    monkeypatch.setattr(rolodex, "BUNDLE_DIR", "/bundle")
    monkeypatch.setenv("LD_LIBRARY_PATH", "/bundle")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/before")

    class FakeAppInfo:
        @staticmethod
        def launch_default_for_uri_async(url, context, _cancel, done):
            sent.append((url, [v for v in context.get_environment()
                               if v.startswith("LD_LIBRARY_PATH=")]))
            done(None, None)

        @staticmethod
        def launch_default_for_uri_finish(_result):
            raise GLib.Error("no browser")
    monkeypatch.setattr(rolodex.Gio, "AppInfo", FakeAppInfo)
    win._open_url("https://example.com")
    # A packaged build's library path must not reach the browser.
    assert sent == [("https://example.com", ["LD_LIBRARY_PATH=/before"])]
    assert said == ["Could not open the web address"]


def test_ROLO0132_each_shortcut_acts_on_the_open_entry(app, tmp_path, monkeypatch):
    win, did = _entry_window(app, tmp_path, monkeypatch, SHOP)
    monkeypatch.setattr(rolodex.time, "time", lambda: 59.0)
    monkeypatch.setattr(win, "_on_edit", lambda _b, eid: did.append(("edit", eid)))
    for action in ("copy-username", "copy-code", "copy-url", "open-url", "edit"):
        win.lookup_action(action).activate(None)
    code = rolodex.totp_code(rolodex.parse_totp_field("TOTP", "JBSWY3DPEHPK3PXP")["secret"], 59.0)
    assert did == [("copy", "sam", "Username"), ("copy", code, "2FA code"),
                   ("copy", "https://example.com/login", "Site"),
                   ("open", "https://example.com/login"), ("edit", win._current_entry_id)]


def test_ROLO0132_a_shortcut_with_nothing_to_act_on_says_so(app, tmp_path, monkeypatch):
    win, did = _entry_window(app, tmp_path, monkeypatch, [("Password", "pw", True), ("URL", "", False)])
    actions = ("copy-username", "copy-code", "copy-url", "open-url")
    for action in actions:
        win.lookup_action(action).activate(None)
    assert did == [("say", "No username to copy"), ("say", "No 2FA code to copy"),
                   ("say", "No web address to copy"),
                   ("say", "No web address starting with http:// or https://")]
    did.clear()
    win._current_entry_id = None
    for action in (*actions, "edit"):
        win.lookup_action(action).activate(None)
    assert did == [("say", "Select an entry first")] * 5


def test_ROLO0131_only_what_the_bundle_changed_is_taken_out_of_the_environment():
    env = {"LD_LIBRARY_PATH": "/b/lib", "LD_LIBRARY_PATH_ORIG": "/before", "GIO_MODULE_DIR": "/b/gio",
           "XDG_DATA_DIRS": os.pathsep.join(["/b/share", "/usr/share"]), "LD_PRELOAD": "/usr/mine.so"}
    assert rolodex.env_without_bundle(env, "/b") == {
        "LD_LIBRARY_PATH": "/before", "GIO_MODULE_DIR": None, "XDG_DATA_DIRS": "/usr/share"}


def test_ROLO0132_an_entry_hidden_by_a_search_is_left_alone(app, tmp_path, monkeypatch):
    win, did = _entry_window(app, tmp_path, monkeypatch, SHOP)
    win.search_entry.set_text("Wi-Fi")
    win._refresh_list()
    for action in ("copy-username", "copy-code", "copy-url", "open-url", "edit"):
        win.lookup_action(action).activate(None)
    assert did == [("say", "Select an entry first")] * 5


def test_ROLO0132_a_keyword_inside_another_word_does_not_win(app, tmp_path, monkeypatch):
    win, did = _entry_window(app, tmp_path, monkeypatch, [
        ("Provider", "Acme", False), ("Email", "sam@example.com", False),
        ("Shopping website", "example.com", False)])
    win._copy_username()
    win._copy_url()
    assert did == [("copy", "sam@example.com", "Email"), ("copy", "example.com", "Shopping website")]


def test_ROLO0132_an_address_without_https_can_be_copied(app, tmp_path, monkeypatch):
    win, did = _entry_window(app, tmp_path, monkeypatch, [("Website", "example.com", False)])
    win._copy_url()
    assert did == [("copy", "example.com", "Website")]


def test_ROLO0132_the_shortcuts_do_nothing_behind_a_dialog(app, tmp_path, monkeypatch):
    win, did = _entry_window(app, tmp_path, monkeypatch, SHOP)
    win.present()
    win._on_edit(None, win._current_entry_id)
    assert win.get_visible_dialog() is not None
    monkeypatch.setattr(win, "_on_edit", lambda *_a: did.append("edit"))
    for action in ("copy-username", "copy-code", "copy-url", "open-url", "edit"):
        win.lookup_action(action).activate(None)
    assert did == []
    win.destroy()


def test_ROLO0132_every_window_shortcut_is_listed_with_its_own_keys(app, tmp_path, monkeypatch):
    bound = []
    monkeypatch.setattr(app, "set_accels_for_action", lambda _name, accels: bound.extend(accels),
                        raising=False)
    _window_with(app, tmp_path, monkeypatch, [])
    assert len(bound) == len(set(bound)), "two actions share keys"
    assert set(bound) <= {accel for accel, _desc in rolodex.ShortcutsDialog.SHORTCUTS}


# --- Duplicate an entry (ROLO-0133) --------------------------------------------------------


def test_ROLO0133_a_copy_is_a_new_entry_that_shares_nothing(app, tmp_path, monkeypatch):
    win, did = _entry_window(app, tmp_path, monkeypatch, SHOP)
    eid = win._current_entry_id
    entry = win.vault["entries"][eid]
    rolodex.update_entry(win.vault, eid, notes="changed")
    entry.update(pinned=True, tags=["work"], expires="2030-01-01", created="2020-01-01T00:00:00+00:00")
    before = copy.deepcopy(entry)
    win.lookup_action("duplicate").activate(None)
    new_id = win._current_entry_id
    assert new_id != eid and did == [("say", 'Added "Shop (copy)"')]
    new = win.vault["entries"][new_id]
    assert new["name"] == "Shop (copy)"
    assert {k: new[k] for k in ("fields", "notes", "category", "tags", "expires")} == {
        k: before[k] for k in ("fields", "notes", "category", "tags", "expires")}
    assert new["history"] == [] and new["pinned"] is False
    assert new["created"] == new["modified"] > before["created"]
    new["fields"][0]["value"] = "other"
    new["tags"].append("x")
    assert win.vault["entries"][eid] == before
    assert new_id in rolodex.load_vault_with_key(win.password, win.vault_path)[0]["entries"]


@pytest.mark.parametrize("categories", [[], ["Games"]])
def test_ROLO0133_the_right_click_menu_offers_duplicate(app, tmp_path, monkeypatch, categories):
    from gi.repository import Gtk
    win = _window_with(app, tmp_path, monkeypatch, categories)
    win.present()
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    menus = []
    real = win._category_menu

    def record(*args, **kwargs):
        menus.append(real(*args, **kwargs))
        return menus[-1]
    monkeypatch.setattr(win, "_category_menu", record)
    for gesture in list(row.observe_controllers()):
        if isinstance(gesture, Gtk.GestureClick) and gesture.get_button() == 3:
            gesture.emit("pressed", 1, 5.0, 5.0)
    pin = menus[0].get_child().get_first_child()
    first = pin.get_next_sibling()
    assert [pin.get_label(), first.get_label()] == ["Pin to top", "Duplicate"]
    # With no category there is nowhere to move an entry to, so the menu ends there.
    assert (first.get_next_sibling() is None) == (not categories)
    before = len(win.vault["entries"])
    first.emit("clicked")
    assert len(win.vault["entries"]) == before + 1
    win.destroy()


# --- Large type (ROLO-0128) ----------------------------------------------------------------


def _cells(dlg):
    """(character, kind class, position) of each character the dialog shows."""
    out = []
    child = dlg.cells.get_first_child()
    while child is not None:
        big = child.get_child().get_first_child()
        kind = [c for c in big.get_css_classes() if c in ("large-digit", "large-symbol")]
        out.append((big.get_label(), kind[0] if kind else "", big.get_next_sibling().get_label()))
        child = child.get_next_sibling()
    return out


def test_ROLO0128_each_character_is_numbered_and_its_kind_is_marked(app):
    dlg = rolodex.LargeTypeDialog("Password", "aO0 #\t")
    assert _cells(dlg) == [("a", "", "1"), ("O", "", "2"), ("0", "large-digit", "3"),
                           ("\N{OPEN BOX}", "large-symbol", "4"), ("#", "large-symbol", "5"), ("U+0009", "large-symbol", "6")]
    dlg._on_closed()
    assert _cells(dlg) == [] and dlg._shown is None


def test_ROLO0128_a_2fa_code_follows_the_clock_until_the_dialog_closes(app, monkeypatch):
    cfg = rolodex.parse_totp_field("TOTP", "JBSWY3DPEHPK3PXP")
    now = [59.0]
    monkeypatch.setattr(rolodex.time, "time", lambda: now[0])
    dlg = rolodex.LargeTypeDialog("2FA code", totp_cfg=cfg)

    def shown():
        return "".join(char for char, _kind, _n in _cells(dlg))
    assert shown() == rolodex.totp_code(cfg["secret"], 59.0)
    assert dlg.remaining.get_text() == "Changes in 1 second"
    now[0] = 60.0
    dlg._tick()
    assert shown() == rolodex.totp_code(cfg["secret"], 60.0)
    assert dlg.remaining.get_text() == "Changes in 30 seconds"
    source = dlg._tick_id
    dlg._on_closed()
    assert GLib.MainContext.default().find_source_by_id(source) is None and dlg._cfg is None


def test_ROLO0128_a_lock_closes_it(app, tmp_path, monkeypatch):
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: None)
    win, _did = _entry_window(app, tmp_path, monkeypatch, SHOP)
    win.present()
    opened = []
    real = rolodex.LargeTypeDialog

    def record(*args):
        opened.append(real(*args))
        return opened[-1]
    monkeypatch.setattr(rolodex, "LargeTypeDialog", record)
    cfg = rolodex.parse_totp_field("TOTP", "JBSWY3DPEHPK3PXP")
    win._large_type_button("2FA code", totp_cfg=cfg).emit("clicked")
    assert win.get_visible_dialog() is opened[0] and len(_cells(opened[0])) == 6
    win._lock()
    assert _cells(opened[0]) == [] and opened[0]._tick_id is None


def test_ROLO0128_the_button_is_on_each_value_that_can_be_read_off(app, tmp_path, monkeypatch):
    from gi.repository import Gtk
    win, _did = _entry_window(app, tmp_path, monkeypatch, [
        ("Username", "sam", False), ("TOTP", "JBSWY3DPEHPK3PXP", True), ("Empty", "", False),
        ("Long", "x" * (rolodex.LARGE_TYPE_MAX + 1), False)])
    tips = []

    def collect(widget):
        if isinstance(widget, Gtk.Button) and widget.get_icon_name() == "zoom-in-symbolic":
            tips.append(widget.get_tooltip_text())
        child = widget.get_first_child()
        while child is not None:
            collect(child)
            child = child.get_next_sibling()
    collect(win.detail_box)
    assert tips == [f"Show {label} in large type" for label in ("Username", "TOTP", "2FA code")]


def test_ROLO0161_a_long_2fa_address_shows_only_a_qr_code_and_drops_it_on_close(
        app, tmp_path, monkeypatch):
    from gi.repository import Gtk
    address = f"otpauth://totp/{'x' * rolodex.LARGE_TYPE_MAX}?secret=JBSWY3DPEHPK3PXP"
    win, _did = _entry_window(app, tmp_path, monkeypatch, [("TOTP", address, True)])
    opened = []
    monkeypatch.setattr(rolodex.LargeTypeDialog, "present", lambda dlg, _parent: opened.append(dlg))
    button = next(w for w in _walk(win.detail_box) if isinstance(w, Gtk.Button)
                  and w.get_icon_name() == "zoom-in-symbolic")
    button.emit("clicked")
    (dlg,) = opened
    assert dlg.qr_picture.get_visible() and dlg.qr_picture.get_paintable() is not None, (
        "the QR picture must show as soon as the dialog opens")
    assert _cells(dlg) == [] and dlg._shown is None
    assert {"Digit", "Symbol"}.isdisjoint(lb.get_text() for lb in _labels(dlg.get_child()))
    assert not dlg.qr_button.get_visible(), "a QR-only dialog needs no QR button"
    assert button.get_tooltip_text() == "Show a QR code: TOTP"
    assert Gtk.test_accessible_has_property(button, Gtk.AccessibleProperty.LABEL)
    dlg.emit("closed")
    assert dlg.qr_picture.get_paintable() is None and dlg._qr == ("", "")
    assert dlg.qr_hint.get_text() == ""


def test_ROLO0161_a_2fa_address_too_large_for_qr_has_only_the_live_code_button(
        app, tmp_path, monkeypatch):
    from gi.repository import Gtk
    address = f"otpauth://totp/{'é' * (rolodex.QR_MAX_BYTES // 2)}?secret=JBSWY3DPEHPK3PXP"
    win, _did = _entry_window(app, tmp_path, monkeypatch, [("TOTP", address, True)])
    tips = [w.get_tooltip_text() for w in _walk(win.detail_box) if isinstance(w, Gtk.Button)
            and w.get_icon_name() == "zoom-in-symbolic"]
    assert tips == ["Show 2FA code in large type"]


# --- Tags (ROLO-0119) ----------------------------------------------------------------------


def test_ROLO0119_tags_are_typed_with_commas_in_any_script():
    win = FakeMainWindow()
    dlg = rolodex.AddEditDialog(win, "Add")
    dlg.tags_entry.set_text("Work, Banking\N{IDEOGRAPHIC COMMA}Joint\N{ARABIC COMMA}Tax")
    assert dlg._is_dirty(), "closing must ask before losing a tag"
    dlg.name_entry.set_text("Bank")
    dlg._on_save(None)
    assert [t.strip() for t in win.added[4]] == ["Work", "Banking", "Joint", "Tax"]


def test_ROLO0119_a_tag_filter_narrows_the_list_and_goes_with_its_last_tag(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    assert not win.tag_filter.get_visible()
    win._finish_add("Bank", [], "", "", "", ["Work", " work ", "Money"])
    win._finish_add("Mail", [], "", "Games", "", ["WORK"])
    ids = {e["name"]: eid for eid, e in win.vault["entries"].items()}
    assert win.vault["entries"][ids["Bank"]]["tags"] == ["Work", "Money"]

    def names():
        return [win.vault["entries"][e]["name"] for e in _listed(win)]
    assert win.tag_filter.get_visible() and win.tag_filter.get_model().get_n_items() == 3
    win.tag_filter.set_selected(2)  # after "All tags" and "Money"
    assert names() == ["Bank", "Mail"]
    win.category_filter.set_selected(1)
    assert names() == ["Mail"], "both filters apply"
    win.category_filter.set_selected(0)
    win.search_entry.set_text("bank")
    win._refresh_list()
    assert names() == ["Bank"], "the search narrows the tag's entries"
    win.search_entry.set_text("")
    win._finish_edit(ids["Mail"], "Mail", [], "", "Games", "", ["work"])
    assert win.tag_filter.get_model().get_string(2) == "work", "the filter shows the new spelling"
    win._show_detail(ids["Bank"])
    assert "Tags: Work, Money" in [lb.get_text() for lb in _labels(win.detail_box)]
    win._finish_edit(ids["Bank"], "Bank", [], "", "", "", [])
    win._finish_edit(ids["Mail"], "Mail", [], "", "", "", [])
    assert not win.tag_filter.get_visible()
    assert len(names()) == len(win.vault["entries"]), "the filter must not outlive its tag"


# --- Expiry dates (ROLO-0120) --------------------------------------------------------------


def test_ROLO0120_the_editor_takes_a_real_date_only():
    from gi.repository import Gtk
    win = FakeMainWindow()
    dlg = rolodex.AddEditDialog(win, "Add")
    dlg.name_entry.set_text("Card")
    for bad in ("2030-02-30", "01/02/2030", "20300101", "2030-W01-1", "soon"):
        dlg.expiry_entry.set_text(bad)
        dlg._on_save(None)
        assert win.added is None and dlg.expiry_entry.has_css_class("error"), bad
    calendar = next(w for w in _walk(dlg.expiry_entry) if isinstance(w, Gtk.Calendar))
    dlg.expiry_entry.set_text("2031-05-31")
    dlg._show_in_calendar(calendar)
    assert calendar.get_date().format("%F") == "2031-05-31", "it opens on the date in the box"
    calendar.set_properties(day=9, month=2, year=2030)
    assert dlg.expiry_entry.get_text() == "2031-05-31", "browsing changes nothing"
    calendar.get_next_sibling().emit("clicked")
    assert dlg.expiry_entry.get_text() == "2030-03-09" and dlg._is_dirty()
    dlg._on_save(None)
    assert win.added[-1] == "2030-03-09"


def test_ROLO0120_an_unreadable_stored_date_does_not_block_an_edit():
    win = FakeMainWindow()
    entry = {"name": "Card", "fields": [], "notes": "", "category": "", "tags": [], "expires": "03/27 "}
    dlg = rolodex.AddEditDialog(win, "Edit", "id", entry)
    dlg._on_save(None)
    assert win.edited[-1] == "03/27"


def test_ROLO0120_a_date_is_saved_shown_and_warned_about(app, tmp_path, monkeypatch):
    monkeypatch.setattr(rolodex, "today", lambda: rolodex.date(2030, 3, 1))
    win = _window_with(app, tmp_path, monkeypatch, [])
    assert not win.expiry_btn.get_visible()
    win._finish_add("Card", [], "", "", "2030-03-09")
    win._finish_add("Old", [], "", "", "2030-02-28")
    win._finish_add("Later", [], "", "", "2031-01-01")
    assert win.expiry_btn.get_visible()
    assert win.expiry_label.get_text() == "2 entries have expired or soon will"
    ids = {e["name"]: eid for eid, e in win.vault["entries"].items()}
    for name, text, warns in (("Card", "Expires on 2030-03-09", True),
                              ("Old", "Expired on 2030-02-28", True),
                              ("Later", "Expires on 2031-01-01", False)):
        win._show_detail(ids[name])
        label = next(lb for lb in _labels(win.detail_box) if lb.get_text().startswith("Expire"))
        assert (label.get_text(), label.has_css_class("warning")) == (text, warns)
    health = [lb.get_text() for lb in _labels(rolodex.PasswordHealthDialog(win).get_child())]
    assert "Expired or expiring soon" in health
    assert health.index("Old") < health.index("Card") and "Later" not in health
    win._finish_edit(ids["Old"], "Old", [], "", "", "2032-05-05")
    saved = rolodex.load_vault_with_key(win.password, win.vault_path)[0]["entries"]
    assert saved[ids["Card"]]["expires"] == "2030-03-09"
    assert saved[ids["Old"]]["expires"] == "2032-05-05"


# --- Pinned entries (ROLO-0014) ------------------------------------------------------------


@pytest.mark.parametrize("categories", [[], ["Games", "Mail"]])
def test_ROLO0014_a_pinned_entry_goes_above_everything_once(app, tmp_path, monkeypatch, categories):
    win = _window_with(app, tmp_path, monkeypatch, categories)
    win.vault["entries"].clear()
    ids = {name: rolodex.add_entry(win.vault, name, [], category=(categories or [""])[-1])
           for name in ("Alpha", "Mid", "Zed")}
    win._refresh_list(select_id=ids["Zed"])

    def names():
        return [r.label.get_text() for r in win.listbox if isinstance(r, rolodex.EntryRow)]
    assert names() == ["Alpha", "Mid", "Zed"]
    win.lookup_action("pin").activate(None)
    assert names() == ["Zed", "Alpha", "Mid"]
    assert isinstance(win.listbox.get_row_at_index(0), rolodex.EntryRow), "above every category"
    assert win._current_entry_id == ids["Zed"]
    if categories:
        win._collapsed_categories.add("Mail")
        win._refresh_list()
        assert names() == ["Zed"], "a collapsed category does not hide a pinned entry"
        win._collapsed_categories.clear()
    saved = rolodex.load_vault_with_key(win.password, win.vault_path)[0]
    assert saved["entries"][ids["Zed"]]["pinned"] is True
    said = []
    monkeypatch.setattr(win, "_toast", said.append)
    win._move_entry_to_category(ids["Zed"], "Other")
    win._move_entry_to_category(ids["Mid"], "Other")
    assert said == ["Moved 1 entry to Other"], "only the pinned row does not move"
    win._move_entry_to_category(ids["Zed"], (categories or [""])[-1])
    win._move_entry_to_category(ids["Mid"], (categories or [""])[-1])
    win.lookup_action("pin").activate(None)
    assert names() == ["Alpha", "Mid", "Zed"]


# --- Entry templates (ROLO-0134) -----------------------------------------------------------


def _fields(dlg):
    return [(r.label_entry.get_text(), r.value_entry.get_text(), r.sens_check.get_active())
            for r in dlg._get_field_rows()]


def test_ROLO0134_a_template_swaps_the_empty_fields_and_keeps_filled_ones():
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Add")
    assert _fields(dlg) == [("Username", "", False), ("Password", "", True)]
    dlg.template_row.set_selected(1)
    assert _fields(dlg) == [("Cardholder", "", False), ("Card number", "", True),
                            ("Security code", "", True), ("PIN", "", True)]
    assert not dlg._is_dirty(), "a template alone must not ask before closing"
    dlg.template_row.set_selected(0)
    dlg._get_field_rows()[1].value_entry.set_text("pw")
    dlg.template_row.set_selected(2)
    # The typed password survives, and the template's own Password is not added beside it.
    assert _fields(dlg) == [("Password", "pw", True), ("Network name", "", False)]
    assert dlg._is_dirty()


def test_ROLO0134_a_template_keeps_a_field_the_user_named():
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Add")
    dlg._get_field_rows()[0].label_entry.set_text("Customer number")
    dlg.template_row.set_selected(2)
    assert [f[0] for f in _fields(dlg)] == ["Customer number", "Network name", "Password"]


def test_ROLO0134_a_card_is_not_called_weak():
    vault = {"version": 3, "categories": [], "entries": {}}
    rolodex.add_entry(vault, "Card", [{"label": label, "value": "1234", "sensitive": hidden}
                                      for label, hidden in rolodex.ENTRY_TEMPLATES[1].fields])
    assert rolodex.audit_passwords(vault) == []


def test_ROLO0134_no_template_stores_a_secret_in_the_open():
    for template in rolodex.ENTRY_TEMPLATES:
        for label, hidden in template.fields:
            assert hidden or not rolodex.is_sensitive_label(label), label


def test_ROLO0134_editing_an_entry_offers_no_template():
    entry = {"name": "Mail", "fields": [], "notes": "", "category": "", "tags": [], "expires": ""}
    assert rolodex.AddEditDialog(FakeMainWindow(), "Edit", "id", entry).template_row is None


# --- Restore through the real dialog (ROLO-0147) --------------------------------------------


@pytest.mark.parametrize("cancel", [False, True])
def test_ROLO0147_a_restore_from_the_open_dialog_replaces_the_vault(app, tmp_path, monkeypatch, cancel):
    """The dialog asked for a method libadwaita does not have, so every restore stopped at
    "Decrypting...". The unit test above supplied that method and passed."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    before = copy.deepcopy(win.vault)
    backup = tmp_path / "b.vault"
    vault, salt = rolodex.create_vault("backup-pw", str(backup))
    rolodex.add_entry(vault, "FromBackup", [])
    rolodex.save_vault(vault, "backup-pw", salt, str(backup))
    win.present()
    win._restore_path = str(backup)
    dlg = rolodex.RestorePasswordDialog(win)
    dlg.present(win)
    _let_it_open(dlg)
    done = []
    real = dlg._unlock_ok
    monkeypatch.setattr(dlg, "_unlock_ok", lambda *a: (real(*a), done.append(1)) and None)
    dlg.pw_entry.set_text("backup-pw")
    dlg._on_unlock()
    if cancel:
        dlg.force_close()
    assert _settle(lambda: done, seconds=30)
    if cancel:
        assert win.vault == before, "a cancelled restore must not land"
    else:
        assert [e["name"] for e in win.vault["entries"].values()] == ["FromBackup"]
        assert rolodex.load_vault_with_key("backup-pw", win.vault_path)[0]["entries"]
    win.destroy()


# --- Check a backup (ROLO-0136) ------------------------------------------------------------


def _check(monkeypatch, path, password=PW):
    win = FakeMainWindow()
    win._restore_path = str(path)
    dlg = rolodex.CheckBackupDialog(win)
    dlg.pw_entry.set_text(password)
    monkeypatch.setattr(rolodex.GLib, "idle_add", lambda fn, *a: fn(*a))
    dlg._try_unlock(password)
    return dlg


def test_ROLO0136_a_good_backup_is_reported_and_not_touched(app, tmp_path, monkeypatch):
    path = tmp_path / "b.vault"
    vault, salt = rolodex.create_vault(PW, str(path))
    for name, day in (("Mail", "2026-03-01"), ("Bank", "2026-05-09")):
        eid = rolodex.add_entry(vault, name, [])
        vault["entries"][eid]["modified"] = f"{day}T10:00:00+00:00"
    rolodex.save_vault(vault, PW, salt, str(path))
    before = path.read_bytes(), sorted(os.listdir(tmp_path))
    dlg = _check(monkeypatch, path)
    assert dlg.status.get_text() == ("This backup opens. It holds 2 entries.\n"
                                     "An entry in it was last edited on 2026-05-09.")
    assert not dlg.status.has_css_class("error") and dlg.pw_entry.get_text() == ""
    assert dlg.main_win.restored is None
    assert (path.read_bytes(), sorted(os.listdir(tmp_path))) == before


def test_ROLO0136_a_backup_that_cannot_be_restored_fails_the_check(app, tmp_path, monkeypatch):
    path = tmp_path / "b.vault"
    vault, salt = rolodex.create_vault(PW, str(path))
    assert _check(monkeypatch, path, "wrong").status.get_text() == "Wrong password for this backup."
    vault["version"] = rolodex.VAULT_VERSION + 1
    rolodex.save_vault(vault, PW, salt, str(path))
    dlg = _check(monkeypatch, path)
    assert "newer version of Tinbox" in dlg.status.get_text()
    assert dlg.status.has_css_class("error") and dlg._unlock_btn.get_sensitive()
    path.write_bytes(b"not a vault")
    assert _check(monkeypatch, path).status.has_css_class("error")


def test_ROLO0136_the_menu_checks_and_only_a_confirmed_restore_restores(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    asked = []

    class Chooser:
        def set_initial_folder(self, _folder):
            pass

        def open(self, _parent, _cancel, _done, dialog_class):
            asked.append(dialog_class)
    monkeypatch.setattr(rolodex, "make_file_dialog", lambda *_a, **_k: Chooser())
    win.lookup_action("check-backup").activate(None)
    win._on_restore_confirmed(None, "cancel")
    win._on_restore_confirmed(None, "restore")
    assert asked == [rolodex.CheckBackupDialog, rolodex.RestorePasswordDialog]


# --- Delete the imported file (ROLO-0137) --------------------------------------------------


def _import_first_of_two(app, tmp_path, monkeypatch, saves=True):
    """Import one of a file's two entries; returns (window, file, the question asked if any)."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    source = tmp_path / "passwords.csv"
    source.write_text("secret")
    asked = []
    monkeypatch.setattr(win, "_toast", lambda *_a: None)
    monkeypatch.setattr(win, "_confirm_destructive", lambda *a: asked.append(a))
    if not saves:
        monkeypatch.setattr(win, "_save", lambda: False)
    win._note_import_source(str(source))
    dlg = rolodex.ImportPreviewDialog(
        win, [{"name": n, "fields": [], "notes": ""} for n in ("New1", "New2")], str(source), 3)
    dlg.checks[1][0].set_active(False)
    dlg._on_import(None)
    return win, source, asked


def test_ROLO0137_an_import_offers_to_delete_its_file_and_asks_first(app, tmp_path, monkeypatch):
    win, source, [question] = _import_first_of_two(app, tmp_path, monkeypatch)
    _heading, body, action, _label, respond, *payload = question
    assert "passwords.csv" in body and "1 entry in it was not imported." in body
    assert "3 columns in it were not imported." in body
    respond(None, "cancel", *payload)
    assert source.exists()
    respond(None, action, *payload)
    assert not source.exists()


def test_ROLO0137_a_link_is_followed_to_the_file_with_the_passwords(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    source, link = tmp_path / "real.csv", tmp_path / "link.csv"
    source.write_text("secret")
    link.symlink_to(source)
    win._note_import_source(str(link))
    win._on_delete_imported(None, "delete", *win._import_source)
    assert not source.exists()


def test_ROLO0137_a_file_replaced_since_it_was_read_is_kept(app, tmp_path, monkeypatch):
    win, source, [question] = _import_first_of_two(app, tmp_path, monkeypatch)
    said = []
    monkeypatch.setattr(win, "_show_message", lambda *a: said.append(a))
    source.write_text("a newer export")
    question[4](None, "delete", *question[5:])
    assert source.exists()
    assert said == [("The File Was Not Deleted", "It has changed since it was imported.")]


def test_ROLO0137_skipped_columns_reach_the_preview(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    shown = []
    monkeypatch.setattr(rolodex.ImportPreviewDialog, "present", lambda self, _p: shown.append(self))
    dlg = rolodex.CsvMappingDialog(win, ["Name", "Password"], [["Mail", "pw"]], "/x.csv")
    dlg.combos[1].set_selected(rolodex.CSV_MAPPING_TARGETS.index("skip"))
    dlg._on_continue(None)
    assert shown[0].skipped_columns == 1


def test_ROLO0137_a_failed_save_keeps_the_only_copy_out_of_reach(app, tmp_path, monkeypatch):
    _win, source, asked = _import_first_of_two(app, tmp_path, monkeypatch, saves=False)
    assert asked == [] and source.exists()


def test_ROLO0137_a_file_that_cannot_be_deleted_is_reported(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    said = []
    monkeypatch.setattr(win, "_show_message", lambda *a: said.append(a))
    source = tmp_path / "a.csv"
    source.write_text("secret")
    win._note_import_source(str(source))

    def refuse(_path):
        raise PermissionError(13, "Permission denied")
    monkeypatch.setattr(rolodex.os, "remove", refuse)
    win._on_delete_imported(None, "delete", *win._import_source)
    assert said == [("The File Was Not Deleted", "Permission denied")]


# --- Security times in Preferences (ROLO-0130) --------------------------------------------


def _choices(row):
    model = row.get_model()
    return [model.get_string(i) for i in range(model.get_n_items())]


def _choose(row, label):
    row.set_selected(_choices(row).index(label))


def test_ROLO0130_durations_are_worded_and_zero_is_never():
    label = rolodex.duration_label
    assert [label(s) for s in (0, -5, 1, 20, 60, 90, 300)] == [
        "Never", "Never", "1 second", "20 seconds", "1 minute", "90 seconds", "5 minutes"]


def test_ROLO0130_a_chosen_lock_time_applies_at_once_and_is_remembered(app, tmp_path, monkeypatch,
                                                                       make_themes):
    win = _window_with(app, tmp_path, monkeypatch, [])
    locks = []
    monkeypatch.setattr(win, "_lock", lambda: locks.append(1))
    dlg = rolodex.PreferencesDialog(make_themes(), win)
    win._last_activity = GLib.get_monotonic_time() - 120 * 1_000_000
    old_timer = win._idle_source_id
    _choose(dlg.idle_row, "1 minute")
    assert rolodex.load_config()["idle_lock_seconds"] == 60
    assert win._idle_source_id not in (None, old_timer)
    assert win._idle_check() is True and not locks, "choosing a time counts as activity"
    win._last_activity -= 61 * 1_000_000
    win._idle_check()
    assert locks == [1]


def test_ROLO0130_never_stops_the_timer_and_the_sleep_lock_until_switched_back(
        app, tmp_path, monkeypatch, desktop, make_themes):
    win = _window_with(app, tmp_path, monkeypatch, [])
    dlg = rolodex.PreferencesDialog(make_themes(), win)
    _choose(dlg.idle_row, "Never")
    assert rolodex.load_config()["idle_lock_seconds"] == 0
    assert win._idle_source_id is None
    desktop(*LOGIN1, True)
    assert win.vault is not None
    _choose(dlg.idle_row, "5 minutes")
    assert win._idle_source_id is not None
    desktop(*LOGIN1, True)
    assert win.vault is None


def test_ROLO0130_a_chosen_clipboard_time_is_used_by_the_next_copy(app, tmp_path, monkeypatch,
                                                                   make_themes):
    win = _window_with(app, tmp_path, monkeypatch, [])
    dlg = rolodex.PreferencesDialog(make_themes(), win)
    said = []

    def copy():
        win._clipboard_pending_value = "pw"
        win._after_copy(True, "pw", "Password", said.append)

    _choose(dlg.clipboard_row, "1 minute")
    assert rolodex.load_config()["clipboard_clear_seconds"] == 60
    copy()
    assert "60s" in said[-1] and win._clipboard_timer_id
    win._cancel_clipboard_timer()
    _choose(dlg.clipboard_row, "Never")
    copy()
    assert said[-1] == "Copied Password" and not win._clipboard_timer_id
    win._clipboard_pending_value = None


def test_ROLO0130_a_hand_edited_time_is_offered_in_its_place_and_kept(app, tmp_path, monkeypatch,
                                                                      make_themes):
    (tmp_path / "conf").write_text('{"idle_lock_seconds": 90, "clipboard_clear_seconds": -1}')
    win = _window_with(app, tmp_path, monkeypatch, [])
    dlg = rolodex.PreferencesDialog(make_themes(), win)
    assert _choices(dlg.idle_row)[:3] == ["1 minute", "90 seconds", "2 minutes"]
    assert dlg.idle_row.get_selected_item().get_string() == "90 seconds"
    assert dlg.clipboard_row.get_selected_item().get_string() == "Never"
    assert _choices(dlg.clipboard_row).count("Never") == 1
    assert rolodex.load_config()["idle_lock_seconds"] == 90


def test_ROLO0130_a_time_that_cannot_be_saved_says_so(app, tmp_path, monkeypatch, make_themes):
    win = _window_with(app, tmp_path, monkeypatch, [])
    dlg = rolodex.PreferencesDialog(make_themes(), win)
    said = []
    monkeypatch.setattr(dlg, "add_toast", lambda toast: said.append(toast.get_title()))
    monkeypatch.setattr(rolodex, "save_config", lambda *_a: False)
    _choose(dlg.idle_row, "1 minute")
    assert said == ["Could not save this setting. It applies until Tinbox locks."]
    assert win.idle_lock_seconds == 60


# --- Text size in Preferences (ROLO-0129) -------------------------------------------------


def _dpi():
    from gi.repository import Gtk
    return Gtk.Settings.get_default().get_property("gtk-xft-dpi")


def test_ROLO0129_a_chosen_text_size_applies_at_once_and_is_remembered(make_themes):
    tm = make_themes()
    desktop = _dpi()
    dlg = rolodex.PreferencesDialog(tm, PreferencesWin())
    assert _choices(dlg.text_size_row)[dlg.text_size_row.get_selected()] == "100%"
    for label, size in (("150%", 150), ("200%", 200)):  # the second must not build on the first
        _choose(dlg.text_size_row, label)
        assert _dpi() == round(desktop * size / 100)
        assert rolodex.load_config()[rolodex.TEXT_SIZE_KEY] == size
    _choose(dlg.text_size_row, "100%")
    assert _dpi() == desktop


def test_ROLO0129_the_saved_text_size_is_used_at_the_next_start(make_themes):
    desktop = _dpi()
    tm = make_themes(text_size=125)
    assert _dpi() == round(desktop * 1.25)
    dlg = rolodex.PreferencesDialog(tm, PreferencesWin())
    assert _choices(dlg.text_size_row)[dlg.text_size_row.get_selected()] == "125%"


@pytest.mark.parametrize("bad", ["huge", 0, 9999, None, [125]])
def test_ROLO0129_a_hand_edited_bad_text_size_falls_back(make_themes, bad):
    assert make_themes(text_size=bad).text_size == 100


def _settle(done, seconds=20.0):
    """Run the main loop until done() or the time is up; returns done()'s last answer. The limit
    is long because a busy machine can take seconds to draw a window; a pass never waits it out."""
    ctx = GLib.MainContext.default()
    end = time.monotonic() + seconds
    while not done() and time.monotonic() < end:
        ctx.iteration(False)
    return done()


def _let_it_open(dlg):
    """Give the dialog a moment on screen, as a person does: libadwaita 1.5 ignores a close that
    comes before its opening has begun to show."""
    assert _settle(lambda: dlg.get_child().get_width() > 0)
    _settle(lambda: False, seconds=0.2)


def _narrow_window(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    win.set_default_size(375, 700)
    win.present()
    return win


@pytest.mark.parametrize("size", [100, 200])
def test_ROLO0129_every_dialog_fits_a_narrow_window(app, tmp_path, monkeypatch, make_themes, size):
    """A dialog that needs more width than the window is cut off at its edge, buttons included.
    The Edit dialog's Save was out of reach this way at normal text size."""
    from gi.repository import Gtk
    themes = make_themes(text_size=size)
    win = _narrow_window(app, tmp_path, monkeypatch)
    eid = rolodex.add_entry(win.vault, "Mail", [
        {"label": "Password", "value": "x" * 60, "sensitive": True}], notes="n")
    rolodex.update_entry(win.vault, eid, notes="changed")
    entry = win.vault["entries"][eid]
    row = ["Mail", "sam@example.com", "pw"]
    dialogs = {
        "edit": lambda: rolodex.AddEditDialog(win, "Edit", eid, entry),
        "add": lambda: rolodex.AddEditDialog(win, "Add"),
        "import": lambda: rolodex.ImportPreviewDialog(win, [dict(entry)], "/x/a.csv"),
        "csv": lambda: rolodex.CsvMappingDialog(win, ["Service", "user", "password"], [row], "a"),
        "password": lambda: rolodex.ChangePasswordDialog(win),
        "export password": lambda: rolodex.ExportPasswordDialog(win),
        "ask again": lambda: rolodex.AskAgainDialog(win, lambda: None),
        "restore": lambda: rolodex.RestorePasswordDialog(win),
        "check backup": lambda: rolodex.CheckBackupDialog(win),
        "categories": lambda: rolodex.ManageCategoriesDialog(win),
        "large type": lambda: rolodex.LargeTypeDialog("Password", "a1#" * 40),
        "bin": lambda: rolodex.RecycleBinDialog(win),
        "history": lambda: rolodex.HistoryDialog(win, eid),
        "health": lambda: rolodex.PasswordHealthDialog(win),
        "shortcuts": rolodex.ShortcutsDialog,
        "preferences": lambda: rolodex.PreferencesDialog(themes, PreferencesWin()),
    }

    def needed(child):
        return child.measure(Gtk.Orientation.HORIZONTAL, -1)[0]
    too_wide = {}
    for name, build in dialogs.items():
        dlg = build()
        dlg.present(win)
        child = dlg.get_child()
        if hasattr(dlg, "status"):  # an error line must not widen the dialog either
            dlg.status.set_text("Incorrect current password, or some other long message.")
            dlg.status.set_visible(True)
        if not _settle(lambda c=child: c.get_width() > 0 and needed(c) <= win.get_width()):
            too_wide[name] = (needed(child), win.get_width())
        dlg.force_close()
    win.destroy()
    assert too_wide == {}


def test_ROLO0129_a_long_value_leaves_the_copy_button_in_a_narrow_window(app, tmp_path,
                                                                         monkeypatch, make_themes):
    from gi.repository import Gtk
    make_themes(text_size=200)
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = rolodex.add_entry(win.vault, "Shop", [
        {"label": "URL", "value": "https://example.com/" + "a" * 200, "sensitive": False},
        {"label": "TOTP", "value": "JBSWY3DPEHPK3PXP", "sensitive": True}], notes="n" * 200)
    rolodex.update_entry(win.vault, eid, name="S" * 200)
    win._show_detail(eid)
    assert win._totp_widgets, "the live code is the widest row, so it must be here"
    assert win.detail_box.measure(Gtk.Orientation.HORIZONTAL, -1)[0] <= 360


def test_ROLO0129_a_password_dialog_is_as_tall_as_its_content(app, tmp_path, monkeypatch):
    from gi.repository import Gtk
    win = _window_with(app, tmp_path, monkeypatch, [])
    win.set_default_size(800, 800)
    win.present()
    dlg = rolodex.ChangePasswordDialog(win)
    dlg.present(win)
    scroll = dlg.status.get_ancestor(Gtk.ScrolledWindow)
    assert scroll is not None
    bar = scroll.get_vadjustment()
    assert _settle(lambda: bar.get_page_size() > 0 and bar.get_upper() <= bar.get_page_size())
    before = bar.get_upper()
    dlg.current_pw.set_text("wrong")
    dlg._on_save(None)  # shows an error line
    assert _settle(lambda: bar.get_upper() > before)
    assert _settle(lambda: bar.get_upper() <= bar.get_page_size()), "the error line needs scrolling"
    win.destroy()


def test_ROLO0129_a_chosen_value_is_shown_whole_in_a_narrow_window(app, tmp_path, monkeypatch,
                                                                   make_themes):
    win = _narrow_window(app, tmp_path, monkeypatch)
    dlg = rolodex.PreferencesDialog(make_themes(), PreferencesWin())
    dlg.present(win)
    rows = {dlg.theme_row: "Automatic", dlg.accent_row: "Follow desktop",
            dlg.text_size_row: "100%", dlg.idle_row: "5 minutes", dlg.clipboard_row: "20 seconds"}

    def value(row):
        return next(lb for lb in _labels(row) if lb.get_text() == rows[row])
    assert _settle(lambda: all(value(r).get_width() > 0 for r in rows))
    cut = [rows[r] for r in rows if value(r).get_layout().is_ellipsized()]
    win.destroy()
    assert cut == []


def test_ROLO0129_large_text_in_a_narrow_dialog_leaves_the_header_to_the_main_button(
        app, tmp_path, monkeypatch, make_themes):
    """Cancel, the title and the main button were drawn over each other. The close button, which
    does what Cancel does, stays."""
    make_themes(text_size=200)
    win = _narrow_window(app, tmp_path, monkeypatch)
    dlg = rolodex.ChangePasswordDialog(win)
    dlg.present(win)

    def shown():
        return {lb.get_text() for lb in _labels(dlg) if lb.get_mapped()}
    assert _settle(lambda: "Change" in shown() and "Cancel" not in shown())
    assert "Change Master Password" not in shown()
    win.set_default_size(1000, 700)
    assert _settle(lambda: {"Cancel", "Change Master Password"} <= shown())
    win.destroy()


# --- The restore dialog around a restore (ROLO-0147) ---------------------------------------


@pytest.mark.parametrize("dialog", [rolodex.RestorePasswordDialog, rolodex.CheckBackupDialog])
def test_ROLO0147_enter_starts_one_try(monkeypatch, dialog):
    dlg = dialog(FakeMainWindow())
    tries = []
    monkeypatch.setattr(dlg, "_try_unlock", tries.append)
    dlg.pw_entry.set_text("pw")
    dlg.pw_entry.emit("entry-activated")
    dlg.pw_entry.emit("entry-activated")
    assert _settle(lambda: tries) and tries == ["pw"]


def test_ROLO0147_a_refused_backup_says_why(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    before = copy.deepcopy(win.vault)
    dlg = rolodex.RestorePasswordDialog(win)
    dlg._unlock_btn.set_sensitive(False)
    dlg._closed = False
    dlg._unlock_ok({"version": rolodex.VAULT_VERSION + 1, "entries": {}}, b"s", "pw", b"k")
    assert dlg.status.get_visible() and "newer version" in dlg.status.get_text()
    assert dlg._unlock_btn.get_sensitive() and win.vault == before


def test_ROLO0147_a_restore_clears_the_old_entry_from_the_pane(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    win._show_detail(_listed(win)[0])
    assert win.detail_box.get_first_child() is not None
    vault, salt, key = rolodex.create_vault_with_key("backup-pw", str(tmp_path / "b.vault"))
    win._finish_restore(vault, salt, "backup-pw", key)
    assert win.detail_box.get_first_child() is None


# --- Never the wrong password (ROLO-0148) ---------------------------------------------------


def test_ROLO0148_copy_secret_leaves_an_entry_hidden_by_a_search_alone(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = rolodex.add_entry(win.vault, "Gmail", [
        {"label": "Password", "value": "", "sensitive": True},
        {"label": "API key", "value": "k-1", "sensitive": True}])
    copied = []
    monkeypatch.setattr(win, "_copy_value", lambda value, label, toast=None: copied.append(value))
    win._refresh_list(select_id=eid)
    win._show_detail(eid)
    win._copy_secret()
    assert copied == ["k-1"], "an empty field must not be copied"
    win.search_entry.set_text("Steam")
    win._refresh_list()
    win._copy_secret()
    assert copied == ["k-1"]


def test_ROLO0148_large_type_does_not_mirror_brackets():
    from gi.repository import Gtk
    before = Gtk.Widget.get_default_direction()
    Gtk.Widget.set_default_direction(Gtk.TextDirection.RTL)
    try:
        cell = rolodex.LargeTypeDialog._cell("(", "1")
        assert cell.get_first_child().get_direction() == Gtk.TextDirection.LTR
    finally:
        Gtk.Widget.set_default_direction(before)


# --- Installing an update (ROLO-0149) -------------------------------------------------------


def test_ROLO0149_an_update_waits_for_an_open_editor(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    win.present()
    installed = []
    monkeypatch.setattr(rolodex, "apply_update", lambda *a, **k: installed.append(1))
    dlg = rolodex.AddEditDialog(win, "Add")
    dlg.present(win)
    staged = rolodex.StagedUpdate(str(tmp_path / "staged"), "")
    win._install_update(staged)
    assert not _settle(lambda: installed, seconds=1.5)
    dlg.force_close()
    assert _settle(lambda: installed, seconds=10)
    win.destroy()


def test_ROLO0149_an_update_wipes_a_copied_secret_before_the_restart(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    wiped = []
    monkeypatch.setattr(rolodex, "clear_clipboard_if_unchanged",
                        lambda value: (time.sleep(0.2), wiped.append(value)))
    win._clipboard_pending_value = "s3cret"
    win._wipe_secrets_for_update()
    assert wiped == ["s3cret"], "the process exits as soon as this returns"


# --- Locking and wiping (ROLO-0152) ---------------------------------------------------------


def test_ROLO0152_a_still_pointer_is_not_activity(app, tmp_path, monkeypatch):
    from gi.repository import Gtk
    win = _window_with(app, tmp_path, monkeypatch, [])
    motion = next(c for c in list(win.observe_controllers())
                  if isinstance(c, Gtk.EventControllerMotion))
    motion.emit("motion", 5.0, 5.0)
    win._last_activity = 0
    motion.emit("motion", 5.0, 5.0)
    assert win._last_activity == 0
    motion.emit("motion", 6.0, 5.0)
    assert win._last_activity > 0


def test_ROLO0152_a_value_copied_twice_leaves_one_timer(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    armed, removed = [], []
    monkeypatch.setattr(rolodex.GLib, "timeout_add_seconds",
                        lambda *a: armed.append(len(armed) + 1) or armed[-1])
    monkeypatch.setattr(rolodex.GLib, "source_remove", removed.append)
    win.clipboard_clear_seconds = 30
    win._clipboard_timer_id = 0
    win._clipboard_pending_value = "pw"
    win._after_copy(True, "pw", "Password")
    win._after_copy(True, "pw", "Password")
    assert armed == [1, 2] and removed == [1]
    win._clipboard_timer_id = 0


def test_ROLO0152_a_lock_empties_an_open_editor(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: None)
    win.present()
    dlg = rolodex.AddEditDialog(win, "Edit", entry={
        "name": "Bank", "category": "", "notes": "n0te", "expires": "",
        "fields": [{"label": "Password", "value": "s3cret", "sensitive": True}]}, entry_id="x")
    dlg.present(win)
    row = dlg._get_field_rows()[0]
    win._lock()
    assert _settle(lambda: row.value_entry.get_text() == "")
    buf = dlg.notes_view.get_buffer()
    assert buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False) == ""
    assert "s3cret" not in repr(dlg._initial_snapshot)


def test_ROLO0152_closing_the_category_window_drops_its_undo(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    dlg = rolodex.ManageCategoriesDialog(win)
    toast = rolodex.show_undo_toast(dlg._toast_overlay, "x", lambda: None)
    dlg._last_undo_toast = toast
    dlg.emit("closed")
    assert dlg._last_undo_toast is None


# --- Data an edit must not lose (ROLO-0153) -------------------------------------------------


def _saved_after_opening(entry, categories=()):
    win = FakeMainWindow({"version": 3, "categories": list(categories), "entries": {"id1": entry}})
    dlg = rolodex.AddEditDialog(win, "Edit", entry=entry, entry_id="id1")
    dlg.name_entry.set_text("Renamed")
    dlg._on_save(None)
    return win.edited


def test_ROLO0153_a_long_value_survives_an_edit():
    value = "x" * 70000 + "END"
    saved = _saved_after_opening({"name": "Key", "category": "", "notes": "", "expires": "",
                                  "fields": [{"label": "Key", "value": value, "sensitive": True}]})
    assert saved[2][0]["value"] == value


def test_ROLO0153_a_category_named_like_the_placeholder_is_kept():
    saved = _saved_after_opening({"name": "A", "category": "(None)", "notes": "", "expires": "",
                                  "fields": []}, ["(None)", "Work"])
    assert saved[4] == "(None)"


# --- Old rows are freed (ROLO-0157) ---------------------------------------------------------


@pytest.mark.parametrize("empty", ["_refresh_list", "_lock"])
def test_ROLO0157_old_rows_do_not_stay_in_memory(app, tmp_path, monkeypatch, empty):
    import gc
    import weakref
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: None)
    win.present()
    _settle(lambda: False, seconds=1)  # until the window is drawn it holds a row itself
    refs = [weakref.ref(row) for row in list(win.listbox)]
    assert len(refs) >= 3
    getattr(win, empty)()

    def freed():
        gc.collect()
        return not any(ref() for ref in refs)
    assert _settle(freed, seconds=5)


def test_ROLO0157_a_failed_save_never_says_it_worked(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    said = []
    monkeypatch.setattr(win, "_toast", said.append)
    monkeypatch.setattr(win, "_toast_undo", lambda message, *_a: said.append(message))
    monkeypatch.setattr(win, "_save", lambda: False)
    eid = next(iter(win.vault["entries"]))
    win._finish_add("New", [], "")
    win._finish_edit(eid, "Steam", [], "")
    win._duplicate(eid)
    win._bulk_move_to([eid], "Games")
    win._on_delete_response(None, "delete", eid)
    win._undo_delete(win.vault, [eid])
    win._on_bulk_delete_response(None, "delete", [eid])
    assert said == []


def test_ROLO0157_a_move_to_the_same_category_is_no_edit(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    eid = next(i for i, e in win.vault["entries"].items() if e["category"] == "Games")
    win.vault["entries"][eid]["modified"] = "2020-01-01T00:00:00+00:00"
    assert win._move_entries_to_category([eid], "Games") == 0
    assert win.vault["entries"][eid]["modified"] == "2020-01-01T00:00:00+00:00"


def test_ROLO0157_a_place_with_no_local_path_is_said(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    shown = []
    monkeypatch.setattr(win, "_show_message", lambda heading, _body: shown.append(heading))

    class Chooser:
        def save_finish(self, _result):
            return Gio.File.new_for_uri("mtp://phone/backup.vault")
        open_finish = save_finish
    win._on_backup_file_chosen(Chooser(), None)
    win._on_backup_chosen(Chooser(), None, rolodex.CheckBackupDialog)
    assert win._export_path(Chooser(), None) is None
    assert shown == ["Choose Another Folder"] * 3


def test_ROLO0157_a_long_category_name_does_not_widen_the_list():
    from gi.repository import Gtk
    row = rolodex.CategoryHeaderRow("Household and insurance paperwork " * 4, 3, False)
    assert row.measure(Gtk.Orientation.HORIZONTAL, -1)[0] < 200


def test_ROLO0157_a_window_that_fails_to_open_is_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(rolodex, "CONFIG_FILE", str(tmp_path / "conf"))
    app = rolodex.RolodexApp()
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)  # only a registered app keeps a list of its windows
    path = str(tmp_path / "v.vault")
    vault, salt, key = rolodex.create_vault_with_key(PW, path)

    def broken(self):
        raise RuntimeError("no signals")
    monkeypatch.setattr(rolodex.MainWindow, "_watch_lock_signals", broken)
    dlg = rolodex.UnlockDialog(app, path, is_new=False)
    dlg._unlock_ok(vault, salt, PW, key)
    assert "no signals" in dlg.status.get_text()
    assert [w for w in app.get_windows() if isinstance(w, rolodex.MainWindow)] == []


@pytest.mark.parametrize("vault, offered", [
    ({"version": 3, "categories": [], "entries": {}, "trash": 5}, True),
    ({"version": 99, "categories": [], "entries": {}, "trash": {}}, False)])
def test_ROLO0157_a_vault_with_bad_contents_offers_a_way_out(app, tmp_path, vault, offered):
    path = str(tmp_path / "v.vault")
    rolodex.create_vault_with_key(PW, path)
    dlg = rolodex.UnlockDialog(app, path, is_new=False)
    dlg._unlock_ok(vault, b"s" * 16, PW, b"k")
    assert dlg.recover_box.get_visible() is offered


# --- Low findings of the code review (ROLO-0158) -------------------------------------------


def test_ROLO0158_a_change_during_the_backup_copy_is_not_overwritten(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])

    def slow_backup(path):
        with open(path, "ab") as fp:
            fp.write(b"synced")
    monkeypatch.setattr(rolodex, "auto_backup", slow_backup)
    with pytest.raises(rolodex.VaultChangedError):
        win._write_vault(win.vault, win._key, win.salt, backup_first=True)
    with open(win.vault_path, "rb") as fp:
        assert fp.read().endswith(b"synced")


def test_ROLO0158_overwrite_on_a_lost_drive_says_so(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    said = []
    monkeypatch.setattr(win, "_show_message", lambda title, _body: said.append(title))

    def lost(_path):
        raise OSError("gone")
    monkeypatch.setattr(rolodex, "vault_fingerprint", lost)
    win._on_changed_vault_response(None, "overwrite")
    assert said == ["Could Not Save"]


def test_ROLO0158_the_open_vault_is_not_a_place_to_write_to(app, tmp_path, monkeypatch):
    from gi.repository import Gio
    win = _window_with(app, tmp_path, monkeypatch, [])
    said = []
    monkeypatch.setattr(win, "_show_message", lambda title, _body: said.append(title))
    assert win._path_to_write(Gio.File.new_for_path(win.vault_path)) is None
    other = str(tmp_path / "other")
    assert win._path_to_write(Gio.File.new_for_path(other)) == other
    assert said == ["Choose Another File"]


def test_ROLO0158_the_unlock_screen_waits_for_the_password_check(app, tmp_path):
    from gi.repository import Gdk, Gtk
    dlg = rolodex.UnlockDialog(app, str(tmp_path / "v.vault"), is_new=True)
    dlg.btn.set_sensitive(False)
    assert not dlg.recover_box.get_sensitive()
    dlg.btn.set_sensitive(True)
    assert dlg.recover_box.get_sensitive()
    dlg.get_focus = lambda: Gtk.Button()
    assert dlg._on_key_pressed(None, Gdk.KEY_Return, 0, 0) is False


def test_ROLO0158_a_password_change_clears_the_boxes(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    changed = []
    monkeypatch.setattr(win, "_finish_change_password", changed.append)
    dlg = rolodex.ChangePasswordDialog(win)
    dlg.current_pw.set_text(PW)
    dlg.new_pw.set_text("another long one")
    dlg.confirm_pw.set_text("another long one")
    dlg._on_save(None)
    assert changed == ["another long one"]
    assert [r.get_text() for r in (dlg.current_pw, dlg.new_pw, dlg.confirm_pw)] == ["", "", ""]


def test_ROLO0158_notes_are_kept_as_typed(app):
    win = FakeMainWindow()
    dlg = rolodex.AddEditDialog(win, "Add Entry")
    dlg.name_entry.set_text("A")
    dlg.notes_view.get_buffer().set_text("  indented\n")
    dlg._on_save(None)
    assert win.added[2] == "  indented\n"


def test_ROLO0158_hide_turned_off_by_hand_stays_off(app):
    entry = {"name": "A", "category": "", "notes": "", "expires": "", "tags": [],
             "fields": [{"label": "Password hint", "value": "the dog", "sensitive": False}]}
    dlg = rolodex.AddEditDialog(FakeMainWindow(), "Edit", entry_id="id1", entry=entry)
    row = dlg._get_field_rows()[-1]
    row.label_entry.set_text("Password hint 2")
    assert not row.sens_check.get_active()


def test_ROLO0158_a_folded_category_keeps_the_focus(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    win.present()
    row = next(r for r in win.listbox if isinstance(r, rolodex.CategoryHeaderRow))
    win._on_row_activated(win.listbox, row)
    focus = win.get_focus()
    assert isinstance(focus, rolodex.CategoryHeaderRow) and focus.category_name == "Games"
    win.destroy()


def test_ROLO0158_the_newest_deletion_is_first_across_time_zones(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    fields = {"fields": [], "notes": "", "category": ""}
    win.vault["trash"] = {
        "a": {**fields, "name": "Older", "deleted": "2026-10-25T02:50:00+02:00"},
        "b": {**fields, "name": "Newer", "deleted": "2026-10-25T02:10:00+01:00"}}
    rows = list(rolodex.RecycleBinDialog(win).box.get_first_child())
    assert [r.get_title() for r in rows] == ["Newer", "Older"]


def test_ROLO0158_a_stamp_that_is_not_text_does_not_blank_the_entry(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = next(iter(win.vault["entries"]))
    win.vault["entries"][eid].update(created=None, modified=5)
    win._show_detail(eid)
    assert win.detail_stack.get_visible_child_name() == "detail"


def test_ROLO0135_the_sheet_is_saved_and_opened_and_holds_no_secret(app, tmp_path, monkeypatch):
    from gi.repository import Gio
    win = _window_with(app, tmp_path, monkeypatch, [])
    rolodex.add_entry(win.vault, "Secret bank", [
        {"label": "Password", "value": "hunter-two", "sensitive": True}])
    opened = []
    monkeypatch.setattr(win, "_open_url", lambda url, _failed: opened.append(url))
    target = tmp_path / "my sheet.html"

    class Chooser:
        def save_finish(self, _result):
            return Gio.File.new_for_path(str(target))
    win._on_emergency_sheet_file_chosen(Chooser(), None)
    page = target.read_text(encoding="utf-8")
    assert win.vault_path in page
    assert not any(secret in page for secret in (PW, "Secret bank", "hunter-two", "Steam"))
    assert opened == [target.as_uri()]
    assert win.lookup_action("emergency-sheet") is not None


# --- Asking for the master password again (ROLO-0123) ---------------------------------------


def _asking_window(app, tmp_path, monkeypatch):
    """A window that asks again, on an entry with a password, unlocked long ago."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = rolodex.add_entry(win.vault, "Bank", [
        {"label": "Password", "value": "hunter-two", "sensitive": True},
        {"label": "Username", "value": "sam", "sensitive": False}])
    win._refresh_list(select_id=eid)
    win.ask_again = True
    win._password_typed_at -= 1000
    asked, copied = [], []
    monkeypatch.setattr(rolodex.AskAgainDialog, "present", lambda self, _win: asked.append(self))
    monkeypatch.setattr(win, "_copy_value", lambda value, _label: copied.append(value))
    return win, eid, asked, copied


def test_ROLO0123_every_way_to_a_hidden_value_asks_first(app, tmp_path, monkeypatch):
    win, eid, asked, copied = _asking_window(app, tmp_path, monkeypatch)
    opened = []
    for name in ("AddEditDialog", "HistoryDialog", "LargeTypeDialog"):
        monkeypatch.setattr(getattr(rolodex, name), "present",
                            lambda self, _win: opened.append(self))
    monkeypatch.setattr(win, "_confirm_destructive", lambda *args: opened.append(args))
    ways = [
        lambda: win._on_toggle_reveal(None, eid), lambda: win._on_edit(None, eid),
        lambda: win._on_history(None, eid), win._on_export, win._on_export_csv, win._copy_secret,
        lambda: win._make_copy_handler("hunter-two", "Password", True)(None),
        lambda: win._large_type_button("Password", "hunter-two", hidden=True).emit("clicked")]
    for number, way in enumerate(ways, 1):
        way()
        assert len(asked) == number
    assert not win._revealed and not opened and not copied
    win._copy_username()
    assert copied == ["sam"] and len(asked) == len(ways), "nothing hidden, so not asked"


def test_ROLO0123_the_right_password_goes_on_once_and_counts_for_a_while(app, tmp_path,
                                                                         monkeypatch):
    win, _eid, asked, copied = _asking_window(app, tmp_path, monkeypatch)
    win._copy_secret()
    dlg = asked[0]
    dlg.pw_entry.set_text("wrong")
    dlg._on_continue()
    assert copied == [] and dlg.status.get_visible()
    dlg.pw_entry.set_text(PW)
    dlg._on_continue()
    assert copied == ["hunter-two"]
    win._copy_secret()
    assert copied == ["hunter-two"] * 2 and len(asked) == 1
    win._password_typed_at -= rolodex.ASK_AGAIN_AFTER_SECONDS
    win._copy_secret()
    assert len(asked) == 2


def test_ROLO0123_turning_it_off_asks_and_it_is_remembered(app, tmp_path, monkeypatch, make_themes):
    win, _eid, asked, _copied = _asking_window(app, tmp_path, monkeypatch)
    dlg = rolodex.PreferencesDialog(make_themes(), win)
    dlg.ask_row.set_active(False)
    assert win.ask_again and dlg.ask_row.get_active() and len(asked) == 1
    asked[0].pw_entry.set_text(PW)
    asked[0]._on_continue()
    assert not win.ask_again and not dlg.ask_row.get_active()
    assert rolodex.load_config()[rolodex.ASK_AGAIN_KEY] is False
    dlg.ask_row.set_active(True)
    assert win.ask_again and rolodex.load_config()[rolodex.ASK_AGAIN_KEY] is True


def test_ROLO0123_the_editor_opens_once_the_password_is_typed(app, tmp_path, monkeypatch):
    # On a real window: the editor is presented while the password dialog is closing.
    win = _window_with(app, tmp_path, monkeypatch, [])
    win.ask_again = True
    win._password_typed_at -= 1000
    win.present()
    win._on_edit(None, next(iter(win.vault["entries"])))
    asking = win.get_visible_dialog()
    assert isinstance(asking, rolodex.AskAgainDialog)
    _let_it_open(asking)
    asking.pw_entry.set_text(PW)
    asking.pw_entry.emit("entry-activated")
    assert _settle(lambda: isinstance(win.get_visible_dialog(), rolodex.AddEditDialog))
    assert asking.pw_entry.get_text() == ""
    win.destroy()


# --- Exporting to a file with its own password (ROLO-0122) ----------------------------------


def test_ROLO0122_the_export_opens_with_its_own_password_only(app, tmp_path, monkeypatch):
    from cryptography.fernet import InvalidToken
    from gi.repository import Gio
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    eid = next(iter(win.vault["entries"]))
    rolodex.update_entry(win.vault, eid, notes="now")
    gone = rolodex.add_entry(win.vault, "Deleted one", [])
    rolodex.trash_entries(win.vault, [gone])
    assert win.vault["entries"][eid]["history"] and win.vault["trash"]
    before = dict(win.vault["entries"])
    said = []
    monkeypatch.setattr(win, "_toast", said.append)
    target = tmp_path / "out.vault"

    class Chooser:
        def save_finish(self, _result):
            return Gio.File.new_for_path(str(target))
    win._on_export_vault_file_chosen(Chooser(), None, "a password for it")
    assert _settle(lambda: said)
    out, _salt = rolodex.load_vault("a password for it", str(target))
    rolodex.migrate_vault(out)
    assert out["entries"][eid]["notes"] == "now" and out["entries"][eid]["history"] == []
    assert out["entries"].keys() == before.keys() and out["trash"] == {}
    if os.name == "posix":
        assert os.stat(target).st_mode & 0o777 == 0o600
    assert win.vault["entries"][eid]["history"], "the open vault keeps its own"
    with pytest.raises(InvalidToken):
        rolodex.load_vault(PW, str(target))


def test_ROLO0122_the_password_is_checked_before_a_file_is_chosen(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    chosen = []
    monkeypatch.setattr(win, "_choose_export_vault_file", chosen.append)
    dlg = rolodex.ExportPasswordDialog(win)
    for first, second in (("short", "short"), ("long enough password", "another one")):
        dlg.pw_entry.set_text(first)
        dlg.confirm_entry.set_text(second)
        dlg._on_continue()
        assert dlg.status.get_visible() and not chosen
    dlg.confirm_entry.set_text("long enough password")
    dlg._on_continue()
    dlg._on_continue()
    assert chosen == ["long enough password"] and dlg.pw_entry.get_text() == ""
    # Asked for the master password first, where that is wanted.
    asked = []
    monkeypatch.setattr(rolodex.AskAgainDialog, "present", lambda self, _win: asked.append(self))
    win.ask_again = True
    win._password_typed_at -= 1000
    win._on_export_vault()
    assert len(asked) == 1


# --- Findings of the review of tonight's code (ROLO-0158) -----------------------------------


def test_ROLO0123_search_does_not_look_at_hidden_values(app, tmp_path, monkeypatch):
    win, eid, _asked, _copied = _asking_window(app, tmp_path, monkeypatch)
    win.search_entry.set_text("hunter")
    win._refresh_list()
    assert _listed(win) == []
    win.search_entry.set_text("sam")
    win._refresh_list()
    assert _listed(win) == [eid]
    win.ask_again = False
    win.search_entry.set_text("hunter")
    win._refresh_list()
    assert _listed(win) == [eid]


def test_ROLO0123_a_cancelled_question_drops_the_secret(app, tmp_path, monkeypatch):
    win, _eid, asked, _copied = _asking_window(app, tmp_path, monkeypatch)
    win._copy_secret()
    asked[0].emit("closed")
    assert asked[0]._action is None


def test_ROLO0158_typed_passwords_are_wiped_when_the_dialog_closes(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    win._restore_path = "/nonexistent"
    change, restore = rolodex.ChangePasswordDialog(win), rolodex.RestorePasswordDialog(win)
    for dlg, row in ((change, change.current_pw), (restore, restore.pw_entry)):
        row.set_text(PW)
        dlg.emit("closed")
        assert row.get_text() == ""


def test_ROLO0158_a_save_that_landed_is_not_called_failed(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    real_save, real_print, written = rolodex.save_vault_with_key, rolodex.vault_fingerprint, []

    def save(*args):
        real_save(*args)
        written.append(1)

    def fingerprint(path):
        if written:
            raise OSError("the drive went away")
        return real_print(path)
    monkeypatch.setattr(rolodex, "save_vault_with_key", save)
    monkeypatch.setattr(rolodex, "vault_fingerprint", fingerprint)
    assert win._save()
    monkeypatch.setattr(rolodex, "vault_fingerprint", real_print)
    with pytest.raises(rolodex.VaultChangedError):
        win._write_vault(win.vault, win._key, win.salt)


def test_ROLO0158_a_row_whose_menu_was_opened_is_freed(app, tmp_path, monkeypatch):
    import gc
    import weakref
    win = _window_with(app, tmp_path, monkeypatch, ["Games", "Work"])
    win.present()
    row = next(r for r in win.listbox if isinstance(r, rolodex.EntryRow))
    menu = win._category_menu(row, "", lambda _c: None, actions=[("x", lambda _e: None)])
    menu.emit("closed")
    ref = weakref.ref(row)
    del row, menu
    win._refresh_list()

    def freed():
        gc.collect()
        return ref() is None
    assert _settle(freed)
    win.destroy()


def test_ROLO0158_pin_and_category_do_not_claim_a_failed_save(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    said = []
    monkeypatch.setattr(win, "_toast", said.append)
    monkeypatch.setattr(rolodex, "show_undo_toast", lambda *args: said.append(args))
    monkeypatch.setattr(win, "_save", lambda: False)
    win._toggle_pin(next(iter(win.vault["entries"])))
    rolodex.ManageCategoriesDialog(win)._finish_delete_category("Games")
    assert said == []


def test_ROLO0158_closing_the_category_dialog_dismisses_its_undo(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, ["Games"])
    dlg = rolodex.ManageCategoriesDialog(win)
    dlg._finish_delete_category("Games")
    dismissed = []
    dlg._last_undo_toast.connect("dismissed", dismissed.append)
    dlg.emit("closed")
    assert dismissed and dlg._undo_toasts == []


def test_ROLO0149_an_update_waits_for_a_file_window_and_an_export(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    installed, shown = [], []
    monkeypatch.setattr(rolodex, "apply_update", lambda *a, **k: installed.append(a))
    staged = types.SimpleNamespace(path=str(tmp_path / "staged"))
    win._pick_file(lambda _parent, _cancel, done, *data: shown.append((done, data)),
                   lambda *args: shown.append(args), "extra")
    win._install_update(staged)
    assert installed == []
    done, data = shown.pop()
    done("chooser", "result", *data)
    assert shown == [("chooser", "result", "extra")]
    rolodex.GLib.source_remove(win._staged_update_id)
    win._install_update(staged)
    assert len(installed) == 1


def test_ROLO0155_closing_deletes_an_update_that_waits(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    path = tmp_path / "staged"
    path.write_bytes(b"x")
    win._file_work = 1
    win._install_update(types.SimpleNamespace(path=str(path)))
    assert path.exists()
    win._cancel_pending_update()
    assert not path.exists()


def test_ROLO0160_health_offers_to_hide_visible_passwords(app, tmp_path, monkeypatch):
    from gi.repository import Gtk
    win = _window_with(app, tmp_path, monkeypatch, [])
    win._finish_add("Banco", [{"label": "Contraseña", "value": "hunter2", "sensitive": False},
                              {"label": "Usuario", "value": "sam", "sensitive": False}], "")
    eid = next(e for e, v in win.vault["entries"].items() if v["name"] == "Banco")
    win._show_detail(eid)
    win._current_entry_id = eid
    assert "hunter2" in [lb.get_text() for lb in _labels(win.detail_box)]
    dialog = rolodex.PasswordHealthDialog(win)
    button = next(b for b in _walk(dialog.get_child()) if isinstance(b, Gtk.Button)
                  and b.get_label() == "Hide them")
    assert "Contraseña" in [lb.get_text() for lb in _labels(dialog.get_child())]
    button.emit("clicked")
    assert [f["sensitive"] for f in win.vault["entries"][eid]["fields"]] == [True, False]
    assert "hunter2" not in [lb.get_text() for lb in _labels(win.detail_box)]
    assert rolodex.visible_passwords(win.vault) == []
    assert "Hide them" not in [b.get_label() for b in _walk(dialog.get_child())
                               if isinstance(b, Gtk.Button)]


def test_ROLO0149_an_update_waits_for_a_running_export(app, tmp_path, monkeypatch):
    import threading
    win = _window_with(app, tmp_path, monkeypatch, [])
    installed, go_on = [], threading.Event()
    monkeypatch.setattr(rolodex, "apply_update", lambda *a, **k: installed.append(a))
    monkeypatch.setattr(rolodex, "save_vault", lambda *_a: go_on.wait(20))
    monkeypatch.setattr(win, "_export_path", lambda *_a: str(tmp_path / "out.vault"))
    staged = types.SimpleNamespace(path=str(tmp_path / "staged"))
    try:
        win._on_export_vault_file_chosen(None, None, "pw")
        win._install_update(staged)
        assert installed == []
        rolodex.GLib.source_remove(win._staged_update_id)
    finally:
        go_on.set()
    for export in rolodex.MainWindow._exports:
        export.join(20)
    win._install_update(staged)
    assert len(installed) == 1


def test_ROLO0122_a_failed_export_after_a_lock_is_reported_elsewhere(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    said = []
    monkeypatch.setattr(win, "_show_message", lambda *args: said.append(args))
    other = types.SimpleNamespace(get_active_window=lambda: "the unlock screen")
    monkeypatch.setattr(rolodex.Gio.Application, "get_default", staticmethod(lambda: other))
    win.vault = None
    app.hold()
    win._export_vault_done("disk full")
    assert said == [("Export Error", "disk full", "the unlock screen")]


@pytest.mark.parametrize("problem,closed", [("", False), ("disk full", False),
                                           ("disk full", True), ("", True)])
def test_ROLO0161_export_holds_until_the_result_is_reported(app, tmp_path, monkeypatch,
                                                          problem, closed):
    win = _window_with(app, tmp_path, monkeypatch, [])
    events, pending, shown = [], [], []
    monkeypatch.setattr(app, "hold", lambda: events.append("hold"))
    monkeypatch.setattr(app, "release", lambda: events.append("release"))
    monkeypatch.setattr(win, "_export_path", lambda *_args: str(tmp_path / "out.vault"))
    monkeypatch.setattr(win, "_toast", lambda _text: events.append("toast"))
    monkeypatch.setattr(rolodex.Gio.Application, "get_default", staticmethod(lambda: None))
    monkeypatch.setattr(Adw.AlertDialog, "present",
                        lambda dialog, parent: shown.append((dialog, parent)))
    monkeypatch.setattr(rolodex.MainWindow, "_exports", [])
    if closed:
        win.present()

    def save(*_args):
        events.append("save")
        if problem:
            raise OSError(problem)
    monkeypatch.setattr(rolodex, "save_vault", save)

    with monkeypatch.context() as worker:
        worker.setattr(rolodex.GLib, "idle_add", lambda fn, *args: pending.append((fn, args)))
        win._on_export_vault_file_chosen(None, None, "pw")
        (export,) = win._exports
        export.join()
    if closed:
        win.close()
        assert (win.vault, win.password, win._key, win._idle_source_id) == (None,) * 4, (
            "the app lives on for the export, so closing must drop the secrets and the idle clock")
    expected = ["hold", "save"]
    assert events == expected, "the worker must finish with the hold still in place"
    ((done, args),) = pending
    done(*args)

    if problem:
        assert len(shown) == 1, f"expected one export error dialog, got {shown}"
        dialog, parent = shown[0]
        assert dialog.get_body() == problem
        assert parent is (None if closed else win), f"unexpected error dialog parent {parent}"
        if closed:
            assert events == expected, "the standalone dialog still needs the hold"
            dialog.emit("closed")
    else:
        assert shown == [], f"a successful export opened {shown}"
        if not closed:
            expected.append("toast")
    assert events == expected + ["release"]


def test_ROLO0123_password_health_asks_first(app, tmp_path, monkeypatch):
    win, _eid, asked, _copied = _asking_window(app, tmp_path, monkeypatch)
    opened = []
    monkeypatch.setattr(rolodex.PasswordHealthDialog, "present", lambda self, _w: opened.append(self))
    win._on_password_health()
    assert len(asked) == 1 and not opened


def _leaked_list(path, *hashes):
    """Write a made-up list spread evenly like the real one, holding *hashes* too."""
    even = {f"{i * (16**40 - 1) // 1999:040X}" for i in range(2000)}
    path.write_text("\n".join(f"{digest}:1" for digest in sorted(even | set(hashes))),
                    encoding="ascii")
    return path


@pytest.fixture
def leaked_health(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    password = "K4!r0v-Snow+kite"
    rolodex.add_entry(win.vault, "AT&T",
                      [{"label": "Password", "value": password, "sensitive": True}])
    digest = hashlib.sha1(password.encode(), usedforsecurity=False).hexdigest().upper()
    path = _leaked_list(tmp_path / "pwnedpasswords.txt", digest)
    pending = []

    class Thread:
        def __init__(self, *, target, args, daemon):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(rolodex.threading, "Thread", Thread)
    monkeypatch.setattr(rolodex.GLib, "idle_add", lambda fn, *args: pending.append((fn, args)))
    return win, path, pending


def _health_text(dialog):
    return [label.get_text() for label in _labels(dialog.get_child())]


def _health_button(dialog, text):
    return next(widget for widget in _walk(dialog.get_child())
                if isinstance(widget, rolodex.Gtk.Button) and widget.get_label() == text)


def _finish_leaked_check(pending):
    callback, args = pending.pop(0)
    callback(*args)


@pytest.mark.parametrize("value", [None, "", 7])
def test_ROLO0125_health_without_a_list(leaked_health, value):
    win, path, pending = leaked_health
    rolodex.save_config({"leaked_passwords_file": value})
    dialog = rolodex.PasswordHealthDialog(win)
    assert "Leaked passwords" in _health_text(dialog)
    assert _health_button(dialog, "Choose the list…")
    instructions = next(label for label in _labels(dialog.get_child())
                        if "haveibeenpwned-downloader pwnedpasswords --single"
                        in label.get_text())
    assert not instructions.get_visible()
    _health_button(dialog, "How to get the list").emit("clicked")
    assert instructions.get_visible()
    assert instructions.get_selectable() and instructions.get_wrap()
    assert not pending, pending


def test_ROLO0125_health_marks_leaked_row_and_keeps_result(leaked_health):
    win, path, pending = leaked_health
    visible = "T4!l0v-Rain+kite"
    rolodex.add_entry(win.vault, "Visible",
                      [{"label": "Contraseña", "value": visible, "sensitive": False}])
    _leaked_list(path, *map(rolodex.password_sha1, ("K4!r0v-Snow+kite", visible)))
    rolodex.save_config({"leaked_passwords_file": str(path)})
    dialog = rolodex.PasswordHealthDialog(win)
    assert "The 1 password looks strong." in _health_text(dialog)
    assert "Checking your passwords against the list…" in _health_text(dialog)
    _finish_leaked_check(pending)
    chip = next(label for label in _labels(dialog.get_child()) if label.get_text() == "Leaked")
    assert {"caption", "error"} <= set(chip.get_css_classes()), chip.get_css_classes()
    assert "2 leaked" in _health_text(dialog)
    assert _health_text(dialog).count("Leaked") == 2, _health_text(dialog)
    assert "The 1 password looks strong." not in _health_text(dialog)
    _health_button(dialog, "Hide them").emit("clicked")
    assert any("2 leaked" in text for text in _health_text(dialog)) and not pending, _health_text(dialog)


@pytest.mark.parametrize("has_passwords", [True, False])
def test_ROLO0125_health_shows_no_matches_only_with_passwords(leaked_health, has_passwords):
    win, path, pending = leaked_health
    if not has_passwords:
        win.vault["entries"].clear()
    _leaked_list(path)
    rolodex.save_config({"leaked_passwords_file": str(path)})
    dialog = rolodex.PasswordHealthDialog(win)
    _finish_leaked_check(pending)
    labels = _health_text(dialog)
    assert ("None of the passwords checked is on this list." in labels) == has_passwords, labels
    assert ("No passwords to check." in labels) != has_passwords, labels


@pytest.mark.parametrize("failure", ["empty", "missing", "unexpected"])
def test_ROLO0125_health_shows_failed_check(leaked_health, monkeypatch, failure):
    win, path, pending = leaked_health
    if failure == "empty":
        path.write_bytes(b"")
    elif failure == "missing":
        path = path.with_name("missing.txt")
    else:
        def fail(*args):
            raise RuntimeError("simulated failure")

        monkeypatch.setattr(rolodex, "find_leaked_hashes", fail)
    rolodex.save_config({"leaked_passwords_file": str(path)})
    dialog = rolodex.PasswordHealthDialog(win)
    _finish_leaked_check(pending)
    labels = _health_text(dialog)
    assert any("Your passwords were not checked." in label for label in labels), labels
    assert "None of the passwords checked is on this list." not in labels, labels
    if failure == "empty":
        assert any("empty" in label for label in labels), labels
    assert rolodex.load_config()["leaked_passwords_file"] == str(path)


def _choose_list(win, dialog, monkeypatch, path):
    monkeypatch.setattr(win, "_pick_file", lambda show, chosen: chosen(
        types.SimpleNamespace(open_finish=lambda result: Gio.File.new_for_path(str(path))), None))
    _health_button(dialog, "Choose another list…").emit("clicked")


def test_ROLO0125_health_saves_a_choice_only_once_it_proves_usable(leaked_health, monkeypatch):
    win, path, pending = leaked_health
    rolodex.save_config({"leaked_passwords_file": str(path)})
    dialog = rolodex.PasswordHealthDialog(win)
    _finish_leaked_check(pending)
    bad = path.with_name("bad.txt")
    bad.write_text("not a list", encoding="ascii")
    _choose_list(win, dialog, monkeypatch, bad)
    _finish_leaked_check(pending)
    assert any("were not checked" in text for text in _health_text(dialog)), _health_text(dialog)
    assert rolodex.load_config()["leaked_passwords_file"] == str(path), "the working list stays"

    good = _leaked_list(path.with_name("good.txt"))
    _choose_list(win, dialog, monkeypatch, good)
    dialog.emit("closed")
    _finish_leaked_check(pending)
    assert rolodex.load_config()["leaked_passwords_file"] == str(good), "saved after closing too"


@pytest.mark.parametrize("closed", [True, False])
def test_ROLO0125_health_drops_results_after_close_or_lock(leaked_health, closed):
    win, path, pending = leaked_health
    rolodex.save_config({"leaked_passwords_file": str(path)})
    dialog = rolodex.PasswordHealthDialog(win)
    if closed:
        dialog.emit("closed")
    else:
        win.vault = None
    _finish_leaked_check(pending)
    assert "Leaked" not in _health_text(dialog), _health_text(dialog)


def test_ROLO0125_health_stops_using_list(leaked_health):
    win, path, pending = leaked_health
    original = path.read_bytes()
    rolodex.save_config({"leaked_passwords_file": str(path), "theme": "dark"})
    dialog = rolodex.PasswordHealthDialog(win)
    _health_button(dialog, "Stop using the list").emit("clicked")
    _finish_leaked_check(pending)
    assert not rolodex.load_config().get("leaked_passwords_file")
    assert rolodex.load_config()["theme"] == "dark"
    assert path.read_bytes() == original
    assert "Leaked" not in _health_text(dialog), _health_text(dialog)
    assert _health_button(dialog, "Choose the list…")


def test_ROLO0125_health_new_choice_wins_when_config_write_fails(leaked_health, monkeypatch):
    win, path, pending = leaked_health
    bad = path.with_name("bad.txt")
    bad.touch()
    rolodex.save_config({"leaked_passwords_file": str(bad)})
    dialog = rolodex.PasswordHealthDialog(win)
    monkeypatch.setattr(rolodex, "save_config", lambda *args: False)
    _choose_list(win, dialog, monkeypatch, path)
    _finish_leaked_check(pending)
    assert "Checking your passwords against the list…" in _health_text(dialog)
    _finish_leaked_check(pending)
    assert "Leaked" in _health_text(dialog), _health_text(dialog)
    assert "Could not save the leaked password list setting." in _health_text(dialog)


# --- Sleep and screen lock without a signal (ROLO-0144) --------------------------------------


@pytest.mark.parametrize("what", ["sleep", "screen"])
def test_ROLO0144_sleep_or_a_locked_screen_locks_the_vault_without_a_signal(
        app, tmp_path, monkeypatch, what):
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: None)
    slept, locked = [5.0], [False]
    monkeypatch.setattr(rolodex, "slept_seconds", lambda: slept[0])
    monkeypatch.setattr(rolodex, "screen_is_locked", lambda: locked[0])
    win = _window_with(app, tmp_path, monkeypatch, [])
    assert win._lock_watch_id and win._lock_watch() and win.vault is not None
    slept[0] += 0.5  # two clocks are never read at quite the same moment
    assert win._lock_watch() and win.vault is not None
    if what == "sleep":
        slept[0] += 30
    else:
        locked[0] = True
    source = win._lock_watch_id
    assert not win._lock_watch()
    assert win.vault is None and win._lock_watch_id == 0
    GLib.source_remove(source)  # by hand here, by the False above when GLib calls it


def test_ROLO0144_auto_lock_off_also_stops_the_check(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    assert win._lock_watch_id
    win.set_idle_lock_seconds(0)
    assert win._lock_watch_id == 0
    win.set_idle_lock_seconds(300)
    assert win._lock_watch_id
    win._on_close_request()
    assert win._lock_watch_id == 0


def test_ROLO0144_the_real_clocks_agree_while_awake():
    first = rolodex.slept_seconds()
    assert abs(rolodex.slept_seconds() - first) < 0.5 and rolodex.screen_is_locked() is False


def test_ROLO0144_never_says_everywhere_that_it_stops_the_sleep_lock(monkeypatch, make_themes):
    monkeypatch.setenv("FLATPAK_ID", "x")
    dialog = rolodex.PreferencesDialog(make_themes(), PreferencesWin())
    assert "sleep" in dialog.idle_row.get_subtitle()


def test_ROLO0138_the_qr_code_shows_when_asked_and_goes_with_the_dialog(app):
    dlg = rolodex.LargeTypeDialog("Password", "hunter2", None, ("hunter2", "Scan this"))
    assert dlg.qr_button.get_visible() and not dlg.qr_picture.get_visible()
    dlg.qr_button.emit("clicked")
    picture = dlg.qr_picture.get_paintable()
    assert picture.get_width() == picture.get_height() == (21 + 8) * 8
    assert dlg.qr_hint.get_text() == "Scan this" and not dlg.qr_button.get_visible()
    dlg._on_closed()
    assert dlg.qr_picture.get_paintable() is None and dlg._qr == ("", "")


def test_ROLO0138_no_qr_code_for_a_live_code_or_a_text_too_long(app):
    cfg = rolodex.parse_totp_field("TOTP", "JBSWY3DPEHPK3PXP")
    assert not rolodex.LargeTypeDialog("2FA code", totp_cfg=cfg).qr_button.get_visible()
    assert not rolodex.LargeTypeDialog("x", "x", None, ("é" * 334, "")).qr_button.get_visible()


def test_ROLO0159_a_dialog_that_will_not_close_does_not_stop_the_lock(app, tmp_path, monkeypatch):
    """libadwaita 1.5 ignores force_close on a dialog it has not drawn yet."""
    monkeypatch.setattr(rolodex.UnlockDialog, "present", lambda self: None)
    win, steam = _edited_window(app, tmp_path, monkeypatch)
    win.present()
    dlg = rolodex.HistoryDialog(win, steam)
    dlg.present(win)
    dlg.reveal_btn.emit("clicked")
    asked = []

    def ignored():
        asked.append(1)
        assert len(asked) < 5, "the lock never ends"
    monkeypatch.setattr(dlg, "force_close", ignored)
    win._lock()
    assert win.vault is None and win._key is None
    assert _texts(dlg.box) == [] and dlg._secrets == []
    assert win not in rolodex.Gtk.Window.list_toplevels()


def test_ROLO0159_an_entry_keeps_its_buttons_on_one_line_clear_of_the_dates(app, tmp_path,
                                                                            monkeypatch):
    """GTK 4.14 put the three buttons on three lines and gave them the height of one."""
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = rolodex.add_entry(win.vault, "Shop", [
        {"label": "TOTP", "value": "JBSWY3DPEHPK3PXP", "sensitive": True}])
    win.set_default_size(1000, 700)
    win.present()
    win._show_detail(eid)
    win.split_view.set_show_content(True)

    def lines_in(widget):
        found = [widget] if isinstance(widget.get_layout_manager(), rolodex.WrapLayout) else []
        for child in widget:
            found += lines_in(child)
        return found
    assert _settle(lambda: all(line.get_width() > 0 for line in lines_in(win.detail_box)))
    lines = lines_in(win.detail_box)
    assert len(lines) == 2, "the code's and the buttons'"
    for line in lines:
        spots = [part.compute_bounds(line)[1] for part in line]
        assert max(s.origin.y for s in spots) < min(s.origin.y + s.size.height for s in spots)
        assert spots[-1].origin.x + spots[-1].size.width <= line.get_width() + 1
    win.destroy()


@pytest.mark.parametrize("mirrored", [False, True])
def test_ROLO0159_a_line_wraps_where_it_must(app, mirrored):
    from gi.repository import Gdk, Gtk
    parts = [Gtk.Box(width_request=wide, height_request=20) for wide in (100, 60, 60)]
    line = rolodex.wrapping_line(*parts, spacing=10)
    line.set_direction(Gtk.TextDirection.RTL if mirrored else Gtk.TextDirection.LTR)
    across, down = Gtk.Orientation.HORIZONTAL, Gtk.Orientation.VERTICAL
    assert line.measure(across, -1)[:2] == (100, 240)
    assert [line.measure(down, wide)[0] for wide in (240, 239, 170, 169, 100)] == [20, 50, 50, 50, 80]
    room = Gdk.Rectangle()
    room.width, room.height = 170, 50
    line.size_allocate(room, -1)
    spots = [part.compute_bounds(line)[1].origin for part in parts]
    assert [(s.x, s.y) for s in spots] == (
        [(70, 0), (0, 0), (110, 30)] if mirrored else [(0, 0), (110, 0), (0, 30)])


# --- Attached files (ROLO-0121) ------------------------------------------------------------


class _Chosen:
    """A file window the user answered with *path*."""

    def __init__(self, path):
        self.path = str(path)

    def open_finish(self, _result):
        return Gio.File.new_for_path(self.path)

    save_finish = open_finish


def _window_with_a_file(app, tmp_path, monkeypatch, data=b"code-1 code-2"):
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = next(i for i, e in win.vault["entries"].items() if e["name"] == "Steam")
    source = tmp_path / "R&D codes.txt"
    source.write_bytes(data)
    win._on_attach_file_chosen(_Chosen(source), None, eid)
    return win, eid


def _button(root, tooltip):
    from gi.repository import Gtk
    return next(w for w in _walk(root) if isinstance(w, Gtk.Button) and w.get_tooltip_text() == tooltip)


def test_ROLO0121_a_file_is_attached_saved_out_and_removed(app, tmp_path, monkeypatch):
    win, eid = _window_with_a_file(app, tmp_path, monkeypatch)
    assert "R&D codes.txt" in _texts(win.detail_box)
    on_disk = rolodex.load_vault_with_key(PW, win.vault_path)[0]["entries"][eid]
    assert rolodex.attachment_bytes(on_disk["attachments"][0]) == b"code-1 code-2"

    picks = []
    monkeypatch.setattr(win, "_pick_file", lambda _show, on_chosen, *data: picks.append((on_chosen, data)))
    _button(win.detail_box, "Save a copy of R&D codes.txt").emit("clicked")
    assert picks == [], "it is asked first: the copy is plain text"
    attachment = win.vault["entries"][eid]["attachments"][0]
    ids = (eid, attachment["id"])
    win._on_save_attachment_response(None, "cancel", attachment["name"], *ids)
    assert picks == []
    win._on_save_attachment_response(None, "save", attachment["name"], *ids)
    [(on_chosen, data)] = picks
    assert data == ids, "an open file window must not keep the file itself past a lock"
    out = tmp_path / "out.txt"
    on_chosen(_Chosen(out), None, *data)
    assert out.read_bytes() == b"code-1 code-2"
    if os.name == "posix":
        assert out.stat().st_mode & 0o777 == 0o600

    # The open vault is never a target: the file would replace it.
    before = open(win.vault_path, "rb").read()
    monkeypatch.setattr(win, "_show_message", lambda *_a: None)
    on_chosen(_Chosen(win.vault_path), None, *data)
    assert open(win.vault_path, "rb").read() == before

    win._on_remove_attachment_response(None, "cancel", *ids)
    assert win.vault["entries"][eid]["attachments"] == [attachment]
    win._on_remove_attachment_response(None, "remove", *ids)
    assert "R&D codes.txt" not in _texts(win.detail_box)
    assert rolodex.load_vault_with_key(PW, win.vault_path)[0]["entries"][eid]["attachments"] == []


def test_ROLO0121_a_file_that_is_too_large_or_damaged_is_reported(app, tmp_path, monkeypatch):
    win = _window_with(app, tmp_path, monkeypatch, [])
    eid = next(iter(win.vault["entries"]))
    said, why = [], []
    monkeypatch.setattr(win, "_show_message", lambda title, body: (said.append(title), why.append(body)))
    big = tmp_path / "big"
    big.write_bytes(b"x" * (rolodex.MAX_ATTACHMENT_BYTES + 1))
    for path in (big, tmp_path / "missing"):
        win._on_attach_file_chosen(_Chosen(path), None, eid)
    assert said == ["The File Was Not Attached"] * 2
    assert "MiB" in why[0] and "missing" in why[1]
    assert win.vault["entries"][eid]["attachments"] == []
    win.vault["entries"][eid]["attachments"] = [{"id": "1", "name": "x", "size": 9, "data": "eA=="}]
    out = tmp_path / "out"
    win._on_attachment_path_chosen(_Chosen(out), None, eid, "1")
    assert said[2:] == ["The File Was Not Saved"] and not out.exists()


def test_ROLO0121_a_copy_that_would_not_fit_is_not_made(app, tmp_path, monkeypatch):
    win, eid = _window_with_a_file(app, tmp_path, monkeypatch)
    monkeypatch.setattr(rolodex, "MAX_ATTACHMENTS_TOTAL_BYTES", 20)
    said = []
    monkeypatch.setattr(win, "_show_message", lambda title, *_a: said.append(title))
    before = len(win.vault["entries"])
    win._duplicate(eid)
    assert len(said) == 1 and len(win.vault["entries"]) == before


def test_ROLO0121_a_locked_window_attaches_and_removes_nothing(app, tmp_path, monkeypatch):
    win, eid = _window_with_a_file(app, tmp_path, monkeypatch)
    ids = (eid, win.vault["entries"][eid]["attachments"][0]["id"])
    win.vault = None  # what the idle lock leaves while a file window is open
    win._on_attach_file_chosen(_Chosen(tmp_path / "R&D codes.txt"), None, eid)
    win._on_remove_attachment_response(None, "remove", *ids)
    out = tmp_path / "out"
    win._on_attachment_path_chosen(_Chosen(out), None, *ids)
    assert not out.exists()


def test_ROLO0121_saving_a_copy_asks_for_the_password_where_wanted(app, tmp_path, monkeypatch):
    win, eid = _window_with_a_file(app, tmp_path, monkeypatch)
    asked, questions = [], []
    monkeypatch.setattr(rolodex.AskAgainDialog, "present", lambda self, _win: asked.append(self))
    monkeypatch.setattr(win, "_confirm_destructive", lambda *a: questions.append(a))
    win.ask_again = True
    win._password_typed_at = -10_000.0
    _button(win.detail_box, "Save a copy of R&D codes.txt").emit("clicked")
    assert len(asked) == 1 and questions == []


@pytest.mark.parametrize("export", ["_on_export", "_on_export_csv"])
def test_ROLO0121_a_plain_export_says_attached_files_are_not_in_it(app, tmp_path, monkeypatch,
                                                                   export):
    win = _window_with(app, tmp_path, monkeypatch, [])
    bodies = []
    monkeypatch.setattr(win, "_confirm_destructive", lambda _h, body, *_a: bodies.append(body))
    getattr(win, export)()
    assert "attached files are not in the file" in bodies[0]
