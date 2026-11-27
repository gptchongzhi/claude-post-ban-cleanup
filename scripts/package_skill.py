#!/usr/bin/env python3
"""Rebuild the portable skill ZIP from an explicit, non-private allowlist."""
import hashlib
import argparse
import io
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


def build(root: Path) -> bytes:
    files = [root / "SKILL.md", root / "使用说明.md", root / "agents/openai.yaml", root / "LICENSE"]
    files += sorted((root / "references").glob("*.md"))
    files += [root / "references/upstream-license.txt"]
    files += [root / "scripts" / name for name in
              ["local_cleanup.py", "windows_cleanup.py", "browser_inventory.py", "cleanup_support.py", "skill_tools.py"]]
    members = {path.relative_to(root).as_posix(): path.read_bytes() for path in files}
    members["MANIFEST.sha256.json"] = json.dumps({name: hashlib.sha256(data).hexdigest() for name, data in members.items()},
                                                sort_keys=True, indent=2).encode("utf-8")
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, data in sorted(members.items()):
            info = ZipInfo("claude-post-ban-cleanup/" + name, (2026, 10, 10, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify committed ZIP / checksum match source without writing")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    data = build(root)
    output = root / "dist/claude-post-ban-cleanup.zip"
    digest = hashlib.sha256(data).hexdigest()
    checksum = f"{digest}  {output.name}\n"
    if args.check:
        if not output.is_file() or output.read_bytes() != data or output.with_suffix(".zip.sha256").read_text(encoding="ascii") != checksum:
            raise SystemExit("ZIP / checksum differs from source. Run package_skill.py before publishing.")
        print("ZIP and checksum match current source.")
    else:
        output.parent.mkdir(exist_ok=True)
        output.write_bytes(data)
        output.with_suffix(".zip.sha256").write_text(checksum, encoding="ascii")
        print(f"Built {output.name}; SHA256 {digest}")


if __name__ == "__main__":
    main()
