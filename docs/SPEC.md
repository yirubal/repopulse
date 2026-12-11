# repopulse: technical spec (draft v0.1)

> Status: **confirmed** (name: repopulse). Claude writes the code; the user reviews it piece by piece.
> Source: the Phase 1 portfolio project ("Python Toolkit CLI") in the Python Backend Roadmap.

## 1. Goal

`repopulse` is a terminal tool that reports on the health of GitHub repositories. It can show one repo,
put several side by side, or check a saved watchlist, and it can export results as JSON or Markdown.

**Learning goals.** The project should give real practice in each Phase 1 topic:

| Roadmap topic | Where it shows up in this project |
|---|---|
| Python data model | `RepoRef` (frozen, hashable, `__str__`), `HealthReport` ordering (`__lt__` / `total_ordering`) |
| Generators | `paginate()` async generator that follows GitHub `Link` headers |
| Decorators | `@retry(attempts, backoff)` for 5xx and network errors; optional `@timed` |
| Context managers | `GitHubClient` as an async context manager (`__aenter__` / `__aexit__`) |
| asyncio | `TaskGroup` per repo, `Semaphore` across repos, timeouts, partial failure |
| Typing | full type hints, `typing.Protocol` for renderers, `mypy --strict` |
| Pydantic v2 | API payload models, `RepoRef` validator, settings via `pydantic-settings` |
| Typer + Rich | commands and options; tables, panels, progress bar, colour |
| pytest | fixtures, `parametrize`, `tmp_path`, `monkeypatch`, `respx` HTTP mocks, `CliRunner` |
| GitHub Actions | lint, type-check and test on every PR; tag-triggered release |

## 2. Commands (v0.1 scope)

| Command | Behaviour |
|---|---|
| `repopulse repo OWNER/NAME` | Health snapshot of one repo (also accepts a full `https://github.com/...` URL) |
| `repopulse compare A B C ...` | Fetches N repos concurrently and prints a table ranked by score |
| `repopulse watchlist add/remove/show` | Manages the saved list of repos in the config file |
| `repopulse status [--fail-under N]` | Runs `compare` over the watchlist; exits 1 if any repo scores below N |
| `repopulse cache clear` | Deletes cached API responses |

Global options: `--format table|json|markdown`, `--out FILE`, `--no-cache`, `--verbose`, `--version`.

## 3. Health signals (GitHub REST v3)

| Signal | Endpoint | Notes |
|---|---|---|
| Stars, forks, archived, license, default branch, `pushed_at` | `GET /repos/{o}/{r}` | `open_issues_count` **includes PRs**, so subtract the open-PR count |
| Latest release | `GET /repos/{o}/{r}/releases/latest` | A 404 means "no releases" and is not an error |
| Open PRs and stale PRs (not updated for more than N days) | `GET /repos/{o}/{r}/pulls?state=open&per_page=100` | Paginated |
| CI on the default branch | `GET /repos/{o}/{r}/actions/runs?branch={default}&per_page=1` | No runs gives `unknown` |

**Scoring.** `health.score(snapshot, now, thresholds) -> HealthReport`. This is a pure function: it makes no I/O
calls and does not call `datetime.now()`. Each rule returns zero or more `Finding(level, message, penalty)`,
and the score is `100 - sum(penalties)`, clamped to the range 0..100. An archived repo is always "archived"
and is never scored.

Default thresholds (configurable): `stale_pr_days=14`, `inactive_days=180`, `release_stale_days=365`.

## 4. Architecture

```
src/repopulse/
  __init__.py     __version__
  __main__.py     python -m repopulse
  cli.py          Typer app: parse args -> call service -> pick renderer -> exit code
  config.py       Settings (pydantic-settings + TOML): watchlist, thresholds, cache_ttl, max_concurrency
  models.py       Pydantic models for API payloads (only the fields we use) + RepoRef
  github.py       GitHubClient (async ctx manager around httpx.AsyncClient), paginate(), error mapping
  service.py      fetch_snapshot(ref), fetch_many(refs): concurrency + partial-failure handling
  health.py       pure scoring rules
  cache.py        on-disk JSON cache with TTL (ETag support as stretch)
  summary.py      RunSummary / RepoSummary: results as plain data, shared by all formats
  formats.py      Renderer protocol + TableRenderer / JsonRenderer / MarkdownRenderer
  render.py       Rich drawing helpers (panel, table, ages, colours)
  errors.py       domain exceptions and their exit codes
tests/
  fixtures/       recorded API JSON responses
  test_*.py       one file per module
```

