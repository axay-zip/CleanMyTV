# TV Home Manager

Change the look of your own Android TV or Google TV without losing your layout, and see what every app on it does.

**[Download it](https://github.com/axay-zip/CleanMyTV/releases)** for Windows or Mac, and read [the guide](docs/guide.md).

It can turn apps off on any Android TV it can connect to. The home screens need the
[cleanyourtv](https://github.com/Gathin23/cleanyourtv) launcher, which the app can install on classic Android TV but not
on Google TV: see [newer TVs](docs/new-tvs.md).

## What it does

- Connects to a TV on your home network by IP address, with help for each way that can fail.
- Shows cleanyourtv's 35 home screens. Pick one, see exactly what will change, then use it.
- Keeps your dock, hidden apps, columns, rows and clock with every look, and lets you edit them.
- Backs up the home screen before every change and checks the backup. If a change fails, it puts the old one back.
- Installs the launcher on classic Android TV, checks that it opens before switching to it, and can bring the original
  home screen back.
- Turns apps off and on again. "Select suggested" ticks the likely junk, and you review it before anything happens.
  Afterwards the app checks that Home opens and that HDMI, the keyboard and the rest still work. If not, it undoes it.
- Uninstalls apps that were added later. This is the only thing that can't be undone, so it asks twice.
- Imports the record that cleanyourtv's own clean-up scripts leave on your computer, so you can undo that too.
- Sorts every app into Protected, Has a job, Your apps, Likely junk or Unknown, and says why.
- Asks the TV which home screen, keyboard, web engine and HDMI service it is using, and locks those. If the TV
  doesn't answer, everything that might be the answer is locked.
- Helps you turn debugging off when you finish, and checks that it really is off.
- Includes a simulated TV, so you can try it without one.

TVs that only offer Wireless debugging with a pairing code need Google's own `adb` on your computer. That part has not
been tried on a real TV yet.

Two things live inside the launcher where no app can read them: the order you arranged with the remote, and choices
made in the launcher's own settings. They can't be backed up. A change of look resets the launcher's settings. It keeps
your order as long as the dock list stays the same.

## What has been tested

- **Mac:** used with a real TV.
- **Windows:** tested on Windows 11 with the simulated TV and Google's Android TV emulator only, not with a real TV.

Details are in [newer TVs](docs/new-tvs.md).

## Run it from source

Clone with `git clone --recurse-submodules`, because the home screens come from cleanyourtv's repository.

You need Python 3.10 or newer.

Mac:

```bash
python3 -m venv .venv
.venv/bin/pip install --require-hashes -r requirements.lock
PYTHONPATH=src .venv/bin/python -m tvmanager
```

Windows (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\pip install --require-hashes -r requirements.lock
$env:PYTHONPATH = "src"; .venv\Scripts\python -m tvmanager
```

To build the downloads yourself, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Your data

The app keeps these in your user account: the key that identifies this computer to your TV, the names and addresses of
TVs you have connected to, and your layout and backups for each TV. A backup includes the list of apps on the TV. Each
backup folder has a note on how to put it back without this app. It sends nothing anywhere else, and has no analytics.

## Credits

Built on the work of [cleanyourtv](https://github.com/Gathin23/cleanyourtv) by Gathin and contributors. This project is
separate from it and not endorsed by it. Everything used is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

MIT licence, see [LICENSE](LICENSE).
