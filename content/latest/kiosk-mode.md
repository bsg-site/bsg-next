---
title: "Show new UK structures on a screen"
description: "Run the BSG's display of new UK structures on a screen at an open day, a meeting or in a corridor: full screen in any browser, with set-up steps for Windows, Mac, Linux, Raspberry Pi and tablets."
social_image: /images/news/2026-12-14-display-mode-card.jpg
---

The display mode shows the [new UK structures](/latest/) on a screen that runs by itself: at an open day, on a meeting stand, in a departmental corridor or a facility's foyer. It needs only a browser and an internet connection, and there is nothing to install, log into or pay for.

## What it shows

- **All the entries at once**: every structure and dataset in the list, as a grid of pictures.
- **A summary**: how many new structures and datasets there are, by technique, which UK funders are named most often, and how many datasets came from Diamond's MX and SAXS beamlines.
- **Each entry in turn, enlarged**: the picture, what it is, when it was released, why it is in the list, the paper and its authors. Two QR codes, well apart, let visitors open the database entry and the paper on their phones. Entries released together in a series are shown once.
- **An invitation to join the BSG**, with the next BSG meeting.

Each entry stays on screen for 25 seconds, so a full cycle takes about ten minutes with a typical week's list. After each cycle the page reloads itself, so a screen left running picks up the weekly update. If the connection drops, it keeps showing what it has.

The page keeps the screen awake where the browser allows it, and hides the mouse pointer after a few seconds.

## The address

```
https://biostructures.org.uk/latest/kiosk/
```

[Open the display →](/latest/kiosk/)

To change how long each entry stays up, add the number of seconds, from 5 to 30:

```
https://biostructures.org.uk/latest/kiosk/?seconds=15
```

### Turning 3D models

On a large or 4K screen, each structure from the PDB appears first as its picture and, after a few seconds, as a 3D model that turns slowly. The model is drawn by the browser at the screen's full resolution, so it stays sharp on a big TV, where the pictures can look soft.

The page decides this by itself. It uses 3D only on screens wider than 2000 pixels with a graphics card, and goes back to the pictures if the models turn jerkily. Smaller screens, Raspberry Pis and old laptops keep the pictures. SAXS entries, and any model that takes too long to load, always keep their picture.

To choose yourself, add `rotate=on` or `rotate=off`:

```
https://biostructures.org.uk/latest/kiosk/?rotate=on
```

Both settings can go together, joined by `&`:

```
https://biostructures.org.uk/latest/kiosk/?rotate=off&seconds=30
```

On a keyboard, **Space** pauses and resumes, and the **arrow keys** step back and forward.

## Full screen in the browser

Every major browser on a computer has a kiosk mode: it opens one page full screen, with no address bar, tabs or menus. A shortcut on the desktop then starts the display with a double-click.

It's a fence, not a lock: Alt+F4 (⌘Q on a Mac) still closes the browser. For a stand you keep an eye on, that's usually enough; see "Locking it down further" below for more.

For a quick test, open the address in any browser and press F11 (Windows and Linux) or ⌃⌘F (Mac).

### On Windows

Right-click the desktop and choose **New → Shortcut**. Paste the line for your browser, click **Next**, call it "BSG display" and click **Finish**. Double-click it to start; Alt+F4 closes it.

**Microsoft Edge** (already on every Windows computer):

```
"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --kiosk "https://biostructures.org.uk/latest/kiosk/" --edge-kiosk-type=fullscreen --no-first-run
```

