# Contributing

```bash
git clone --recurse-submodules <this repository>
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements-dev.lock
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
PYTHONPATH=src .venv/bin/python scripts/smoke_window.py    # opens the real window for a few seconds
```

- Work on a branch and open a pull request. `main` always works, so run the checks above before pushing.
  GitHub runs them only when asked: Actions, Tests, Run workflow.
- **App descriptions** live in `src/tvmanager/data/catalogue.json`, one app per line. Say what the app does and, for
  `protected` and `job`, what stops without it. `junk` needs a reason of its own: being on many lists isn't one.
- **Moving to a newer cleanyourtv:** update the submodule, run `scripts/build_evidence.py`, and review the protected
  list if its test fails.
- **Changing dependencies:** edit `pyproject.toml`, then
  `uv pip compile --universal --python-version 3.10 --generate-hashes --no-header pyproject.toml -o requirements.lock`,
  and the same with `--extra dev` for `requirements-dev.lock`. Update `THIRD_PARTY_NOTICES.md`.
- **The launcher:** `src/tvmanager/data/launcher.apk` is signed with the project's key, which is not in this
  repository. `scripts/build_launcher.py` rebuilds it (Java 17 and the Android SDK). Your copy is signed with your own key, so a TV can't move between your build and a released one without uninstalling the launcher first.
- **Releasing:** change the version in `src/tvmanager/__init__.py` and `CHANGELOG.md`, merge, then push a tag such as
  `v1.0.0`. GitHub builds and tests the Windows app and leaves a draft release. Build the Mac app on a Mac with
  `scripts/build_app.py`, add it and its checksum to the draft, then publish by hand. Use Python from python.org or
  python-build-standalone, because Homebrew's only works
  on the newest macOS. Build outside your home folder, so your user name can't end up in the app.
- Never commit keys, TV addresses, app lists or screenshots from a real TV.
