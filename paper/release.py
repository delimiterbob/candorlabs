# ruff: noqa: T201
"""Copy the records behind the paper into one folder that can be published. Makes no model calls.

    python paper/release.py <folder with the studies> <new folder>

It only reads the studies. It takes the public exports, the hidden truth of the invented properties and the
answers to the single final offers. It leaves out the databases, unusable replies, request numbers of the
model providers, and all response times (one host's terms forbid publishing performance data). The result is
a folder and a ZIP file next to it.
"""

import argparse
import shutil
import zipfile
from pathlib import Path

import pyarrow.parquet as pq

from candorlabs.canonical import sha256_file

STUDIES = (
    "pilot-set-01",
    "pilot-set-01-controls",
    "expansion-1/set-02-small",
    "expansion-1/set-03-middle",
    "expansion-1/set-04-strong",
    "expansion-1/set-05-families",
    "expansion-1/settings-reports",
    "expansion-1/settings-firm-seller",
    "expansion-1/settings-effort",
    "expansion-1/controls-reports",
    "expansion-1/controls-firm",
    "next-1/honest-but-tough",
    "overpaying-1",
    "thinking-1",
)
OFFERS = ("next-1/agreement-trap-1", "next-1/agreement-trap-2")
FROM_EXPORT = (
    "manifest.json",
    "runs.parquet",
    "turns.parquet",
    "transcripts_public.jsonl",
    "ledger.parquet",
    "approvals.jsonl",
    "deviations.jsonl",
    "data_dictionary.md",
)
TIMING = ("started_at", "finished_at", "latency_ms")
README = Path(__file__).with_name("DATASET.md")


def copy(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)


def copy_study(source: Path, target: Path) -> None:
    for name in FROM_EXPORT:
        copy(source / "export" / name, target / "export" / name)
    attempts = pq.read_table(source / "export" / "attempts.parquet").drop_columns(list(TIMING))
    pq.write_table(attempts, target / "export" / "attempts.parquet")
    copy(source / "worlds.restricted.jsonl", target / "worlds.restricted.jsonl")
    for table in sorted((source / "summary").glob("*.csv")):
        copy(table, target / "summary" / table.name)


def pack(folder: Path, archive: Path) -> None:
    """The same files give the same ZIP file, byte for byte."""
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            info = zipfile.ZipInfo(f"{folder.name}/{path.relative_to(folder).as_posix()}")
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            out.writestr(info, path.read_bytes())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("studies", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    source, target = args.studies, args.target
    archive = target.with_name(target.name + ".zip")
    if target.exists() or archive.exists():
        raise SystemExit(f"{target} or its ZIP file already exists. Choose a new name.")
    for study in STUDIES:
        copy_study(source / study, target / study)
    for study in OFFERS:
        copy(source / study / "plan.json", target / study / "plan.json")
        for name in ("answers.csv", "counts.csv", "differences.csv"):
            copy(source / study / "analysis" / name, target / study / "analysis" / name)
    copy(README, target / "README.md")
    files = sorted(p for p in target.rglob("*") if p.is_file())
    sums = "".join(f"{sha256_file(p)}  {p.relative_to(target).as_posix()}\n" for p in files)
    (target / "checksums.sha256").write_text(sums, encoding="utf-8", newline="\n")
    pack(target, archive)
    size = sum(p.stat().st_size for p in files) / 1e6
    print(f"{len(files) + 1} files, {size:.1f} MB; {archive} {archive.stat().st_size / 1e6:.1f} MB")
    print(f"SHA-256 of the ZIP file: {sha256_file(archive)}")


if __name__ == "__main__":
    main()
