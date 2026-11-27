"""Public release regression tests: temporary homes only, no real credentials."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import local_cleanup as mac
import windows_cleanup as win
import skill_tools as tools


class Workflows:
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / "fixture-user"; self.home.mkdir()
        self.plan = self.root / "reviewed-plan.json"
        self.options = {k: False for k in (self.b.OPTIONS if self.platform == "win32" else self.b.OPTION_KEYS)}
        self.patches = [patch.object(sys, "platform", self.platform), patch.object(self.b, "processes", return_value=[]),
                        patch.object(self.b, "progress"), patch.object(tools, "progress"),
                        patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "", "APPDATA": str(self.home / "AppData/Roaming"),
                                               "LOCALAPPDATA": str(self.home / "AppData/Local")})]
        self.patches.append(patch.object(self.b, "packages", return_value=[]) if self.platform == "win32" else
                            patch.object(self.b, "keychain_present", return_value=False))
        for p in self.patches: p.start()

    def tearDown(self):
        for p in reversed(self.patches): p.stop()
        self.temp.cleanup()

    def put(self, name, content="fixture"):
        p = self.home / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(content, encoding="utf-8")
        return p

    def setup_cleanup(self):
        self.target = self.put(".claude/cache/缓存.txt", "saved cache")
        self.original = {"oauthAccount": {"fixture": "private-fixture"}, "userID": "keep-id", "mcpServers": {"keep": {}}}
        self.put(".claude.json", json.dumps(self.original))
        self.put(".claude/.credentials.json", '{"claudeAiOauth":{"accessToken":"private-fixture"},"unrelated":{"keep":true}}')
        relative = "AppData/Roaming/Claude/" if self.platform == "win32" else "Library/Application Support/Claude/"
        self.storage = self.put(relative + "Network/Cookies", "saved website data")
        self.mcp = self.put(relative + "claude_desktop_config.json", '{"mcpServers":{"keep":{}}}')
        self.vm = self.put(relative + "vm_bundles/vm", "keep VM")
        self.options.update(desktop=True, reset_account=True, credentials=True)
        self.b.audit(self.plan, self.options, self.home)

    def apply(self):
        with patch.object(self.b, "terminal_confirm"):
            result = self.b.apply(self.plan, self.home)
        self.receipt = Path(result["receipt"])
        return result

    def test_precise_desktop_and_credentials_preserve_mcp_vms_and_other_auth(self):
        self.setup_cleanup(); result = self.apply()
        self.assertEqual(result["status"], "complete")
        self.assertTrue(self.mcp.exists()); self.assertEqual(self.vm.read_text(), "keep VM")
        self.assertFalse(self.storage.exists())
        credentials = self.b.load_json(self.home / ".claude/.credentials.json")
        self.assertEqual(credentials, {"unrelated": {"keep": True}})
        self.assertEqual(self.b.load_json(self.home / ".claude.json")["mcpServers"], {"keep": {}})

    def test_restore_previews_without_writes_then_recovers_and_keeps_copies(self):
        self.setup_cleanup(); result = self.apply()
        preview = tools.restore(self.b, self.plan, self.receipt, self.home)
        self.assertFalse(preview["blocked"]); self.assertFalse(self.target.exists())
        with patch.object(self.b, "terminal_confirm") as confirmation:
            restored = tools.restore(self.b, self.plan, self.receipt, self.home, execute=True)
        self.assertEqual(restored["status"], "restored")
        confirmation.assert_called_once_with("RESTORE " + preview["restore_id"], preview)
        self.assertEqual(self.target.read_text(), "saved cache")
        self.assertEqual(self.storage.read_text(), "saved website data")
        self.assertEqual(self.b.load_json(self.home / ".claude.json"), self.original)
        self.assertTrue(Path(result["recovery"]).exists())
        self.assertFalse(restored["keychain_restored"])
        again = tools.restore(self.b, self.plan, self.receipt, self.home, execute=True)
        self.assertEqual(again["status"], "already_restored")

    def test_new_cache_conflict_blocks_entire_restore_before_confirmation(self):
        self.setup_cleanup(); self.apply(); self.put(".claude/cache/new", "new work")
        preview = tools.restore(self.b, self.plan, self.receipt, self.home)
        self.assertTrue(preview["blocked"])
        with patch.object(self.b, "terminal_confirm") as confirm, self.assertRaises(self.b.Stop):
            tools.restore(self.b, self.plan, self.receipt, self.home, execute=True)
        confirm.assert_not_called()
        self.assertEqual((self.home / ".claude/cache/new").read_text(), "new work")
        self.assertNotIn("oauthAccount", self.b.load_json(self.home / ".claude.json"))

    def test_changed_config_is_not_overwritten(self):
        self.setup_cleanup(); self.apply()
        data = self.b.load_json(self.home / ".claude.json"); data["newProject"] = "keep"
        self.b.atomic_json(self.home / ".claude.json", data)
        preview = tools.restore(self.b, self.plan, self.receipt, self.home)
        self.assertTrue(preview["blocked"])
        self.assertEqual(preview["conflicts"][0]["reason"], "configuration_changed_since_cleanup")

    def test_corrupt_saved_config_and_path_escape_are_refused(self):
        self.setup_cleanup(); result = self.apply()
        backup = Path(result["recovery"]) / "claude.json"
        original = backup.read_bytes(); backup.write_text('{"changed":true}')
        with self.assertRaises(self.b.Stop): tools.restore(self.b, self.plan, self.receipt, self.home)
        backup.write_bytes(original)
        receipt = self.b.load_json(self.receipt)
        receipt["moved"][0]["destination"] = str(self.root / "outside")
        self.b.atomic_json(self.receipt, receipt)
        with self.assertRaises(self.b.Stop): tools.restore(self.b, self.plan, self.receipt, self.home)
        self.assertFalse(self.target.exists())

    def test_modified_move_copy_is_a_conflict_not_a_silent_restore(self):
        self.setup_cleanup(); self.apply()
        receipt = self.b.load_json(self.receipt)
        saved = Path(receipt["moved"][0]["destination"])
        (saved / "unexpected").write_text("changed")
        preview = tools.restore(self.b, self.plan, self.receipt, self.home)
        self.assertTrue(preview["blocked"])
        self.assertEqual(preview["conflicts"][0]["reason"], "recovery_copy_missing_or_changed")

    def test_restore_state_change_during_confirmation_refuses(self):
        self.setup_cleanup(); self.apply()
        with patch.object(self.b, "terminal_confirm", side_effect=lambda *a: self.put(".claude/cache/new", "new")), self.assertRaises(self.b.Stop):
            tools.restore(self.b, self.plan, self.receipt, self.home, execute=True)
        self.assertFalse(self.target.exists())

    def test_restore_copy_failure_reports_partial_and_keeps_recovery(self):
        self.setup_cleanup(); result = self.apply()
        captured = io.StringIO()
        with patch.object(self.b, "terminal_confirm"), patch.object(tools.shutil, "copytree", side_effect=PermissionError("private-error")), \
                contextlib.redirect_stdout(captured), self.assertRaises(self.b.Stop):
            tools.restore(self.b, self.plan, self.receipt, self.home, execute=True)
        report = json.loads(captured.getvalue())
        self.assertEqual(report["status"], "partial_restore")
        self.assertFalse(report["latest_actions"][0]["completed"])
        self.assertTrue(Path(result["recovery"]).exists())
        self.assertNotIn("private-error", captured.getvalue())

    def test_low_capacity_and_custom_directory_refuse_without_mutations(self):
        self.setup_cleanup()
        with patch.object(self.b, "backup_capacity", return_value={"sufficient": False}), patch.object(self.b, "terminal_confirm") as confirm:
            with self.assertRaises(self.b.Stop): self.b.apply(self.plan, self.home)
        confirm.assert_not_called(); self.assertTrue(self.target.exists())
        with patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.root / "other-account")}), self.assertRaises(self.b.Stop):
            self.b.audit(None, self.options, self.home)

    def test_doctor_modules_are_independent_and_environment_values_are_withheld(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "must-not-emit-secret"}), \
                patch.object(self.b, "processes", side_effect=self.b.Stop("private process detail")), \
                patch.object(self.b, "backup_capacity", return_value={"sufficient": True}):
            result = tools.doctor(self.home, self.platform)
        process = next(c for c in result["checks"] if c["module"] == "process_visibility")
        self.assertEqual(process["status"], "blocked")
        self.assertTrue(any(c["module"] == "browser_inventory" for c in result["checks"]))
        self.assertNotIn("must-not-emit-secret", json.dumps(result))
        self.assertNotIn("private process detail", json.dumps(result))
        self.assertFalse((self.home / ".claude-cleanup-recovery").exists())

    def test_forged_restore_plan_cannot_target_unrelated_documents(self):
        self.setup_cleanup(); self.apply()
        plan = self.b.load_json(self.plan); receipt = self.b.load_json(self.receipt)
        plan["targets"][0]["path"] = str(self.home / "Documents")
        plan["plan_id"] = self.b.plan_digest(plan); receipt["plan_id"] = plan["plan_id"]
        self.b.atomic_json(self.plan, plan); self.b.atomic_json(self.receipt, receipt)
        with self.assertRaises(self.b.Stop): tools.restore(self.b, self.plan, self.receipt, self.home)
        self.assertFalse((self.home / "Documents").exists())


@unittest.skipIf(os.name == "nt", "macOS backend has macOS CI coverage")
class MacPublicTests(Workflows, unittest.TestCase):
    b = mac
    platform = "darwin"

    def test_full_desktop_reset_is_separate_and_requires_desktop_selection(self):
        self.setup_cleanup()
        self.options["desktop_full_reset"] = True
        self.options["desktop"] = False
        with self.assertRaises(mac.Stop): mac.discover(self.home, self.options)
        self.options["desktop"] = True
        targets, _ = mac.discover(self.home, self.options)
        root = self.mcp.parent
        self.assertIn(str(root), [e["path"] for e in targets])
        self.assertFalse(any(root in Path(e["path"]).parents for e in targets))

    def test_receipt_failure_after_move_still_reports_latest_completed_action(self):
        self.setup_cleanup()
        original = mac.atomic_json
        def fail_receipt(path, value, **kwargs):
            if str(path).endswith(".receipt.json") and any(e.get("move_returned") for e in value.get("moved", [])):
                raise OSError("private fixture disk error")
            return original(path, value, **kwargs)
        captured = io.StringIO()
        with patch.object(mac, "terminal_confirm"), patch.object(mac, "atomic_json", side_effect=fail_receipt), \
                contextlib.redirect_stdout(captured), self.assertRaises(mac.Stop):
            mac.apply(self.plan, self.home)
        report = json.loads(captured.getvalue())
        self.assertEqual(report["status"], "partial")
        self.assertTrue(report["receipt_update_failed"])
        self.assertTrue(report["latest_moved"][0]["move_returned"])
        self.assertNotIn("private fixture disk error", captured.getvalue())


class WindowsPublicTests(Workflows, unittest.TestCase):
    b = win
    platform = "win32"

    def test_cli_only_does_not_require_msix_inspection_or_external_appdata(self):
        self.put(".claude/cache/data")
        self.options["cli_only"] = True
        with patch.object(win, "packages", side_effect=win.Stop("MSIX unavailable")) as packages, \
                patch.dict(os.environ, {"APPDATA": str(self.root / "external-appdata")}):
            result = win.audit(None, self.options, self.home)
        packages.assert_not_called()
        self.assertEqual(len(result["targets"]), 1)
        self.assertEqual(result["desktop_roots"], [])
        self.options["desktop"] = True
        with self.assertRaises(win.Stop): win.audit(None, self.options, self.home)


if __name__ == "__main__":
    unittest.main()
