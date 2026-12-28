#!/usr/bin/env bash
set -euo pipefail
prefix=dist/alltick_real_time_market_data_api
rm -f "$prefix"-*.whl "$prefix"-*.tar.gz
expected_version="$(python -c 'from runpy import run_path; print(run_path("src/alltick/_version.py")["__version__"])')"
python -m build
artifacts=("$prefix"-*.whl "$prefix"-*.tar.gz)
python -m twine check --strict "${artifacts[@]}"
python - "${artifacts[@]}" <<'PY'
from pathlib import Path
import sys, tarfile, zipfile
for path in map(Path, sys.argv[1:]):
    names = zipfile.ZipFile(path).namelist() if path.suffix == ".whl" else tarfile.open(path).getnames()
    for required in ("LICENSE", "py.typed", "alltick-api.json"):
        assert any(required in name for name in names), (path, required)
    assert not any(
        ".env" in name.lower() or "secret" in name.lower() or "token" in name.lower()
        for name in names
    )
PY
venv=""
trap 'if [[ -n "$venv" ]]; then rm -rf "$venv"; fi' EXIT
for artifact in "${artifacts[@]}"; do
    venv="$(mktemp -d)"
    uv venv --seed "$venv"
    uv pip install --python "$venv/bin/python" "$artifact"
    "$venv/bin/python" -I - "$expected_version" <<'PY'
import sys
from importlib.metadata import version
import alltick

assert alltick.__version__ == version("AllTick-Real-time-Market-Data-API") == sys.argv[1]
PY
    "$venv/bin/alltick" doctor
    "$venv/bin/alltick" resolve Apple 腾讯 EUR/USD
    if "$venv/bin/alltick" resolve SPX500; then exit 1; fi
    rm -rf "$venv"
done
