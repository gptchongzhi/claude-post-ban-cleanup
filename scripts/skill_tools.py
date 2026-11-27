"""Read-only capability checks and conflict-aware, confirmed filesystem restore.

Never restores Keychain or browser UI actions. Recovery copies are retained.
Only v2 receipts contain sufficient evidence for automated restore.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import uuid

import local_cleanup as mac
from cleanup_support import APP_VERSION, progress


def backend(platform: str):
    if platform == "darwin":
        return mac
    if platform == "win32":
        import windows_cleanup
        return windows_cleanup
    raise mac.Stop("Client writes support macOS and native Windows only.")


def doctor(home: Path, platform: str) -> dict:
    checks = []

    def check(name, function):
        try:
            checks.append({"module": name, "status": "verified", "result": function()})
        except Exception:
            checks.append({"module": name, "status": "blocked", "message": "Check failed; private contents withheld."})

    root = Path(__file__).resolve().parents[1]
    checks.append({"module": "runtime", "status": "verified" if sys.version_info >= (3, 10) else "blocked",
                   "python": ".".join(map(str, sys.version_info[:3])), "skill_version": APP_VERSION,
                   "skill_directory": str(root), "platform": platform})
    checks.append({"module": "interactive_confirmation", "status": "available" if sys.stdin.isatty() and sys.stdout.isatty() else "manual_terminal_required"})
    required = ["SKILL.md", "scripts/local_cleanup.py", "scripts/windows_cleanup.py",
                "scripts/browser_inventory.py", "scripts/cleanup_support.py", "scripts/skill_tools.py"]
    missing = [name for name in required if not (root / name).is_file()]
    checks.append({"module": "package", "status": "blocked" if missing else "verified", "missing_files": missing})
    manifest = root / "MANIFEST.sha256.json"
    if manifest.is_file():
        def verify_manifest():
            files = json.loads(manifest.read_text(encoding="utf-8"))
            if not isinstance(files, dict) or any(not isinstance(n, str) or Path(n).is_absolute() or ".." in Path(n).parts for n in files):
                raise ValueError("Invalid package manifest")
            changed = [n for n, digest in files.items() if not (root / n).is_file() or hashlib.sha256((root / n).read_bytes()).hexdigest() != digest]
            if changed:
                raise ValueError("Package content mismatch")
            return {"matching_files": len(files), "limits": "Detects drift / corruption; this manifest is not a publisher signature"}
        check("package_integrity", verify_manifest)
    else:
        checks.append({"module": "package_integrity", "status": "source_checkout_or_legacy_install", "message": "Downloadable ZIP includes a file manifest; verify release checksum independently."})
    if platform in {"darwin", "win32"}:
        b = backend(platform)
        if platform == "darwin":
            check("client_scope", lambda: b.config_scope(home) or {"config_directory": str(home / ".claude")})
            check("keychain_presence", b.keychain_present)
        else:
            check("cli_scope", lambda: b.layout(home, cli_only=True))
            check("desktop_scope", lambda: b.layout(home))
        check("process_visibility", b.processes)
        check("backup_capacity", lambda: b.backup_capacity(home))
        from browser_inventory import inventory
        check("browser_inventory", lambda: inventory(home, platform))
    else:
        checks.append({"module": "client", "status": "unsupported_read_only"})
    keys = {"ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR",
            "ANTHROPIC_PROFILE", "ANTHROPIC_FEDERATION_RULE_ID", "ANTHROPIC_ORGANIZATION_ID"}
    checks.append({"module": "authentication_environment", "status": "inventory_only",
                   "present_keys": sorted(keys.intersection(os.environ)),
                   "message": "Values and credential helpers are not read or executed. Shared API / profile credentials are not cleanup targets."})
    checks.append({"module": "agent_file_and_browser_control", "status": "not_verified",
                   "message": "The Agent must check its own file, terminal and UI permissions. Browser inventory does not clear site data."})
    return {"status": "doctor", "version": APP_VERSION, "source_modified": False, "checks": checks}


def content_entries(b, path: Path) -> list[dict]:
    tree = b.entries(path) if hasattr(b, "entries") else b.tree_entries(path, hashes=True)
    return [{k: v for k, v in e.items() if k != "mode"} for e in tree]


def allowed_target(b, home: Path, path: Path, plan: dict) -> bool:
    options = plan["options"]
    if plan.get("platform") == "win32":
        candidates = [home / ".claude" / n for n in b.CLI_CACHES]
        for root in b.desktop_roots(plan["context"]):
            names = b.DESKTOP_CACHES + (b.DESKTOP_STORAGE if options["desktop"] else ())
            candidates.extend(root / n for n in names)
        return path in candidates
    candidates = [home / n for n in b.CACHE_PATHS]
    if options["desktop_full_reset"]:
        candidates.extend(home / n for n in b.DESKTOP_PATHS)
    else:
        for relative in b.DESKTOP_ROOTS:
            names = b.DESKTOP_CACHES + (b.DESKTOP_STORAGE if options["desktop"] else ())
            candidates.extend(home / relative / n for n in names)
    if options["uninstall"]:
        candidates.extend(b.app_paths(home))
    if path in candidates:
        return True
    for relative, pattern in (("Library/Logs/DiagnosticReports", b.DIAGNOSTIC_RE),
                              ("Library/Application Support/CrashReporter", b.CRASH_REPORTER_RE)):
        if path.parent == home / relative and pattern.fullmatch(path.name):
            return True
    return bool(options["desktop_full_reset"] and path.parent == home / "Library/Preferences/ByHost" and b.BYHOST_RE.fullmatch(path.name))


def allowed_config(home: Path, path: Path, options: dict) -> bool:
    return bool((options["credentials"] and path == home / ".claude/.credentials.json") or
                (options["reset_account"] and (path == home / ".claude.json" or
                 (path.parent == home / ".claude/backups" and path.name.startswith(".claude.json.backup.")))))


def metadata(b, path: Path, home: Path, plan: dict) -> None:
    if plan.get("platform") == "win32":
        b.metadata_path(path, home, plan["context"])
    else:
        b.metadata_output_path(path, home)


def restore_preview(b, plan_path: Path, receipt_path: Path, home: Path) -> dict:
    plan, receipt = b.load_json(plan_path), b.load_json(receipt_path)
    if receipt.get("schema") != 2 or plan.get("schema") != 2:
        raise b.Stop("Automatic restore requires v2 plan / receipt evidence. For older batches use reviewed manual recovery.")
    b.validate_receipt(receipt, home)
    if (plan.get("home") != str(home) or plan.get("plan_id") != receipt["plan_id"] or
            plan.get("plan_id") != b.plan_digest(plan)):
        raise b.Stop("Restore plan / receipt / user mismatch.")
    if hasattr(b, "require_windows"):
        if plan.get("platform") != "win32" or b.layout(home, plan["options"].get("cli_only", False)) != plan["context"]:
            raise b.Stop("Windows layout changed; automatic restore requires reviewed original paths.")
    else:
        if "platform" in plan:
            raise b.Stop("Wrong-platform restore plan.")
        b.validate_options(plan["options"])
        b.config_scope(home)
    metadata(b, plan_path, home, plan)
    metadata(b, receipt_path, home, plan)
    selected = {e["path"]: e for e in plan["targets"]}
    configs = {e["path"]: e for e in plan["configs"]}
    if len(selected) != len(plan["targets"]) or len(configs) != len(plan["configs"]):
        raise b.Stop("Duplicate restore plan paths refused.")
    for source in selected:
        p = Path(source); b.safe_path(p)
        if not allowed_target(b, home, p, plan):
            raise b.Stop("Restore target outside cleanup allowlist.")
    for source in configs:
        p = Path(source); b.safe_path(p)
        if not allowed_config(home, p, plan["options"]):
            raise b.Stop("Restore config outside cleanup allowlist.")
    recovery = Path(receipt["recovery"])
    quarantine = Path(receipt.get("quarantine", receipt.get("trash")))
    actions, conflicts, skipped = [], [], []
    seen = set()
    for record in receipt["moved"]:
        source = record["source"]
        if source not in selected or source in seen:
            raise b.Stop("Unrecognized / duplicate move mapping.")
        seen.add(source)
        index = next(i for i, e in enumerate(plan["targets"], 1) if e["path"] == source)
        original = Path(source)
        saved = quarantine / f"{index:03d}-{original.name}"
        if record["destination"] != str(saved) or not isinstance(record.get("entries"), list):
            raise b.Stop("Restore move mapping / evidence mismatch.")
        expected = [{k: v for k, v in e.items() if k != "mode"} for e in record["entries"]]
        if b.exists(original):
            if content_entries(b, original) == expected:
                skipped.append({"path": source, "reason": "original_content_present"})
                continue
            conflicts.append({"path": source, "reason": "new_or_changed_data_at_original_path"})
            continue
        if not b.exists(saved) or content_entries(b, saved) != expected:
            conflicts.append({"path": str(saved), "reason": "recovery_copy_missing_or_changed"})
            continue
        actions.append({"kind": "copy", "source": str(saved), "destination": source,
                        "evidence_sha256": hashlib.sha256(b.canonical(expected)).hexdigest(),
                        "bytes": sum(e.get("size", 0) for e in expected)})
    after = receipt["config_after"]
    if not isinstance(after, dict):
        raise b.Stop("Invalid config restore evidence.")
    for source, digest in after.items():
        if source not in configs or not re.fullmatch(r"[0-9a-f]{64}", str(digest)):
            raise b.Stop("Unrecognized config restore mapping.")
        original = Path(source)
        saved = recovery / ("claude.json" if original == home / ".claude.json" else Path("dot-claude") / original.relative_to(home / ".claude"))
        data = b.load_json(saved)
        if hasattr(b, "entries"):
            fingerprint = b.fingerprint(saved)
            if fingerprint["content_sha256"] != configs[source]["content_sha256"]:
                raise b.Stop("Config backup no longer matches reviewed content.")
        elif b.tree_entries(saved, hashes=True)[0]["sha256"] != configs[source]["content_sha256"]:
            raise b.Stop("Config backup no longer matches reviewed content.")
        original_digest = hashlib.sha256(b.canonical(data)).hexdigest()
        current = hashlib.sha256(b.canonical(b.load_json(original))).hexdigest() if b.exists(original) else None
        if current == original_digest:
            skipped.append({"path": source, "reason": "original_content_present"})
        elif current is not None and current != digest:
            conflicts.append({"path": source, "reason": "configuration_changed_since_cleanup"})
        else:
            actions.append({"kind": "config", "source": str(saved), "destination": source,
                            "original_sha256": original_digest, "expected_current_sha256": current,
                            "bytes": saved.stat().st_size})
    needed = sum(e["bytes"] for e in actions) + 1024 * 1024
    if shutil.disk_usage(home).free < needed:
        conflicts.append({"path": str(home), "reason": "insufficient_space_for_restore_copies"})
    result = {"status": "restore_preview", "version": APP_VERSION, "home": str(home),
              "plan_id": plan["plan_id"], "batch_id": receipt["batch_id"], "actions": actions,
              "conflicts": conflicts, "skipped": skipped, "blocked": bool(conflicts),
              "recovery_copies_retained": True, "keychain_restored": False,
              "limits": "Filesystem only. Keychain deletion and browser UI deletion require re-login / separate recovery."}
    result["restore_id"] = hashlib.sha256(b.canonical(result)).hexdigest()
    return result


def restore(b, plan_path: Path, receipt_path: Path, home: Path, execute=False) -> dict:
    b.require_windows() if hasattr(b, "require_windows") else b.require_macos()
    preview = restore_preview(b, plan_path, receipt_path, home)
    if not execute:
        return preview
    if preview["blocked"]:
        raise b.Stop("Restore conflicts require manual review; no restore writes performed.")
    if not preview["actions"]:
        return {**preview, "status": "already_restored"}
    if b.processes():
        raise b.Stop("Claude / related processes must exit normally before restore.")
    b.terminal_confirm("RESTORE " + preview["restore_id"], preview)
    if restore_preview(b, plan_path, receipt_path, home)["restore_id"] != preview["restore_id"] or b.processes():
        raise b.Stop("Restore state changed during confirmation; preview and confirm again.")
    log_path = receipt_path.with_name(receipt_path.stem + ".restore-" + uuid.uuid4().hex + ".receipt.json")
    plan = b.load_json(plan_path)
    metadata(b, log_path, home, plan)
    log = {"status": "partial", "restore_id": preview["restore_id"], "actions": [],
           "recovery_copies_retained": True}
    try:
        if hasattr(b, "entries"):
            b.atomic_json(log_path, log, new=True)
        else:
            b.atomic_json(log_path, log, overwrite=False)
        for action in preview["actions"]:
            source, destination = Path(action["source"]), Path(action["destination"])
            b.safe_path(destination)
            if b.processes():
                raise b.Stop("Claude started during restore; remaining actions stopped.")
            record = {**action, "completed": False}
            log["actions"].append(record); b.atomic_json(log_path, log)
            # Recheck both the saved copy and original destination per action.
            if action["kind"] == "copy":
                if b.exists(destination) or hashlib.sha256(b.canonical(content_entries(b, source))).hexdigest() != action["evidence_sha256"]:
                    raise b.Stop("Restore copy / destination changed; no overwrite performed.")
            else:
                current = hashlib.sha256(b.canonical(b.load_json(destination))).hexdigest() if b.exists(destination) else None
                if current != action["expected_current_sha256"]:
                    raise b.Stop("Config changed during restore; no overwrite performed.")
                if hashlib.sha256(b.canonical(b.load_json(source))).hexdigest() != action["original_sha256"]:
                    raise b.Stop("Saved config changed during restore.")
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            b.safe_path(destination.parent)
            progress("restoring_verified_copy")
            if action["kind"] == "config":
                b.atomic_json(destination, b.load_json(source))
                if hashlib.sha256(b.canonical(b.load_json(destination))).hexdigest() != action["original_sha256"]:
                    raise b.Stop("Restored config verification failed.")
            else:
                if source.is_dir():
                    shutil.copytree(source, destination, symlinks=True)
                else:
                    # Exclusive creation prevents silently replacing new data.
                    with source.open("rb") as src, destination.open("xb") as dst:
                        shutil.copyfileobj(src, dst)
                    shutil.copystat(source, destination)
                if content_entries(b, source) != content_entries(b, destination):
                    raise b.Stop("Restored copy verification failed.")
            record["completed"] = True; b.atomic_json(log_path, log)
        log["status"] = "restored"; b.atomic_json(log_path, log)
        return {"status": "restored", "restore_receipt": str(log_path), "restored_count": len(log["actions"]),
                "recovery_copies_retained": True, "keychain_restored": False}
    except (Exception, KeyboardInterrupt):
        log["status"] = "partial"
        failed = False
        try:
            b.atomic_json(log_path, log)
        except (Exception, KeyboardInterrupt):
            failed = True
        b.emit({"status": "partial_restore", "restore_receipt": str(log_path),
                "latest_actions": log["actions"], "receipt_update_failed": failed,
                "recovery_copies_retained": True, "remaining_actions_executed": False})
        raise b.Stop("Restore stopped; keep recovery copies and review the partial restore receipt.") from None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Read-only runtime, package and capability checks")
    p = sub.add_parser("restore", help="Preview conflicts; use --execute for confirmed filesystem restore")
    p.add_argument("--plan", type=Path, required=True)
    p.add_argument("--receipt", type=Path, required=True)
    p.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    try:
        home = Path.home().absolute()
        result = doctor(home, sys.platform) if args.command == "doctor" else restore(
            backend(sys.platform), args.plan.absolute(), args.receipt.absolute(), home, args.execute)
        mac.emit(result); return 0
    except (mac.Stop, OSError, ValueError, KeyError, TypeError, EOFError, KeyboardInterrupt):
        mac.emit({"status": "stopped", "message": "Check / restore stopped. Preserve recovery materials; private contents withheld."})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
