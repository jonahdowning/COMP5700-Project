"""Task-2 tests: one per function."""

import pytest
import yaml

from src.comparator import (
    NO_NAME_DIFF,
    NO_REQ_DIFF,
    diff_element_names,
    diff_element_requirements,
    load_kde_yamls,
)

KDES_A = {
    "element1": {"name": "container user", "requirements": ["4.1 Ensure a user", "4.2 Ensure base images"]},
    "element2": {"name": "healthcheck", "requirements": ["4.6 Ensure HEALTHCHECK"]},
}
KDES_B = {
    "element1": {"name": "container user", "requirements": ["4.1 Ensure a user"]},
    "element2": {"name": "add instruction", "requirements": ["4.9 Ensure COPY instead of ADD"]},
}


def test_load_kde_yamls(tmp_path):
    a, b = tmp_path / "a-kdes.yaml", tmp_path / "b-kdes.yaml"
    a.write_text(yaml.safe_dump(KDES_A))
    b.write_text(yaml.safe_dump(KDES_B))
    assert load_kde_yamls(a, b) == (KDES_A, KDES_B)

    bad = tmp_path / "bad.yaml"
    bad.write_text("- just\n- a list\n")
    with pytest.raises(ValueError):
        load_kde_yamls(a, bad)
    with pytest.raises(FileNotFoundError):
        load_kde_yamls(a, tmp_path / "missing.yaml")


def test_diff_element_names(tmp_path):
    out = tmp_path / "names.txt"
    assert diff_element_names(KDES_A, KDES_B, out) == ["add instruction", "healthcheck"]
    assert out.read_text() == "add instruction\nhealthcheck\n"

    same = tmp_path / "same.txt"
    assert diff_element_names(KDES_A, KDES_A, same) == []
    assert same.read_text().strip() == NO_NAME_DIFF


def test_diff_element_requirements(tmp_path):
    out = tmp_path / "reqs.txt"
    diff = diff_element_requirements(KDES_A, KDES_B, out)
    assert diff == [
        ("add instruction", "4.9 Ensure COPY instead of ADD"),
        ("container user", "4.2 Ensure base images"),
        ("healthcheck", "4.6 Ensure HEALTHCHECK"),
    ]
    assert out.read_text().splitlines()[1] == "container user,4.2 Ensure base images"

    same = tmp_path / "same.txt"
    assert diff_element_requirements(KDES_B, KDES_B, same) == []
    assert same.read_text().strip() == NO_REQ_DIFF
