"""Regression tests for the V1.2.0 release gate and generated update manifests."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/publish-hub.yml"
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
COMMIT = "a" * 40
ARTIFACTS = (
    "FluxScope-Manager.exe",
    "FluxScope-ESP32-Flasher.exe",
    "FluxScope-Hub-rndis.bin",
    "FluxScope-Hub-ncm.bin",
    "FluxScope-PC.exe",
)


def step_script(text: str, step_name: str) -> str:
    lines = text.splitlines()
    marker = "      - name: " + step_name
    try:
        start = lines.index(marker)
    except ValueError as exc:
        raise AssertionError(f"Missing workflow step: {step_name}") from exc
    run_line = next((i for i in range(start + 1, len(lines)) if lines[i] == "        run: |"), None)
    if run_line is None:
        raise AssertionError(f"Missing run block for: {step_name}")
    body = []
    for line in lines[run_line + 1:]:
        if line.strip() and len(line) - len(line.lstrip(" ")) < 10:
            break
        body.append(line[10:] if line.startswith(" " * 10) else "")
    return "\n".join(body).rstrip() + "\n"


def run_bash_syntax(script: str, label: str) -> None:
    result = subprocess.run(
        ["bash", "-n"], input=script, text=True, capture_output=True, check=False
    )
    assert result.returncode == 0, f"{label} bash syntax error:\n{result.stderr}"


def test_manifest_generation(manifest_shell: str) -> None:
    match = re.search(r"(?ms)^python - <<'PY'\n(.*?)^PY\s*$", manifest_shell)
    assert match, "Could not extract the release manifest Python block"
    with tempfile.TemporaryDirectory(prefix="fluxscope-release-manifest-") as tmp:
        work = Path(tmp)
        (work / "VERSION").write_text(VERSION + "\n", encoding="utf-8")
        dist = work / "dist"
        dist.mkdir()
        for name in ARTIFACTS:
            (dist / name).write_bytes(("synthetic artifact: " + name).encode("utf-8"))
        for profile in ('rndis','ncm'):
            (dist / f'FluxScope-Hub-{profile}-ota.bin').write_bytes(b'\xe9test-image')
        env = os.environ.copy()
        env.update({
            "GITHUB_RUN_ID": "123456",
            "GITHUB_RUN_ATTEMPT": "2",
            "GITHUB_SHA": COMMIT,
        })
        result = subprocess.run(
            [sys.executable, "-c", match.group(1)],
            cwd=work,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr or result.stdout
        manifest = json.loads((dist / "manifest.json").read_text(encoding="utf-8"))
        pc_manifest = json.loads((dist / "pc-manifest.json").read_text(encoding="utf-8"))
        assert manifest["schema"] == pc_manifest["schema"] == 1
        assert manifest["version"] == pc_manifest["version"] == VERSION
        assert manifest["tag"] == pc_manifest["tag"] == "hub-123456-2"
        assert manifest["commit"] == pc_manifest["commit"] == COMMIT
        assert set(manifest["files"]) == set(ARTIFACTS[:-1])
        assert set(pc_manifest["files"]) == {"FluxScope-PC.exe"}
        for name in ARTIFACTS:
            data = (dist / name).read_bytes()
            info = (pc_manifest if name == "FluxScope-PC.exe" else manifest)["files"][name]
            assert info["size"] == len(data)
            assert info["sha256"] == hashlib.sha256(data).hexdigest()

        # The current updater must accept both legacy asset tags and SemVer tags.
        sys.path.insert(0, str(ROOT / "desktop"))
        from releases import PC_NAME, validate_manifest

        validate_manifest(manifest, "hub-123456-2")
        validate_manifest(pc_manifest, "hub-123456-2")
        semantic = dict(manifest, tag="v" + VERSION)
        validate_manifest(semantic, "v" + VERSION)
        print("PASS: release manifests, artifact SHA256, PC manifest and legacy/SemVer updater compatibility")


def make_mock_tools(folder: Path) -> None:
    gh = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
state_path = Path(os.environ["MOCK_STATE"])
state = json.loads(state_path.read_text())
args = sys.argv[1:]
def save():
    state_path.write_text(json.dumps(state))
if args[:1] == ["api"] and "branches/main" in args[1]:
    print(state["main_sha"])
elif args[:2] == ["release", "list"]:
    print(json.dumps(state["releases"]))
elif args[:2] == ["release", "create"]:
    tag = args[2]
    title = args[args.index("--title") + 1]
    if "--verify-tag" not in args:
        print("missing --verify-tag", file=sys.stderr); sys.exit(2)
    if tag not in state["tags"]:
        print("release tag missing", file=sys.stderr); sys.exit(3)
    assets = [a for a in args[3:] if a.startswith("dist/")]
    state["releases"].append({"tagName": tag, "name": title, "assets": assets})
    save()
    print("mock release created")
else:
    print("unexpected gh command: " + repr(args), file=sys.stderr)
    sys.exit(2)
'''
    git = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
state_path = Path(os.environ["MOCK_STATE"])
state = json.loads(state_path.read_text())
args = sys.argv[1:]
def save():
    state_path.write_text(json.dumps(state))
def tag_name(ref):
    return ref.rsplit("/", 1)[-1]
if args[:1] == ["ls-remote"]:
    ref = args[-1]
    tag = tag_name(ref)
    if tag in state["tags"]:
        print(state["tags"][tag] + "\t" + ref)
elif args[:1] == ["fetch"]:
    src, dst = args[-1].split(":", 1)
    tag = tag_name(src)
    if tag not in state["tags"]:
        sys.exit(1)
    state["local_tags"][tag] = state["tags"][tag]
    save()
elif args[:1] == ["rev-list"]:
    print(state["local_tags"][args[-1]])
elif args[:1] == ["tag"]:
    state["local_tags"][args[1]] = args[2]
    save()
elif args[:1] == ["push"]:
    tag = tag_name(args[-1])
    state["tags"][tag] = state["local_tags"][tag]
    save()
else:
    print("unexpected git command: " + repr(args), file=sys.stderr)
    sys.exit(2)
'''
    for name, content in (("gh", gh), ("git", git)):
        path = folder / name
        if os.name == "nt":
            # Git Bash does not guarantee a python3 executable on Windows.
            script = folder / (name + ".py")
            script.write_text(content, encoding="utf-8")
            executable = sys.executable.replace("\\", "/")
            source = str(script).replace("\\", "/")
            path.write_text('#!/bin/sh\nexec "' + executable + '" "' + source + '" "$@"\n', encoding="utf-8")
        else:
            path.write_text(content, encoding="utf-8")
        path.chmod(0o755)


def run_publish_case(publish_shell: str, state: dict, run_id: str = "123456", ota_enabled: str = "false") -> tuple[subprocess.CompletedProcess, dict]:
    with tempfile.TemporaryDirectory(prefix="fluxscope-release-gate-") as tmp:
        work = Path(tmp)
        (work / "VERSION").write_text(VERSION + "\n", encoding="utf-8")
        (work / "CHANGELOG.md").write_text("# Test release\n", encoding="utf-8")
        bin_dir = work / "bin"
        bin_dir.mkdir()
        make_mock_tools(bin_dir)
        state_path = work / "state.json"
        state_path.write_text(json.dumps(state), encoding="utf-8")
        env = os.environ.copy()
        env.update({
            "PATH": str(bin_dir) + os.pathsep + env.get("PATH", ""),
            "MOCK_STATE": str(state_path),
            "OTA_ENABLED": ota_enabled,
            "GITHUB_REPOSITORY": "jimjury/FluxScope-Hub",
            "GITHUB_SHA": COMMIT,
            "GITHUB_RUN_ID": run_id,
            "GITHUB_RUN_ATTEMPT": "1",
        })
        if os.name == "nt":
            # Git Bash prepends its own git.exe to PATH. Keep this fixture
            # isolated from real repositories and remotes on that platform.
            init = work / "mock-init.sh"
            mock_dir = str(bin_dir).replace("\\", "/")
            init.write_text('git(){ "' + mock_dir + '/git" "$@"; }\ngh(){ "' + mock_dir + '/gh" "$@"; }\n', encoding="utf-8")
            env["BASH_ENV"] = str(init)
        result = subprocess.run(
            ["bash", "-c", publish_shell],
            cwd=work,
            env=env,
            text=True,
            capture_output=True,
            check=False,
        )
        final_state = json.loads(state_path.read_text(encoding="utf-8"))
        return result, final_state


def test_publish_gate(publish_shell: str) -> None:
    base = {"main_sha": COMMIT, "tags": {}, "local_tags": {}, "releases": []}
    result, state = run_publish_case(publish_shell, json.loads(json.dumps(base)))
    assert result.returncode == 0, result.stderr or result.stdout
    assert state["tags"]["v" + VERSION] == COMMIT
    assert state["tags"]["hub-123456-1"] == COMMIT
    assert len(state["releases"]) == 1
    assert state["releases"][0]["name"] == "FluxScope Hub V" + VERSION
    base_assets = {"dist/"+name for name in ARTIFACTS} | {"dist/manifest.json", "dist/pc-manifest.json"}
    ota_assets = {"dist/"+name for name in ("firmware-manifest.json","ota-manifest.json","ota-manifest.sig","FluxScope-Hub-web.bin","FluxScope-Hub-rndis-ota.bin","FluxScope-Hub-ncm-ota.bin")}
    assert set(state["releases"][0]["assets"]) == base_assets, "USB-only release must not expose unsigned OTA files"
    result, signed = run_publish_case(publish_shell, json.loads(json.dumps(base)), ota_enabled="true")
    assert result.returncode == 0, result.stderr or result.stdout
    assert set(signed["releases"][0]["assets"]) == base_assets | ota_assets
    result, unknown = run_publish_case(publish_shell, json.loads(json.dumps(base)), ota_enabled="")
    assert result.returncode != 0 and not unknown["tags"] and not unknown["releases"]

    existing = json.loads(json.dumps(base))
    existing["tags"]["v" + VERSION] = COMMIT
    result, state = run_publish_case(publish_shell, existing, run_id="123457")
    assert result.returncode == 0, result.stderr or result.stdout
    assert state["tags"]["v" + VERSION] == COMMIT
    assert state["tags"]["hub-123457-1"] == COMMIT

    wrong_tag = json.loads(json.dumps(base))
    wrong_tag["tags"]["v" + VERSION] = "b" * 40
    result, state = run_publish_case(publish_shell, wrong_tag, run_id="123458")
    assert result.returncode != 0
    assert not state["releases"], "A mismatched SemVer tag must never publish"

    duplicate = json.loads(json.dumps(base))
    duplicate["releases"] = [{"tagName": "hub-older-1", "name": "FluxScope Hub V" + VERSION}]
    result, state = run_publish_case(publish_shell, duplicate, run_id="123459")
    assert result.returncode != 0
    assert not state["tags"], "A duplicate release must be rejected before tag creation"

    stale = json.loads(json.dumps(base))
    stale["main_sha"] = "b" * 40
    result, state = run_publish_case(publish_shell, stale, run_id="123460")
    assert result.returncode != 0
    assert not state["tags"], "A stale main build must never publish"
    print("PASS: current-main gate, unique release, idempotent SemVer tag, mismatched tag rejection and legacy release tag")


def test_ota_signing_modes(sign_shell: str) -> None:
    sys.path.insert(0, str(ROOT / "tools"))
    import ota_package as ota
    with tempfile.TemporaryDirectory(prefix="fluxscope-release-signing-") as tmp:
        work = Path(tmp)
        dist = work / "dist"
        dist.mkdir()
        web = work / "web"
        for name in ota.REQUIRED:
            p = web / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(name.encode())
        ota.build_bundle(web, dist / ota.ASSETS["web"])
        for profile in ("rndis", "ncm"):
            (dist / ota.ASSETS[profile]).write_bytes(b"\xe9test-image")
        (work / "VERSION").write_text(VERSION, encoding="utf-8")
        if os.name=="nt":shutil.copytree(ROOT / "tools",work / "tools")
        else:(work / "tools").symlink_to(ROOT / "tools", target_is_directory=True)
        priv, pub = work / "test-private.pem", work / "test-public.pem"
        subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(priv)], check=True)
        subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)], check=True)
        output = work / "output"
        def run(private, public):
            output.write_text("", encoding="utf-8")
            for name in ("ota-manifest.json", "ota-manifest.sig"):
                (dist / name).unlink(missing_ok=True)
            env = dict(os.environ, OTA_PRIVATE=private, OTA_PUBLIC=public,
                       GITHUB_OUTPUT=str(output), RUNNER_TEMP=str(work),
                       GITHUB_RUN_ID="123456", GITHUB_RUN_ATTEMPT="1", GITHUB_SHA=COMMIT)
            result = subprocess.run(["bash", "-c", sign_shell], cwd=work, env=env, text=True, capture_output=True)
            return result, output.read_text().strip()
        result, mode = run("", "")
        assert result.returncode == 0 and mode == "enabled=false"
        assert not (dist / "ota-manifest.json").exists() and not (dist / "ota-manifest.sig").exists()
        for private, public in ((priv.read_text(), ""), ("", pub.read_text()), (priv.read_text(), "invalid")):
            result, mode = run(private, public)
            assert result.returncode != 0 and not mode
        result, mode = run(priv.read_text(), pub.read_text())
        assert result.returncode == 0 and mode == "enabled=true", result.stderr
        assert ota.verify(dist, pub)["version"] == VERSION
    print("PASS: unsigned OTA omitted, partial/invalid keys rejected, real signed OTA verified")


def main() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    manifest_shell = step_script(text, "Prepare verified release manifest")
    publish_shell = step_script(text, "Publish only a successful current main build")
    run_bash_syntax(manifest_shell, "manifest preparation")
    run_bash_syntax(publish_shell, "release publishing")
    sign_shell = step_script(text, "Sign and verify combined OTA manifest")
    run_bash_syntax(sign_shell, "OTA signing")
    test_ota_signing_modes(sign_shell)
    assert "needs: [windows, firmware, tests]" in text
    assert "contents: write" in text
    assert "--verify-tag" in publish_shell
    assert "git ls-remote --refs origin" in publish_shell
    assert "git push origin" in publish_shell
    assert "gh release create" in publish_shell
    assert "gh api --method POST" not in publish_shell
    for name in ARTIFACTS:
        assert name in manifest_shell or name in publish_shell, f"Missing release asset: {name}"
    assert (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").startswith("# V" + VERSION + "\n")
    test_manifest_generation(manifest_shell)
    test_publish_gate(publish_shell)
    print("PASS: V1.2 release workflow regression suite")


if __name__ == "__main__":
    main()
