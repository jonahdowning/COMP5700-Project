"""Task-3: Executor.

Maps the Task-2 differences to Hadolint rules, runs Hadolint on a folder of
Dockerfiles, and summarises the findings in a CSV.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pandas as pd

from src.comparator import NO_NAME_DIFF, NO_REQ_DIFF

NO_DIFFERENCES = "NO DIFFERENCES FOUND"
NO_MAPPING = "NO MAPPING FOUND"

# CIS Docker Benchmark section 4 ("Container Images and Build File") is the only
# section about Dockerfiles. Each recommendation maps to the Hadolint rules that
# check the same thing. Recommendations with no Hadolint equivalent map to [].
CIS_TO_HADOLINT: dict[str, list[str]] = {
    "4.1": ["DL3002"],                    # container user -> last USER should not be root
    "4.2": ["DL3006", "DL3007"],          # trusted base images -> tag images, avoid :latest
    "4.3": ["DL3015"],                    # unnecessary packages -> --no-install-recommends
    "4.4": [],                            # image scanning: not a Dockerfile lint
    "4.5": [],                            # content trust: daemon/env setting
    "4.6": ["DL3057"],                    # HEALTHCHECK instruction
    "4.7": ["DL3009", "DL3014"],          # update instructions not alone -> clean lists, use -y
    "4.8": [],                            # setuid/setgid: needs image inspection
    "4.9": ["DL3020"],                    # COPY instead of ADD
    "4.10": [],                           # secrets: no Hadolint rule
    "4.11": ["DL3008", "DL3013", "DL3016", "DL3018", "DL3028", "DL3033", "DL3041"],  # pin package versions
    "4.12": [],                           # signed artifacts: not a Dockerfile lint
}

# Keyword fallback for KDE names that mention a Dockerfile concept directly.
KEYWORD_TO_HADOLINT: dict[str, list[str]] = {
    "healthcheck": ["DL3057"],
    "sudo": ["DL3004"],
    "add instruction": ["DL3020"],
    "copy instruction": ["DL3020"],
    "base image": ["DL3006", "DL3007"],
    "image tag": ["DL3006", "DL3007"],
    "latest tag": ["DL3007"],
    "package version": ["DL3008", "DL3013", "DL3016", "DL3018"],
    "workdir": ["DL3000"],
    "expose": ["DL3011"],
}

_CIS_ID = re.compile(r"(?<![\d.])(4\.\d{1,2})(?![\d.])")


def load_diff_files(path1: str | os.PathLike, path2: str | os.PathLike) -> tuple[str, str]:
    """Function 1: read the two Task-2 TEXT files (names diff, requirements diff)."""
    texts = []
    for raw in (path1, path2):
        path = Path(raw)
        if not path.is_file():
            raise FileNotFoundError(f"Difference file not found: {path}")
        if path.suffix.lower() != ".txt":
            raise ValueError(f"Expected a .txt file: {path}")
        texts.append(path.read_text().strip())
    return texts[0], texts[1]


def map_differences_to_rules(names_text: str, reqs_text: str,
                             output_path: str | os.PathLike) -> list[str] | str:
    """Function 2: decide which Hadolint rules the differences map to and write them out.

    Writes and returns NO DIFFERENCES FOUND, NO MAPPING FOUND, or the sorted
    list of rule IDs (one per line in the file).
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if names_text.strip() == NO_NAME_DIFF and reqs_text.strip() == NO_REQ_DIFF:
        path.write_text(NO_DIFFERENCES + "\n")
        return NO_DIFFERENCES

    rules: set[str] = set()
    for line in (names_text + "\n" + reqs_text).splitlines():
        if line.strip() in (NO_NAME_DIFF, NO_REQ_DIFF):
            continue
        # Requirement lines are "NAME,4.1 Ensure ..."; the CIS id comes after the comma.
        requirement = line.split(",", 1)[1] if "," in line else ""
        match = _CIS_ID.match(requirement.strip())
        if match:
            rules.update(CIS_TO_HADOLINT.get(match.group(1), []))
        else:
            # Bare names (no requirement) and non-Dockerfile CIS sections (1-3, 5-7) are
            # never mapped; every name difference also appears with its requirement.
            continue
        lowered = line.lower()
        for keyword, ids in KEYWORD_TO_HADOLINT.items():
            if keyword in lowered:
                rules.update(ids)

    if not rules:
        path.write_text(NO_MAPPING + "\n")
        return NO_MAPPING
    result = sorted(rules)
    path.write_text("\n".join(result) + "\n")
    return result