Close every Edge window first. If the shortcut opens an ordinary window, Edge was still running in the background: turn off Startup boost (Edge's **Settings → System and performance**) and try again.

**Google Chrome**:

```
"C:\Program Files\Google\Chrome\Application\chrome.exe" --kiosk "https://biostructures.org.uk/latest/kiosk/" --user-data-dir="%LOCALAPPDATA%\BSGDisplay" --no-first-run
```

The separate profile folder (`--user-data-dir`) keeps the display apart from your own Chrome, with no bookmarks, history or saved passwords, and lets the shortcut work even when Chrome is already open.

**Mozilla Firefox**:

```
"C:\Program Files\Mozilla Firefox\firefox.exe" --kiosk "https://biostructures.org.uk/latest/kiosk/"
```

Close every Firefox window first, or it opens an ordinary window instead.

### On a Mac

Open Terminal (**Applications → Utilities**), paste the line for your browser and press Return. ⌘Q closes the display.

**Google Chrome**:

```
open -na "Google Chrome" --args --kiosk "https://biostructures.org.uk/latest/kiosk/" --user-data-dir="$HOME/BSGDisplay" --no-first-run
```

**Mozilla Firefox**:

```
open -na Firefox --args --kiosk "https://biostructures.org.uk/latest/kiosk/"
```

### On Linux

The same switch works with Chrome, Chromium and Firefox; put the line in a desktop launcher if you like.

```
google-chrome --kiosk "https://biostructures.org.uk/latest/kiosk/" --user-data-dir="$HOME/.bsg-display" --no-first-run
```

```
firefox --kiosk "https://biostructures.org.uk/latest/kiosk/"
```

### On a Raspberry Pi

A Raspberry Pi behind a TV or monitor makes a cheap, quiet display that starts by itself when it is switched on. This works on a Raspberry Pi 4 or 5 with the current Raspberry Pi OS (with desktop), which comes with Chromium.

1. Set the Pi to log in to the desktop automatically, and turn off screen blanking: run `sudo raspi-config`, then **System Options → Boot / Auto Login → Desktop Autologin**, and **Display Options → Screen Blanking → No**.
2. Make Chromium start the display when the desktop starts: open a terminal and run

   ```
   nano ~/.config/labwc/autostart
   ```

   add this line, then save with Ctrl+O and exit with Ctrl+X:

   ```
   chromium --kiosk --noerrdialogs --disable-infobars --no-first-run "https://biostructures.org.uk/latest/kiosk/" &
   ```

   On older systems the browser is called `chromium-browser`; use that name if `chromium` is not found.
3. Restart with `sudo reboot`. To get out, plug in a keyboard and press Alt+F4.

A smart TV's own browser can usually open the address too, but most cannot hide their menus or keep the screen on, so a small computer or a Pi plugged into the TV works better.

## Locking it down further

### Windows: a kiosk account

Windows 10 and 11 Pro, Enterprise and Education can set up a proper kiosk: a separate local account that only runs Microsoft Edge, on one page. In **Settings → Accounts → Other users**, choose **Set up a kiosk**, pick Microsoft Edge, then **As a digital sign or interactive display**, and paste the display's address. When that account signs in there's no desktop, Start menu or taskbar, and if the browser is closed it starts again; Ctrl+Alt+Delete is the way out. Windows Home doesn't have this. At a university or institute, ask your IT team: they may already set up screens this way.

### iPad and iPhone: Guided Access

Guided Access keeps the tablet in one app. Turn it on in **Settings → Accessibility → Guided Access** and set a passcode. Open the display's address in Safari, press the side, top or Home button (whichever yours has) three times, draw a circle round the address bar to switch it off, and tap **Start**. Three presses and the passcode end it. Also set **Settings → Display & Brightness → Auto-Lock** to Never while it runs.

### Android: app pinning

App pinning keeps the tablet in the browser. Turn it on in Settings (usually under **Security**; on Samsung it's "Pin windows"), with "Ask for PIN before unpinning". Open the display's address in Chrome, go to the recent apps screen, tap Chrome's icon and choose **Pin**.

## Before the visitors arrive

- Plug in the power and turn off sleep and the screen saver in the computer's own settings.
- Check the internet connection (the venue's Wi-Fi or eduroam), and let the display run through one full cycle.
- Try one of the QR codes with your phone from where visitors will stand. If they are hard to scan, move the screen closer, or make the browser window larger so the codes grow with it.
- There is no sound, so the volume doesn't matter.

## Questions and ideas

If you use the display at an event, we'd like to hear how it went and what you'd add: let the [committee](/about/committee/) know.
