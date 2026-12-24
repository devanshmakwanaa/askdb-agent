"""Turn logs into the README's scores. No number in the README is typed by hand."""

import argparse
import random
import re
from pathlib import Path
from statistics import fmean

from askdb.run import load_log

NAMES = {"single_prompt": "Single prompt", "run_and_fix": "Agent: run and fix", "checked_steps": "Agent: checked steps"}
SCORES = re.compile(r"(?<=<!-- scores -->\n).*?(?=<!-- /scores -->)", re.DOTALL)


def gap(a: list[dict], b: list[dict], resamples: int = 10_000, seed: int = 0) -> tuple[float, float, float]:
    """How many points a scores above b, and the 95% range around that.

    The range comes from drawing the questions again at random, many times, and seeing how much the
    gap moves. Both logs always get the same draw, because they answered the same questions.
    """
    _check_fair([a, b])
    right_in_b = {line["question_id"]: line["correct"] for line in b}
    differences = [line["correct"] - right_in_b[line["question_id"]] for line in a]
    draw = random.Random(seed)
    gaps = sorted(100 * fmean(draw.choices(differences, k=len(differences))) for _ in range(resamples))
    return 100 * fmean(differences), gaps[int(0.025 * resamples)], gaps[int(0.975 * resamples)]


def readme_table(logs: dict[str, list[dict]]) -> str:
    """The score table, then each agent's gap to the single prompt."""
    logs = {setup: logs[setup] for setup in NAMES if setup in logs}
    _check_fair(list(logs.values()))
    first = next(iter(logs.values()))
    lines = [f"Same model for every row (`{first[0]['model']}`), same {len(first)} questions, "
             f"code at commit `{first[0]['commit'][:7]}`.", "",
             "| Setup | Right | BIRD's exact rule | Steps | Tokens | Seconds |", "| --- | --- | --- | --- | --- | --- |"]
    for setup, log in logs.items():
        right, exact = (100 * fmean(line[key] for line in log) for key in ("correct", "exact"))
        steps, seconds = fmean(len(line["steps"]) for line in log), fmean(line["seconds"] for line in log)
        tokens = fmean(line["tokens_in"] + line["tokens_out"] for line in log)
        lines.append(f"| {NAMES[setup]} | {right:.1f}% | {exact:.1f}% | {steps:.1f} | {tokens:,.0f} | {seconds:.1f} |")
    if "single_prompt" in logs and len(logs) > 1:
        lines += ["", "Steps, tokens and seconds are averages per question. Gap to the single prompt:", ""]
        for setup in [setup for setup in logs if setup != "single_prompt"]:
            points, low, high = gap(logs[setup], logs["single_prompt"])
            name = NAMES[setup].removeprefix("Agent: ").capitalize()
            chance = "" if low > 0 or high < 0 else ", so it could be chance"
            lines.append(f"- {name}: **{points:+.1f} points** (95% range: {low:+.1f} to {high:+.1f}{chance})")
    return "\n".join(lines)


def _check_fair(logs: list[list[dict]]) -> None:
    for key in ("question_id", "model", "commit"):
        if len({frozenset(line[key] for line in log) for log in logs}) > 1:
            raise ValueError(f"these logs can't be compared: {key} differs")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m askdb.report", description=__doc__.splitlines()[0])
    p.add_argument("logs", type=Path, nargs="+", metavar="LOG", help="one log per setup, written by askdb.run")
    p.add_argument("--readme", type=Path, help="write the scores between <!-- scores --> and <!-- /scores -->")
    return p


def main(arguments: list[str] | None = None) -> None:
    args = parser().parse_args(arguments)
    logs: dict[str, list[dict]] = {}
    for path in args.logs:
        log = load_log(path)
        if not log:
            raise SystemExit(f"{path} is empty")
        if log[0]["setup"] in logs:
            raise SystemExit(f"these are two logs from {log[0]['setup']}; give one per setup")
        logs[log[0]["setup"]] = log
    table = readme_table(logs)
    print(table)
    if args.readme:
        text = args.readme.read_text(encoding="utf-8")
        if not SCORES.search(text):
            raise SystemExit(f"{args.readme} has no lines <!-- scores --> and <!-- /scores --> to write between")
        args.readme.write_text(SCORES.sub(lambda _: f"\n{table}\n\n", text), encoding="utf-8")


if __name__ == "__main__":
    main()
