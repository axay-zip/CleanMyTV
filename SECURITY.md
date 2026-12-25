# Security

## Reporting a problem

Please use GitHub's private vulnerability reporting on this repository's Security tab, not a public issue.

## What this version relies on

- **Fixed commands.** Everything the app can send to a TV is a constant in `Query` in `src/tvmanager/device.py`. Tests
  fail if one of them could change a TV or if anything else talks to it.
- **No network port.** The window gets its page as text. `scripts/smoke_window.py` fails if a port is opened.
- **The page is boxed in.** It loads nothing from outside, runs only its own script, and can call only the functions
  named in `PAGE_FUNCTIONS`. Text from the TV is only ever shown as text. `unsafe-eval` is allowed because pywebview
  builds its functions that way; the app's own script never evaluates text.
- **Home networks only.** Addresses outside private ranges are refused.
- **Its own key,** readable only by your user account.

## Known limits

- ADB over the network is not encrypted on most TVs. Use a network you trust and turn debugging off afterwards.
- Anyone who can read files in your user account can read the key. "Forget this computer's key" deletes it here; revoke
  it on the TV as well.
