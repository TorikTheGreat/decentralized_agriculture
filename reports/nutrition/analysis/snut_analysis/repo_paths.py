"""Locate the repository root without counting folder levels.

The root is the nearest ancestor directory that contains both `whitepaper/` and
`reports/`. Scripts use SOURCES (local, gitignored source files) and ANALYSIS (this
report's analysis folder) instead of fixed `parents[n]` offsets, so moving folders
does not break them.
"""
from pathlib import Path


def repo_root(start: Path | None = None) -> Path:
    here = (start or Path(__file__)).resolve()
    for d in (here, *here.parents):
        if (d / "whitepaper").is_dir() and (d / "reports").is_dir():
            return d
    raise RuntimeError(f"repository root not found above {here}")


REPO_ROOT = repo_root()
SOURCES = REPO_ROOT / "sources"
ANALYSIS = Path(__file__).resolve().parent.parent
