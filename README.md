# COMP5700 Project: CIS Requirement Change Detector and Hadolint Runner

The program compares two versions of the CIS Docker Benchmark. It finds which key data elements (KDEs) and requirements changed between them, maps those changes to [Hadolint](https://github.com/hadolint/hadolint) rules, and runs Hadolint on a folder of Dockerfiles.

## Team

| Name | Banner ID | Email |
|---|---|---|
| Jonah Downing | 904288859 | jmd0178@auburn.edu |
| Mason Boyd | 904287158 | mtb0111@auburn.edu |

## LLM used (Task-1)

**Gemma-3-1B**, instruction-tuned: [`google/gemma-3-1b-it`](https://huggingface.co/google/gemma-3-1b-it), run locally through Hugging Face `transformers` with greedy decoding, so the same input always gives the same output.

## Repository layout

| Path | Contents |
|---|---|
| `src/extractor.py` | Task-1: `load_documents`, `build_zero_shot_prompt`, `build_few_shot_prompt`, `build_chain_of_thought_prompt`, `extract_kdes`, `dump_llm_outputs` |
| `src/comparator.py` | Task-2: `load_kde_yamls`, `diff_element_names`, `diff_element_requirements` |
| `src/executor.py` | Task-3: `load_diff_files`, `map_differences_to_rules`, `run_hadolint`, `write_csv` |
| `tests/` | 13 test cases, one per function |
| `PROMPT.md` | The zero-shot, few-shot and chain-of-thought prompts |
| `outputs/<doc1>__<doc2>/` | Generated YAML, TXT and CSV files for each input pair |
| `main.py` | Runs Task-1 → Task-2 → Task-3 end to end |
| `.github/workflows/tests.yml` | Runs every test on each push and pull request |

The output folder for each input pair contains these files:

- `<doc>-kdes.yaml`: KDEs for each document (Task-1)
- `llm_outputs.txt`: every prompt and Gemma response (Task-1)
- `element_name_differences.txt` and `element_requirement_differences.txt`: the differences (Task-2)
- `hadolint_rules.txt`: the mapped Hadolint rules, `NO DIFFERENCES FOUND`, or `NO MAPPING FOUND` (Task-3)
- `hadolint_results.csv`: `FilePath, DefaultSeverity, RULEID, COUNT` (Task-3)

## Setup

```bash
python3 -m venv comp5700-venv
source comp5700-venv/bin/activate
pip install -r requirements.txt
brew install hadolint            # or download from https://github.com/hadolint/hadolint/releases
huggingface-cli login            # Gemma is gated: accept its license on Hugging Face first
```

## Running

The Dockerfile dataset is **not** included in this repository. Pass its folder with `--dockerfiles`. The folder is searched recursively.

**With the binary** (built with PyInstaller for macOS arm64, about 224 MB, so it is attached to the GitHub [Releases](https://github.com/jonahdowning/COMP5700-Project/releases) page instead of committed). Download it to `dist/comp5700`, run `chmod +x dist/comp5700`, then run it inside the virtual environment above. Hadolint must be on your PATH, and you must be logged in to Hugging Face. Each pair takes about 2–3 minutes the first time.

```bash
./dist/comp5700 docker-cis-v0.pdf docker-cis-v1.pdf --dockerfiles /path/to/dockerfiles
./dist/comp5700 docker-cis-v0.pdf docker-cis-v2.pdf --dockerfiles /path/to/dockerfiles
./dist/comp5700 docker-cis-v1.pdf docker-cis-v2.pdf --dockerfiles /path/to/dockerfiles
./dist/comp5700 docker-cis-v1.pdf docker-cis-v1.pdf --dockerfiles /path/to/dockerfiles
./dist/comp5700 docker-cis-v2.pdf docker-cis-v2.pdf --dockerfiles /path/to/dockerfiles
```

**From source:** `python main.py <pdf1> <pdf2> --dockerfiles <dir>`

**To build the binary:** `./build_binary.sh`. This produces `dist/comp5700`.

**Tests:** `pytest -v`

## Design notes

- **Task-1:** Recommendation titles (for example, `4.1 Ensure that a user for the container has been created`) are parsed from each PDF. They are sent to Gemma in chunks of 20, once with each of the three prompt types. The model's answers in the form `<id> | <KDE>` are merged into one YAML file per document, so one KDE can list several requirements.
- **Task-3:** Only CIS section 4, *Container Images and Build File*, is about Dockerfiles. Each section-4 recommendation is mapped to the Hadolint rules that check the same thing. For example, 4.1 maps to DL3002, 4.6 to DL3057 and 4.9 to DL3020. Recommendations with no Hadolint equivalent, such as 4.5 (content trust) or 4.10 (secrets), map to nothing. When the result is `NO DIFFERENCES FOUND` or `NO MAPPING FOUND`, every Hadolint rule is used.
- **CI:** the tests replace Gemma and Hadolint with fakes, so GitHub Actions does not need the multi-GB model or a Hugging Face token.
