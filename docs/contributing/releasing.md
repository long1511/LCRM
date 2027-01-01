# Releasing

A release pushes two images from one commit to the repository's GitHub Container Registry namespace: `ghcr.io/<owner>/lcrm-backend` and `ghcr.io/<owner>/lcrm-frontend`. They carry the same version, so "self-hosting 1.4.2" names one commit rather than an API version and whatever the UI happened to be. Nothing is published to PyPI.

## The whole process

Bump `version` in `backend/pyproject.toml`, open a PR, merge it.

That is the end of the list. Nothing else is typed, and in particular **you do not create the tag**.

On merge to `master`, `.github/workflows/tag-release.yml` reads the version back out of `backend/pyproject.toml`, creates tag `v<version>` on the commit that carried the bump, publishes a GitHub Release with generated notes, and starts `publish.yml`.

`backend/pyproject.toml` is the only place the version is written. Deriving the tag from it rather than typing it is the point: the two cannot disagree if only one of them is ever authored.

!!! tip "Releasing a version already on master"
    Run **Tag release** from the Actions tab. It re-reads the file and releases whatever it says, so a version that predates this workflow can still be cut without an empty commit.

!!! warning "Merging the bump *is* the release"
    There is no separate "publish" button to hold. If you want to land work now and release it later, keep the version bump out of that PR and open a one-line PR when you are ready.

## What this version does and does not cover

`backend/pyproject.toml` versions **the server and the web UI**: both images are built from one tag.

Two versions in this repo are deliberately not part of it:

- **`mobile/pubspec.yaml`** is the Flutter app's own version, and it ships through the Play Store and the App Store on its own schedule. It is not bumped here and does not track this number.
- **`frontend/package.json`** is `0.0.1` and always has been. The web UI ships as the image tagged from the git tag, so nothing reads that field.

## What runs, in order

| Job | What it proves |
| --- | --- |
| `ci-passed` | `tests.yml` passed on exactly these files: the backend suite, the RLS pass, the web checks and the migration check. It does not run the suite again. It accepts the run of the branch that was merged when the files are identical, otherwise waits for the run on the merge commit, and stops the release if that failed. |
| `version` | The tag matches the version in `backend/pyproject.toml`. |
| `frontend-image`, `backend-image` | Build and push the GHCR images, tagged `<version>` and `latest`. Tag refs only. |

`tests.yml` still builds the wheel and starts it from a clean environment outside the source tree, because a missing `INSTALLED_APPS` entry in the hatch `packages` list imports fine from a checkout and fails after `pip install`.

## Rehearsing without publishing

Run **Release** from the Actions tab against a branch. The image jobs are gated on a tag ref, so they skip. The version step says in its own output that it skipped the tag comparison, because a skipped check and a passing one look identical in the Actions UI.

## Version numbers

[PEP 440](https://peps.python.org/pep-0440/), which is what decides whether the GitHub Release is marked as a pre-release. `1.4.0rc1` is a pre-release; `1.4.0.post1` is not.

Tags are `v`-prefixed. Both `v1.4.0` and `1.4.0` trigger `publish.yml`, and `tag-release.yml` checks both spellings before deciding a version is unreleased.

## When something goes wrong

**"No release: a tag for X already exists."** The workflow found the tag and stopped. If that tag is a leftover from an abandoned release, delete both it and its GitHub Release, then re-run **Tag release**.

**The tag and the packaged version disagree.** Only reachable via a hand-pushed tag. Delete the tag and the Release, fix `backend/pyproject.toml`, and let `tag-release.yml` do it.

**A bad image was pushed.** Release a new patch version; it moves `latest` forward. Anyone pinned to the bad version tag has to move off it themselves.

## Bumping the actions

One trap, because it fails at run time rather than at review time: **`astral-sh/setup-uv` has no major or minor tags.** They were removed in v8, so `astral-sh/setup-uv@v10` does not resolve and the step errors. Every reference to it must be a full version (`@v10.0.1`). The `actions/*` and `pnpm/*` actions do publish moving major tags, and are referenced that way.
