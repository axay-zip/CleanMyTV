# Changelog

Versions follow [Semantic Versioning](https://semver.org/). The number lives in `src/tvmanager/__init__.py`.

## 1.0.0 (25 December 2026)

First version to download. The versions below were steps towards it and were never released.

- A Windows installer and a Mac app that need nothing else installed.
- Finish safely: steps to turn debugging off, and a check that the TV refuses connections.
- Every licence can be read inside the app, under About.
- The launcher, signed with the project's key, is included.

## 0.4.0 (unreleased)

- Install the cleanyourtv launcher on classic Android TV, and go back to the original home screen.
- Pairing for TVs that only offer Wireless debugging, through Google's own adb. Not yet tried on a real TV.
- `scripts/build_launcher.py` builds the launcher from the pinned source and signs it with the project's own key.

## 0.3.0 (unreleased)

- Turn apps off and on, one or many at a time, with a review of what stops working.
- Uninstall apps that were installed later, one at a time.
- Checks the TV after every change and puts the apps back if something it relies on stopped.
- An interrupted change can be finished, undone or kept.
- Imports recovery records made by cleanyourtv's scripts.

## 0.2.0 (unreleased)

- Gallery of cleanyourtv's 35 home screens, with a preview of every setting that will change.
- Your layout (dock, hidden apps, columns, rows, clock) is kept with every look and can be edited.
- A checked backup before every change, one-click undo, and automatic undo when a change fails.
- A change cut off by a lost connection is noticed the next time you connect.

## 0.1.0 (unreleased)

- Connect to a TV by address, with setup steps and specific help when it fails.
- List every app in five groups, with the reason, what stops without it, and community evidence.
- Simulated TV for trying the app.
- Read-only: no command that changes a TV exists in this version.
