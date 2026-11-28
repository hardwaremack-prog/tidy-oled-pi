# Tidy OLED for Raspberry Pi

The little 128×64 OLED that TidyOS and The Shelf use on the ESP32 boards, now on a Raspberry Pi 400. It's drawn the same way, with the boards' own fonts and layouts, pixel for pixel. It works on any Pi with the 40-pin header (Pi 400, 500, 5, 4).

![All the pages](docs/pages.png)

**The pages** turn every 5–10 seconds, and a page is skipped until it has something to show.

*The same pages as TidyOS and The Shelf:* status · watch face · now playing with bouncing bars · the sunlit earth · news, one headline at a time · today's affirmation · big clock · weather · the last 4 days of temperatures · world times · color of the day · CPU temperature · new messages (from The Shelf, if it runs on this Pi) · stopwatch

*The Pi's own pages:*
- **CPU speed**: the speed right now against the speed this model runs at out of the box, with a mark at stock on the bar. It shows `OC 2000` if you've overclocked, plus the governor.
- **Power & voltage**: CPU core and RAM voltage. On a Pi 5 or 500 it also shows the whole board's watts and the 5V input. It warns in big reversed letters when the voltage is low *right now* or the Pi is being slowed down, and it remembers if it happened since boot.
- **Cores**: a load bar for each core, the load average, and RAM and swap bars.
- **Network**: the last 60 seconds of download (filled) and upload (line), the speed now, and the totals since boot. **When there's a burst of traffic (over 500 KB/s by default), the screen jumps to this page by itself**, stays while it lasts, and carries on 5 seconds after it calms down.
- **Top CPU / Top RAM**: the 3 busiest programs, like `top`. Programs with many processes (like Chromium) are added together, and Python or Node programs show their script's name.

## Wiring (the header on the back of the Pi 400)

![Wiring](docs/wiring.svg)

Go by the labels printed on your screen, not the order in the drawing: some screens swap VCC and GND. Find pin 1 with `pinout` (or a meter: pin 1 reads 3.3V against pin 6) before plugging in, because the Pi 400 header looks flipped compared to a regular Pi.

| Screen | Pi pin | What it is |
|---|---|---|
| VCC | **1** | 3.3V (*not* 5V, because the screen's pull-ups would put 5V on the Pi's data pins) |
| SDA | **3** | GPIO2 / SDA |
| SCL | **5** | GPIO3 / SCL |
| GND | **6** | Ground |
| *button (optional)* | **11** and **9** | GPIO17 and Ground |

```
  Pi 400 header, pins 1-12 (run `pinout` on the Pi to see which end is pin 1)
     odd row:   [1 3.3V] [3 SDA] [5 SCL] [7] [9 GND] [11 GPIO17]
     even row:  [2 5V  ] [4 5V ] [6 GND] [8] [10   ] [12      ]
```

**In-line, easy soldering:** cut 4 female-to-female jumpers in half, solder the cut ends to the screen's pads, put heat-shrink on each joint and over the bundle, and push the female ends onto the header. For a cleaner plug, solder them to a 2×20 female header so it can only go on one way. To add the button, run two more wires from pins 9 and 11 to any small push button.

## Install

```
unzip tidy-oled-pi.zip && cd tidy-oled-pi
sudo ./install.sh
sudo reboot          # only the first time (it turns on I2C at 400 kHz)
```

It starts by itself at every boot. To check that the screen is seen, run `i2cdetect -y 1`; it should show `3c`.

## Pi keyboard shortcuts

These work straight after installing, from any window: **F4** Bluetooth, **F8** hold / pause, **F9** next page, **Ctrl+Alt+G** games, **Ctrl+Alt+O** terminal, **Ctrl+Alt+M** music play / pause, **Ctrl+Alt+N** next song. On the Pi 400 and 500 keyboards the F keys are on the number row, so hold **Fn** (F4 = Fn+4). While nothing is open, Tidy OLED only watches for these keys and other typing goes through untouched. While a game, the terminal or Bluetooth is open, the keyboard goes to it until you close it. To turn all of them off, use the **Pi keyboard** switch in the remote.

## Tidy OLED Remote (the desktop icon)

