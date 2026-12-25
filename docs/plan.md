# TV Home Manager: design and build plan

Working name. Draft 1, 25 December 2026. **Nothing here has been built yet.**

## 1. What it is for

A desktop app for Mac and Windows that lets you change your TV's home screen and clean out unwanted apps
yourself, without an AI agent, seeing and approving every change first.

**Goals**
- Connect to a TV by IP address, with on-screen help for debugging and anything else that is missing.
- Pick a home screen from a gallery and apply it while keeping your own layout.
- List every app on the TV, explain what it is, and disable or re-enable the ones you choose.
- Back up before every change, and make undo a normal button.
- No Python, Java, Android SDK or terminal needed by the person using it.

**Not in version 1**
- Rooting, flashing firmware, or getting around locks a manufacturer has set.
- Fire TV, Roku, Samsung or LG TVs. Android TV and Google TV only.
- Accounts, cloud sync, analytics or remote access from outside the home.
- Automatic cleaning. The app suggests; you choose.

**It has failed if** it leaves a TV without a working home screen, HDMI, remote or network, or if a change cannot
be traced and undone.

## 2. What you would see

```
+--------------------------------------------------------------------+
| TV Home Manager        Living room TV  (connected)     [Disconnect]|
+--------------+-----------------------------------------------------+
| Connect      |  Home screens                                       |
| Home screens |  [Aerial]   [Aurora]   [Scenes]   [Onyx]            |
| My layout    |   in use                                            |
| Apps         |                                                     |
| Backups      |  Layout: (o) keep mine   ( ) use the theme's own    |
| Activity     |                             [Preview] [Apply]       |
| About        |                                                     |
+--------------+-----------------------------------------------------+
```

| Screen | What it does |
|---|---|
| **Connect** | Enter an IP address, or choose a saved TV. Shows step-by-step help and says which step failed: TV off, port closed, or prompt not accepted |
| **Home screens** | Gallery with screenshots, "keep my layout" on by default, picture credits, and import for your own themes |
| **My layout** | Dock apps and their order, hidden apps, columns, rows, clock format |
| **Apps** | The app list from section 4, with search, filters and a review step |
| **Backups** | Every restore point: date, TV, what changed, and a Restore button |
| **Activity** | Plain-language log of what was changed. Can be saved as a file with addresses and serials removed |
| **About** | Version, update check, licences and credits |

Every change follows the same path: **choose, review the exact changes, back up, apply, check the TV, report.**

## 3. Keeping your layout when the theme changes

A theme is a settings file plus pictures. The app keeps your layout in its own file and combines the two:

| Comes from the theme | Comes from your layout |
|---|---|
| Wallpapers, captions, background, glow, glass, focus style, seasonal effects | Dock apps and order, hidden apps, columns, rows, clock format |

Facts found in the launcher's code that shape this:

- **Order arranged on the TV** is ignored when the dock app list changes. Keeping your dock list constant should
  preserve it. This must be proven on the real TV in phase 2.
- **Choices made in the launcher's own settings** (columns, rows, clock format, wallpaper pick, animations) are
  cleared by every theme push. The app sends back those that have a theme setting. A wallpaper picked on the TV
  is not carried over.
- **Those two things live in private storage** the app cannot read or back up. The first time, you therefore set
  your layout in the app. It cannot be imported from the TV.

"Use the theme's own layout" stays available, because some themes are designed for a set number of columns. Apps a
theme names that are not on your TV are listed in the preview.

## 4. The app list

### Groups

| Group | Meaning | Can it be selected? |
|---|---|---|
| **Protected** | The TV needs it to start, show a home screen, or be controlled | No, locked, with the reason shown |
| **Has a job** | Runs a feature: HDMI, casting, voice, updates, soundbar | Yes, with a warning naming what stops |
| **Your apps** | Netflix, Hotstar and similar | Yes, never pre-selected |
| **Likely junk** | Ads, tracking, promotions, old launcher leftovers | Yes. "Select suggested" ticks these |
| **Unknown** | Not enough evidence | Yes, never suggested |

Each row shows the package name, a friendly name where known, a description, on/off state, whether it came with the
TV or was installed later, and **why it is in that group**. Android does not give out friendly names cheaply over
this connection, so uncommon apps may show only a package name.

### How an app gets its group (first match wins)

1. **Fixed protected list**, taken from cleanyourtv's core package rules.
2. **Live checks on this TV:** the current home screen, active keyboard, active web engine, HDMI and tuner services,
   Bluetooth remote, installer and Settings. If a check cannot be read, its candidates stay locked.
