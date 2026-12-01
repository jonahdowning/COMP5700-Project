"""Task-1: Extractor.

Reads two CIS benchmark PDFs, builds zero-shot / few-shot / chain-of-thought
prompts, asks Gemma-3-1B to identify key data elements (KDEs) for every
recommendation, and saves one YAML file per document plus a text log of every
LLM call.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Callable, Iterable

import yaml

MODEL_NAME = "google/gemma-3-1b-it"
MAX_PDF_BYTES = 50 * 1024 * 1024
CHUNK_SIZE = 20  # recommendations per prompt; keeps prompts well inside Gemma's context

PROMPT_TYPES = ("zero-shot", "few-shot", "chain-of-thought")

_REC_START = re.compile(r"^(\d+(?:\.\d+)+)\s+([A-Z].*)$")
_REC_END = re.compile(r"^(.*?)\s*\((?:Automated|Manual)\)\s*$")
_LLM_LINE = re.compile(r"^\W*(\d+(?:\.\d+)+)\W*?\s*(?:\||:|-|–|=>|->)\s*(.+?)\s*$")


# --------------------------------------------------------------------------- #
# Function 1: input loading + validation
# --------------------------------------------------------------------------- #
def load_documents(path1: str | os.PathLike, path2: str | os.PathLike) -> list[tuple[str, str]]:
    """Validate two PDF paths and return [(document_name, text), (document_name, text)].

    Validation: argument type, file exists and is a regular file, `.pdf`
    extension, non-empty and below 50 MB, starts with the `%PDF-` magic bytes,
    parses as a PDF, and contains extractable text.
    """
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    documents = []
    for raw in (path1, path2):
        if not isinstance(raw, (str, os.PathLike)) or str(raw).strip() == "":
            raise TypeError(f"Document path must be a non-empty string or path, got {raw!r}")
        path = Path(raw).expanduser()
        if not path.exists():
            raise FileNotFoundError(f"Input document not found: {path}")
        if not path.is_file():
            raise ValueError(f"Input document is not a file: {path}")
        if path.suffix.lower() != ".pdf":
            raise ValueError(f"Input document must be a .pdf file: {path}")
        size = path.stat().st_size
        if size == 0:
            raise ValueError(f"Input document is empty: {path}")
        if size > MAX_PDF_BYTES:
            raise ValueError(f"Input document is larger than 50 MB: {path}")
        with path.open("rb") as fh:
            if not fh.read(5).startswith(b"%PDF-"):
                raise ValueError(f"Input document is not a valid PDF (bad header): {path}")
        try:
            reader = PdfReader(str(path))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
        except (PdfReadError, OSError) as exc:
            raise ValueError(f"Could not read PDF {path}: {exc}") from exc
        if not text.strip():
            raise ValueError(f"No extractable text in PDF: {path}")
        documents.append((path.stem, text))
    return documents


def parse_requirements(text: str) -> list[str]:
    """Pull every recommendation title ("4.1 Ensure ...") out of a CIS benchmark's text."""
    lines = [line.strip() for line in text.splitlines()]
    found: dict[str, str] = {}
    for i, line in enumerate(lines):
        start = _REC_START.match(line)
        if not start:
            continue
        title = start.group(2)
        j = i
        # Titles can wrap onto up to three more lines; stop at the next numbered heading.
        while not _REC_END.match(title) and j < i + 3 and j + 1 < len(lines):
            j += 1
            if _REC_START.match(lines[j]):
                break
            title += " " + lines[j]
        end = _REC_END.match(title)
        if not end or "...." in title or re.search(r"\((?:Automated|Manual)\)", end.group(1)):
            continue
        rec_id = start.group(1)
        # Later occurrences (the body) win over the table of contents.
        found[rec_id] = re.sub(r"\s+", " ", end.group(1)).strip()

    def sort_key(rec_id: str):
        return [int(part) for part in rec_id.split(".")]

    return [f"{rec_id} {found[rec_id]}" for rec_id in sorted(found, key=sort_key)]


# --------------------------------------------------------------------------- #
# Functions 2-4: prompt builders
# --------------------------------------------------------------------------- #
OUTPUT_FORMAT = (
    "Output format: one line per requirement, exactly\n"
    "<requirement id> | <key data element>\n"
    "Do not add any other text."
)


def _format_requirements(requirements: Iterable[str]) -> str:
    reqs = [r.strip() for r in requirements if r and r.strip()]
    if not reqs:
        raise ValueError("At least one requirement is needed to build a prompt")
    return "\n".join(reqs)


