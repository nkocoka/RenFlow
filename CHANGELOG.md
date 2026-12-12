# Changelog

All notable changes to RenFlow are documented here. The format loosely follows [Keep a Changelog](https://keepachangelog.com/) and the project uses semantic versioning.

## [0.2.0] — 2026-11-29

### Changed

- First-run flow now requires `/setup`: the visitor creates a custom super administrator (email, account, password). No demo accounts or preset passwords are shipped.
- UI direction changed to a restrained, data-oriented control surface. All narrative/marketing copy and story-themed decorations were removed.
- Typography switched to bundled Source Han Sans (primary) and Smiley Sans (accent), with larger body and form text.
- Brand mark restored to the original RenFlow SVG flow mark; the mascot icon is no longer used.
- Navigation renamed: Dashboard → 看板; “试玩室” → “试玩”; “构建试玩” → “构建”.
- Build pages display an uploader-defined **构建版本** label instead of generic “NOW PLAYING / WEB BUILD” labels.
- Default projects removed. The only automatic project is 演示项目 (`demo`), created from the Ren'Py standard production template.
- Project creation now uses the template and remains super-admin controlled.
- Account permission matrix and role descriptions removed from the team UI. Role/account configuration is visible only to the administrator who manages accounts.
- The distributed sample Web build was removed to keep the repository light; the upload/play feature remains available.

### Added

- First-run `/setup` with strong password policy and one-time setup token.
- Sidebar system block now displays the server host name instead of `STORAGE / LOCAL`.
- `Ren'Py 标准制作模板 v1.1`: six production branches and 18 child tasks assigned to content roles.
- `scripts/import_build.py` for importing a Ren'Py Web ZIP from disk.
- Bundled open-source font files and attribution.
- Reworked build, play, dashboard, workflow and team layouts.
- Login page hides internal project identifiers and license text; footer shows only the version.
- Project authorship and copyright credited to **NKOCOKA**.
- Added a PyInstaller-based portable Windows build (`RenFlow.exe`); first launch creates `data/renflow.db`, `data/uploads/` and `data/builds/` next to the executable.
- Windows launcher detects a free port and opens the browser after the server is ready.
- Removed the sidebar and activity-panel LIVE decorations.
- Expanded account roles: 制作人, 美术, 文案, 程序, 音频.
- Role-scoped upload folders and category filtering; each content role can upload its own asset types.
- Workflow editing is available to 制作人; other roles can update their own child tasks.
- Merged the 主创 and 制作人 roles into a single 制作人 role.
- Workflow tree branches and header now show existing asset counts; task progress remains in the ledger.
- Renamed "叶子任务" to "子任务" in the UI.
- Producer-only main-branch creation/deletion with cascade; branch controls sit beside the tree.
- One-time first-login onboarding explains the account role, permissions and upload scopes.
- Added a closable GitHub floating button linking to the project repository.
- Producer-managed project background with aspect-ratio-preserving display.
- Template metadata is now visible only to the super administrator.
- Audio and video previews in the resource detail panel.
- UI resources can be uploaded and managed by both 美术 and 程序.
- Programmers see a one-click Ren'Py Web build guide on the build page.
- Super administrators can edit the top-left brand name, tagline and icon.
- Users can upload a custom avatar (max 5 MB, max 5000×5000).
- Fixed stale project backgrounds by cache-busting the cover URL and disabling client caching.
- Default project renamed to 演示项目 (`demo`); the bundled test Web build was removed and the database is reset to first-run setup.

## [0.1.0] — 2026-11-29

First public, runnable release.

### Added

- Versioned resource library with immutable version history, downloads and image comparison.
- Five-star ratings and comments for authenticated accounts.
- Ren'Py Web build upload with ZIP validation, safe extraction and browser play room.
- Cross-origin isolation headers for WebAssembly/SharedArrayBuffer compatibility.
- Dashboard with project stage, weighted overall progress, KPIs, recent assets, activity and playable build spotlight.
- Vertical, orthogonal development tree rendered as SVG, with interactive nodes and weighted progress roll-up.
- Super-admin workflow editor (create/update/delete nodes, status, progress, weight, owner, due date, colour).
- Team directory, account creation, role changes, account activation and password resets.
- Project switching, project settings, stage and target date.
- Project-scoped search, notifications, activity feed.
- Session auth with PBKDF2 passwords, HttpOnly cookies, CSRF protection, login throttling and security headers.
- Docker, Docker Compose, systemd/deployment docs, CI workflow and end-to-end tests.

### Known limitations

- Build content runs same-origin with the app inside a sandboxed iframe; trusted team builds only.
- Image-only visual version comparison.
- SQLite and local filesystem only; single-worker deployment recommended.

- Desktop and source launchers now bind to `0.0.0.0` by default for LAN access; `--host` and `--port` remain fully overrideable, with a console warning and LAN URL.

- Super administrators can permanently delete a project; the operation cascades resources, builds, workflow nodes, comments, ratings and stored files.
- Deactivated accounts can be permanently deleted; active accounts must be disabled first, and self/last-super-admin deletion is blocked.

- Added explicit subtask creation entry points on the workflow header, task ledger and each branch card; the drawer pre-selects the chosen branch as parent.

- Assets can now be linked to a leaf workflow subtask during upload; the selected task is shown on the resource detail and contributes directly to the task/branch asset counts.

- Added a supervisor to `python -m app`, `python run_renflow.py` and the EXE: daily 00:00 forced restart, health-check watchdog for hangs, automatic worker restart, and Windows QuickEdit disabled to prevent accidental console pauses.