3. **Our own reviewed catalogue**, a readable file in Git with name, group, description and source.
4. **Community evidence:** how many of cleanyourtv's device lists disable it, giving extra weight to the same
   brand and Android version.
5. Otherwise **Unknown**.

Counts alone never make something junk. Netflix is disabled in 34 lists and is still a normal app, so "Likely junk"
always needs a catalogue entry that someone reviewed.

### Actions

- **Disable** is the standard action. It is reversible and removes nothing.
- **Re-enable** is always available, including for apps disabled before this app was used.
- **Uninstall** is offered only for apps installed later, never for apps that came with the TV. It is a separate
  button with its own confirmation, because app data and logins cannot be recovered.

## 5. Backup and recovery

Before each change the app saves a **restore point** on the computer:

| Saved | Not possible to save |
|---|---|
| State of every package, current home app, theme settings, wallpapers and captions, your layout, relevant system settings | App logins and data, order arranged on the TV, choices made in the launcher's settings |

- If the restore point cannot be written and read back, the change does not start.
- Restore returns things to **how they were**, so an app that was already disabled stays disabled.
- The first restore point for a TV is kept permanently. Of the others, the latest 30 are kept.
- Restore points follow the TV itself rather than its IP address, which can change.
- Records already made by cleanyourtv's scripts can be imported, including the one from cleaning your TV.
- After a change the app checks that Home opens, the HDMI service is on and the TV still answers. If Home fails, it
  restores automatically and says so.
- If the connection drops midway, the restore point lists what was done, and the app offers to finish or undo.
- A readable copy of the undo commands is saved too, so recovery does not depend on this app.

## 6. Security

**Main risk:** debugging gives any approved computer wide control of the TV. On most TVs this connection is also
**not encrypted**. The app says so plainly and encourages turning it off when finished.

| Risk | Protection |
|---|---|
| A website or another device controls the app | Native window with no network port for commands |
| Text from the TV or a theme runs as a command or script | Package names checked against a strict pattern, fixed command templates, no free-form command box, all text displayed as text |
| A malicious theme file | Size and type limits, known settings only, no paths outside the theme folder, pictures decoded and re-saved |
| Stolen connection key | The app makes its own key, readable only by your user account. "Forget this computer" deletes it, with steps to revoke it on the TV |
| Connecting to the wrong device | Private network addresses only. Shows model and Android version first, and warns if a saved TV's identity changed |
| Tampered dependencies | Exact versions with checksums, automated vulnerability alerts, checksum for every release |
| Private details leaking | No analytics. Addresses, serials and keys excluded from Git and from exported logs |

The only internet access is an optional update check that opens the release page. It never installs by itself.

A **Finish safely** button walks through turning debugging off, then checks that the port is closed.

## 7. How it gets built

### Approaches considered

| Approach | For | Against |
|---|---|---|
| **A. Python core with a native window (chosen)** | Matches cleanyourtv's tools and works without Google's ADB; one codebase for both systems | Around 50 to 80 MB (estimate); unsigned builds trigger warnings |
| B. Tauri (Rust) | Smaller, polished | The connection and safety logic would be rewritten in Rust, more risk for no visible gain |
| C. Local web page | Quickest | Opens a port on the computer that must be defended; feels less like an app |

**Choice:** Python, `pywebview` for the window, plain HTML/CSS/JavaScript for the screens, `adb-shell` for the
connection, and PyInstaller for packaging.

cleanyourtv has separate Bash and PowerShell scripts. The app will not call either. It has one Python version of the
steps, tested to match cleanyourtv's safety rules, so both systems behave the same.

### Newer TVs
Some newer Google TVs allow only encrypted Wireless debugging with a pairing code. That needs Google's own `adb`,
whose terms restrict redistribution, so the app will find an installed copy or link to Google's download page.

### The launcher
The app needs the cleanyourtv launcher on the TV. Building it needs Java and the Android SDK, so releases will include
a ready-made copy, built from a pinned version of the source by the project's build system.

**Android only updates an app signed with the same key.** The launcher on your TV was signed with this Mac's own
development key. So:
- Your TV keeps its current launcher, which works with the app as is.
- The project gets one permanent signing key, stored outside Git and backed up by you. Losing it means nobody can
  update in place.
- Moving your TV to that version later needs one uninstall and reinstall. The app would first hand Home to another
  launcher, and would explain that the order arranged on the TV is lost.

### Files

```
tv-manager/
  README.md  CHANGELOG.md  LICENSE  THIRD_PARTY_NOTICES.md  SECURITY.md  CONTRIBUTING.md
  pyproject.toml            version number lives only here
  src/tvmanager/
    device.py               connect, identify, run approved commands
    packages.py             list apps, sort into groups
    safety.py               protected list and live checks
    layout.py  themes.py    combine and apply home screens
    backup.py               restore points and undo
    changes.py              review, back up, apply, check
    ui/                     screens
  catalogue/                reviewed app descriptions
  vendor/cleanyourtv/       pinned link to the original project
  tests/                    includes a simulated TV
  .github/workflows/        tests and release builds
```

