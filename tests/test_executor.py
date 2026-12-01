"""Task-3 tests: one per function. Hadolint is faked so tests do not need it installed."""

import json
import subprocess
from pathlib import Path

import pandas as pd
import pytest

from src import executor
from src.comparator import NO_NAME_DIFF, NO_REQ_DIFF
from src.executor import (
    NO_DIFFERENCES,
    NO_MAPPING,
    load_diff_files,
    map_differences_to_rules,
    run_hadolint,
    write_csv,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dockerfiles"


def test_load_diff_files(tmp_path):
    a, b = tmp_path / "names.txt", tmp_path / "reqs.txt"
    a.write_text(NO_NAME_DIFF + "\n")
    b.write_text("container user,4.1 Ensure a user\n")
    assert load_diff_files(a, b) == (NO_NAME_DIFF, "container user,4.1 Ensure a user")
    with pytest.raises(FileNotFoundError):
        load_diff_files(a, tmp_path / "missing.txt")


def test_map_differences_to_rules(tmp_path):
    out = tmp_path / "rules.txt"
    assert map_differences_to_rules(NO_NAME_DIFF, NO_REQ_DIFF, out) == NO_DIFFERENCES
    assert out.read_text().strip() == NO_DIFFERENCES

    # Only non-Dockerfile CIS sections differ -> no Hadolint rule applies
    assert map_differences_to_rules("tls certificate", "tls certificate,2.6 Ensure TLS", out) == NO_MAPPING
    # Keywords in a non-Dockerfile requirement are ignored too (5.18 is a runtime setting)
    assert map_differences_to_rules(
        NO_NAME_DIFF, "host devices not directly exposed,5.18 Ensure host devices are not exposed", out
    ) == NO_MAPPING
    assert out.read_text().strip() == NO_MAPPING

    rules = map_differences_to_rules(
        "container user",
        "container user,4.1 Ensure that a user for the container has been created\n"
        "copy,4.9 Ensure that COPY is used instead of ADD in Dockerfiles",
        out,
    )
    assert rules == ["DL3002", "DL3020"]
    assert out.read_text() == "DL3002\nDL3020\n"


def _fake_hadolint(monkeypatch):
    def fake_run(cmd, capture_output, text):
        files = [arg for arg in cmd if "Dockerfile" in arg]
        findings = []
        for f in files:
            findings.append({"code": "DL3020", "file": f, "level": "error", "line": 4, "message": "Use COPY"})
            findings.append({"code": "DL3006", "file": f, "level": "warning", "line": 1, "message": "Tag"})
            findings.append({"code": "DL3006", "file": f, "level": "warning", "line": 2, "message": "Tag"})
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(findings), stderr="")

    monkeypatch.setattr(executor.shutil, "which", lambda name: "/usr/bin/hadolint")
    monkeypatch.setattr(executor.subprocess, "run", fake_run)


def test_run_hadolint(tmp_path, monkeypatch):
    _fake_hadolint(monkeypatch)
    rules = tmp_path / "rules.txt"

    rules.write_text(NO_MAPPING + "\n")  # all rules
    df_all = run_hadolint(rules, FIXTURES)
    assert isinstance(df_all, pd.DataFrame)
    assert len(df_all) == 6  # 2 Dockerfiles x 3 findings
    assert set(df_all["RULEID"]) == {"DL3020", "DL3006"}

    rules.write_text("DL3020\n")  # only the listed rule
    df_some = run_hadolint(rules, FIXTURES)
    assert list(df_some["RULEID"]) == ["DL3020", "DL3020"]


def test_write_csv(tmp_path):
    df = pd.DataFrame([
        {"FilePath": "a/Dockerfile", "Line": 1, "RULEID": "DL3006", "DefaultSeverity": "warning", "Message": "m"},
        {"FilePath": "a/Dockerfile", "Line": 2, "RULEID": "DL3006", "DefaultSeverity": "warning", "Message": "m"},
        {"FilePath": "b/Dockerfile", "Line": 4, "RULEID": "DL3020", "DefaultSeverity": "error", "Message": "m"},
    ])
    out = tmp_path / "results.csv"
    write_csv(df, out)
    saved = pd.read_csv(out)
    assert list(saved.columns) == ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]
    assert saved.values.tolist() == [["a/Dockerfile", "warning", "DL3006", 2], ["b/Dockerfile", "error", "DL3020", 1]]

    empty = tmp_path / "empty.csv"
    write_csv(df.iloc[0:0], empty)
    assert empty.read_text().strip() == "FilePath,DefaultSeverity,RULEID,COUNT"