**Dependency rule:** `cli -> service -> github/cache -> models`. `health` and `render` depend only on `models`,
and no module imports `cli`. Because `health.py` contains no I/O, it can be tested exhaustively without a network.

### Concurrency
- Each run uses one `httpx.AsyncClient`, so connections are pooled. Timeout is 10 s.
- Within one repo, the 4 endpoints are fetched concurrently with `asyncio.TaskGroup`.
- Across repos, `asyncio.Semaphore(max_concurrency=8)` limits the number of requests in flight.
- Partial failure: each per-repo coroutine catches its own errors and returns `Result = Ok | Err`. One 404 becomes
  an error row and does not cancel the other repos. This matters because `TaskGroup` cancels the remaining tasks
  when one raises.
- `@retry` handles 5xx and network errors with up to 3 attempts and exponential backoff. 4xx responses are never retried.

### Rate limits and auth
- The token is resolved in this order: env `GITHUB_TOKEN`, then `gh auth token` (run as a subprocess), then anonymous.
  Anonymous mode allows only 60 requests per hour, so the tool prints a warning on stderr.
- The token is **never** accepted as a CLI flag (it would end up in shell history). It is never written to config,
  cache or logs.
- On a 403 or 429 with `X-RateLimit-Remaining: 0`, the tool raises `RateLimitError`, which includes the reset time.
  It honours `Retry-After` for secondary limits.

### Config and cache
- Config lives in `platformdirs.user_config_dir("repopulse")/config.toml`. It is read with `tomllib` and written
  with `tomli-w`. Environment variables with the prefix `REPOPULSE_` override it.
- Cache lives in `platformdirs.user_cache_dir("repopulse")/`, with one JSON file per request URL hash:
  `{fetched_at, etag, body}`. The default TTL is 600 s.
- Stretch: send `If-None-Match` with the stored ETag. A 304 reply does not count against the rate limit.

### Output conventions
- Results go to **stdout**. Progress bars, spinners and warnings go to **stderr**, so
  `repopulse compare ... --format json | jq` works.
- The tool honours `NO_COLOR`. JSON output comes from `model_dump(mode="json")`.
- Exit codes: `0` ok · `1` health check failed (`--fail-under`) · `2` usage error · `3` GitHub/API error
  (not found, auth, rate limit, network).

## 5. Tooling

| Concern | Choice |
|---|---|
| Python | `requires-python >= 3.12`; local dev on 3.15; CI matrix on the oldest and newest supported versions |
| Project/env | `uv` (`uv init --package`, `uv.lock`, `uv run`, `uv tool install .`) |
| Runtime deps | typer, rich, httpx, pydantic, pydantic-settings, platformdirs, tomli-w |
| Dev deps | pytest, pytest-asyncio, pytest-cov, respx, ruff, mypy |
| Lint/format | `ruff check`, `ruff format` |
| Types | `mypy --strict` on `src/` |
| Tests | Offline by default. Tests that hit the real API are marked `@pytest.mark.live` and skipped unless asked for |
| CI | GitHub Actions on `pull_request` and `push` to `main`: `uv sync --locked` -> ruff -> mypy -> pytest `--cov-fail-under=80` |
| Release | Tag `v*`, which runs build and GitHub Release (PyPI trusted publishing is a stretch) |
| Git | `main` is protected. Each milestone gets a branch, then a PR, then a green CI run, then a merge |

## 6. Milestones and acceptance criteria

**M0: Scaffold**
- The repo is created with a uv src layout, deps are declared, and ruff, mypy and pytest are configured in `pyproject.toml`.
- `repopulse --version` and `python -m repopulse --version` both work. One `CliRunner` test passes.
- The CI workflow runs on a PR and passes. The README skeleton covers what the tool is, why it exists and how to install it.

**M1: `repo` command**
- `RepoRef` parses `owner/name` and GitHub URLs, and rejects anything else with a clear message.
- `GitHubClient.get_repo()` returns a `Repo` model, and the result is shown in a Rich panel.
- A 404 prints "repo not found" and exits 3. A network error gives a friendly message. Anonymous mode prints a warning.
- Token lookup (env `GITHUB_TOKEN`, then `gh auth token`, then anonymous) lives in `auth.py`.
- Tests: model parsing from a fixture; respx tests for 200, 404 and 403 (rate limit); a CLI output test.

