# Third-party notices

TV Home Manager is an independent project. It is not made or endorsed by cleanyourtv, Google, TCL, or any app or
TV maker it names. Product names belong to their owners.

## Included in this repository

### cleanyourtv, by Gathin and contributors

<https://github.com/Gathin23/cleanyourtv>, pinned in `vendor/cleanyourtv`. MIT.

- `src/tvmanager/data/evidence.json` is counted from its `examples/` device lists and quotes their notes.
- The fixed protected list in `src/tvmanager/safety.py` comes from its `tools/recovery.py`.
- `src/tvmanager/vendored/theme_restart.py` is an unchanged copy of its `tools/theme_restart.py`.
- The way files are sent and put in place follows its `tools/b64push.py` and `tools/theme.sh`.
- The home screens in the gallery are read from its `themes/` folder. Their wallpapers have their own authors and
  licences, listed in each theme's `CREDITS.md` and shown in the app. Not all of them are MIT.
- Apps are turned off and on with the commands its clean-up tools use, and its recovery records can be imported.
- `scripts/build_launcher.py` builds its launcher, which the app can install on a TV. The launcher contains the Outfit
  typeface (SIL Open Font License 1.1) and Microsoft Fluent Emoji pictures (MIT). Their licences are
  `FONT-LICENSE-OFL.txt` and `ICONS-LICENSE-FLUENT-EMOJI.txt` in its `launcher/` folder. It also contains
  AndroidX libraries (Apache-2.0). Downloads include all of these licences, under About in the app.
- How the launcher is installed and removed follows its `launcher/build-and-install.sh`.
- The setup and connection help is based on its README and troubleshooting guide.

```
MIT License

Copyright (c) 2026 Gathin

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

```

### Outfit typeface, by The Outfit Project Authors

`src/tvmanager/ui/outfit.ttf`. SIL Open Font License 1.1, in full in `src/tvmanager/ui/OUTFIT-LICENSE-OFL.txt`.

## Installed alongside the app

These are not stored here. The downloads include each one's full licence text, under About in the app.

| Package | Licence | Used on |
|---|---|---|
| adb-shell | Apache-2.0 | both |
| rsa | Apache-2.0 | both |
| cryptography | Apache-2.0 or BSD-3-Clause | both |
| pyasn1 | BSD-2-Clause | both |
| cffi | MIT-0 | both |
| pycparser | BSD-3-Clause | both |
| pywebview | BSD-3-Clause | both |
| bottle | MIT | both |
| proxy_tools | MIT | both |
| typing_extensions | PSF-2.0 | both |
| pyobjc | MIT | Mac |
| pythonnet, clr_loader | MIT | Windows |
| Microsoft Edge WebView2 SDK | BSD-3-Clause | Windows |
| Python | PSF-2.0 | both |
| PyInstaller (starts the app) | GPL-2.0 with an exception for packaged apps | both |
