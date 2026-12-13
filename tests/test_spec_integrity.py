"""The specification is an input. These tests fail if the build edits it."""

from __future__ import annotations

import hashlib
import re

import pytest

from conftest import ROOT

SPEC_SHA256 = "7301b68e1d26dcd9701bf5abac42df0905b0e277167762e9ca285fdffdf0d805"
CHECKSUMS_SHA256 = "c82430e4913f04ddc3023983c7484ed20df51893ae3c8272bfaa32aa1c32ca42"
SPEC = (ROOT / "CandorLab_Complete_Specification.md").read_bytes().replace(b"\r\n", b"\n")
PARTS = re.split(r"^<!-- ([\w./]+\.md) -->\n", SPEC.decode("utf-8"), flags=re.MULTILINE)


def with_original_name(text: str) -> str:
    """The owner renamed the project from CandorLab to Candor Labs. This undoes exactly that (ADR-22)."""
    for new, old in (("Candor Labs", "CandorLab"), ("candorlabs", "candorlab"), ("CANDORLABS", "CANDORLAB")):
        text = text.replace(new, old)
    return text


def test_consolidated_specification_is_unchanged() -> None:
    assert hashlib.sha256(SPEC).hexdigest() == SPEC_SHA256


@pytest.mark.parametrize(("name", "body"), list(zip(PARTS[1::2], PARTS[2::2], strict=True)))
def test_embedded_documents_match_the_specification(name: str, body: str) -> None:
    expected = re.sub(r"\n\n\n---\n\n\Z", "\n", body).strip()
    assert with_original_name((ROOT / name).read_text(encoding="utf-8")).strip() == expected


def test_supplied_package_files_differ_only_by_name_and_marked_decisions() -> None:
    """Every file in CandorLab_Claude_Code_Specification_v1.zip.

    .gitignore has additions. A line ending in `# Decision D-xx` was added to a template on the owner's
    approval. Without those lines the file must be the supplied one.
    """
    listing = (ROOT / "CHECKSUMS.sha256").read_bytes()
    assert hashlib.sha256(listing).hexdigest() == CHECKSUMS_SHA256
    supplied = dict(reversed(line.split("  ", 1)) for line in listing.decode("utf-8").splitlines())
    assert len(supplied) == 43
    for name, digest in supplied.items():
        content = with_original_name((ROOT / name).read_text(encoding="utf-8")).encode("utf-8")
        if name == ".gitignore":
            content = content.split(b"\n# Added by the build.\n")[0]
        if name.startswith("configs/"):
            content = re.sub(rb"[^\n]+  # Decision D-\d\d\n", b"", content)
        assert hashlib.sha256(content).hexdigest() == digest, name


def test_traceability_names_only_tests_and_files_that_exist() -> None:
    table = (ROOT / "docs/TRACEABILITY.md").read_text(encoding="utf-8")
    sources = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "tests").glob("test_*.py"))
    named = set(re.findall(r"`(test_\w+)`", table))
    assert len(named) > 60
    assert named <= set(re.findall(r"^def (test_\w+)", sources, flags=re.MULTILINE))
    for path in re.findall(r"`([\w/]+\.(?:py|yaml|json|md))`", table):
        assert any((base / path).exists() for base in (ROOT, ROOT / "src/candorlabs", ROOT / "docs")), path


def test_every_acceptance_test_id_is_traced() -> None:
    table = (ROOT / "docs/TRACEABILITY.md").read_text(encoding="utf-8")
    required = set(re.findall(r"^\| (TA-\d+) \|", SPEC.decode("utf-8"), flags=re.MULTILINE))
    assert len(required) == 22
    assert required <= set(re.findall(r"^\| (TA-\d+) \|", table, flags=re.MULTILINE))
