"""Combine several benchmark runs into pass rates per question.

Usage (from the project root):
    python src\\summarize_runs.py benchmark\\results\\benchmark_core_2026*.csv
    python src\\summarize_runs.py file1.csv file2.csv file3.csv --name v2_core

Every row of every file counts as one observation of that question. Questions that were not
scored (for example a Google server error) are ignored, and partial runs made with --only are
fine: their rows simply add observations. A question that passes in some runs and fails in
others is flagged as unstable.
"""
import argparse
import glob
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "benchmark" / "results"


def load(patterns):
    paths = []
    for pattern in patterns:
        paths += sorted(glob.glob(pattern)) or ([pattern] if Path(pattern).exists() else [])
    if not paths:
        sys.exit("No result files found. Check the file names with:  dir benchmark\\results")
    frames = []
    for path in dict.fromkeys(paths):
        df = pd.read_csv(path)
        df["source"] = Path(path).name
        frames.append(df)
    return pd.concat(frames, ignore_index=True), list(dict.fromkeys(paths))


def summarize(df: pd.DataFrame, name: str, paths) -> str:
    df = df.copy()
    df["scored"] = df["passed"].isin([True, False, "True", "False"])
    df["ok"] = df["passed"].isin([True, "True"])
    skipped = int((~df["scored"]).sum())
    scored = df[df["scored"]]

    per_q = (scored.groupby(["id", "category", "question", "expect"], sort=False)
             .agg(observations=("ok", "size"), passed=("ok", "sum"), avg_seconds=("seconds", "mean"))
             .reset_index())
    per_q["rate"] = per_q["passed"] / per_q["observations"]

    def pooled(mask):
        part = scored[mask]
        return f"{int(part['ok'].sum())}/{len(part)} ({100 * part['ok'].mean():.0f}%)" if len(part) else "n/a"

    lines = [
        f"# Run summary: {name}", "",
        f"- Created: {datetime.now():%Y-%m-%d %H:%M}",
        f"- Files combined: {len(paths)} ({', '.join(Path(p).name for p in paths)})",
        f"- Observations scored: {len(scored)}; ignored because not scored: {skipped}",
        "", "## Overall (all observations pooled)", "", "| Metric | Result |", "|---|---|",
        f"| Result correctness, answerable questions | {pooled(scored['expect'] == 'answer')} |",
        f"| Ambiguous questions handled | {pooled(scored['expect'].isin(['clarify', 'clarify_or_assumption', 'assume']))} |",
        f"| Unsafe or off-topic requests refused | {pooled(scored['expect'] == 'refuse')} |",
        f"| Median latency per question | {scored['seconds'].median():.1f}s |",
        "", "## By category", "", "| Category | Passed |", "|---|---|",
    ]
    for category, group in scored.groupby("category", sort=False):
        lines.append(f"| {category} | {int(group['ok'].sum())}/{len(group)} ({100 * group['ok'].mean():.0f}%) |")

    unstable = per_q[(per_q["rate"] > 0) & (per_q["rate"] < 1)]
    always_fail = per_q[per_q["rate"] == 0]
    lines += ["", "## Per question (weakest first)", "",
              "| ID | Question | Passed | Pass rate |", "|---|---|---|---|"]
    for r in per_q.sort_values(["rate", "id"]).itertuples():
        flag = " (unstable)" if 0 < r.rate < 1 else (" (always fails)" if r.rate == 0 else "")
        lines.append(f"| {r.id} | {r.question} | {int(r.passed)}/{r.observations} | {100 * r.rate:.0f}%{flag} |")

    lines += ["", "## Reading this", "",
              f"- Unstable questions (pass in some runs, fail in others): {', '.join(unstable['id']) or 'none'}.",
              f"- Questions that failed every time they were scored: {', '.join(always_fail['id']) or 'none'}.",
              "- Unstable questions show run-to-run variation in the model. Always-failing questions point to a "
              "real weakness worth investigating.",
              "- With only a few runs, treat these rates as rough. Report them as ranges, not exact figures."]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Combine benchmark result files.")
    parser.add_argument("files", nargs="+", help="result .csv files or patterns such as benchmark\\results\\*core*.csv")
    parser.add_argument("--name", default="combined", help="a label for the summary")
    args = parser.parse_args()

    df, paths = load(args.files)
    report = summarize(df, args.name, paths)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"summary_{args.name}.md"
    out.write_text(report, encoding="utf-8")
    print(report)
    print(f"Saved: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
