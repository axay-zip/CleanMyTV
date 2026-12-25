# Guide

## 1. Install the app

Download it from [Releases](https://github.com/axay-zip/CleanMyTV/releases). You don't need Python or anything else.

**Windows 10 or 11**
1. Open the file ending in `windows-x64-setup.exe`.
2. If you see "Windows protected your PC", choose **More info**, then **Run anyway**.
3. Open **TV Home Manager** from the Start menu.

**Mac with Apple silicon**
1. Open the zip, and move **TV Home Manager** to Applications.
2. Open it. The Mac says it can't check the app. Choose **Done**.
3. Open System Settings, then Privacy & Security, scroll down, and choose **Open Anyway**.
4. If the Mac asks whether the app may find devices on your local network, allow it. It can't reach your TV otherwise.

The warnings appear because the app has no paid certificate. They can't tell you whether the file was changed on the
way. To check that yourself, compare it with `SHA256SUMS.txt` on the release page:

```
Windows PowerShell:  Get-FileHash TV-Home-Manager-*.exe
Mac Terminal:        shasum -a 256 TV-Home-Manager-*.zip
```

## 2. Connect to your TV

The first screen lists the steps: find the TV's address, unlock Developer options, turn on USB debugging, connect, and
choose **Allow** on the TV. Each problem it can recognise comes with what to try next.

Want to look around first? Choose **Try a simulated one**.

## 3. Choose a home screen

Pick a look under **Home screens**. You see what will change before you use it. **My layout** has your dock, hidden apps,
columns and clock, which every look keeps.

A TV on its original Android TV home screen is offered the cleanyourtv launcher first. Google TV isn't: see
[newer TVs](new-tvs.md).

## 4. Turn apps off

**Apps** sorts everything on the TV into groups and says why. Choose **Select suggested**, untick what you want to keep, then
review. Turning off can be undone. Uninstalling can't.

## 5. Undo

Every change is saved first. Open **Backups** and choose **Put it back**. Each backup folder also has a note on how to undo
it without this app.

## 6. Finish safely

Choose **Finish safely** at the top. Turn debugging off on the TV, then let the app check that the TV really refuses
connections. Your home screen and apps stay as they are.

## Remove the app

Go back to the original home screen first, if you want it back.

- **Windows:** Settings, Apps, TV Home Manager, Uninstall.
- **Mac:** move the app to the Bin.

Your layout, backups and key stay on the computer. To remove them too, delete this folder:

- **Windows:** `%APPDATA%\TV Home Manager`
- **Mac:** `Library/Application Support/TV Home Manager` in your home folder
