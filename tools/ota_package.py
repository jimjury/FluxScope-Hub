"""Host-side deterministic OTA package and signed manifest. No production private key in source."""
import hashlib
import json
import re
import struct
import subprocess
from pathlib import Path
import argparse

MAGIC = b"FSWEB1\r\n"
MAX_WEB = 4 * 1024 * 1024
MAX_APP = 3 * 1024 * 1024
MAX_FILES = 512
MAX_PATH = 60  # SPIFFS object name is 64 bytes including /a/ and NUL
MAX_FILE = 2 * 1024 * 1024
REQUIRED = {"mobile.html", "mobile.js", "mobile.css", "mobile-history.js", "index.html", "portal.js", "portal.css", "network.html",
            "resources.html", "resources.js", "compute.html", "compute.js",
            "cloud-client.js", "fluxscope/index.html", "fluxscope/app.js",
            "fluxscope/style.css", "fluxscope/bridge.js", "fluxscope/gru-worker.js",
            "fluxscope/parquet-worker.js", "fluxscope/task-context.js", "fluxscope/task-profiles.js",
            "fluxscope/task-profiles.css", "fluxscope/experiment-contract.js", "fluxscope/sohuda-kernel.js",
            "fluxscope/experiment-tools.js", "fluxscope/experiment-tools.css",
            "resource-catalog.js", "fluxscope/resource-catalog.js"}
ASSETS = {"rndis": "FluxScope-Hub-rndis-ota.bin",
          "ncm": "FluxScope-Hub-ncm-ota.bin", "web": "FluxScope-Hub-web.bin"}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def path_ok(name):
    return (isinstance(name, str) and 0 < len(name) <= MAX_PATH
            and re.fullmatch(r"[A-Za-z0-9_./-]+", name) is not None
            and ".." not in name
            and all(p not in ("", ".") for p in name.split("/")))

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def inspect_bundle(raw):
    require(12 <= len(raw) <= MAX_WEB and raw[:8] == MAGIC, "invalid web package")
    count = struct.unpack_from(">I", raw, 8)[0]
    require(0 < count <= MAX_FILES, "invalid file count")
    cursor, seen = 12, set()
    for _ in range(count):
        require(cursor + 38 <= len(raw), "truncated header")
        n, size = struct.unpack_from(">HI", raw, cursor)
        h = raw[cursor+6:cursor+38]
        cursor += 38
        require(0 < n <= MAX_PATH and size <= MAX_FILE and cursor+n+size <= len(raw), "invalid entry size")
        name = raw[cursor:cursor+n].decode("ascii")
        cursor += n
        require(path_ok(name) and name not in seen, "unsafe or duplicate path")
        seen.add(name)
        require(hashlib.sha256(raw[cursor:cursor+size]).digest() == h, "entry hash mismatch")
        cursor += size
    require(cursor == len(raw) and REQUIRED <= seen, "trailing data or missing required assets")
    return seen

def build_bundle(source, target):
    source, target = Path(source), Path(target)
    require(source.is_dir(), "web source missing")
    files = []
    total = 12
    for p in sorted(source.rglob("*")):
        require(not p.is_symlink(), "symlink is not permitted")
        if not p.is_file():
            continue
        name = p.relative_to(source).as_posix()
        require(path_ok(name), "unsafe path: " + name)
        size = p.stat().st_size
        total += 38+len(name)+size
        require(size <= MAX_FILE and total <= MAX_WEB and len(files) < MAX_FILES, "package size/count limit")
        raw = p.read_bytes()
        require(len(raw) == size, "source changed during packaging")
        files.append((name.encode("ascii"), raw))
    result = MAGIC + struct.pack(">I", len(files)) + b"".join(
        struct.pack(">HI", len(name), len(raw)) + hashlib.sha256(raw).digest() + name + raw
        for name, raw in files)
    inspect_bundle(result)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(result)
    return len(result)

def asset_info(dist, key):
    p = Path(dist)/ASSETS[key]
    limit = MAX_WEB if key == "web" else MAX_APP
    require(p.is_file() and 0 < p.stat().st_size <= limit, "missing/oversize asset: "+p.name)
    raw = p.read_bytes()
    require(0 < len(raw) <= limit, "asset size limit")
    if key == "web":
        inspect_bundle(raw)
    else:
        require(raw[0] == 0xe9, "not an ESP application image")
    return {"name": p.name, "size": len(raw), "sha256": digest(raw)}

def validate_identity(version, commit, tag):
    require(re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version) is not None, "invalid SemVer")
    require(len(version) < 24 and re.fullmatch(r"[0-9a-f]{40}", commit) is not None, "invalid commit/version")
    require(re.fullmatch(r"(?:hub|huawei)-(?:[0-9]+-[0-9]+|fw-"+re.escape(version)+r")", tag) is not None, "invalid release tag")

def manifest(dist, version, commit, tag):
    validate_identity(version, commit, tag)
    return {"schema": 1, "version": version, "commit": commit, "tag": tag,
            "target": "esp32s3", "flash_bytes": 16777216,
            "firmware": {k: asset_info(dist, k) for k in ("rndis", "ncm")},
            "web": asset_info(dist, "web")}

def sign(dist, key):
    dist = Path(dist)
    subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key), "-out",
                    str(dist/"ota-manifest.sig"), str(dist/"ota-manifest.json")], check=True)

def verify(dist, public_key):
    dist = Path(dist)
    p, s = dist/"ota-manifest.json", dist/"ota-manifest.sig"
    require(p.is_file() and 0 < p.stat().st_size <= 8192, "manifest size")
    require(s.is_file() and 0 < s.stat().st_size <= 128, "signature size")
    subprocess.run(["openssl", "dgst", "-sha256", "-verify", str(public_key),
                    "-signature", str(s), str(p)], check=True, capture_output=True)
    value = json.loads(p.read_bytes())
    require(value == manifest(dist, value["version"], value["commit"], value["tag"]), "manifest or asset mismatch")
    return value

def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="action", required=True)
    b = sub.add_parser("bundle"); b.add_argument("source"); b.add_argument("output")
    m = sub.add_parser("manifest"); m.add_argument("dist"); m.add_argument("version")
    m.add_argument("commit"); m.add_argument("tag")
    for action in ("sign", "verify"):
        s = sub.add_parser(action); s.add_argument("dist"); s.add_argument("key")
    a = p.parse_args()
    if a.action == "bundle":
        print("web bytes:", build_bundle(a.source, a.output))
    elif a.action == "manifest":
        value = manifest(a.dist, a.version, a.commit, a.tag)
        (Path(a.dist)/"ota-manifest.json").write_text(json.dumps(value, indent=2)+"\n", encoding="utf-8")
    elif a.action == "sign":
        sign(a.dist, a.key)
    else:
        print("verified:", verify(a.dist, a.key)["version"])

if __name__ == "__main__":
    main()