def build_zero_shot_prompt(requirements: Iterable[str]) -> str:
    """Zero-shot prompt: task description only, no examples."""
    return (
        "You are a security analyst reading the CIS Docker Benchmark.\n"
        "A key data element (KDE) is the specific configuration item, file, setting, "
        "or resource that a security requirement is about (2 to 5 words).\n"
        "Identify the key data element for each requirement below.\n"
        f"{OUTPUT_FORMAT}\n\n"
        "Requirements:\n"
        f"{_format_requirements(requirements)}\n"
    )


FEW_SHOT_EXAMPLES = (
    "Requirement: 2.2 Ensure the logging level is set to 'info'\n"
    "Answer: 2.2 | logging level\n\n"
    "Requirement: 3.1 Ensure that the docker.service file ownership is set to root:root\n"
    "Answer: 3.1 | docker.service file ownership\n\n"
    "Requirement: 5.10 Ensure that the memory usage for containers is limited\n"
    "Answer: 5.10 | container memory limit\n"
)


def build_few_shot_prompt(requirements: Iterable[str]) -> str:
    """Few-shot prompt: task description plus three worked examples."""
    return (
        "You are a security analyst reading the CIS Docker Benchmark.\n"
        "A key data element (KDE) is the specific configuration item, file, setting, "
        "or resource that a security requirement is about (2 to 5 words).\n"
        "Here are examples:\n\n"
        f"{FEW_SHOT_EXAMPLES}\n"
        "Now identify the key data element for each requirement below.\n"
        f"{OUTPUT_FORMAT}\n\n"
        "Requirements:\n"
        f"{_format_requirements(requirements)}\n"
    )


def build_chain_of_thought_prompt(requirements: Iterable[str]) -> str:
    """Chain-of-thought prompt: asks the model to reason through fixed steps first."""
    return (
        "You are a security analyst reading the CIS Docker Benchmark.\n"
        "A key data element (KDE) is the specific configuration item, file, setting, "
        "or resource that a security requirement is about (2 to 5 words).\n"
        "Think step by step for each requirement:\n"
        "1. Find what the requirement asks to ensure, restrict, or configure.\n"
        "2. Find the object of that action (a file, a daemon setting, a container option, "
        "an image property).\n"
        "3. Shorten that object to a 2-5 word noun phrase. That phrase is the KDE.\n"
        "Example reasoning: '5.10 Ensure that the memory usage for containers is limited' -> "
        "the action is 'limit', the object is 'memory usage for containers' -> "
        "5.10 | container memory limit\n"
        "Reason silently, then write only the final answers.\n"
        f"{OUTPUT_FORMAT}\n\n"
        "Requirements:\n"
        f"{_format_requirements(requirements)}\n"
    )


PROMPT_BUILDERS: dict[str, Callable[[Iterable[str]], str]] = {
    "zero-shot": build_zero_shot_prompt,
    "few-shot": build_few_shot_prompt,
    "chain-of-thought": build_chain_of_thought_prompt,
}


# --------------------------------------------------------------------------- #
# LLM wrapper (Gemma-3-1B via transformers), with an on-disk cache
# --------------------------------------------------------------------------- #
class GemmaGenerator:
    """Callable prompt -> text using Gemma-3-1B. Greedy decoding so runs are repeatable."""

    def __init__(self, model_name: str = MODEL_NAME, cache_dir: str | os.PathLike | None = None,
                 max_new_tokens: int = 512):
        self.model_name = model_name
        self.max_new_tokens = max_new_tokens
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._model = None
        self._tokenizer = None

    def _load(self):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if torch.cuda.is_available():
            device, dtype = "cuda", torch.bfloat16
        elif torch.backends.mps.is_available():
            device, dtype = "mps", torch.bfloat16
        else:
            device, dtype = "cpu", torch.float32
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_name)
        self._model = AutoModelForCausalLM.from_pretrained(self.model_name, dtype=dtype).to(device)
        self._model.eval()

    def _cache_path(self, prompt: str) -> Path | None:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(f"{self.model_name}\n{prompt}".encode()).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def __call__(self, prompt: str) -> str:
        cache = self._cache_path(prompt)
        if cache and cache.exists():
            return json.loads(cache.read_text())["output"]
        if self._model is None:
            self._load()
        import torch

        messages = [{"role": "user", "content": [{"type": "text", "text": prompt}]}]
        inputs = self._tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True,
            return_dict=True, return_tensors="pt",
        ).to(self._model.device)
        with torch.inference_mode():
            generated = self._model.generate(
                **inputs, max_new_tokens=self.max_new_tokens, do_sample=False,
            )
        new_tokens = generated[0][inputs["input_ids"].shape[-1]:]
        output = self._tokenizer.decode(new_tokens, skip_special_tokens=True).strip()
        if cache:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps({"prompt": prompt, "output": output}))
        return output


