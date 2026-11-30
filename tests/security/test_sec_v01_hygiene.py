"""Security hygiene & SEC-01 verification tests."""

from pathlib import Path
import subprocess

SENSITIVE_SAMPLE_PATHS = [
    ".env",
    ".env.local",
    "fin.db",
    "vault.sqlite",
    "vault.sqlcipher",
    "vault.key.json",
    "chase.csv",
    "stanford_fcu.ofx",
    "statement.qfx",
    "private.key",
    "cert.pem",
    "data/vault.db",
    "backups/latest.age",
    "logs/app.log",
]


def test_gitignore_blocks_sensitive_files(repo_root: Path) -> None:
    """SEC-01: Verify root .gitignore ignores all financial DBs, exports, keys, and env files."""
    unignored = []
    for rel in SENSITIVE_SAMPLE_PATHS:
        res = subprocess.run(
            ["git", "check-ignore", "-q", rel],
            cwd=repo_root,
            check=False,
        )
        if res.returncode != 0:
            unignored.append(rel)
    assert not unignored, f"Sensitive paths not ignored by .gitignore: {unignored}"
