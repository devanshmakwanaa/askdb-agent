import json

import pytest

from askdb.report import gap, main, readme_table


def log(marks, **fields):
    return [{"question_id": i, "setup": "single_prompt", "model": "m", "commit": "c", "correct": bool(mark),
             "exact": bool(mark), "steps": [{}], "tokens_in": 1000, "tokens_out": 50, "seconds": 2.0, **fields}
            for i, mark in enumerate(marks)]


@pytest.fixture
def three_logs():
    single = log([1] * 5 + [0] * 15)
    single[4]["exact"] = False
    return {"checked_steps": log([1] * 12 + [0] * 8, setup="checked_steps", steps=[{}] * 6),
            "single_prompt": single,
            "run_and_fix": log([1] * 6 + [0] * 14, setup="run_and_fix", steps=[{}] * 3)}


def test_gap_on_known_logs():
    points, low, high = gap(log([1] * 60 + [0] * 40), log([1] * 50 + [0] * 50))
    assert points == pytest.approx(10.0) and 0 < low < 10 < high < 20


def test_identical_logs_have_no_gap():
    assert gap(log([1, 0, 1]), log([1, 0, 1])) == (0.0, 0.0, 0.0)


def test_gap_pairs_by_question_not_by_order():
    a = log([1, 0, 1, 0])
    assert gap(list(reversed(a)), a) == (0.0, 0.0, 0.0)


@pytest.mark.parametrize("change", ["question_id", "model", "commit"])
def test_unfair_comparisons_are_refused(change):
    with pytest.raises(ValueError, match=change):
        gap(log([1, 0]), log([1, 0], **{change: "different"}))


def test_table_has_every_setup_in_order(three_logs):
    table = readme_table(three_logs)
    assert table.index("Single prompt") < table.index("run and fix") < table.index("checked steps")
    assert "| Single prompt | 25.0% | 20.0% | 1.0 | 1,050 | 2.0 |" in table


def test_a_gap_that_could_be_chance_says_so(three_logs):
    lines = readme_table(three_logs).splitlines()
    small, large = (next(line for line in lines if line.startswith(f"- {name}")) for name in ("Run and fix", "Checked steps"))
    assert "+5.0 points" in small and "could be chance" in small
    assert "+35.0 points" in large and "could be chance" not in large


def test_the_command_fills_the_scores_part_of_the_readme(three_logs, tmp_path, capsys):
    paths = []
    for name, lines in three_logs.items():
        paths.append(tmp_path / f"{name}.jsonl")
        paths[-1].write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    readme = tmp_path / "README.md"
    readme.write_text("# Title\n<!-- scores -->\nold\n<!-- /scores -->\nThe rest ✓\n", encoding="utf-8")
    main([*map(str, paths), "--readme", str(readme)])
    text = readme.read_text(encoding="utf-8")
    assert text.startswith("# Title\n<!-- scores -->\n") and text.endswith("\n<!-- /scores -->\nThe rest ✓\n")
    assert "old" not in text and "| Single prompt | 25.0% |" in text
    assert "20 questions" in capsys.readouterr().out


def test_a_readme_without_the_markers_is_left_alone(three_logs, tmp_path):
    path, readme = tmp_path / "log.jsonl", tmp_path / "README.md"
    path.write_text("".join(json.dumps(line) + "\n" for line in three_logs["single_prompt"]), encoding="utf-8")
    readme.write_text("# Title\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="scores"):
        main([str(path), "--readme", str(readme)])
    assert readme.read_text(encoding="utf-8") == "# Title\n"


def test_the_command_refuses_two_logs_of_one_setup_and_empty_logs(three_logs, tmp_path):
    path, empty = tmp_path / "log.jsonl", tmp_path / "empty.jsonl"
    path.write_text("".join(json.dumps(line) + "\n" for line in three_logs["single_prompt"]), encoding="utf-8")
    empty.write_text("", encoding="utf-8")
    with pytest.raises(SystemExit, match="two logs from single_prompt"):
        main([str(path), str(path)])
    with pytest.raises(SystemExit, match="empty.jsonl is empty"):
        main([str(path), str(empty)])
