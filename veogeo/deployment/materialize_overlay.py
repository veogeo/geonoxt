#!/usr/bin/env python3
"""Create an isolated GeoNode source tree with the GeoNoXT overlay applied."""
from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

MARKERS = {
    b"<VEOGEO_BLANK_CONTEXT>": b" ",
    b"<VEOGEO_SPACE>": b" ",
    b"<VEOGEO_TAB>": b"\t",
    b"<VEOGEO_CR>": b"\r",
}


def tree_signature(path: Path) -> tuple[tuple[str, str], ...]:
    entries = []
    for item in sorted(path.rglob("*")):
        relative_path = item.relative_to(path)
        if "__pycache__" in relative_path.parts or item.suffix == ".pyc" or item.name == ".DS_Store":
            continue
        relative = relative_path.as_posix()
        if item.is_symlink():
            value = "link:" + str(item.readlink())
        elif item.is_file():
            value = "file:" + hashlib.sha256(item.read_bytes()).hexdigest()
        elif item.is_dir():
            value = "dir"
        else:
            value = "other"
        entries.append((relative, value))
    return tuple(entries)


def clear_directory_contents(path: Path) -> None:
    for child in path.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    root = args.repo_root.resolve()
    output = args.output.resolve()
    target_root = (root / "veogeo" / "target").resolve()
    if not output.is_relative_to(target_root) or output == target_root:
        raise SystemExit("Overlay output must be inside veogeo/target/")

    patch_path = root / "veogeo" / "patches" / "geonode-cloud-overlay.patch"
    patch_bytes = patch_path.read_bytes()
    for marker, replacement in MARKERS.items():
        patch_bytes = patch_bytes.replace(marker, replacement)

    output.parent.mkdir(parents=True, exist_ok=True)
    # Keep staging outside the Git checkout so `git apply` cannot target the
    # original worktree instead of the generated copy.
    staging = Path(tempfile.mkdtemp(prefix="geonode-overlay-"))
    try:
        archive = subprocess.run(
            ["git", "archive", "--format=tar", "HEAD"],
            cwd=root,
            check=True,
            stdout=subprocess.PIPE,
        ).stdout
        subprocess.run(["tar", "-xf", "-", "-C", str(staging)], input=archive, check=True)
        # The overlay itself is committed, but it belongs to the checkout, not
        # to the generated GeoNode application source mounted into containers.
        shutil.rmtree(staging / "veogeo", ignore_errors=True)

        with tempfile.NamedTemporaryFile(prefix="geonode-cloud-overlay-", suffix=".patch") as patch_file:
            patch_file.write(patch_bytes)
            patch_file.flush()
            subprocess.run(["git", "apply", "--check", patch_file.name], cwd=staging, check=True)
            subprocess.run(["git", "apply", patch_file.name], cwd=staging, check=True)

        for source_name, destination_name in (("geonoxt", "geonoxt"), ("docker", "docker")):
            source = root / "veogeo" / "src" / source_name
            destination = staging / destination_name
            shutil.copytree(source, destination, dirs_exist_ok=True, symlinks=True)
        shutil.copy2(root / "veogeo" / "src" / "seed-cloud-demo.sh", staging / "seed-cloud-demo.sh")
        # Local credentials stay out of the patch, but remain available to the
        # container exactly as they were with the former whole-checkout mount.
        for local_config in (".env_dev", ".env.geoserver-cloud", ".env_test_cloud"):
            local_path = root / local_config
            if local_path.is_file():
                shutil.copy2(local_path, staging / local_config)

        if output.exists() and tree_signature(output) == tree_signature(staging):
            shutil.rmtree(staging)
            print(f"Overlay source is current at {output}")
            print("OVERLAY_UPDATED=0")
            return

        if output.exists():
            # Keep the mounted directory inode stable; Docker bind mounts keep
            # their original inode if the directory itself is replaced.
            clear_directory_contents(output)
            shutil.copytree(staging, output, dirs_exist_ok=True, symlinks=True)
            shutil.rmtree(staging)
        else:
            shutil.move(str(staging), str(output))
        print(f"Materialized GeoNoXT overlay source at {output}")
        print("OVERLAY_UPDATED=1")
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise


if __name__ == "__main__":
    main()
