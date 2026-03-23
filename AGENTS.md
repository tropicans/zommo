# AGENTS.md

## Project Overview

Automates joining and recording Zoom meetings inside a Docker container (Ubuntu 20.04, Xfce, VNC, PulseAudio, FFmpeg, pyautogui). Includes a Flask web UI for meeting management, recording browsing, and live logs. The primary runtime is Linux inside Docker, not a native desktop.

## Repository Layout

- `zoomrec.py` -- main scheduler, Zoom UI automation, recording orchestration, Telegram notifications (1300+ lines).
- `ui_app.py` -- Flask web UI: dashboard, meetings CRUD, recordings, logs, settings. Served via Waitress.
- `ui_backend.py` -- shared backend: CSV I/O, runtime state JSON, recording listing, validation. Imported by both `zoomrec.py` and `ui_app.py`.
- `Dockerfile` -- production image. Exposes VNC (5901) and web UI (8080).
- `res/entrypoint.sh` -- container startup: VNC, Xfce, PulseAudio, then launches `zoomrec.py` and `waitress-serve ui_app:app`.
- `res/xfce.sh` -- Xfce desktop bootstrap.
- `res/requirements.txt` -- Python deps: pyautogui, schedule, psutil, opencv-python, pillow, requests, flask, waitress.
- `res/img/` -- 27 PNG reference images for pyautogui screen matching.
- `res/home/` -- container home directory skeleton (`.config/`, `Desktop/`).
- `templates/` -- Jinja2 templates for the web UI (dashboard, meetings, recordings, logs, settings).
- `static/app.css` -- web UI stylesheet.
- `stitch/` -- UI design reference/mockup artifacts (screen.png + code.html per page).
- `example/` -- sample `Dockerfile`, `meetings.csv`, and `audio/hello.wav`.
- `recordings/` -- default recording output directory (includes `screenshots/` for debug).
- `.github/workflows/` -- CI: `pylint.yml`, `docker-publish.yml`, `codeql.yml`, `snyk.yml`, `snyk-container-analysis.yml`, `stale.yml`, `label.yml`.

## External Rule Files

No `.cursorrules`, `.cursor/rules/`, or `.github/copilot-instructions.md` files exist.

## Build Commands

```bash
docker build -t zoomrec:local .                  # main image
docker build -t zoomrec-custom:local example      # example customization image
python -m pip install -r res/requirements.txt     # local deps for linting/syntax
```

## Run Commands

```bash
python zoomrec.py              # limited local check (needs X11/Zoom for real behavior)
waitress-serve --port=8080 ui_app:app   # web UI standalone
```

Prefer containerized execution; see `docker run` examples in `README.md`.

## Lint Commands

```bash
pylint zoomrec.py ui_app.py ui_backend.py     # primary lint (CI runs pylint on all .py files)
```

CI installs `pylint` on Python 3.8 via `.github/workflows/pylint.yml`. No project-level config for pylint (no `.pylintrc`). A `.ruff_cache/` directory exists from local developer use (ruff 0.12.5), but ruff has no committed config and no CI integration.

## Test Commands

There is no automated test suite. No `pytest`, `unittest`, or `tox` configuration exists. Tests are listed as future work in the README.

```bash
python -m py_compile zoomrec.py       # syntax-only validation
python -m py_compile ui_app.py        # syntax-only validation
python -m py_compile ui_backend.py    # syntax-only validation
```

If you add pytest-based tests:

```bash
pytest path/to/test_file.py               # run one test file
pytest path/to/test_file.py -k test_name  # run a single test by name
```

Update this file with exact commands when tests are added.

## Agent Expectations

- Make targeted changes; preserve the current architecture unless explicitly asked to refactor.
- Favor small, low-risk edits in `zoomrec.py`; it is large, stateful, and tightly coupled to runtime.
- Do not invent tooling not present in the repository.
- Keep container assumptions in mind: most behaviors only work inside Docker/X11.
- Prefer minimal diffs. Do not reformat entire files when touching one function.

## Code Style

- Python, 4-space indentation.
- `snake_case` for functions, variables, parameters.
- `UPPER_CASE` for module-level constants and global mutable state (`ONGOING_MEETING`, `IMG_PATH`, `REC_PATH`).
- `CapWords` for classes (`BackgroundThread`, `HideViewOptionsThread`).
- Keep formatting consistent with surrounding code.
- Only comment non-obvious automation or process behavior.

## Imports

- Explicit imports only; no wildcards.
- Group: standard library first, then third-party, then local (`from ui_backend import ...`).
- One import per line for most cases. Multi-symbol `from` imports (e.g., Flask) are acceptable when the file already does this.

## Types

- The codebase is untyped with no static type checking.
- Do not add large-scale typing churn.
- Minimal type hints on new isolated helpers are fine.

## Naming Conventions

- Match existing domain language: `meet_id`, `meet_pw`, `description`, `duration`.
- Reuse CSV column names: `weekday`, `time`, `duration`, `id`, `password`, `description`, `record`.
- CSV delimiter is semicolon (`CSV_DELIMITER = ";"`).
- Helper names should describe behavior: `join_audio`, `check_connecting`, `exit_process_by_name`.

## Error Handling

- UI automation is failure-prone; code defensively.
- Recoverable `pyautogui` failures: log, optionally screenshot in debug mode, return `False` or continue.
- Setup failures in `main()`: raise to halt startup.
- Prefer specific exceptions; when using broad `except Exception`, log enough context to diagnose.
- `ui_backend.py` uses atomic writes (`tempfile.mkstemp()` + `os.replace()`) with cleanup on exception.

## Logging

- Use the `logging` module. Format: `%(asctime)s %(levelname)s %(message)s`, level `INFO`.
- `info` for milestones (Zoom started, recording started, meeting joined).
- `error` for failures (join failed, recording failed).
- `debug` for repeated status checks.
- Keep messages short and actionable.

## Process and Shell Conventions

- `subprocess.Popen` with `shell=True` and `preexec_fn=os.setsid` for process groups.
- Shutdown via `os.killpg(os.getpgid(pid), signal.SIGQUIT)`.
- `atexit.register()` ensures FFmpeg cleanup.
- `psutil` for process discovery by name.
- Build paths with `os.path.join(...)`.

## Automation-Specific Guidance

- `pyautogui.locateCenterOnScreen()` with `confidence=0.9` is the core UI detection pattern.
- `pyautogui.FAILSAFE = False` is set globally.
- Reuse existing helpers before adding duplicate image-search logic.
- New UI steps must tolerate transient failures and timing delays.
- Preserve debug screenshot behavior in error branches guarded by `DEBUG`.
- Be cautious with recursive retry flows (e.g., `join_audio()`).

## Data and Configuration

Key environment variables:

| Variable | Purpose |
|----------|---------|
| `DEBUG` | Enable debug screenshots |
| `DISPLAY_NAME` | Zoom display name |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | Notifications |
| `TZ` | Timezone (default `Europe/Berlin`) |
| `VNC_PW`, `VNC_PORT`, `VNC_RESOLUTION` | VNC config |
| `ZOOMREC_UI_PORT` | Web UI port (default `8080`) |
| `ZOOMREC_UI_SECRET` | Flask session secret |
| `ZOOMREC_UI_USERNAME` / `ZOOMREC_UI_PASSWORD` | Basic auth (empty = disabled) |

- CSV input at `${HOME}/meetings.csv`, semicolon-delimited, 7 columns.
- Runtime state communicated via `runtime_state.json` (atomic JSON).
- Manual run requests via `manual_run.json` (UI writes, recorder polls).
- Do not silently change CSV column names or delimiter behavior.
