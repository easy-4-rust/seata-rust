"""Prepare pinned Rust 1.85 GNU standard-library inputs in an isolated D/E sysroot.

Does not run rustup, an installer, or any downloaded executable/script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile
import tomllib
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "https://static.rust-lang.org/dist/channel-rust-1.85.0.toml"
MANIFEST_SHA = "009e8b5ff43f12bf644b5e5b9fd89f96453072062a450c623882f64e85405da5"
COMPONENT_SHA = "285e105d25ebdf501341238d4c0594ecdda50ec9078f45095f793a736b1f1ac2"
MARKER = "rust-std-1.85.0-x86_64-unknown-linux-gnu/rust-std-x86_64-unknown-linux-gnu/"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(cache: Path, sysroot: Path):
    for path in [cache, sysroot]:
        assert path.is_absolute() and path.drive.upper() in {"D:", "E:"}
    cache.mkdir(parents=True, exist_ok=True)
    manifest = cache / "channel-rust-1.85.0.toml"
    if not manifest.exists():
        with urllib.request.urlopen(MANIFEST, timeout=60) as response:
            manifest.write_bytes(response.read())
    assert sha(manifest) == MANIFEST_SHA
    parsed = tomllib.loads(manifest.read_text())
    assert parsed["pkg"]["rustc"]["version"].startswith("1.85.0 (4d91de4e4")
    component = parsed["pkg"]["rust-std"]["target"]["x86_64-unknown-linux-gnu"]
    assert component["available"] and component["xz_hash"] == COMPONENT_SHA
    url = component["xz_url"]
    assert url.startswith("https://static.rust-lang.org/dist/2025-02-20/")
    archive = cache / PurePosixPath(url).name
    if not archive.exists():
        with urllib.request.urlopen(url, timeout=60) as response, archive.open("xb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
    assert sha(archive) == COMPONENT_SHA
    record_file = cache / "verified-component.json"
    if sysroot.exists():
        record = json.loads(record_file.read_text())
        assert Path(record["sysroot"]) == sysroot
        actual = {str(p.relative_to(sysroot)).replace("\\", "/"): sha(p)
                  for p in sysroot.rglob("*") if p.is_file()}
        assert actual == record["files"]
        return record
    sysroot.mkdir(parents=True)
    files = {}
    with tarfile.open(archive, "r:xz") as tar:
        for member in tar.getmembers():
            if not member.isfile() or not member.name.startswith(MARKER + "lib/rustlib/"):
                continue
            relative = member.name[len(MARKER):]
            destination = sysroot / relative
            assert ".." not in PurePosixPath(relative).parts
            assert destination.resolve().is_relative_to(sysroot.resolve())
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(tar.extractfile(member).read())
            files[relative] = sha(destination)
    assert any("/libstd-" in name and name.endswith(".rlib") for name in files)
    record = dict(manifest_url=MANIFEST, manifest_sha256=MANIFEST_SHA, component_url=url,
                  component_sha256=COMPONENT_SHA, component_bytes=archive.stat().st_size,
                  compiler_version=parsed["pkg"]["rustc"]["version"], sysroot=str(sysroot), files=files)
    record_file.write_text(json.dumps(record, indent=2) + "\n")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT.parent / ".seata-linux-185-inputs")
    parser.add_argument("--sysroot", type=Path, default=ROOT.parent / ".seata-linux-185-sysroot")
    args = parser.parse_args()
    record = prepare(args.cache.resolve(), args.sysroot.resolve())
    print(json.dumps({key: value for key, value in record.items() if key != "files"}, indent=2))
