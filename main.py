"""Run the full pipeline: Extractor (Task-1) -> Comparator (Task-2) -> Executor (Task-3).

Usage:
    python main.py docker-cis-v0.pdf docker-cis-v1.pdf --dockerfiles ./dockerfiles
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from src import comparator, executor, extractor


def run(pdf1: str, pdf2: str, dockerfiles: str, outdir: str, hadolint: str) -> Path:
    docs = extractor.load_documents(pdf1, pdf2)
    out = Path(outdir) / f"{docs[0][0]}__{docs[1][0]}"
    out.mkdir(parents=True, exist_ok=True)
    generator = extractor.GemmaGenerator(cache_dir=Path(outdir) / ".llm_cache")

    # Task-1
    yaml_paths, records = [], []
    for name, text in docs:
        print(f"[Task-1] Extracting KDEs from {name} with {extractor.MODEL_NAME} ...", flush=True)
        _, recs = extractor.extract_kdes(name, text, generator=generator, output_dir=out)
        yaml_paths.append(out / f"{name}-kdes.yaml")
        records.extend(recs)
    extractor.dump_llm_outputs(records, out / "llm_outputs.txt")

    # Task-2
    print("[Task-2] Comparing KDE files ...", flush=True)
    kdes1, kdes2 = comparator.load_kde_yamls(*yaml_paths)
    names_txt, reqs_txt = out / "element_name_differences.txt", out / "element_requirement_differences.txt"
    comparator.diff_element_names(kdes1, kdes2, names_txt)
    comparator.diff_element_requirements(kdes1, kdes2, reqs_txt)

    # Task-3
    print("[Task-3] Mapping differences to Hadolint rules and scanning Dockerfiles ...", flush=True)
    names_text, reqs_text = executor.load_diff_files(names_txt, reqs_txt)
    rules_txt = out / "hadolint_rules.txt"
    mapped = executor.map_differences_to_rules(names_text, reqs_text, rules_txt)
    df = executor.run_hadolint(rules_txt, dockerfiles, hadolint_bin=hadolint)
    executor.write_csv(df, out / "hadolint_results.csv")

    print(f"Rules: {mapped if isinstance(mapped, str) else ', '.join(mapped)}")
    print(f"Hadolint findings: {len(df)}")
    print(f"Outputs written to {out}")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="COMP5700 CIS requirement change detector + Hadolint runner")
    parser.add_argument("pdf1", help="First CIS benchmark PDF, e.g. docker-cis-v0.pdf")
    parser.add_argument("pdf2", help="Second CIS benchmark PDF, e.g. docker-cis-v1.pdf")
    parser.add_argument("--dockerfiles", default="dockerfiles",
                        help="Folder of Dockerfiles to scan (searched recursively). Default: ./dockerfiles")
    parser.add_argument("--outdir", default="outputs", help="Where results go. Default: ./outputs")
    parser.add_argument("--hadolint", default="hadolint", help="Path to the hadolint executable")
    args = parser.parse_args(argv)
    try:
        run(args.pdf1, args.pdf2, args.dockerfiles, args.outdir, args.hadolint)
    except (FileNotFoundError, ValueError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    import multiprocessing

    # Needed in the PyInstaller binary: helper processes started by torch would
    # otherwise re-run main() without arguments.
    multiprocessing.freeze_support()
    sys.exit(main())
