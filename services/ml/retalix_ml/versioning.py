"""Feature-schema and code versioning used for lineage and training/serving skew checks."""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import platform
import subprocess
from pathlib import Path

from product_discontinuation import config, features


def feature_version(feature_columns: list[str], horizon: int) -> str:
    """Deterministic identifier of the feature contract: column list + feature-engineering source code.

    Any change to `features.py` or to the model's columns yields a new version, so predictions stored with
    one version can never be silently compared with features produced by different code.
    """
    payload = json.dumps({"columns": list(feature_columns), "horizon": int(horizon),
                          "source": inspect.getsource(features)}, sort_keys=True)
    return f"fs-h{horizon}-{hashlib.sha256(payload.encode()).hexdigest()[:12]}"


def git_commit(default: str = "unknown") -> str:
    env = os.environ.get("GIT_SHA")
    if env:
        return env
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=config.PROJECT_ROOT, capture_output=True,
                             text=True, timeout=5, check=True)
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return default


def file_sha256(path: str | Path, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            digest.update(block)
    return digest.hexdigest()


def environment_versions() -> dict[str, str]:
    import numpy
    import pandas
    import scipy
    import shap
    import sklearn

    return {"python": platform.python_version(), "scikit-learn": sklearn.__version__, "shap": shap.__version__,
            "pandas": pandas.__version__, "numpy": numpy.__version__, "scipy": scipy.__version__}
