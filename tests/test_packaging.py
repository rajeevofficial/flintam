"""Every data file under src/flint ships in the package."""
import fnmatch
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_package_data_covers_every_data_file():
    config = tomllib.loads((ROOT / "pyproject.toml").read_text())
    package_data = config["tool"]["setuptools"]["package-data"]
    src = ROOT / "src"
    missing = []
    for path in (src / "flint").rglob("*"):
        if not path.is_file() or path.suffix in (".py", ".pyc") or "__pycache__" in path.parts:
            continue
        package = ".".join(path.parent.relative_to(src).parts)
        patterns = package_data.get(package, []) + package_data.get("*", [])
        if not any(fnmatch.fnmatch(path.name, p) for p in patterns):
            missing.append(str(path.relative_to(src)))
    assert missing == []