def find_dockerfiles(directory: str | os.PathLike) -> list[Path]:
    """Every file under `directory` named like a Dockerfile, or whose content starts with FROM."""
    root = Path(directory)
    if not root.is_dir():
        raise FileNotFoundError(f"Dockerfile directory not found: {root}")
    found = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or any(part.startswith(".") for part in path.relative_to(root).parts):
            continue
        if "dockerfile" in path.name.lower():
            found.append(path)
            continue
        if path.suffix == "" and path.stat().st_size < 1_000_000:
            try:
                head = path.read_text(errors="ignore")[:4000]
            except OSError:
                continue
            if re.search(r"^\s*FROM\s+\S+", head, re.MULTILINE | re.IGNORECASE):
                found.append(path)
    return found


def _read_rules_file(rules_path: Path) -> list[str] | None:
    """Rule IDs from the Task-3 text file, or None meaning 'run every rule'."""
    content = rules_path.read_text().strip()
    if content in (NO_DIFFERENCES, NO_MAPPING) or not content:
        return None
    return [line.strip() for line in content.splitlines() if line.strip()]


def run_hadolint(rules_path: str | os.PathLike, dockerfiles_dir: str | os.PathLike,
                 hadolint_bin: str = "hadolint", batch_size: int = 200) -> pd.DataFrame:
    """Function 3: run Hadolint on every Dockerfile and return the findings as a DataFrame.

    With NO DIFFERENCES FOUND / NO MAPPING FOUND every rule is used (DL3057 is
    off by default in Hadolint, so it is switched on explicitly). Otherwise only
    the listed rules are kept.
    """
    rules_path = Path(rules_path)
    if not rules_path.is_file():
        raise FileNotFoundError(f"Rules file not found: {rules_path}")
    binary = shutil.which(hadolint_bin) or (hadolint_bin if Path(hadolint_bin).is_file() else None)
    if binary is None:
        raise FileNotFoundError(f"Hadolint executable not found: {hadolint_bin}")

    selected = _read_rules_file(rules_path)
    files = find_dockerfiles(dockerfiles_dir)
    columns = ["FilePath", "Line", "RULEID", "DefaultSeverity", "Message"]
    rows = []
    for start in range(0, len(files), batch_size):
        batch = files[start:start + batch_size]
        cmd = [binary, "--no-fail", "-f", "json", "--warning", "DL3057"]
        proc = subprocess.run(cmd + [str(f) for f in batch], capture_output=True, text=True)
        try:
            findings = json.loads(proc.stdout or "[]")
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Hadolint returned invalid JSON: {proc.stderr or proc.stdout}") from exc
        for item in findings:
            rows.append({
                "FilePath": item.get("file"), "Line": item.get("line"),
                "RULEID": item.get("code"), "DefaultSeverity": item.get("level"),
                "Message": item.get("message"),
            })
    df = pd.DataFrame(rows, columns=columns)
    if selected is not None:
        df = df[df["RULEID"].isin(selected)].reset_index(drop=True)
    return df


def write_csv(df: pd.DataFrame, output_path: str | os.PathLike) -> pd.DataFrame:
    """Function 4: CSV with FilePath, DefaultSeverity, RULEID, COUNT (one row per file/rule)."""
    headers = ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]
    if df.empty:
        summary = pd.DataFrame(columns=headers)
    else:
        summary = (df.groupby(["FilePath", "DefaultSeverity", "RULEID"]).size()
                   .reset_index(name="COUNT").sort_values(["FilePath", "RULEID"]))
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    summary.to_csv(path, index=False)
    return summary