## 8. Versions and Git

- **Its own repository**, separate from the `cleanyourtv` copy, which is linked at an exact commit
  (currently `1c3254d`). Updating it is a deliberate, reviewed change.
- **Version numbers** follow `major.minor.patch`, starting at `0.1.0`, shown on the About screen.
- **Saved files carry a format version**, so later releases can upgrade them after making a copy.
- **`main` always works.** Changes arrive through branches and pull requests, with automatic tests on both systems.
- **A version tag builds** the Mac app, the Windows app and checksums as a draft release. A person publishes it.
- **Never committed:** keys, backups, TV addresses, logs, screenshots of your TV.
- Nothing is pushed to GitHub or made public without your yes.

## 9. Credit and licences

| Used | Licence | What we do |
|---|---|---|
| cleanyourtv (launcher, themes, device lists) | MIT, Gathin | Keep the notice, credit and link prominently |
| Outfit typeface | SIL Open Font License | Include its licence |
| adb-shell, rsa | Apache 2.0 | Include licences |
| cryptography | Apache 2.0 or BSD | Include licence |
| pywebview | BSD 3-Clause | Include licence |
| PyInstaller | GPL with an exception for packaged apps | Allowed for any app licence |
| Theme pictures | Varies: public domain, CC0, CC BY, CC BY-SA, Unsplash | Show each theme's credits in the gallery and include its `CREDITS.md` |

- Pictures under **CC BY-SA** keep that licence. They are not covered by our own.
- **11 of the 35 themes have no credits file.** They have no pictures, or cleanyourtv describes the pictures as drawn
  for the theme, which puts them under its MIT licence. The app credits cleanyourtv for these.
- Streaming logos belong to their owners. The app says it is unofficial and not linked to cleanyourtv, TCL, Google
  or Apple.
- The notices list is generated and checked at each release, covering dependencies of dependencies too.
- Proposed licence for our code: **MIT**, matching cleanyourtv.

## 10. Build order

Each phase ends with something you can try. Work stops for your review between phases.

| Phase | Delivers | Done when |
|---|---|---|
| **1. Look, don't touch** | Repository, connection help, app list with groups, simulated TV for tests | Your TV's apps are listed correctly and no command that changes the TV exists in the code |
| **2. Home screens** | Restore points, gallery, layout editor, preview, apply, undo | Five theme switches in a row keep your dock and tile order; undo returns the original |
| **3. Clean up** | Disable, re-enable, uninstall, health checks, import of the existing record | Protected apps cannot be selected or forced; a dropped connection can be finished or undone |
| **4. New TVs** | Launcher installation and pairing for newer TVs | Install and rollback proven on a TV or emulator before being offered |
| **5. Release** | Mac and Windows apps, notices, guide, `1.0.0` | Someone with no developer tools can install and use it on each system |

### Testing
- **Automatic:** grouping rules, layout combining, backup and restore, hostile names and theme files, and lost
  connections, all against the simulated TV on Mac and Windows.
- **Match check:** our protected rules must be at least as strict as cleanyourtv's whenever its pinned version moves.
- **Real TV:** your TCL on Android 9, read-only first, then one harmless app, then full runs.
- **Windows:** automatic tests cover the logic, but someone must try the app on a real Windows PC. Until then its
  releases are marked beta.

## 11. Extras included, and ideas for later

**Included:** plain-language review before each change, automatic undo if Home breaks, "Finish safely", import of
existing records, and a check for apps that came back after a TV update.

**Later:** your own photos as wallpapers, scheduled seasonal themes, finding TVs on the network, shareable
clean-up lists, more languages.

## 12. Costs and open risks

- **Security warnings on download.** Without paid certificates, macOS and Windows warn on first open. Apple's
  developer programme costs about US$99 a year, and Windows certificates vary. Not needed for personal use.
- **One real test TV.** Other brands rely on community evidence until people report results, so the app says when a
  TV model is untested.
- **TV updates** can re-enable apps or change behaviour.
- **cleanyourtv may change.** Pinning protects us, but updates need review.

## 13. Decisions for you

| Decision | Recommended |
|---|---|
| Private or public | Start private, decide on public at phase 5 |
| Name | "TV Home Manager" until you choose one |
| Paid certificates | Skip for now |
| Who tests on Windows | Needed by phase 5. Do you have a Windows PC? |
