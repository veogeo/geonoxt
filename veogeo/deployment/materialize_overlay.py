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
    parser.add_argument(
        "--exclude-local-env-files",
        action="store_true",
        help="Remove all .env* files at every depth from the generated source (for image build contexts).",
    )
    args = parser.parse_args()

    root = args.repo_root.resolve()
    output = args.output.resolve()
    target_root = (root / "veogeo" / "target").resolve()
    if not output.is_relative_to(target_root) or output == target_root:
        raise SystemExit("Overlay output must be inside veogeo/target/")

    patch_names = (
        "geonode-cloud-overlay.patch",
        "geonode-thumbnail-storage-delivery.patch",
        "geonode-taskferry-dependencies.patch",
        "geonode-taskferry-django6-dependencies.patch",
        "geonode-numpy2-compat.patch",
        "geonode-django6-permission-ordering.patch",
        "geonode-taskferry-management-command.patch",
        "geonode-taskferry-resource-service.patch",
        "geonode-taskferry-runtime.patch",
        "geonode-taskferry-set-permissions.patch",
        "geonode-taskferry-strict-routing.patch",
        "geonode-taskferry-task-options.patch",
        "geonode-taskferry-settings-compat.patch",
        "geonode-taskferry-simple-tasks.patch",
        "geonode-taskferry-geoserver-tasks.patch",
        "geonode-taskferry-upload-harvesting.patch",
        "geonode-cog-publication.patch",
        "geonode-taskferry-import-logging.patch",
        "geonode-taskferry-django-task-tests.patch",
        "geonode-taskferry-upload-test-compat.patch",
        "geonode-taskferry-workflow-leases.patch",
        "geonode-taskferry-policies.patch",
        "geonode-taskferry-runtime-compat.patch",
        "geonode-taskferry-cloudtasks-queue-id.patch",
        "geonode-gcs-storage-dependency.patch",
        "geonode-cloudrun-static-build.patch",
        "geonode-thumbnail-storage-consumers.patch",
        "geonode-taskferry-upload-storage-context.patch",
        "geonode-vector-cog-publication-check.patch",
        "geonode-taskferry-callback-service-errors.patch",
        "geonode-remote-geonode-wms-capabilities.patch",
        "geonode-3dtiles-dataset-creation.patch",
        "geonode-3dtiles-storage-content.patch",
        "geonode-3dtiles-globe-placement.patch",
        "geonode-3dtiles-geodetic-convergence.patch",
        "geonode-styled-thumbnail-refresh.patch",
        "geonode-thumbnail-wms-response.patch",
        "geonode-thumbnail-render-validation.patch",
        "geonode-document-preview.patch",
        "geonode-oidc-silent-authorization.patch",
        "geonode-geoserver-userinfo-roles.patch",
    )
    patches = []
    for patch_name in patch_names:
        patch_bytes = (root / "veogeo" / "patches" / patch_name).read_bytes()
        if not patch_bytes.strip():
            print(f"Skipped empty {patch_name}")
            continue
        for marker, replacement in MARKERS.items():
            patch_bytes = patch_bytes.replace(marker, replacement)
        patches.append((patch_name, patch_bytes))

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

        for patch_name, patch_bytes in patches:
            with tempfile.NamedTemporaryFile(prefix="geonode-overlay-", suffix=".patch") as patch_file:
                patch_file.write(patch_bytes)
                patch_file.flush()
                subprocess.run(["git", "apply", "--check", patch_file.name], cwd=staging, check=True)
                subprocess.run(["git", "apply", patch_file.name], cwd=staging, check=True)
            print(f"Applied {patch_name}")

        for source_name, destination_name in (("geonoxt", "geonoxt"), ("docker", "docker")):
            source = root / "veogeo" / "src" / source_name
            destination = staging / destination_name
            shutil.copytree(source, destination, dirs_exist_ok=True, symlinks=True)
        shutil.copy2(root / "veogeo" / "src" / "seed-cloud-demo.sh", staging / "seed-cloud-demo.sh")
        if args.exclude_local_env_files:
            for local_config in staging.rglob(".env*"):
                if local_config.is_file() or local_config.is_symlink():
                    local_config.unlink()
        else:
            # Preserve local Compose behavior. Image builders must opt out so
            # credentials never enter a Docker build context.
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