The installer puts a **Tidy OLED Remote** icon on the desktop and in the menu (Accessories / System Tools). Double-click it and a window opens that shows the screen **live, pixel for pixel** (like the screen on The Shelf's Home page), with:

- **Previous / Hold this page / Next** (or the arrow keys and Space)
- **Jump to a page**: pick any of the 20 pages from the list. Pages with nothing to show yet are greyed out.
- **Turn screen off / on**
- **Screen settings**: brightness, dim level, dim after, turn off after, night mode and hours, pixel shift
- **Check for updates** at the bottom: shows what's new, and **Update now** downloads and installs the newest version from GitHub. Progress shows on the remote and on the OLED, and Tidy OLED restarts on the new version by itself. (The installer lets Tidy OLED run only its own updater as administrator, so this needs no password.)
- **Stopwatch start / stop / reset** when you're on the stopwatch page, so you don't need a button for it
- **Music while you play**: drop MIDI files in and they play one after another (see below)
- **Games**, the **Terminal** and the **Pi keyboard** switch (see below)

It works even before the screen is wired up. The remote shows "no screen found – mirror only", and the screen is picked up by itself once it's connected. To use the remote from your phone too, set `listen = 0.0.0.0` under `[remote]` in the settings, then open `http://<pi name>.local:8099`.

![The remote](docs/remote.png)

## Boot and shutdown on the screen

![Boot, ready, shutdown](docs/boot.png)

Tidy OLED starts early in the boot, so the screen scrolls the **real boot log** live: kernel messages, then every service as it starts, with an inverse `OK` tag (or a blinking `!!` if one fails). A bar along the top shows seconds since power-on and how many startup jobs are left. When the boot finishes it shows **READY**, how long it took, how many services are running (and how many failed), and the IP address. Then the pages start.

When you shut down or restart, it shows **SHUTTING DOWN** or **RESTARTING** over a log of each service stopping. Tidy OLED is one of the last things to stop, so you see almost all of it. The last picture says **Safe to switch off** or **Restarting...**. If the Pi keeps its 3.3V pin powered after it halts, that message stays up until you switch off.

## Terminal on the screen

A real bash shell on the little screen: 32 columns by 10 lines, with a blinking cursor and a short prompt so there's room to type. Full-screen programs like `htop`, `nano` and `less` work too.

- **Pi keyboard:** **Ctrl+Alt+O** opens it and closes it again. While it's open, your typing goes to the OLED shell only.
- **Remote:** click **Terminal**, then just type in the remote window. Ctrl+V pastes, and there are buttons for Esc, Tab, Ctrl+C, Ctrl+D and the arrows.
- Type `exit` to leave.
- For safety, the terminal only works on the Pi itself. It's turned off for phones and other computers, even if you open the remote to your network.

## Games

![The games](docs/games.png)

**Snake**, **Blocks** (falling blocks), **Bricks** and **Missile Command**, played on the little screen. Each one keeps its best score.

- **From the remote:** click a game. While that window is selected, play with **W A S D or the arrow keys**, **Space** (fire / drop / launch), **P** (pause) and **Esc** (back), or use the on-screen pad, which also works from a phone.
- **With the Pi 400's own keyboard:** **Ctrl+Alt+G** opens the game menu on the screen, even with the remote closed. While the games are open, the keyboard is reserved for them, so W A S D doesn't type into other windows. Press **Esc** in the menu to give the keyboard back.
- **Mouse:** in the remote, use the mouse (or a finger on a phone) right on the screen picture. The Pi's own mouse plays too; the desktop pointer freezes while the games are open and comes back when you leave.
  - Missile Command: aim and click to fire, like the arcade original.
  - Bricks: the paddle follows the mouse, and a click launches the ball.
  - Blocks: move the mouse to line the piece up; left-click turns it, right-click drops it.
  - Snake: click above, below or beside the head to turn that way.
  - Menus: point at a game and click to play; click to resume or play again.
- The optional button pauses a game.

How to play:
- **Snake:** eat the dots and don't hit the walls or yourself. It speeds up as it grows.
- **Blocks:** W or Up turns the piece, A and D move it, S drops it faster, and Space drops it all the way. Clear lines to level up.
- **Bricks:** A and D move the paddle, and Space launches the ball. Where the ball hits the paddle sets its angle. Each new level has a new pattern.
- **Missile Command:** move the crosshair with W A S D, and Space fires from the base. Explosions take out incoming missiles, and they chain. Some missiles split from wave 3 on. Save the cities.

## Music while you play (MIDI)

The remote has a **Music while you play** box. Drag MIDI files (`.mid`, `.midi`, `.kar`) from the file manager onto the remote window, or click the box to pick them. The first time you add songs they start playing right away. When a song ends the next one starts by itself, and after the last song it goes back to the first.

- **Play / Pause, back, next, Stop, Shuffle** and **Volume** are in the box. Click a song in the list to play it, and **x** removes it.
- It plays through the Pi's own sound with FluidSynth and a General MIDI sound font, so it keeps playing with the remote closed. Sound goes to the HDMI screen's speakers or to Bluetooth headphones paired with F4.
- **In a game:** **Fn+5** back, **Fn+6** play / pause, **Fn+7** next song. **Anywhere:** **Ctrl+Alt+M** play / pause, **Ctrl+Alt+N** next song.
- The song name shows on the OLED's **Now playing** page.
- The songs are kept in `~/Music/MIDI`, so you can copy files in there too. You can change the folder and sound font under `[midi]` in `/etc/tidy-oled.ini`.

## Bluetooth on the screen (F4)

Pair a Bluetooth mouse, keyboard, headphones or game controller with just the Pi 400's keyboard. No mouse is needed to click the desktop's Bluetooth icon.

- **F4** opens it. Bluetooth turns on and starts scanning, and nearby devices appear, strongest first. **C** means connected and **P** means paired.
- **Up/Down** (or W/S) picks a device, and **Enter** pairs, trusts and connects it in one go. On a paired device, Enter connects or disconnects it.
- **Delete** forgets the device, **R** scans again, and **F4** or **Esc** closes it.
- A Bluetooth keyboard that asks for a code shows it big on the screen; type it on the new keyboard, then Enter.
- The remote's **Bluetooth** button shows the same list, with Pair / Connect / Disconnect / Forget buttons.

## F8 and F9: buttons on the Pi 400's keyboard

F8 and F9 work as the screen's buttons, whatever window you're in:

| Key | Pages | Stopwatch page | Games |
|---|---|---|---|
| **F9** | next page | next page | back to the menu |
| **Shift+F9** | previous page | previous page | |
| **F8** | hold this page / let them turn | start / stop | pause / resume |
| **Shift+F8** | | reset | |

Either one also wakes or brightens the screen. They're left alone while the OLED terminal is open, so programs in it can use them.

## The button (does what BOOT does on the boards)

- **tap once**: hold this page (HOLD shows in the corner), tap again to let the pages turn
- **tap twice**: next page
- **stopwatch page**: hold 1 s to start or stop, hold 3 s to reset

No button? `sudo systemctl kill -s USR1 tidy-oled` goes to the next page, and `-s USR2` holds or lets go.

## Looking after the screen

OLEDs wear where pixels stay lit, so Tidy OLED looks after its screen. Everything here can be changed in the remote under **Screen settings** (brightness and dim sliders, dim after, turn off after, night mode and hours, pixel shift). Changes work straight away and are kept. They can also be set under `[care]` in the settings file:

- **Pixel shift:** every 3 minutes the whole picture moves by 1 pixel, cycling through 4 positions, so the lines that never move don't always wear the same pixels. It's off during games, the terminal and the boot screens.
- **Auto-dim:** after 5 minutes with nothing happening, the screen drops to low brightness. Any typing or mouse movement on the Pi, a button press, the remote, a new message, music playing or a network burst keeps it bright or brings full brightness straight back.
- **Night mode:** dim from 11pm to 7am (any press brings it back to full brightness for a minute). Set `night = off` to turn the screen off at night instead (any press lights it for a minute), or `night = no` to leave it alone.
- Lowering the everyday brightness (`contrast` under `[screen]`, for example 120 instead of 207) makes it last noticeably longer, and `sleep_minutes` turns it off completely after a while.

## Settings: `/etc/tidy-oled.ini`

Screen address (0x3C / 0x3D), pages to leave out (`skip = news, world_time`), how busy the network must be to jump to its page, `driver = sh1106` for the 1.3" screens, `flip = yes` if it's upside down, brightness, sleep after X minutes, the button's pin, your own latitude/longitude for weather, and The Shelf's address. After a change, run `sudo systemctl restart tidy-oled`.

## Where things come from

Weather and the 4-day graph come from Open-Meteo, and your place is found from your internet address (ipwho.is, then ipapi.co, then ip-api.com) unless you set it. The news comes from NPR, then BBC. The song playing comes from any player `playerctl` can see (VLC, browsers, Spotify). Messages come from The Shelf's `/api/messaging/conversations`. None of these need keys.

## Check the pages without a screen

```
python3 tidy_oled.py --preview pictures
```
This saves a picture of every page into `pictures/` (it needs Pillow), using made-up numbers.

Remove: `sudo ./uninstall.sh`
