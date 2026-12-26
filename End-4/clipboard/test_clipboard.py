import importlib.util
import base64
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


paste = load("clipboard_paste", "clipboard-paste.py")
custom = load("customizations", "customizations.py")
pins = load("clipboard_pins", "clipboard-pins.py")
TARGET = {"address": "0x123", "pid": 123, "stableId": "a", "mapped": True, "class": "kitty"}


class PasteTests(unittest.TestCase):
    def test_terminal_shortcuts_do_not_include_enter(self):
        for app in ("kitty", "Alacritty", "footclient", "org.wezfurlong.wezterm", "org.gnome.Terminal", "org.kde.konsole"):
            with self.subTest(app=app):
                keys = paste.paste_mods({"class": app, "initialClass": ""})
                self.assertEqual(keys, "CTRL SHIFT")

    def test_invalid_lua_fields_do_not_reach_dispatch(self):
        for field, value in (("pid", True), ("pid", -1), ("pid", 2**40),
                             ("address", "0x0"), ("address", '0x1"'), ("stableId", 5),
                             ("stableId", "A"), ("stableId", 'a"; error()'), ("stableId", "a\n")):
            target = dict(TARGET, **{field: value})
            with self.subTest(field=field, value=value), patch.object(paste, "run") as run:
                with self.assertRaises(paste.PasteError):
                    paste.deliver(target, target)
                run.assert_not_called()

    def test_eval_success_without_dispatch_receipt_is_not_delivery(self):
        from unittest.mock import MagicMock
        sock = MagicMock()
        sock.return_value.__enter__.return_value.recv.return_value = b""
        with patch.object(paste.socket, "socket", sock), patch.object(paste, "run") as run, \
             patch.dict(paste.os.environ, XDG_RUNTIME_DIR="/fixture", HYPRLAND_INSTANCE_SIGNATURE="test"):
            run.return_value.stdout = b"ok"
            with self.assertRaises(paste.PasteError):
                paste.deliver(TARGET, TARGET)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][:2], ["hyprctl", "eval"])

    def test_only_matching_dispatch_receipt_confirms_delivery(self):
        with patch.object(paste.socket, "socket") as sock, patch.object(paste, "run") as run, \
             patch.object(paste.secrets, "token_hex", return_value="abc"), \
             patch.dict(paste.os.environ, XDG_RUNTIME_DIR="/fixture", HYPRLAND_INSTANCE_SIGNATURE="test"):
            events = sock.return_value.__enter__.return_value
            events.recv.side_effect = [b"custom>>wrong\ncustom>>a", b"bc\n"]
            paste.deliver(TARGET, TARGET)
            self.assertEqual(events.recv.call_count, 2)
            self.assertEqual(run.call_count, 1)
            self.assertIn('window = "address:0x123", mods = "CTRL SHIFT", key = "v"', run.call_args.args[0][2])

    def test_browser_and_title_do_not_select_terminal_shortcut(self):
        keys = paste.paste_mods({"class": "zen", "title": "Terminal documentation"})
        self.assertEqual(keys, "CTRL")

    def test_reused_address_is_not_original_window(self):
        with patch.object(paste, "hypr", return_value=[dict(TARGET, stableId="b")]):
            with self.assertRaises(paste.PasteError):
                paste.find_target(TARGET)

    def test_missing_target_never_injects_keys(self):
        with patch.object(paste, "run") as run:
            with self.assertRaises(paste.PasteError):
                paste.find_target(None)
            run.assert_not_called()

    def test_invalid_entry_does_not_reach_commands(self):
        with patch.object(paste, "run") as run:
            with self.assertRaises(paste.PasteError):
                paste.paste("12;touch /tmp/bad", TARGET)
            run.assert_not_called()

    def test_decode_bytes_pass_unchanged_and_only_paste_keys_are_sent(self):
        data = b"hello\n$(never-a-shell)\x00\xff"
        def execute(argv, **kwargs):
            if argv == ["cliphist", "decode"]:
                self.assertEqual(kwargs["input"], b"123")
                kwargs["stdout"].write(data)
            else:
                self.assertEqual(argv, ["wl-copy"])
                self.assertEqual(kwargs["stdin"].read(), data)

        with patch.object(paste, "run", side_effect=execute) as run, patch.object(paste, "wait_for_target", return_value=TARGET), patch.object(paste, "deliver") as deliver:
            paste.paste("123", TARGET)
        deliver.assert_called_once_with(TARGET, TARGET)
        self.assertEqual(run.call_count, 2)

    def test_failed_decode_never_publishes_partial_data(self):
        def failed(argv, **kwargs):
            kwargs["stdout"].write(b"partial")
            raise paste.PasteError("decoder failed")

        with patch.object(paste, "run", side_effect=failed) as run, patch.object(paste, "deliver") as deliver:
            with self.assertRaises(paste.PasteError):
                paste.paste("123", TARGET)
            run.assert_called_once()
            self.assertTrue(run.call_args.kwargs["stdout"].closed)
            deliver.assert_not_called()

    def test_pinned_paste_uses_only_verified_bytes_and_propagates_failure(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = pins.PinStore(root / "pins")
            data = (b"pinned\0content" * 30000) + b"\xff"
            identifier = store.pin(data)
            output = root / "output"
            copy = root / "wl-copy"
            copy.write_text('#!/bin/sh\ntest "$#" = 0 || exit 2\ncat > "$TEST_COPY"\n')
            copy.chmod(0o700)
            env = dict(PATH=folder + os.pathsep + os.environ["PATH"],
                       CLIPBOARD_PIN_ROOT=str(store.root), TEST_COPY=str(output))
            with patch.dict(os.environ, env), patch.object(paste, "wait_for_target", return_value=TARGET), \
                    patch.object(paste, "deliver") as deliver:
                paste.paste("pin:" + identifier, TARGET)
                self.assertEqual(output.read_bytes(), data)
                deliver.assert_called_once_with(TARGET, TARGET)
                output.unlink()
                Path(store.list()[0]["path"]).write_bytes(data[:-1] + b"x")
                with self.assertRaises(paste.PasteError):
                    paste.paste("pin:" + identifier, TARGET)
                self.assertFalse(output.exists())
                deliver.assert_called_once()

    def test_closed_destination_leaves_copy_without_sending_keys(self):
        with patch.object(paste, "run") as run, patch.object(paste, "wait_for_target", side_effect=paste.PasteError("closed")):
            with self.assertRaises(paste.PasteError):
                paste.paste("123", TARGET)
        self.assertEqual([call.args[0][0] for call in run.call_args_list], ["cliphist", "wl-copy"])

    @unittest.skipUnless(shutil.which("cliphist"), "cliphist binary is required for the decode regression")
    def test_real_cliphist_decodes_selected_id_for_text_and_image(self):
        samples = (
            b"clipboard decode regression\nsecond line",
            base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1sAAAAASUVORK5CYII="),
        )
        with tempfile.TemporaryDirectory() as directory:
            db = str(Path(directory) / "test.db")
            original_run = paste.run
            for sample in samples:
                with self.subTest(kind="image" if sample.startswith(b"\x89PNG") else "text"):
                    subprocess.run(["cliphist", "-db-path", db, "store"], input=sample, capture_output=True, check=True)
                    listing = subprocess.run(["cliphist", "-db-path", db, "list"], capture_output=True, check=True).stdout
                    entry_id = listing.splitlines()[0].split(b"\t", 1)[0].decode()
                    copied = []

                    def execute(argv, **kwargs):
                        if argv == ["cliphist", "decode"]:
                            return original_run(["cliphist", "-db-path", db, "decode"], **kwargs)
                        if argv == ["wl-copy"]:
                            copied.append(kwargs["stdin"].read())
                            return subprocess.CompletedProcess(argv, 0)
                        self.fail(f"Unexpected command: {argv[0]}")

                    with patch.object(paste, "run", side_effect=execute), \
                         patch.object(paste, "wait_for_target", return_value=TARGET), patch.object(paste, "deliver") as deliver:
                        paste.paste(entry_id, TARGET)
                    self.assertEqual(copied, [sample])
                    deliver.assert_called_once_with(TARGET, TARGET)

    def test_both_picker_layers_block_paste(self):
        for namespace in ("quickshell:overview", "quickshell:wStartMenu"):
            layers = {"screen": {"levels": {"2": [{"namespace": namespace}]}}}
            with patch.object(paste, "hypr", return_value=layers):
                self.assertTrue(paste.overview_visible())

    def test_focus_switch_after_restore_aborts(self):
        with patch.object(paste, "overview_visible", return_value=False), \
             patch.object(paste, "find_target", return_value=TARGET), \
             patch.object(paste, "run"), patch.object(paste.time, "sleep"), \
             patch.object(paste, "hypr", side_effect=[TARGET, dict(TARGET, address="0x456")]):
            with self.assertRaises(paste.PasteError):
                paste.wait_for_target(TARGET)


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = self.root / "config"
        self.backups = self.root / "backups"
        self.package = self.root / "package"
        self.package.mkdir()
        (self.package / "clipboard-paste.py").write_text("# helper\n")
        (self.package / "clipboard-integration.json").write_text(json.dumps([
            {"path": "quickshell/ii/one.qml", "before": "old one", "after": "new one"},
            {"path": "quickshell/ii/two.qml", "before": "old two", "after": "new two"},
        ]))
        for name, text in (("one.qml", "old one"), ("two.qml", "old two")):
            path = self.config / "quickshell/ii" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        (self.config / "hypr/custom").mkdir(parents=True)
        self.custom_file = self.config / "hypr/custom/keybinds.lua"
        self.custom_file.write_text("keep this binding")
        self.addCleanup(patch.stopall)
        patch.object(custom, "HERE", self.package).start()

    def test_repeated_install_does_not_change_or_rebackup(self):
        custom.install(self.config, self.backups)
        count = len(list(self.backups.iterdir()))
        self.assertEqual(custom.plan(self.config), [])
        custom.install(self.config, self.backups)
        self.assertEqual(len(list(self.backups.iterdir())), count)
        self.assertEqual(self.custom_file.read_text(), "keep this binding")

    def test_snapshot_helper_preserves_local_edits(self):
        (self.package / "hypr_snapshot.py").write_text("# snapshot")
        custom.install(self.config, self.backups)
        helper = self.config / "hypr/custom/scripts/hypr_snapshot.py"
        self.assertEqual(helper.read_text(), "# snapshot")
        self.assertEqual(custom.plan(self.config), [])
        helper.write_text("# personal edit")
        with self.assertRaises(custom.CompatibilityError):
            custom.plan(self.config)

    def test_upstream_change_stops_entire_install(self):
        (self.config / "quickshell/ii/two.qml").write_text("unrecognized upstream code")
        with self.assertRaises(custom.CompatibilityError):
            custom.install(self.config, self.backups)
        self.assertEqual((self.config / "quickshell/ii/one.qml").read_text(), "old one")
        self.assertFalse(self.backups.exists())

    def test_supported_previous_version_can_upgrade_but_unknown_edits_stop(self):
        edits = json.loads((self.package / "clipboard-integration.json").read_text())
        edits[0].update(exact=True, previous=["previous one"])
        (self.package / "clipboard-integration.json").write_text(json.dumps(edits))
        target = self.config / "quickshell/ii/one.qml"
        target.write_text("previous one")
        custom.install(self.config, self.backups)
        self.assertEqual(target.read_text(), "new one")
        self.assertEqual(custom.plan(self.config), [])
        target.write_text("previous one with personal edits")
        with self.assertRaises(custom.CompatibilityError):
            custom.plan(self.config)

    def test_write_failure_rolls_back_all_previous_edits(self):
        original = custom.write_atomic
        calls = 0

        def fail_second(path, content, mode=None):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError("simulated write failure")
            original(path, content, mode)

        with patch.object(custom, "write_atomic", side_effect=fail_second):
            with self.assertRaises(OSError):
                custom.install(self.config, self.backups)
        self.assertEqual((self.config / "quickshell/ii/one.qml").read_text(), "old one")

    def test_restore_preserves_the_pre_restore_configuration(self):
        snapshot = custom.backup(self.config, self.backups)
        self.custom_file.write_text("newer binding")
        custom.restore(self.config, self.backups, snapshot)
        self.assertEqual(self.custom_file.read_text(), "keep this binding")
        others = [p for p in self.backups.iterdir() if p != snapshot]
        self.assertEqual(len(others), 1)
        self.assertEqual((others[0] / "hypr/custom/keybinds.lua").read_text(), "newer binding")


class PinTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "pins"
        self.store = pins.PinStore(self.root)

    def test_read_only_empty_list_does_not_create_storage(self):
        self.assertEqual(self.store.list(), [])
        self.assertFalse(self.root.exists())

    def test_text_survives_reopening_and_has_private_readable_file(self):
        data = "saved text\nwith unicode: café".encode()
        identifier = self.store.pin(data, "12\tsaved text")
        reopened = pins.PinStore(self.root)
        item = reopened.list()[0]
        self.assertEqual(reopened.read(identifier)[0], data)
        self.assertEqual(Path(item["path"]).suffix, ".txt")
        self.assertEqual(Path(item["path"]).read_bytes(), data)
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o700)
        self.assertEqual(Path(item["path"]).stat().st_mode & 0o777, 0o600)

    def test_chunked_pin_validates_the_whole_utf8_stream(self):
        prefix = b"a" * (128 * 1024 - 1)
        for suffix, folder in [(b"\xc3\xa9", "text"), (b"\xc3", "files"), (b"ab\0", "files")]:
            with self.subTest(suffix=suffix):
                data = prefix + suffix
                identifier = self.store.pin(data)
                item = self.store.list()[0]
                self.assertEqual(Path(item["file"]).parent.name, folder)
                self.assertEqual(self.store.read(identifier)[0], data)
                self.assertEqual(item["bytes"], len(data))

    def test_decode_failure_does_not_publish_or_leave_partial_data(self):
        import os
        self.store.pin(b"original")
        original = self.store.list()
        decoder = Path(self.temp.name) / "cliphist"
        decoder.write_text("#!/bin/sh\nprintf partial\nexit 1\n")
        decoder.chmod(0o700)
        with patch.dict(os.environ, PATH=str(decoder.parent) + os.pathsep + os.environ["PATH"]):
            with self.assertRaises(pins.PinError):
                self.store.pin_history("12", "12\tpartial")
        self.assertEqual(self.store.list(), original)
        self.assertFalse(list(self.root.glob(".pin-*")))

    def test_repinning_same_content_deduplicates_and_tracks_history_references(self):
        identifier = self.store.pin(b"keep this", "1\tkeep this")
        again = self.store.pin(b"keep this", "2\tkeep this")
        self.assertEqual(identifier, again)
        self.assertEqual(len(self.store.list()), 1)
        self.assertEqual(self.store.list()[0]["sources"], ["1\tkeep this", "2\tkeep this"])

    def test_unpin_deletes_only_selected_pin(self):
        first = self.store.pin(b"one")
        second = self.store.pin(b"two")
        first_file = next(Path(p["path"]) for p in self.store.list() if p["id"] == first)
        self.store.unpin(first)
        self.assertFalse(first_file.exists())
        self.assertEqual(self.store.read(second)[0], b"two")
        self.store.unpin(first)
        self.assertEqual(len(self.store.list()), 1)

    def test_snapshot_releases_lock_and_is_independent_of_later_edits(self):
        data = b"saved contents" * 16000
        identifier = self.store.pin(data)
        path = Path(self.store.list()[0]["path"])
        with self.store.snapshot(identifier) as (stream, mime):
            with (self.root / ".lock").open("a") as lock:
                pins.fcntl.flock(lock, pins.fcntl.LOCK_EX | pins.fcntl.LOCK_NB)
            path.write_bytes(b"new contents")
            self.assertEqual(stream.read(), data)
            self.assertTrue(mime.startswith("text/"))
        self.assertTrue(stream.closed)

    def test_modified_file_is_not_silently_pasted(self):
        identifier = self.store.pin(b"original")
        Path(self.store.list()[0]["path"]).write_bytes(b"changed")
        with self.assertRaises(pins.PinError):
            self.store.read(identifier)

    def test_history_matching_handles_new_ids_without_hiding_preview_collisions(self):
        prefix = b"same visible prefix " * 6
        pinned = prefix + b"pinned ending"
        other = prefix + b"different ending"
        pin_id = self.store.pin(pinned, "1\tsame preview")
        samples = {"2": pinned, "3": other}
        matches = self.store.match_history(["2\tsame preview", "3\tsame preview"], samples.__getitem__)
        self.assertEqual(matches, {"2\tsame preview": pin_id})

    def test_streamed_match_needs_all_bytes_and_successful_exit(self):
        import os
        decoder = Path(self.temp.name) / "cliphist"
        decoder.write_text("#!/bin/sh\nread id\nhead -c 524289 /dev/zero\ntest \"$id\" = 2\n")
        decoder.chmod(0o700)
        pin_id = self.store.pin(bytes(524289), "1\timage")
        with patch.dict(os.environ, PATH=str(decoder.parent) + os.pathsep + os.environ["PATH"]):
            matches = self.store.match_history(["2\timage", "3\timage"])
        self.assertEqual(matches, {"2\timage": pin_id})

    def test_listing_still_checks_each_file_for_symlink_escape(self):
        self.store.pin(b"first")
        self.store.pin(b"second")
        file = Path(self.store.list()[-1]["path"])
        file.unlink()
        file.symlink_to(self.root.parent / "outside")
        with self.assertRaises(pins.PinError):
            self.store.list()

    def test_list_paths_are_not_saved_in_the_index(self):
        self.store.pin(b"hello")
        self.assertTrue(Path(self.store.list()[0]["path"]).is_file())
        self.assertNotIn("path", self.store.load()[0])

    def test_reused_history_id_is_not_mistaken_for_saved_content(self):
        self.store.pin(b"original complete content", "1\tsame preview")
        matches = self.store.match_history(["1\tsame preview"], lambda _: b"other complete content")
        self.assertEqual(matches, {})

    @unittest.skipUnless(shutil.which("cliphist"), "cliphist is required")
    def test_real_history_wipe_does_not_delete_pinned_image(self):
        data = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aZ1sAAAAASUVORK5CYII=")
        db = str(Path(self.temp.name) / "history.db")
        subprocess.run(["cliphist", "-db-path", db, "store"], input=data, capture_output=True, check=True)
        listing = subprocess.run(["cliphist", "-db-path", db, "list"], capture_output=True, check=True).stdout
        entry = listing.splitlines()[0]
        identifier = entry.split(b"\t")[0]
        decoded = subprocess.run(["cliphist", "-db-path", db, "decode"], input=identifier, capture_output=True, check=True).stdout
        original_run = subprocess.run
        def run(argv, **kwargs):
            if argv == ["cliphist", "decode"]:
                argv = ["cliphist", "-db-path", db, "decode"]
            return original_run(argv, **kwargs)

        with patch.object(pins.subprocess, "run", side_effect=run):
            pin_id = self.store.pin_history(identifier.decode(), entry.decode())
        self.assertEqual(decoded, data)
        subprocess.run(["cliphist", "-db-path", db, "wipe"], capture_output=True, check=True)
        self.assertEqual(self.store.read(pin_id)[0], data)
        item = self.store.list()[0]
        self.assertEqual(item["mime"], "image/png")
        self.assertEqual(Path(item["path"]).suffix, ".png")


if __name__ == "__main__":
    unittest.main()