def normalize_kde_name(name: str) -> str:
    """Reduce an LLM answer to a short lowercase noun phrase.

    Gemma-1B often echoes the whole requirement ("Ensure that the X is set to Y");
    keep just the subject X, plus any " - <path>" qualifier, so the same element
    gets the same name in both documents.
    """
    name = re.sub(r"[*_`\"']", "", name).strip().lower()
    name = re.sub(r"\s+", " ", name).strip(" .;,")
    suffix = ""
    qualifier = re.search(r"\s+-\s+(\S.*)$", name)
    if qualifier:
        suffix, name = " - " + qualifier.group(1), name[:qualifier.start()]
    name = re.sub(r"^ensure\s+(that\s+)?", "", name)
    name = re.sub(r"^(the|a|an|only)\s+", "", name)
    name = re.sub(r"\s+(is|are|has been|have been|should be|must be)\b.*$", "", name)
    name = (name.strip(" .;,") + suffix).strip()
    if re.fullmatch(r"[\d.\s|:-]*", name):  # model echoed the id instead of a name
        return ""
    return name[:80]


def parse_llm_output(output: str, valid_ids: set[str]) -> dict[str, str]:
    """Map requirement id -> KDE name from lines like '4.1 | container user'."""
    result: dict[str, str] = {}
    for line in output.splitlines():
        match = _LLM_LINE.match(line.strip())
        if not match:
            continue
        rec_id, kde = match.group(1), normalize_kde_name(match.group(2))
        if rec_id in valid_ids and kde and rec_id not in result:
            result[rec_id] = kde
    return result


# --------------------------------------------------------------------------- #
# Function 5: run all three prompts through the LLM and write the YAML
# --------------------------------------------------------------------------- #
def extract_kdes(document_name: str, text: str, generator: Callable[[str], str] | None = None,
                 output_dir: str | os.PathLike = "outputs",
                 llm_name: str = MODEL_NAME) -> tuple[dict, list[dict]]:
    """Identify KDEs in one document with the zero-shot, few-shot and CoT prompts.

    Returns (kdes, records). `kdes` is the nested dictionary that is saved to
    `<output_dir>/<document_name>-kdes.yaml`:

        element1:
          name: container user
          requirements:
            - 4.1 Ensure that a user for the container has been created

    `records` holds one entry per LLM call for `dump_llm_outputs`.
    """
    if generator is None:
        generator = GemmaGenerator(cache_dir=Path(output_dir) / ".llm_cache")
    requirements = parse_requirements(text)
    if not requirements:
        raise ValueError(f"No CIS recommendations found in {document_name}")
    by_id = {req.split(" ", 1)[0]: req for req in requirements}

    kde_to_reqs: dict[str, set[str]] = {}
    records: list[dict] = []
    for prompt_type in PROMPT_TYPES:
        builder = PROMPT_BUILDERS[prompt_type]
        for start in range(0, len(requirements), CHUNK_SIZE):
            chunk = requirements[start:start + CHUNK_SIZE]
            prompt = builder(chunk)
            output = generator(prompt)
            records.append({
                "llm": llm_name, "prompt": prompt, "prompt_type": prompt_type,
                "output": output, "document": document_name,
            })
            chunk_ids = {req.split(" ", 1)[0] for req in chunk}
            for rec_id, kde in parse_llm_output(output, chunk_ids).items():
                kde_to_reqs.setdefault(kde, set()).add(by_id[rec_id])

    def sort_key(req: str):
        return [int(part) for part in req.split(" ", 1)[0].split(".")]

    kdes = {
        f"element{i}": {"name": name, "requirements": sorted(kde_to_reqs[name], key=sort_key)}
        for i, name in enumerate(sorted(kde_to_reqs), start=1)
    }
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / f"{document_name}-kdes.yaml").open("w") as fh:
        yaml.safe_dump(kdes, fh, sort_keys=False, allow_unicode=True, width=1000)
    return kdes, records


# --------------------------------------------------------------------------- #
# Function 6: dump every LLM call to a text file
# --------------------------------------------------------------------------- #
def dump_llm_outputs(records: Iterable[dict], output_path: str | os.PathLike) -> Path:
    """Write all LLM calls in the *LLM Name* / *Prompt Used* / *Prompt Type* / *LLM Output* format."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    blocks = []
    for rec in records:
        blocks.append(
            f"*LLM Name*\n{rec['llm']}\n"
            f"*Prompt Used*\n{rec['prompt'].rstrip()}\n"
            f"*Prompt Type*\n{rec['prompt_type']}\n"
            f"*LLM Output*\n{rec['output'].rstrip()}\n"
        )
    path.write_text("\n".join(blocks))
    return path
