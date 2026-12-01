# 6. Git and GitHub

[Back to README](../README.md) · [Development environment](05-development-environment.md)

## The basic ideas

- **Git** records versions of files in a repository on your machine.
- A **GitHub** repository is a hosted copy or collaboration point. Git works locally without GitHub.
- The **working tree** is the files as they currently appear on disk, including edits not yet recorded.
- **Staging** selects changes for the next snapshot. `git add` stages files.
- A **commit** is a named, recorded snapshot of staged changes.
- A **branch** is a movable line of commits used to develop work separately. The current branch name can be checked with `git branch --show-current`.
- A **remote** is a named URL for another repository, often hosted on GitHub. `git remote -v` lists configured remotes; none was configured at the time of this audit.
- **Push** sends local commits to a remote; **pull** brings remote commits into the local branch.

GitHub is not required to run this project. No publishing or remote setup is performed by the documentation.

## `.gitignore` and generated files

The root `.gitignore` excludes local or reproducible artifacts: virtual environments, caches, build output, local environment files, generated dataset contents, and research output folders. It preserves `.gitkeep` markers so empty data directories remain visible in Git. Do not put credentials in source or documentation; `.env` files are ignored, while `.env.example` can document non-secret configuration names.

The Python `uv.lock` and frontend `pnpm-lock.yaml` should be tracked. Project manifests declare direct dependency requirements; lockfiles record the resolved dependency versions and integrity data so collaborators can install a consistent set. Do not hand-edit or casually remove them.

The SQLite database and raw/processed dataset contents are excluded because market data may be large, licensed, private, or reproducible from an approved source. The repository tracks only empty directory markers, not downloaded market data.

## A safe daily workflow

Check the current state before editing:

```bash
git status --short
git diff
```

After changes, run the relevant checks, inspect what will be recorded, then stage only intended files:

```bash
git diff --check
git status --short
git add README.md docs/
git diff --cached
```

When the staged changes are understood and ready, a commit can be made with a message that describes the change:

```bash
git commit -m "Document project architecture"
```

If working on an isolated feature, create a branch before editing:

```bash
git switch -c docs/knowledge-transfer
```

Only push or pull when a remote exists and you intend to publish or synchronize. Inspect `git status` and the remote before doing so. This guide does not perform a commit, push, pull, remote change, or history edit.
