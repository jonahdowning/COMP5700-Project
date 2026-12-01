"""Task-2: Comparator.

Compares the two KDE YAML files produced by Task-1 by element name and by
(element name, requirement) pairs.
"""

from __future__ import annotations

import os
from pathlib import Path

import yaml

NO_NAME_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
NO_REQ_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"


def _load_one(path: str | os.PathLike) -> dict:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"YAML file not found: {path}")
    if path.suffix.lower() not in (".yaml", ".yml"):
        raise ValueError(f"Expected a .yaml file: {path}")
    try:
        data = yaml.safe_load(path.read_text()) or {}
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Top level of {path} must be a mapping of elements")
    for key, element in data.items():
        if not isinstance(element, dict) or "name" not in element:
            raise ValueError(f"Element {key!r} in {path} must have a 'name'")
        reqs = element.get("requirements") or []
        if not isinstance(reqs, list):
            raise ValueError(f"Element {key!r} in {path} has non-list requirements")
    return data


def load_kde_yamls(path1: str | os.PathLike, path2: str | os.PathLike) -> tuple[dict, dict]:
    """Function 1: load and validate the two Task-1 YAML files."""
    return _load_one(path1), _load_one(path2)


def _name_to_reqs(kdes: dict) -> dict[str, set[str]]:
    result: dict[str, set[str]] = {}
    for element in kdes.values():
        name = str(element["name"]).strip()
        result.setdefault(name, set()).update(str(r).strip() for r in element.get("requirements") or [])
    return result


def diff_element_names(kdes1: dict, kdes2: dict, output_path: str | os.PathLike) -> list[str]:
    """Function 2: element names present in one file but not the other, one per line."""
    names1, names2 = set(_name_to_reqs(kdes1)), set(_name_to_reqs(kdes2))
    diff = sorted(names1 ^ names2)
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(("\n".join(diff) if diff else NO_NAME_DIFF) + "\n")
    return diff


def diff_element_requirements(kdes1: dict, kdes2: dict,
                              output_path: str | os.PathLike) -> list[tuple[str, str]]:
    """Function 3: (NAME, REQU) pairs present in one file but not the other.

    Covers both an element missing from one file (all of its requirements are
    reported) and an element whose requirement list changed.
    """
    map1, map2 = _name_to_reqs(kdes1), _name_to_reqs(kdes2)
    diff: list[tuple[str, str]] = []
    for name in sorted(set(map1) | set(map2)):
        for req in sorted(map1.get(name, set()) ^ map2.get(name, set())):
            diff.append((name, req))
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(f"{name},{req}" for name, req in diff) if diff else NO_REQ_DIFF
    path.write_text(body + "\n")
    return diff
