"""Task-1 tests: one per function. The LLM is replaced by a fake so tests run without Gemma."""

from pathlib import Path

import pytest
import yaml

from src.extractor import (
    build_chain_of_thought_prompt,
    build_few_shot_prompt,
    build_zero_shot_prompt,
    dump_llm_outputs,
    extract_kdes,
    load_documents,
)

ROOT = Path(__file__).resolve().parent.parent
REQS = [
    "4.1 Ensure that a user for the container has been created",
    "4.6 Ensure that HEALTHCHECK instructions have been added to container images",
]
SAMPLE_TEXT = """
4.1 Ensure that a user for the container has been created (Automated)
Profile Applicability
4.6 Ensure that HEALTHCHECK instructions have been added to
container images (Automated)
5.4 Ensure that privileged containers are not used (Automated)
"""


def test_load_documents(tmp_path):
    docs = load_documents(ROOT / "docker-cis-v0.pdf", ROOT / "docker-cis-v1.pdf")
    assert [name for name, _ in docs] == ["docker-cis-v0", "docker-cis-v1"]
    assert all("CIS Docker Benchmark" in text for _, text in docs)

    with pytest.raises(FileNotFoundError):
        load_documents(tmp_path / "missing.pdf", ROOT / "docker-cis-v0.pdf")
    not_pdf = tmp_path / "notes.txt"
    not_pdf.write_text("hello")
    with pytest.raises(ValueError):
        load_documents(not_pdf, ROOT / "docker-cis-v0.pdf")
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_text("not really a pdf")
    with pytest.raises(ValueError):
        load_documents(fake_pdf, ROOT / "docker-cis-v0.pdf")


def test_build_zero_shot_prompt():
    prompt = build_zero_shot_prompt(REQS)
    assert isinstance(prompt, str)
    assert REQS[0] in prompt and REQS[1] in prompt
    assert "<requirement id> | <key data element>" in prompt
    assert "Answer:" not in prompt  # zero-shot: no examples
    with pytest.raises(ValueError):
        build_zero_shot_prompt([])


def test_build_few_shot_prompt():
    prompt = build_few_shot_prompt(REQS)
    assert isinstance(prompt, str)
    assert REQS[0] in prompt
    assert prompt.count("Answer:") == 3  # three worked examples


def test_build_chain_of_thought_prompt():
    prompt = build_chain_of_thought_prompt(REQS)
    assert isinstance(prompt, str)
    assert REQS[1] in prompt
    assert "step by step" in prompt.lower()


def test_extract_kdes(tmp_path):
    calls = []

    def fake_llm(prompt):
        calls.append(prompt)
        return "Here you go:\n4.1 | Container User\n4.6 | container user\n5.4 | privileged containers\n"

    kdes, records = extract_kdes("docker-cis-test", SAMPLE_TEXT, generator=fake_llm, output_dir=tmp_path)

    assert len(calls) == 3  # one chunk x three prompt types
    assert [r["prompt_type"] for r in records] == ["zero-shot", "few-shot", "chain-of-thought"]
    saved = yaml.safe_load((tmp_path / "docker-cis-test-kdes.yaml").read_text())
    assert saved == kdes
    by_name = {e["name"]: e["requirements"] for e in kdes.values()}
    # One KDE can map to several requirements
    assert by_name["container user"] == [
        "4.1 Ensure that a user for the container has been created",
        "4.6 Ensure that HEALTHCHECK instructions have been added to container images",
    ]
    assert by_name["privileged containers"] == ["5.4 Ensure that privileged containers are not used"]


def test_dump_llm_outputs(tmp_path):
    records = [{"llm": "google/gemma-3-1b-it", "prompt": "P1", "prompt_type": "zero-shot", "output": "O1"},
               {"llm": "google/gemma-3-1b-it", "prompt": "P2", "prompt_type": "few-shot", "output": "O2"}]
    path = dump_llm_outputs(records, tmp_path / "llm_outputs.txt")
    text = path.read_text()
    assert text.startswith("*LLM Name*\ngoogle/gemma-3-1b-it\n*Prompt Used*\nP1\n*Prompt Type*\nzero-shot\n*LLM Output*\nO1")
    assert text.count("*LLM Name*") == 2
