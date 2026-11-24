# OBSIDIAN 1.0.0: test results (2026-11-24)

## Automated test suite (pytest)

| Run | Result |
|---|---|
| Full suite, `QT_QPA_PLATFORM=offscreen` | **58 passed, 1 skipped.** The skipped test needs a system tray, which the offscreen platform lacks; the run below covers it. |
| UI tests, real Windows platform (`QT_QPA_PLATFORM=windows`) | **9 passed** (includes the tray, close-to-tray and always-on-top tests) |

Raw logs are in `pytest-offscreen.txt` and `pytest-ui-windows.txt`. JUnit XML is in `junit-*.xml`.

Coverage areas:
- `test_storage.py`: schema creation and migration, reuse on a second launch, settings round-trip, tasks, goals and settings persisting across restarts, task ordering
- `test_tasks_goals.py`: task CRUD, validation (empty or too-long titles, bad priority or date, control characters), overdue and due-today summary, primary objective logic, history, streaks, carry-over, goal limit, settings validation
- `test_focus_analytics.py`: Pomodoro start, pause and resume; a full focus → short break → focus → long break cycle; session recording; partial sessions on reset; custom durations; skip; analytics aggregates and daily progress
- `test_calendar.py`: Google client-file validation, client file stored only in the keyring, timed, all-day, cancelled and declined event parsing, iCloud VEVENT parsing, paginated calendar list and events, HTTP error mapping (401, 403 rate limit, 403 forbidden, 429, 500), network failure, sync cache with toggling calendars, offline, auth, recovery and disconnect, remote deletions, contained unexpected errors
- `test_security_windows.py`: secure-store chunking past the Windows 2560-byte limit, iCloud credential validation, no secrets in the source tree, the real `HKCU\…\Run` registry round-trip
- `test_ui.py`: onboarding completion, every page rendering, dashboard quick add and objective, task filters and search, task dialog validation, focus controls, close-to-tray, always-on-top, window geometry, sync backoff schedule, background sync thread → cache → UI signal

## Packaged executable verification (`dist\OBSIDIAN.exe`, 61.9 MB)

Each check ran on a copy of the exe in an unrelated folder, with `PATH` reduced to `C:\Windows;C:\Windows\System32`, so no Python or venv was available.

| Check | Result |
|---|---|
| Fresh launch, then `--smoke-test` | exit 0, frozen=True, window visible, welcome screen shown, Inter font loaded, tray icon present, database created (schema v1) |
| Windows Credential Manager from the exe | `keyring=ok:WinVaultKeyring`: a 1500-character chunked secret was written, read back and deleted |
| Bundled integrations | `google_auth_oauthlib`, `caldav` and `icalendar` import correctly |
| TLS from the exe | `https://www.googleapis.com` returned 200 (the CA bundle is included) |
| Persistence | Relaunch restored the onboarded state, 16 tasks, 45 objectives, 8 cached events, settings and window geometry |
| Single instance | A second launch activated the first and exited in 3.1 s with code 0 |
| Startup at login | The Run-key command is `"<exe path>" --minimized`. With *Start in the tray at login* on, the window stays hidden; a manual launch shows it |
| Desktop shortcut | The `.lnk` is created through WScript.Shell with the correct target, arguments and icon |
| Desktop widget (added later) | `--widget` smoke run: `widget=True`. The widget rendered from the exe with the clock, next event, objective, focus timer and progress. `tests/test_widget.py`: 4/4 pass on the real Windows platform. Full suite now **62 passed, 1 skipped** |
| No console window | Built with `console=False`; stdout and stderr go to `%LOCALAPPDATA%\OBSIDIAN\logs` |

## Not tested here (needs your accounts)

- A live Google OAuth sign-in and real calendar sync. This needs your Google Cloud OAuth client file and a browser sign-in (see README §3). The HTTP layer, paging, error handling and caching are tested against a fake Google API.
- A live iCloud CalDAV login. This needs your Apple ID app-specific password.
