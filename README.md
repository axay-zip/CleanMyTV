# TV Home Manager

See every app on your own Android TV or Google TV, what each one does, and which ones are likely junk.

**Version 0.1.0 only looks.** It has no way to change anything on a TV. Turning apps off, changing home screens and
backups come in later versions: see [the plan](docs/plan.md).

## What it does

- Connects to a TV on your home network by IP address, with help for each way that can fail.
- Sorts every app into Protected, Has a job, Your apps, Likely junk or Unknown, and says why.
- Asks the TV which home screen, keyboard, web engine and HDMI service it is using, and locks those. If the TV
  doesn't answer, everything that might be the answer is locked.
- Includes a simulated TV, so you can try it without one.

It can't yet connect to TVs that only offer Wireless debugging with a pairing code.

## Run it from source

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

Windows has not been tried on a real PC yet.

## Your data

The app keeps two things in your user account: the key that identifies this computer to your TV, and the names and
addresses of TVs you have connected to. It sends nothing anywhere else, and has no analytics.

## Credits

Built on the work of [cleanyourtv](https://github.com/Gathin23/cleanyourtv) by Gathin and contributors. This project is
separate from it and not endorsed by it. Everything used is listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

MIT licence, see [LICENSE](LICENSE).
