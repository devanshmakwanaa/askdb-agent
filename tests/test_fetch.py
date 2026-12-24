import contextlib
import hashlib
import zipfile
from urllib.request import urlopen

import pytest

from askdb.fetch import DUMP, FILES, fetch, fetch_all, unpack
from askdb.questions import ANSWERS, PROMPTS, SCHEMAS


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "source.jsonl"
    path.write_text("the real questions", encoding="utf-8")
    return path


def test_wrong_checksum_is_refused(source, tmp_path):
    with pytest.raises(ValueError, match="questions.jsonl yourself"):
        fetch(source.as_uri(), "0" * 64, tmp_path / "questions.jsonl")
    assert [p.name for p in tmp_path.iterdir()] == ["source.jsonl"]


def test_a_file_is_fetched_once(source, tmp_path):
    target = tmp_path / "new" / "questions.jsonl"
    checksum = sha256(source)
    fetch(source.as_uri(), checksum, target)
    source.unlink()
    fetch(source.as_uri(), checksum, target)      # would fail if it downloaded again
    assert target.read_text(encoding="utf-8") == "the real questions"


def test_a_damaged_file_is_fetched_again(source, tmp_path):
    target = tmp_path / "questions.jsonl"
    target.write_text("half of it", encoding="utf-8")
    fetch(source.as_uri(), sha256(source), target)
    assert target.read_text(encoding="utf-8") == "the real questions"


@pytest.mark.parametrize("failures, works", [(2, True), (3, False)])
def test_a_dropped_connection_is_tried_three_times(source, tmp_path, monkeypatch, failures, works):
    tries = []

    def flaky(*args, **options):
        tries.append(args)
        if len(tries) <= failures:
            raise ConnectionResetError("connection lost")
        return urlopen(*args, **options)
    monkeypatch.setattr("askdb.fetch.urlopen", flaky)
    monkeypatch.setattr("askdb.fetch.time.sleep", lambda _: None)
    with contextlib.nullcontext() if works else pytest.raises(ConnectionResetError):
        fetch(source.as_uri(), sha256(source), tmp_path / "questions.jsonl")
    assert len(tries) == 3 and (tmp_path / "questions.jsonl").exists() == works


def test_unpack_takes_one_file_out_of_the_zip(tmp_path):
    with zipfile.ZipFile(tmp_path / "bird.zip", "w") as archive:
        archive.writestr(DUMP, "CREATE TABLE a (id integer);")
        archive.writestr("minidev/other.sql", "not this one")
    for _ in range(2):    # the second time changes nothing
        unpack(tmp_path / "bird.zip", DUMP, tmp_path / "BIRD_dev.sql")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["BIRD_dev.sql", "bird.zip"]
    assert (tmp_path / "BIRD_dev.sql").read_text(encoding="utf-8") == "CREATE TABLE a (id integer);"


def test_fetch_all_gets_every_file_and_unpacks_the_database(source, tmp_path, monkeypatch):
    with zipfile.ZipFile(tmp_path / "bird.zip", "w") as archive:
        archive.writestr(DUMP, "CREATE TABLE a (id integer);")
    monkeypatch.setattr("askdb.fetch.FILES", {
        "data/questions.jsonl": (source.as_uri(), sha256(source)),
        "minidev_0703.zip": ((tmp_path / "bird.zip").as_uri(), sha256(tmp_path / "bird.zip"))})
    fetch_all(tmp_path / "bird")
    assert (tmp_path / "bird/data/questions.jsonl").exists() and (tmp_path / "bird/BIRD_dev.sql").exists()


def test_the_pinned_files_are_the_ones_the_project_reads():
    assert {path.as_posix() for path in (ANSWERS, PROMPTS, SCHEMAS)} | {"minidev_0703.zip"} == set(FILES)
    for url, checksum in FILES.values():
        assert url.startswith("https://") and len(checksum) == 64 and "main" not in url
