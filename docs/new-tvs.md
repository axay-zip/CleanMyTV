# Newer TVs

What the app does on a TV that isn't set up yet, and what has been tested.

## Installing the launcher

| Original home screen | Offered | Why |
|---|---|---|
| Android TV (`com.google.android.tvlauncher`) | Yes | Tested, below |
| Google TV (`com.google.android.apps.tv.launcherx`) | No | Turning it off has left some TVs restarting over and over, and others ignore the switch while it is on. See cleanyourtv's `docs/TROUBLESHOOTING.md` |
| Anything else, more than one user profile, or a TV that asks which home to use | No | Not tested |

Steps: save which home screen the TV has, send the launcher and compare checksums, install it, open it and see it stay
open, ask the TV to switch, turn the original off only if the TV didn't switch, then check Home, HDMI, the keyboard and the
rest. A failure at any step turns the original on, opens it, and removes the launcher.

## Pairing

The app's own connection can't do the encryption that Wireless debugging needs. If the port isn't 5555 and the TV
answers in a way the app doesn't understand, it uses the `adb` on your computer. Google's terms don't let this project
include `adb`.

## Tested from Windows 11, 25 December 2026

The app has been used with a real TV only from a Mac. From Windows it has been tested only on Google's emulator, with
Android TV 16:

| | App's own connection | Google's `adb`, unencrypted |
|---|---|---|
| Turn three apps off and on again | Passed | Passed |
| Install the launcher, change the look and layout, undo, restart | Passed | Passed |
| Go back to the original home screen | Passed | Passed |
| Connection cut while changing apps, sending the launcher or changing the look, then undone | Passed | Not tested |

The Windows installer was also tested: installing, updating, opening and uninstalling.

## Tested on Google's emulator, 25 December 2026

| | Android TV 12 | Google TV 14 |
|---|---|---|
| Install, switch, restart twice | Passed | Refused, as intended |
| Change the look after installing | Passed | |
| Go back, restart | Passed: original home, launcher gone | |
| A check failing after the switch | Passed: original home came back by itself | |
| Turn nine apps off and on again | | Passed |
| Install, look and going back through Google's `adb` | Passed, unencrypted | |

**Not tested:** pairing itself and an encrypted connection, because the emulator can't join its Wi-Fi while its Ethernet is
connected. Installing on a real TV.
