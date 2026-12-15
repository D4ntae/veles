"""Targeted mutation smoke checks for general infrastructure safeguards.

Run explicitly: python tests/check_mutations.py
Only disposable copies are mutated. A timeout, setup error, import error, or
collection error is an invalid run, never evidence that a mutant was caught.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Mutation:
    name: str
    source: str
    old: str
    new: str
    test: str


MUTATIONS = (
    Mutation(
        "allow-unowned-directory",
        "clean.py",
        "not conventional\n",
        "False\n",
        "test_directory_ownership.py::test_unowned_populated_directory_is_never_adopted",
    ),
    Mutation(
        "allow-symlink-component",
        "clean.py",
        "if component.is_symlink():",
        "if False:",
        "test_directory_ownership.py::test_symlink_components_are_rejected",
    ),
    Mutation(
        "omit-rollback-restoration",
        "publication.py",
        "backup.rename(target)",
        "None  # mutation: skip restoring previous files",
        "test_publication.py::test_rename_failures_preserve_previous_copy[commit]",
    ),
    Mutation(
        "delete-backup-after-failed-rollback",
        "publication.py",
        "if committed or not backup.exists():",
        "if True:",
        "test_publication.py::test_rename_failures_preserve_previous_copy[rollback]",
    ),
    Mutation(
        "restore-falsy-secret-disclosure",
        "config.py",
        "elif config_field.secret:",
        "elif config_field.secret and value:",
        "test_documented_config.py::test_all_populated_secret_values_are_redacted",
    ),
    Mutation(
        "accept-files-as-sdk-directories",
        "tools.py",
        '"ok": path.is_dir()',
        '"ok": path.exists()',
        "test_documented_prerequisites.py::test_files_are_not_a_valid_sdk_directory_layout",
    ),
)


def prepare_copy(destination: Path) -> None:
    package = destination / "buildtools"
    package.mkdir(parents=True)
    # Copy only dependency-free infrastructure, not plugins or native sources.
    for name in (
        "__init__.py",
        "clean.py",
        "publication.py",
        "config.py",
        "schema.py",
        "tools.py",
        "errors.py",
        "console.py",
    ):
        shutil.copy2(ROOT / "buildtools" / name, package / name)
    tests = destination / "tests"
    (tests / "unit").mkdir(parents=True)
    shutil.copy2(ROOT / "tests" / "conftest.py", tests / "conftest.py")
    for name in {mutation.test.split("::")[0] for mutation in MUTATIONS}:
        shutil.copy2(ROOT / "tests" / "unit" / name, tests / "unit" / name)
    shutil.copy2(ROOT / "pyproject.toml", destination / "pyproject.toml")


def run_tests(directory: Path, selectors: list[str]) -> tuple[int, int]:
    report = directory / "results.xml"
    environment = os.environ.copy()
    for name in ("PYTEST_ADDOPTS", "PYTEST_PLUGINS", "PYTHONPATH"):
        environment.pop(name, None)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "--tb=short",
            f"--junitxml={report}",
            *selectors,
        ],
        cwd=directory,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if not report.is_file():
        raise RuntimeError(
            f"pytest produced no report:\n{result.stdout}\n{result.stderr}"
        )
    tree = ET.parse(report)
    cases = tree.findall(".//testcase")
    failures = tree.findall(".//testcase/failure")
    if (
        result.returncode not in (0, 1)
        or not cases
        or tree.findall(".//error")
        or tree.findall(".//skipped")
    ):
        raise RuntimeError(f"invalid test run:\n{result.stdout}\n{result.stderr}")
    if result.returncode == 1 and not failures:
        raise RuntimeError(
            f"pytest failed without a failing test:\n{result.stdout}\n{result.stderr}"
        )
    return result.returncode, len(failures)


def main() -> int:
    with tempfile.TemporaryDirectory(
        prefix="veles-infrastructure-mutations-"
    ) as temporary:
        workspace = Path(temporary)
        baseline = workspace / "baseline"
        prepare_copy(baseline)
        status, _ = run_tests(baseline, ["tests/unit"])
        if status != 0:
            raise RuntimeError("baseline tests must pass before mutation checks")
        print("Baseline: PASS", flush=True)
        survivors = []
        for index, mutation in enumerate(MUTATIONS):
            directory = workspace / f"mutant-{index}"
            prepare_copy(directory)
            source = directory / "buildtools" / mutation.source
            text = source.read_text(encoding="utf-8")
            if text.count(mutation.old) != 1:
                raise RuntimeError(f"mutation anchor changed: {mutation.name}")
            changed = text.replace(mutation.old, mutation.new, 1)
            compile(changed, str(source), "exec")
            source.write_text(changed, encoding="utf-8")
            status, failures = run_tests(directory, [f"tests/unit/{mutation.test}"])
            if status == 1:
                print(
                    f"DETECTED: {mutation.name} ({failures} failing cases)", flush=True
                )
            else:
                survivors.append(mutation.name)
                print(f"SURVIVED: {mutation.name}", flush=True)
        print(
            f"Detected {len(MUTATIONS) - len(survivors)}/{len(MUTATIONS)} targeted mutations."
        )
        return 1 if survivors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.TimeoutExpired, ET.ParseError) as error:
        print(f"Mutation check invalid: {error}", file=sys.stderr)
        sys.exit(2)
