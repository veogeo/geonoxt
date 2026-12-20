#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
PROFILE="$ROOT/deployments/cloud-run/overlays/geonode-cloud-runtime"
cd "$ROOT"
python3 "$PROFILE/verify-environment-lock.py"
if [[ -n "$(git status --porcelain --untracked-files=all -- veogeo/src veogeo/patches)" ]] || [[ -n "$(git ls-files --others --ignored --exclude-standard -- veogeo/src veogeo/patches)" ]]; then
  echo "Overlay inputs must be tracked and clean" >&2
  exit 1
fi
if ! git diff --quiet HEAD --; then
  echo "Commit tracked changes before building" >&2
  exit 1
fi
CONTEXT="$ROOT/veogeo/target/cloudrun-build-source"
python3 veogeo/deployment/materialize_overlay.py --repo-root "$ROOT" --output "$CONTEXT" --exclude-local-env-files
python3 "$PROFILE/verify-environment-lock.py" --context "$CONTEXT"
python3 "$ROOT/veogeo/cloud-automation/deployments/cloud-run/overlays/geonode-cloud-runtime/validate_build_context.py" "$CONTEXT"
python3 - "$CONTEXT/Dockerfile" "$PROFILE/environment.lock.json" <<'PYCODE'
import json, sys
from pathlib import Path
dockerfile, lock = map(Path, sys.argv[1:])
text = dockerfile.read_text()
old = "FROM geonode/geonode-base:latest-ubuntu-26.04"
if text.count(old) != 1:
    raise SystemExit("Unexpected Dockerfile base")
build = json.loads(lock.read_text())["build"]
text = text.replace(old, "FROM " + build["base_image"])
text = text.replace("LABEL maintainer=", "COPY " + build["python_constraints"] + " /opt/noxt-python-constraints.txt\n\nLABEL maintainer=", 1)
text = text.replace("python -m pip install --no-cache-dir -U pip setuptools wheel",
                    "python -m pip install --no-cache-dir --index-url " + build["python_index"]
                    + " -c /opt/noxt-python-constraints.txt -U pip setuptools wheel")
text = text.replace("pip install --no-cache-dir -e .",
                    "pip install --no-cache-dir --no-build-isolation --index-url " + build["python_index"]
                    + " -c /opt/noxt-python-constraints.txt -e .")
start = text.index("RUN apt-get update")
end = text.index("    && sed -i", start)
continuation = chr(92) + "\n"
packages = "".join("    " + name + "=" + version + " " + continuation
                   for name, version in build["apt_packages"].items())
text = text[:start] + ("RUN apt-get update -y && apt-get install -y --no-install-recommends "
                       + continuation + packages) + text[end:]
dockerfile.write_text(text)
PYCODE
IMAGE="${1:?Pass the local image name and tag}"
PLATFORM="$(python3 -c 'import json, sys; print(json.load(open(sys.argv[1]))["build"]["platform"])' "$PROFILE/environment.lock.json")"
docker build --platform "$PLATFORM" --tag "$IMAGE" --file "$CONTEXT/Dockerfile" "$CONTEXT"