**M2: Health signals and score**
- The release, the open PRs (via `paginate()`) and the latest workflow run are fetched concurrently with a `TaskGroup`.
- `health.py` rules are pure, and `now` is injected. Findings are shown colour-coded by level.
- Tests: table-driven `parametrize` tests for every rule; pagination over 3 mocked pages.

**M3: `compare` and concurrency**
- N repos are fetched concurrently, bounded by a semaphore. A progress bar is shown on stderr, and results are sorted by score.
- A failed repo appears as an error row while the others still render. The `@retry` decorator is in place.
- `scripts/bench.py` compares sequential and concurrent fetching. (Numbers to be recorded on a healthy connection: the first run was on a degraded link, ~0.1–80 KB/s, where concurrency could not help.)
- Tests: partial failure; the concurrency bound is respected; retry counts and backoff.

**M4: Config, watchlist, cache and token**
- The `watchlist` commands work and `status --fail-under` sets the exit code. (Token lookup was brought forward into M1.)
- The disk cache uses a TTL. `--no-cache` and `cache clear` work. Only 200 and 404 answers are cached (with the `Link` header, so pagination works from the cache); errors never are.
- Bad config (invalid TOML, unknown key, out-of-range value, invalid repo) is a `ConfigError` with exit code 2.
- Tests never touch the real config or cache folders (autouse `isolated_dirs` fixture).
- Tests: config round-trip in `tmp_path`; env override via `monkeypatch`; cache hit, miss and expiry with an injected clock.

**M5: Output formats**
- The `Renderer` protocol is implemented as table, JSON and Markdown renderers. `--out` writes to a file.
- All formats read one data model, `summary.RunSummary` (Snapshot + HealthReport → RepoSummary). JSON is that model serialised, so its shape is documented and stable.
- stdout and stderr are kept separate, and `NO_COLOR` is respected.
- Tests: the JSON output parses and validates against the models; Markdown output is checked against expected output.

**M6: Polish and ship v0.1.0**
- Coverage is at least 80%, and mypy and ruff are both clean. CI enforces the 80% minimum and checks that the package builds.
- The README has install steps, usage examples, a mermaid architecture diagram, a demo image
  (an SVG made by `scripts/screenshot.py` with Rich's `save_svg`, instead of a `vhs` GIF), a CI badge and a "Design decisions" section.
- No license for now (owner's decision). `CHANGELOG.md`, and the version is defined only in `pyproject.toml` (`importlib.metadata`).
- `.github/workflows/release.yml`: pushing a `v*` tag checks that the tag matches the version, runs the tests, builds the package and publishes a GitHub Release with notes from the CHANGELOG.
- The `v0.1.0` tag is pushed and a GitHub Release is published.

## 7. Stretch (after v0.1)
- `status --live`: a dashboard that refreshes itself (Rich `Live`).
- ETag conditional requests.
- Smaller downloads: the REST PR list is ~1 MB per 100 PRs uncompressed, while we only need `updated_at` and `draft`. Options: Search API counts (`is:pr is:open`, `updated:<date`) or one GraphQL query per repo (needs a token).
- `scan PATH`: offline report on a local repo (TODO/FIXME counts, lines per language), built as a generator pipeline.
- A scheduled GitHub Action that posts a weekly Markdown report as an issue.
- Phase 5 tie-in: expose `repo` and `compare` as MCP tools.

## 8. Out of scope for v0.1
GitLab and Bitbucket, the GraphQL API, a web UI, and historical storage in a database.

## 9. Decision log

| Decision | Why |
|---|---|
| REST rather than GraphQL | It is simpler to learn and mock, and it shows pagination and rate limits plainly. GraphQL can be added later |
| httpx rather than aiohttp | One library covers sync and async, it is used by FastAPI's test client (Phase 2) and it works with respx for mocks |
| uv rather than poetry or pip | It is fast, includes a lockfile and is the current standard |
| No `--token` flag | Tokens passed as flags leak into shell history and process lists |
| Pure `health.py` with an injected `now` | Scoring stays deterministic and tests need no time-freezing library |
