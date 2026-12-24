"""Download BIRD's questions and database, and refuse anything that isn't the exact version this project uses.

BIRD Mini-Dev is CC BY-SA 4.0, by the BIRD team: https://bird-bench.github.io
"""

import argparse
import hashlib
import shutil
import time
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen

QUESTIONS = "https://huggingface.co/datasets/birdsql/bird_mini_dev/resolve/5b256b5a9c17478f06ed6912612e9a14d17065c8/"
DATABASE = "https://drive.usercontent.google.com/download?id=13VLWIwpw5E3d5DUkMvzw7hvHE67a4XkG&export=download&confirm=t"
FILES = {   # where it goes: (where it comes from, SHA-256)
    **{name: (QUESTIONS + name, checksum) for name, checksum in {
        "data/mini_dev_postgresql.jsonl": "ff8b561724d8e643bc906434e9e612cc43a782a385764f1c288ffe82c73cbc2c",
        "baseline_inference/mini_dev_postgresql.jsonl": "f745c324fe3ddc6d1f683d9713e9afe480addf59d71e413dfbccc1333eb11dab",
        "baseline_inference/schemas/postgresql.json": "32b57c6e29601c6b6da629f38472c63b057279a14c4bb2678a20d4663a1d0799",
    }.items()},
    "minidev_0703.zip": (DATABASE, "aeb211c0e39010bbdae3838bb5e8bd27dc446ed77495b1709f85ccc9bf67f2be"),
}
DUMP = "minidev/MINIDEV_postgresql/BIRD_dev.sql"


def fetch(url: str, sha256: str, target: Path) -> None:
    """Download one file, unless the right version is already there."""
    if target.exists() and _sha256(target) == sha256:
        return
    print(f"fetching {target.name}", flush=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    for last_try in (False, False, True):
        try:
            with urlopen(Request(url, headers={"User-Agent": "askdb-agent"}), timeout=60) as source, part.open("wb") as file:
                shutil.copyfileobj(source, file, length=1 << 20)
            break
        except OSError:
            if last_try:
                raise
            time.sleep(20)
    if _sha256(part) != sha256:
        part.unlink()
        raise ValueError(f"{url} gave a different file than expected. The site may be busy, so try again later, "
                         f"or download it in a browser and save it as {target} yourself.")
    part.replace(target)


def unpack(archive: Path, member: str, target: Path) -> None:
    with zipfile.ZipFile(archive) as files:
        if target.exists() and target.stat().st_size == files.getinfo(member).file_size:
            return
        print(f"unpacking {target.name}", flush=True)
        part = target.with_name(target.name + ".part")
        with files.open(member) as source, part.open("wb") as file:
            shutil.copyfileobj(source, file, length=1 << 20)
        part.replace(target)


def fetch_all(data_dir: Path) -> None:
    for name, (url, sha256) in FILES.items():
        fetch(url, sha256, data_dir / name)
    unpack(data_dir / "minidev_0703.zip", DUMP, data_dir / "BIRD_dev.sql")


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m askdb.fetch", description=__doc__.splitlines()[0])
    p.add_argument("--data", type=Path, required=True, help="folder to fill")
    return p


def main(arguments: list[str] | None = None) -> None:
    fetch_all(parser().parse_args(arguments).data)


if __name__ == "__main__":
    main()
