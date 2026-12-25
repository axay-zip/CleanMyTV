# Security

## Reporting a problem

Please use GitHub's private vulnerability reporting on this repository's Security tab, not a public issue.

## What this version relies on

- **Fixed commands.** Questions are constants in `Query` in `src/tvmanager/device.py`, and tests fail if one could change
  a TV. Changes are made only in `tvfiles.py`, `appchanges.py` and `launcher.py`, from fixed templates
  and names that match a strict pattern. The one exception is restarting the home screen, which uses an unchanged copy of cleanyourtv's code.
- **Only what you previewed.** The page can apply the last preview by its id. It can't send file names or settings then.
- **Locked apps stay locked.** The page only sends package names. Whether an app may be changed is decided again from
  the TV's own answers when you preview and once more just before the change.
- **The original home screen is the way back.** It is never uninstalled, and is turned off only after the new one has
  been seen running. The launcher file is checked against its checksum before it is sent.
- **One outside program.** Only `googleadb.py` can start one: the `adb` already on your computer, never through a shell.
  The pairing code isn't put on its command line.
- **Backup first.** If the backup can't be made and read back, nothing is sent. New files are checked on the TV before
  they replace anything.
- **No network port.** The window gets its page as text. `scripts/smoke_window.py` fails if a port is opened.
- **The page is boxed in.** It loads nothing from outside, runs only its own script, and can call only the functions
  named in `PAGE_FUNCTIONS`. Text from the TV is only ever shown as text. `unsafe-eval` is allowed because pywebview
  builds its functions that way; the app's own script never evaluates text.
- **Home networks only.** Addresses outside private ranges are refused.
- **Its own key,** readable only by your user account.

## Known limits

- With Wireless debugging, Google's adb uses its own key in your user account, not this app's.
- ADB over the network is not encrypted on most TVs. Use a network you trust and turn debugging off afterwards.
- Anyone who can read files in your user account can read the key. "Forget this computer's key" deletes it here; revoke
  it on the TV as well.
