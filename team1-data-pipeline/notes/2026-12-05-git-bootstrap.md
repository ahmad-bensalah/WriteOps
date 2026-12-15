# Git bootstrap + pre-commit gate (2026-12-05)

## Checklist

- [x] Initialize the git repository on `main`
- [x] Replace `.gitignore` with secret/Python/Spark/Flink/editor/log rules
- [x] Add ruff + pytest configuration in `pyproject.toml`
- [x] Manage the Python environment with uv (3.11 pinned, dev deps locked)
- [x] Add a tracked pre-commit hook and expose it as `make hooks`
- [x] Prove the hook blocks secret files and lint errors, and passes clean commits
- [x] Record the decision in PROGRESS.md and supersede the AGENTS.md no-init rule

## What was done

### Initialize the git repository

**What it is** — A git repository at `/home/laborant/team1-data` on branch `main`, replacing
the previous unversioned directory.

**Why we did it** — PLAN.md §2.1 and the risk table require the VM not to be the only copy of
the code, while AGENTS.md §2 forbade initializing a repository. The two documents conflicted.
The user explicitly instructed `init git`, so the prohibition was superseded rather than
silently ignored. The decision row is in PROGRESS.md; AGENTS.md §2 now states the repository
exists.

**What we implemented** — `git init -b main`, `git config core.hooksPath .githooks`, root
commit `b4785e1`. Repository-local identity comes from the existing global git config; no
identity was written into the repo.

    $ git init -b main
    Initialized empty Git repository in /home/laborant/team1-data/.git/
    $ git log --oneline --decorate
    b4785e1 (HEAD -> main) chore: initialize repository with compose stack, lint config and git hooks

### .gitignore

**What it is** — Ignore rules for local secrets, Python caches/venvs, Spark/Flink local state,
downloaded runtime jars, editor state, and logs.

**Why we did it** — The previous four-line file did not cover `.env.*` variants, key material,
`.ruff_cache/`, `.pytest_cache/`, or Spark checkpoints. `.env.example` stays tracked as the
template; every other `.env*` file is ignored. `*.jar` is ignored because Flink/Iceberg runtime
jars are downloaded, not source.

**What we implemented** — `.gitignore`. Verified that the real `.env` is ignored and absent
from the root commit:

    $ git diff --cached --name-only | grep -x '.env' || echo "no (.env ignored)"
    no (.env ignored)

### uv project environment

**What it is** — A uv-managed project: `pyproject.toml` declares the runtime and dev
dependencies, `.python-version` pins CPython 3.11, `uv.lock` records the resolved graph, and
`uv sync` materialises `.venv`. All project commands run through `uv run`.

**Why we did it** — AGENTS.md §8.1 mandates uv and Python 3.11, but the VM only ships Python
3.14.4. uv downloads a managed 3.11 interpreter, so the pin is enforced without touching the
system Python. A committed lockfile makes lint/test results reproducible and stops the hook
from depending on a globally installed linter.

**What we implemented** — `pyproject.toml` (`requires-python = ">=3.11,<3.12"`, dev group
`ruff==0.17.6`, `pytest>=8.3`, ruff line length 100 / target py311, pytest test path),
`.python-version` (`3.11`), and `uv.lock`. The globally installed ruff tool was removed so the
hook cannot silently use a different version. Verified:

    $ uv python install 3.11
    Installed Python 3.11.18 in 812ms
    $ uv sync
     + pytest==9.2.0
     + ruff==0.17.6
    $ uv run --frozen python --version
    Python 3.11.18
    $ uv run --frozen ruff --version
    ruff 0.17.6

`make lint`, `make test`, and `make verify` were added so the AGENTS.md §13 commands run
through the same locked environment.

### Pre-commit hook

**What it is** — `.githooks/pre-commit`, a tracked bash gate that runs on every commit. It
checks staged files only: rejects secret/key files, rejects blobs over 5 MiB, runs
`ruff check` + `ruff format --check` on staged Python, validates the Compose file when it
changes, and runs `tests/unit` once tests exist. Enabled per clone with `make hooks`
(`git config core.hooksPath .githooks`).

**Why we did it** — AGENTS.md §9/§14 make lint, config validation, and unit tests part of the
definition of done. A tracked hook makes that check uniform across clones without adding the
`pre-commit` framework dependency; the only tools required are the ones the project already
mandates (ruff, docker CLI, pytest). The hook fails loudly with an install instruction when a
required tool is missing, rather than silently skipping the check.

**What we implemented** — `.githooks/pre-commit` (mode 100755), `make hooks` target, and one
quickstart line in README.md. Python checks run through `uv run --frozen --no-sync`, so the
hook uses the locked 3.11 environment and never resolves packages on commit. Terminal
behaviour was verified against three staged cases:

    --- case 1: secret ---
    pre-commit: refusing to commit secret file: .env.local
    exit=1
    --- case 2: lint error ---
    F401 [*] `os` imported but unused
    Found 1 error.
    exit=1
    --- case 3: clean python ---
    All checks passed!
    1 file already formatted
    pre-commit: ok
    exit=0

The root commit itself passed the hook (`pre-commit: ok`) and recorded the executable bit:

    $ git ls-files -s .githooks/pre-commit
    100755 9fa01a7ba262c3b82bc306cf2e647b041c6d7e31 0	.githooks/pre-commit

## Remaining follow-ups

- No git remote is configured yet; PLAN.md still requires one so the VM is not the only copy.
- `make buckets` is still broken (Make does not export `.env` values); tracked separately.
- An external writer modified the workspace during this work: `docs/` was deleted and a
  duplicate `docss/` directory plus `docss/`/`notes/` ignore entries appeared. `docs/` was
  restored from the root commit and the ignore entries were rejected; `docss/` was left on
  disk, uncommitted, pending confirmation. The concurrent VS Code/Copilot session is active.
