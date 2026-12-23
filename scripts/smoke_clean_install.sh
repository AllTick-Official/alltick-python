#!/usr/bin/env bash
set -euo pipefail
rm -rf dist
python -m build
python -m twine check --strict dist/*
python - <<'PY'
from pathlib import Path
import tarfile, zipfile
for path in Path("dist").iterdir():
    names = zipfile.ZipFile(path).namelist() if path.suffix == ".whl" else tarfile.open(path).getnames()
    for required in ("LICENSE", "py.typed", "alltick-api.json"):
        assert any(required in name for name in names), (path, required)
    assert not any(
        ".env" in name.lower() or "secret" in name.lower() or "token" in name.lower()
        for name in names
    )
PY
for artifact in dist/*.whl dist/*.tar.gz; do
    venv="$(mktemp -d)"
    uv venv --seed "$venv"
    uv pip install --python "$venv/bin/python" "$artifact"
    "$venv/bin/python" -c 'import alltick; assert alltick.__version__ == "0.1.0"'
    "$venv/bin/alltick" doctor
    "$venv/bin/alltick" resolve Apple 腾讯 EUR/USD
    if "$venv/bin/alltick" resolve SPX500; then exit 1; fi
    rm -rf "$venv"
done
