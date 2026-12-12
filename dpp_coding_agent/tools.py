
import os
import subprocess

from pathlib import Path

from agents import function_tool


# DPP project directory
PROJECT_ROOT = Path(
    os.environ["DPP_PROJECT_PATH"]
).resolve()

EXCLUDED_DIRS = {
    ".git",
    ".venv",
    "env",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    ".mypy_cache"
}

PROTECTED_FILES = {
    ".env",
    ".env.local",
    ".env.production",
    "id_rsa",
    "id_ed25519"
}


def validate_path(filename: str) -> Path:

    path = (PROJECT_ROOT / filename).resolve()

    if not path.is_relative_to(PROJECT_ROOT):
        raise ValueError("Access outside DPP is prohibited")

    if path.name in PROTECTED_FILES:
        raise ValueError("Access to sensitive files is prohibited")

    if any(part in EXCLUDED_DIRS for part in path.relative_to(
        PROJECT_ROOT
    ).parts):
        raise ValueError("Access to excluded directories is prohibited")

    return path


@function_tool
def list_project_files() -> str:
    """List source files and directories in the DPP repository."""

    files = []

    for path in PROJECT_ROOT.rglob("*"):

        if any(part in EXCLUDED_DIRS for part in path.parts):
            continue

        if path.is_file() and path.name not in PROTECTED_FILES:
            files.append(
                str(path.relative_to(PROJECT_ROOT))
            )

    return "\n".join(files[:500])


@function_tool
def read_project_file(filename: str) -> str:
    """Read a source file from the DPP repository."""

    path = validate_path(filename)

    if not path.is_file():
        return "File does not exist"

    if path.stat().st_size > 500_000:
        return "File too large to read"

    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return "Cannot read binary file"


@function_tool
def write_project_file(
    filename: str,
    content: str
) -> str:
    """Create or update a DPP source file.
    Always request human approval before writing.
    """

    path = validate_path(filename)

    if len(content.encode("utf-8")) > 500_000:
        return "File exceeds permitted size"

    exists = path.exists()

    print("\nProposed file change:")
    print(f"File: {path.relative_to(PROJECT_ROOT)}")
    print(f"Operation: {'UPDATE' if exists else 'CREATE'}")
    print(f"Characters: {len(content)}")

    approval = input(
        "\nApply this file change? Type YES to approve: "
    )

    if approval != "YES":
        return "Modification rejected by user"

    path.parent.mkdir(parents=True, exist_ok=True)

    path.write_text(content, encoding="utf-8")

    return f"Successfully updated {filename}"


@function_tool
def run_project_tests() -> str:
    """Run pytest against the DPP test suite."""

    approval = input(
        "\nRun DPP pytest suite? Type YES to approve: "
    )

    if approval != "YES":
        return "Test execution rejected"

    result = subprocess.run(
        ["python", "-m", "pytest", "-q"],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        timeout=120
    )

    return (
        f"Exit code: {result.returncode}\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )
