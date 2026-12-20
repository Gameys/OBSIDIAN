# OBSIDIAN

[![Download](https://img.shields.io/github/v/release/Gameys/OBSIDIAN?label=download&logo=windows&style=for-the-badge&color=8FA6C8)](https://github.com/Gameys/OBSIDIAN/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/Gameys/OBSIDIAN/total?style=for-the-badge&color=3D4B63)](https://github.com/Gameys/OBSIDIAN/releases)
[![License: MIT](https://img.shields.io/github/license/Gameys/OBSIDIAN?style=for-the-badge&color=3D4B63)](LICENSE)
![Windows 10 | 11](https://img.shields.io/badge/Windows-10%20%7C%2011-3D4B63?style=for-the-badge)

OBSIDIAN is a personal productivity dashboard for Windows 10 and 11, in a dark "Obsidian Black" design. It starts with Windows, lives in the system tray and shows your Google Calendar (the same account Notion Calendar uses). Notion Calendar doesn't need to be running.

**[⬇ Download the latest version](https://github.com/Gameys/OBSIDIAN/releases/latest)**: the installer (`OBSIDIAN-Setup-<version>.exe`) or a portable single `.exe`. Free and open source (MIT).

| Area | What you get |
|---|---|
| **Dashboard** | Live clock and date, today's primary objective, daily progress ring (objectives, focus and tasks), focus hours, completed and outstanding tasks, focus streak, upcoming appointments, a countdown to the next event, and **Rate your day** from 0 to 10 with your 7-day average |
| **Calendar** | Read-only Google Calendar sync over OAuth 2.0, multiple calendars with per-calendar toggles, sync every 5 minutes, an offline cache, retry with backoff after failures, a reconnect prompt when access expires, and optional iCloud over CalDAV |
| **Tasks** | Create, edit and delete tasks, with priorities (Low to Urgent), deadlines, completion tracking, filters (Open, Today, Overdue, Completed) and search |
| **Notes** | Write notes that save as you type. Colour the text you select, rate a note with up to 5 stars in any colour, search, pin the important ones to the top, and press `Ctrl+Shift+N` from anywhere in the app to start a new one. They're stored in the same encrypted database as your tasks |
| **Goals** | Daily objectives with one primary objective, completion tracking, carry-over from yesterday, a 30-day history chart, a streak and a completion rate |
| **Focus** | Pomodoro timer where you set any length to the second, up to 99:59:59: type the hours, minutes and seconds into the big **Set duration** editor (or use ↑/↓), or pick 15m, 25m, 45m, 1h or 2h. Focus, short break and long break each have their own length. Once started, the same big digits count down, with a progress line underneath. A quartz clock **ticks** softly while you focus (a one-minute recording on a seamless loop; switch it off with **Ticking sound** in Timer settings; breaks are quiet). Start, pause, resume, reset and skip; long-break cycles; session logging; and break notifications with a chime |
| **Analytics** | Daily and weekly focus hours, tasks completed, average session length, completion rate, streaks and a productivity history table |
| **Activity heatmaps** | Two separate year-long, GitHub-style contribution graphs: **Focus** and **Objectives**. Set your daily focus goal on the Focus graph; days that reach it show at full brightness, and the graph counts how many days met it. Hover a day for details, click it for a breakdown, and see streaks |
| **Agenda as tasks** | With **Calendar events as tasks** on (Tasks page or Settings), yesterday's and today's events become tasks. Tick off what you actually did; any of yesterday's you didn't tick show as overdue. The **Agenda** filter lists them by day. Renamed, moved and cancelled events update automatically, and ticked-off ones are never removed |
| **Tasks & overall graphs** | The Tasks page has its own year graph with your daily task target on it. Analytics adds an **Overall** graph that combines focus, objectives and tasks |
| **Pep talk** | A line at the top of the Dashboard cheers you on or roasts you, based on today's focus against the time of day: from "feels like you don't want to pursue your dreams" to "go touch grass" after 2 hours nearly non-stop. From 21:00 to 05:00 it only motivates. It changes at random every 40–90 minutes, and immediately when your situation changes. Use ↻ for another line; turn it off in Settings |
| **When you focus** | On Analytics, a heatmap of the weekday and hour you focus most, which switches to a bar graph of focus time per hour of the day (30 days, 90 days or a year). A summary line says things like "You focus most around 10:00–11:00 · busiest day: Wednesday". It uses your graph colours |
| **Hide emails** | **Settings → Privacy → Hide email addresses** masks every email shown in the app and its widgets (you@gmail.com becomes ••••••@gmail.com), including calendar names, connected accounts, events and tasks. Handy for screenshots and screen sharing |
| **Graph colours** | The contribution graphs have their own colours, separate from the theme. Choose **Classic** (green squares), Theme accent, Ocean, Sunset, Violet, Monochrome or any custom colour. Use the palette button on a graph or **Settings → Personalise → Graph colours**. Changes apply instantly |
| **Focus labels** | Tag what each focus session was for (e.g. Math, Coding, Reading) using the **Focusing on** picker under the timer. **Manage labels…** adds, renames, recolours (any colour) and deletes labels; deleting one keeps its time. The **By label** card shows where your focus went today, this week or over 30 days, and desktop widgets show the current label |
| **Session length** | Type any focus or break length under the timer, or tap a preset (15/25/45/60/90). The new length applies immediately when the timer is idle, otherwise from the next session |
| **Frosted theme** | A see-through glass look: the window and desktop widgets show a soft, blurred copy of your desktop wallpaper under a tinted wash (like Windows 11's Mica). It stays frosted when the window isn't focused, follows the window as you move it, updates when you change wallpaper, and adds more tint over bright wallpapers to keep text readable. Menus and dialogs stay solid. Pick **Frosted** in Settings → Personalise |
| **Personalise** | In **Settings → Personalise**: choose one of 8 themes (including a light one and **Frosted**) or pick your own Accent, Background, Panel and Text colours, with a live preview. You can also rename the app and replace its logo, which changes it in the window, sidebar, tray, taskbar, widget and desktop shortcut. Click **Apply & restart**. Internally it stays `OBSIDIAN.exe` with the same data folder, so renaming never affects updates, startup or your data |
| **Music on the dashboard** | A card showing what's playing. Tap it to pause or play, double tap to skip, triple tap to go back. It uses the same Windows media controls as the music widget |
| **Music widget** | A desktop widget showing what's playing in **Apple Music**: album art, title, artist and album, a progress bar, and previous / play-pause / next buttons. Add one from the tray menu, Settings, or a widget's right-click menu, or add the **Music** section to any widget. It reads Windows' own media controls (the same info as the volume pop-up), so there is no Apple sign-in and nothing leaves your PC. Apple Music comes first; if it isn't open, it shows whatever else is playing (Spotify, or music in your browser) |
| **TopBar link** | [TopBar](https://github.com/Gameys/TopBar) (a polybar-style top bar for Windows) can show your **focus timer**, the **dashboard pep talk** and **today's progress** (focus time vs. your daily target, sessions, week total, streak), and start, pause, skip or reset focus from the bar. OBSIDIAN offers a local named pipe that only your Windows account can open; nothing leaves your PC. Turn it off in **Settings → Privacy → Share with TopBar** |
| **Desktop widgets** | As many desktop cards as you like, each showing what you choose (clock, next event, upcoming events, primary objective, today's tasks, focus timer, progress, focus stats, pep talk, music) in the order you choose. Drag an edge or corner to resize; the contents scale. Right-click or ⚙ to customise, duplicate or remove a widget, or **lock its position & size** (or use Lock widgets in Settings or the tray to lock them all) |
| **Windows** | Single-file `OBSIDIAN.exe` with no console, launch at startup (toggle), system tray, minimise or close to tray, always-on-top, remembered window position and size, desktop shortcut, single instance |

---

## Screenshots

**Dashboard**: clock, next event, primary objective, daily progress, stats, upcoming appointments, today's tasks and the pep talk

![Dashboard](docs/screenshots/dashboard.png)

**Desktop widgets**: as many as you like, each with its own sections, size and position. Drag an edge to resize (the contents scale), and lock them in place.

![Desktop widgets](docs/screenshots/widgets.png)

**Frosted theme**: the window and widgets turn to frosted glass over your wallpaper (shown here over a sample wallpaper)

<table>
<tr>
<td width="78%"><img src="docs/screenshots/frosted.png" alt="Frosted theme"></td>
<td width="22%"><img src="docs/screenshots/frosted-widget.png" alt="Frosted desktop widget"></td>
</tr>
</table>

**Music widget**: what's playing in Apple Music, with album art, progress, and previous / play-pause / next

<img src="docs/screenshots/music-widget.png" alt="Music widget" width="420">

**Focus timer**: set any length in hours, minutes and seconds (or pick a preset), then watch the same big digits count down

<table>
<tr>
<td width="50%"><b>Set duration</b>: type the hours, minutes and seconds, or pick 15m, 25m, 45m, 1h or 2h<br><img src="docs/screenshots/focus-set-duration.png" alt="Focus page: set duration editor"></td>
<td width="50%"><b>Counting down</b>: the running session, with a progress line under the digits<br><img src="docs/screenshots/focus-countdown.png" alt="Focus page: countdown"></td>
</tr>
</table>

<table>
<tr>
<td width="72%"><b>Analytics</b>: focus and task stats, plus the Overall, Focus and Objectives contribution graphs<br><img src="docs/screenshots/analytics.png" alt="Analytics"></td>
<td width="28%"><b>Focus</b> (compact window): countdown, focus labels and the By label breakdown<br><img src="docs/screenshots/focus-compact.png" alt="Focus page in a compact window"></td>
</tr>
</table>

**Goals**: daily objectives, completion, streak and a year of history

![Goals](docs/screenshots/goals.png)

**Notes**: a searchable list beside an editor that saves as you type, with coloured text and star ratings

![Notes](docs/screenshots/notes.png)

**Settings**: Windows behaviour, desktop widgets, and personalisation (themes, your own colours, graph colours, name and logo)

![Settings](docs/screenshots/settings.png)

---

## 1. Install

1. Go to the **[latest release](https://github.com/Gameys/OBSIDIAN/releases/latest)** and download **`OBSIDIAN-Setup-<version>.exe`**.
2. Run it. It installs just for your Windows account (no administrator rights needed) and adds a Start menu shortcut, with optional desktop and start-at-sign-in options. It can be removed from Windows' **Apps** list like any other app.
   *Prefer no installation? Download `OBSIDIAN-<version>-portable.exe` instead, put it in a permanent folder and run it.*
3. OBSIDIAN opens on its welcome screen:
   1. **Welcome**: click *Get started*.
   2. **Connect your calendar**: see section 3. You can choose *Skip for now* and connect later in **Settings**.
   3. **Daily goals**: set today's primary objective, your daily focus and task targets, and the focus session length. *Launch at Windows startup* and *Create desktop shortcut* are on by default.
4. Click *Open dashboard*.

No Python or administrator rights are needed. Windows SmartScreen may warn the first time because the exe isn't code-signed. Click *More info* and then *Run anyway*. To check the download first, see [Verifying OBSIDIAN yourself](#5-verifying-obsidian-yourself).

Later versions can be installed by running the newer installer over the old one; your data is kept.

### Where data lives

| What | Where |
|---|---|
| Tasks, goals, focus sessions, settings, calendar cache | `%LOCALAPPDATA%\OBSIDIAN\obsidian.db` (SQLite) |
| Logs | `%LOCALAPPDATA%\OBSIDIAN\logs\` |
| Google tokens, the OAuth client file, iCloud password | **Windows Credential Manager** (generic credentials named `OBSIDIAN`) |
| Startup entry | `HKCU\Software\Microsoft\Windows\CurrentVersion\Run\OBSIDIAN` |

### Uninstall

Turn off *Launch at Windows startup* in Settings, quit from the tray menu and delete the exe. Then delete `%LOCALAPPDATA%\OBSIDIAN` and the desktop shortcut. To remove saved credentials, disconnect in Settings first, or remove the `OBSIDIAN` entries in *Control Panel → Credential Manager → Windows Credentials*.

---

## 2. Everyday use

- **Tray icon:** click it to show or hide the window. Right-click it to start or pause focus, add a new task, sync the calendar, toggle always-on-top or quit.
- **Closing the window** keeps OBSIDIAN running in the tray. You can change this in Settings under *Keep running when closed*. To exit completely, use **Quit** in the tray menu or press `Ctrl+Q`.
- **Resizing:** the layout adapts to the window width, down to 400×480.
  - **Wide** (1180 px and up): the full layout.
  - **Medium** (860–1180 px): the sidebar becomes an icon rail (hover an icon for its name) and pages reflow into two columns.
  - **Compact** (under 860 px): a single column with the essentials only. Stat tiles, timer settings, secondary charts and history tables are hidden; the clock and timer get smaller; the heatmap shows only the most recent months; and rows stack vertically.
- **Restart:** right-click the tray icon → **Restart OBSIDIAN**, or use **Settings → Application → Restart**.
- **Updating:** put the new build in a folder named `new` next to the exe, so the path is `…\new\OBSIDIAN.exe` (this is where `pyinstaller --distpath dist\new` writes it). OBSIDIAN checks for it every minute. When it finds one, it shows **Update ready · Restart** in the sidebar and **Install update and restart** in the tray menu. One click swaps the exe and restarts, and your data stays put. You can also use **Settings → Install update…** to pick a new `OBSIDIAN.exe` from anywhere.
- **Keyboard shortcuts:** `Ctrl+1`…`Ctrl+8` switch pages, `Ctrl+N` adds a task, `Ctrl+Shift+N` starts a note, `Ctrl+R` syncs the calendar and `Space` starts or pauses the timer on the Focus page.
- **Desktop widget:** turn it on from the tray menu (*Show desktop widget*) or in **Settings → Desktop widget**. It's a compact card with the clock, next event and countdown, your primary objective (tick it off right there), the focus timer with play and pause, and today's progress.
  - **Moving it:** drag it anywhere. It remembers its position, including on other monitors.
  - **Opening OBSIDIAN:** double-click the widget.
  - **Options:** right-click it, or use the ⚙ button.
  - **Layer:** by default it sits on the desktop behind your windows. Turn on *Keep widget above other windows* to make it float on top instead.
  - **At sign-in:** the widget also appears when OBSIDIAN starts in the tray.
  - **Limits:** Windows' Win+D "show desktop" hides it until you click a window again. It can't be added to the Windows 11 Widgets board (Win+W), which only accepts Store-packaged apps.
- **Daily progress** is the average of three parts, each capped at 100%: today's objectives completed, focus minutes against your daily target, and tasks completed against your daily target. The objectives part counts only on days that have objectives.
- Starting a second copy of OBSIDIAN brings the running window to the front.

---

## 3. Connecting Google Calendar

Notion Calendar shows events from your Google account. When OBSIDIAN connects to that same account, it shows the same events, read-only.

Google requires every app that reads calendars to have its own OAuth client. OBSIDIAN doesn't ship a shared client, so no credentials are hard-coded. You create your own once, for free, in about five minutes:

1. Open <https://console.cloud.google.com/> and create a project, for example "OBSIDIAN".
2. **Enable the API:** go to *APIs & Services → Library*, search for **Google Calendar API** and click *Enable*.
3. **Set up the consent screen:** go to *APIs & Services → OAuth consent screen* (called *Google Auth Platform → Branding/Audience* in the new console).
   - User type: **External**. App name: `OBSIDIAN`. Support email and developer email: your address.
   - Under **Test users**, add the Google address whose calendar you want to see.
   - You don't need to add scopes on this screen. OBSIDIAN asks only for `calendar.readonly`.
4. **Create the client:** go to *APIs & Services → Credentials → Create credentials → OAuth client ID*. For application type, choose **Desktop app** and click *Create*.
5. Click **Download JSON**. The file is named something like `client_secret_XXXX.json`.
6. In OBSIDIAN, open **Settings** (or the welcome screen), choose **Import client file…** and select that JSON file.
   OBSIDIAN checks the file and stores it in Windows Credential Manager. **You can then delete the downloaded file.**
7. Click **Connect Google**. Your browser opens, and you:
   - sign in with the account you added as a test user,
   - may see "Google hasn't verified this app". This is expected for your own private client, so click *Continue*,
   - allow **View your calendars**.
8. The browser shows *"OBSIDIAN is connected"*. OBSIDIAN syncs straight away and then every five minutes.

Pick which calendars appear on the **Calendar** page using the toggles on the right. A new connection starts with the calendars that are visible in your Google or Notion Calendar.

> **Weekly re-sign-in in Testing mode:** while the consent screen's publishing status is *Testing*, Google expires refresh tokens after **7 days**. OBSIDIAN then shows *"Calendar needs reconnecting"* and keeps showing cached events until you click **Reconnect**. To avoid this, set *Publishing status* to **In production** on the consent screen. For a personal app that uses only the read-only calendar scope, you can keep using it unverified.

### Optional: iCloud Calendar

1. Go to <https://account.apple.com>, then *Sign-In and Security → App-Specific Passwords*, and create a password called "OBSIDIAN".
2. In **Settings → iCloud Calendar**, enter your Apple ID email and that password, then click **Connect**.

OBSIDIAN checks the login against `caldav.icloud.com` before it saves anything.

### Troubleshooting

| Symptom | Fix |
|---|---|
| "This is a 'Web application' client" | Create the OAuth client as a **Desktop app** type instead. |
| "Access blocked: app has not completed verification" | Add your Google address under **Test users** on the consent screen. |
| "The Google Calendar API is not enabled" | Enable it in the API Library (step 2) for the same project. |
| "Offline — showing cached events" | There's no network. OBSIDIAN retries after 30 s, 1 min, 2 min and then every 5 min. |
| Sign-in window closed by mistake, or Google showed an error page | Click **Cancel** in OBSIDIAN, fix the step Google mentions, then click **Connect Google** again. Sign-in times out after 3 minutes. |
| The browser opened with the wrong Google account | While OBSIDIAN is waiting, click **Copy sign-in link** and paste it into the browser profile where you use that account. |

Logs are in `%LOCALAPPDATA%\OBSIDIAN\logs\obsidian.log`. Tokens are never written to the logs.

---

## 4. Security

- **OAuth 2.0 with PKCE** uses the installed-app loopback flow (`google-auth-oauthlib`). The only scope requested is `https://www.googleapis.com/auth/calendar.readonly`.
- The refresh and access tokens, the OAuth client secret and the iCloud app password are stored only in **Windows Credential Manager**, through `keyring`. Values larger than one credential blob are split into chunks. Secrets never go into SQLite, settings, logs or source code.
- **Disconnect** deletes the local tokens and revokes the Google token. Cached events for that account are removed too.
- All input is validated: lengths, control characters, ranges, dates, email and the structure of the client file.
- Authentication failures are reported as "Reconnect". Network failures fall back to the offline cache and retry with backoff. Unexpected provider errors are contained, so they never crash the app.
- `.gitignore` excludes `client_secret*.json`, token files, databases and logs.

### Encrypted data (since v1.5.0)
- `obsidian.db` is encrypted with **SQLCipher 4** (AES-256 per page, with HMAC-SHA512 integrity checks). A copied database file can't be read without its key.
- The key is a random 256-bit value stored in **Windows Credential Manager** (`OBSIDIAN` → `db.key`). It's saved and read back before any data is encrypted.
- Existing unencrypted databases are converted on first launch. The encrypted copy is checked row count by row count before the original is removed.
- If the key is ever lost, for example after a Windows credential reset, OBSIDIAN tells you and offers to **start fresh**. It never deletes the locked file; it renames it to `obsidian.locked-<date>.db`.
- Older plaintext copies may remain in free disk space after conversion. **BitLocker** removes that concern entirely.

### Signed updates (since v1.5.0)
- Every build ships with `OBSIDIAN.exe.sig`, an **Ed25519** signature over its version, size and SHA-256 fingerprint.
- OBSIDIAN contains only the public key (`obsidian/update_key.py`). Before installing, it refuses an update in any of these cases:
  - there's no signature,
  - the signature doesn't verify,
  - the fingerprint doesn't match,
  - the version isn't newer than the one running.
- The bytes it verifies are exactly the bytes it installs.
- The private signing key is stored only in the build PC's Credential Manager (`OBSIDIAN-build` → `update-signing-key`). It isn't in the repo or the exe. `build.ps1` signs automatically.
  - **Back it up:** `python tools/sign_update.py export D:\somewhere-offline\obsidian-signing.key`. If it's lost, future builds need a new key, and you install that one build manually.
- To ship an update, put `OBSIDIAN.exe` **and** `OBSIDIAN.exe.sig` in the `new` folder next to the installed exe.

---

## 5. Verifying OBSIDIAN yourself

You don't have to trust the download. OBSIDIAN is open source and small enough to check yourself, with or without an AI assistant. Pick the level of assurance you want.

### Level 1: check the download is intact
Compare the installer's fingerprint with `SHA256SUMS.txt` from the same release:
```powershell
Get-FileHash .\OBSIDIAN-Setup-<version>.exe -Algorithm SHA256
```
This proves the file wasn't corrupted or swapped in transit. It does **not** prove what's inside.

### Level 2: review the source code
Clone the repo and read it, or ask an AI coding assistant such as [Claude Code](https://claude.com/claude-code) to review it for you:
```
git clone https://github.com/Gameys/OBSIDIAN
cd OBSIDIAN
claude
> Review this project for security and privacy issues. What data leaves the computer, where does it go,
> and how are passwords, tokens and the database protected? Point out anything suspicious.
```

The parts worth reading closely:

| File | What it does |
|---|---|
| `obsidian/integrations/google_calendar.py` | Everything sent to Google: OAuth sign-in (read-only scope) and reading calendar events |
| `obsidian/integrations/icloud_caldav.py` | Everything sent to iCloud (only if you connect it) |
| `obsidian/integrations/secure_store.py` | How tokens and passwords are kept in Windows Credential Manager |
| `obsidian/storage/db.py` | Database encryption (SQLCipher) and the plaintext-to-encrypted conversion |
| `obsidian/integrations/updater.py`, `update_signing.py` | How updates are verified before installing |
| `obsidian/integrations/windows.py` | Startup entry, desktop shortcut, title-bar colours |

**Every place the app goes online** is in that list. You can confirm it with one search:
```powershell
Select-String -Path obsidian\*.py, obsidian\*\*.py, obsidian\*\*\*.py -Pattern "requests\.|urlopen|https://|DAVClient|AuthorizedSession|webbrowser"
```
The only matches are:
- Google sign-in, calendar reading and token revoke on disconnect
- iCloud CalDAV
- links you click
- a temporary sign-in listener on `127.0.0.1`
- a connectivity check that only runs in the diagnostic `--smoke-test` mode

There's no analytics, telemetry or "phone home".

### Level 3: run the tests
```powershell
py -3.12 -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:QT_QPA_PLATFORM = "offscreen"; .\.venv\Scripts\python.exe -m pytest -q
```
The suite (about 140 tests) shows the security behaviour working: input validation, the encrypted database being unreadable without its key, tampered or unsigned updates being rejected, tokens stored only in the credential store, and no secrets in the source tree.

### Level 4: build it yourself (strongest)
Reviewing the source proves what the source does, but not that a downloaded `.exe` was built from it. PyInstaller builds aren't byte-for-byte reproducible, so your build won't match the published checksum exactly. For full assurance, **build your own exe** from the code you reviewed (see the next section). Then you don't need to trust the published download at all.

> An AI or human review is a strong check, not a guarantee. If you find something wrong, please open an issue.

---

## 6. Building from source

Requirements: Windows 10/11 and Python 3.12 (`winget install Python.Python.3.12`).

```powershell
cd path\to\OBSIDIAN
.\build.ps1             # creates .venv, installs requirements, generates assets, runs tests, builds
# or double-click build.bat
```

The build writes everything to `dist\release\`: the installer `OBSIDIAN-Setup-<version>.exe`, the portable `OBSIDIAN-<version>-portable.exe` (a single file of about 65 MB with no console window) with its update signature, `LICENSE.txt`, `THIRD-PARTY-NOTICES.txt` and `SHA256SUMS.txt`. Building the installer needs [Inno Setup](https://jrsoftware.org/isinfo.php) (`winget install JRSoftware.InnoSetup`); without it, only the portable exe is made.

To run from source without building:

```powershell
.\.venv\Scripts\python.exe -m obsidian       # with console logging
.\.venv\Scripts\pythonw.exe run_obsidian.pyw  # no console
```

### Tests

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
.\.venv\Scripts\python.exe -m pytest -v
```

The suite covers storage and migrations, persistence across restarts, task, goal and settings validation, the Pomodoro engine (using a fake clock), analytics, Google client-file validation, event parsing, paging and HTTP error mapping, iCloud VEVENT parsing, sync caching with offline, auth and unexpected failures, chunking of secure-store secrets, the startup registry round-trip and Qt UI flows (onboarding, quick add, objectives, focus controls, the task dialog, close-to-tray, always-on-top, geometry and the background sync thread). The tests use an in-memory keyring and temporary databases, so they never touch your real data or credentials.

To check a built exe, run `OBSIDIAN.exe --smoke-test 6 --screenshot out.png`. It launches, writes `smoke-test.txt` to the data folder and exits. The report includes a Credential Manager round-trip, imports of the bundled integrations and a TLS check. Set `OBSIDIAN_DATA_DIR` to point it at a scratch folder.

### Project layout

```
obsidian/
  app.py               bootstrap: logging, single instance, startup flags
  context.py           composition root (wires storage, services, integrations)
  config.py            data paths, resource paths, launch command
  core/                models, validation, time helpers, observer
  storage/             SQLite database + migrations, repositories
  services/            tasks, goals, focus (Pomodoro), analytics, calendar sync, settings
  integrations/        Google Calendar (OAuth/REST), iCloud CalDAV, secure store, Windows shell
  ui/                  theme, icons, widgets, controllers (threads/timers), pages, onboarding, main window
  assets/              Inter font (OFL), icon, chime
tests/                 pytest suite
tools/                 make_assets.py (icon/chime), ui_screens.py (render pages for review)
OBSIDIAN.spec          PyInstaller spec      build.ps1 / build.bat   build scripts
```

OBSIDIAN is released under the [MIT License](LICENSE). Third-party components are listed in [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt).

The Inter typeface is © The Inter Project Authors and licensed under the SIL Open Font License (`obsidian/assets/fonts/Inter-LICENSE.txt`).
