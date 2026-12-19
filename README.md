# Tidy OLED for Raspberry Pi

**A tiny two-color screen on the back of your Raspberry Pi that turns it into a little command center.** It shows the weather, the news, the time around the world and how your Pi is doing. It also runs a real terminal, 12 games, a music player and an offline AI chat, and a remote on the desktop mirrors it all. It's the same 128×64 OLED that TidyOS and The Shelf use on the ESP32 boards, drawn pixel for pixel with their fonts and layouts, and it wires straight onto the 40-pin header (Pi 400, 500, 5, 4) with 4 wires.

<p align="center">
  <img src="docs/photo-pi400.jpg" alt="Tidy OLED wired to the back of a Raspberry Pi 400" width="62%">
  <img src="docs/photo-closeup.jpg" alt="Close-up of the OLED showing the CPU page" width="34%">
</p>
<p align="center"><i>The real thing: the OLED soldered inline to the Pi 400's back header, showing the CPU page.</i></p>

![Weather, news, the sunlit earth, network bursts, stocks, the keys page, the terminal, Missile Command, AI chat, the system monitor, Wi-Fi and the Pironman case lights](docs/hero.png)

<p align="center"><i>Weather · news · the sunlit earth · network bursts · a real terminal · Missile Command · offline AI chat · system monitor</i></p>

![The music visualizer's six looks](docs/visualizer.png)

<p align="center"><i>The music visualizer: bars · mirror · radial · kaleidoscope · starfield · scope, moving to whatever the Pi plays</i></p>

## What it does

- **Keeps you in the know.** Pages turn on their own: [weather and the last 4 days of temperatures](#the-pages), news headlines, a big clock, world times, the sunlit earth, today's affirmation and new messages from The Shelf.
- **Watches your Pi.** It shows CPU speed against stock, power and 5V warnings, each core's load, the busiest programs, and the network. When a download or upload spikes, it jumps to the network page on its own.
- **Gives you [a real terminal](#terminal-on-the-screen) on the little screen.** Press **Ctrl+Alt+O** for a bash shell, then `top`, `nano`, whatever you like. **Esc** leaves.
- **Has [12 games](#games).** Snake, Blocks, Bricks, Missile Command, Minesweeper, 2048, Paradrop, Deep Drill, StuntCopter, Checkers, Chess and a Doodle pad. Play them with the Pi's keyboard and mouse, and each keeps its high score. **Ctrl+Alt+G**.
- **Plays [music while you play](#music-while-you-play-midi).** MIDI, MP3 and Opus play one after another or shuffled, with [six visualizers](#shuffle-and-the-visualizer) like The Shelf's. It can shrink MP3s to Opus at about 1/8 the size, keeping the tags and album art. Play / pause and next work from **F6 / F7** in games, **Ctrl+Alt+M / N** anywhere, and your **Bluetooth speaker's buttons**.
- **Runs [an AI chat](#apps-menu-ctrlalta) offline.** It uses the small AI that runs on the Pi itself, the same one as the RPi Task Manager, and nothing you type leaves the Pi. When you need the memory, switch it off from the same menu.
- **Puts [handy tools](#apps-menu-ctrlalta) a key away.** **Ctrl+Alt+A** opens Wi-Fi (join a network and type its password right on the Pi's keyboard), the System monitor (with a face that sweats when it's hot), a keyboard stopwatch, Bluetooth pairing (**F4**), screen off, Check for updates and Reboot.
- **Shows [boot and shutdown](#boot-and-shutdown-on-the-screen) on the screen.** You can watch every service start and stop, and it says *Safe to switch off* at the end.
- **Has [a remote](#tidy-oled-remote-the-desktop-icon) on the desktop.** It shows a live mirror of the screen, buttons for everything, a music box with album art, the games pad and the settings.
- **Is kind to the screen.** It dims when idle, uses a night mode, and moves the picture a pixel now and then so nothing burns in.

## Easy install

On the Raspberry Pi, open a terminal and paste this one line:

```
curl -sSL https://raw.githubusercontent.com/hardwaremack-prog/tidy-oled-pi/main/get.sh | bash
```

It downloads Tidy OLED, installs everything it needs, and starts it. The same line updates it later, or use **Check for updates** in the Tidy OLED Remote. The first time, reboot once afterwards (`sudo reboot`) so the screen's connection is switched on.

**The Tidy OLED folder on the desktop** has everything in one place: *Music (MP3 and Opus)*, *MIDI songs*, *Doodles (in Pictures)*, *Saved settings and high scores*, the *Settings file (tidy-oled.ini)* (editing it needs `sudo`), the *Program files*, plus the Remote and Apps icons and a link to this help page. They're shortcuts, so deleting the folder doesn't delete your music or drawings.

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

## The pages

![All the pages](docs/pages.png)

**The pages** turn every 5–10 seconds, and a page is skipped until it has something to show.

*The same pages as TidyOS and The Shelf:* status · watch face · now playing with bouncing bars · the sunlit earth · news, one headline at a time · **stocks**, as on TidyOS's desktop (Anthropic, Nvidia, AMD, Apple, Microsoft, Google, Amazon, Meta, Tesla gliding along, with the S&P 500 and Dow under them, every 5 minutes) · today's affirmation · big clock · weather · the last 4 days of temperatures · world times · color of the day · CPU temperature · new messages (from The Shelf, if it runs on this Pi) · stopwatch

*The Pi's own pages:*
- **CPU speed**: the speed right now against the speed this model runs at out of the box, with a mark at stock on the bar. It shows `OC 2000` if you've overclocked, plus the governor.
- **Power & voltage**: how many watts the Pi is using, and whether its 5V supply is OK. It warns in big reversed letters when the voltage is low *right now* or the Pi is being slowed down, and it remembers if it happened since boot.
  - **Pi 5 / 500:** the whole board's watts and the 5V input, measured by the Pi itself.
  - **Pi 400 / 4:** these can't measure their own power, so it shows an **estimate** (marked ~ and "estimated"), worked out from how busy and fast the CPU is: about 2.7 W idle to about 6 W flat out on a Pi 400. Their only 5V reading is an alarm that trips below 4.63V, so it says **5V supply OK** or **5V LOW NOW!**.
  - **Real measurements on a Pi 400:** add an **INA219** or **INA226** power sensor board (a few dollars) in the 5V line. Connect its VCC, GND, SDA and SCL to the same 4 pins as the screen (they share them), and the power going to the Pi through its VIN+ and VIN- terminals. Tidy OLED finds it by itself and shows the real volts, amps and watts. If your board's current-sense resistor isn't 0.1 ohm (marked R100), set `shunt_ohms` under `[power]` in the settings.
- **Cores**: a load bar for each core, the load average, and RAM and swap bars.
- **Network**: the last 60 seconds of download (filled) and upload (line), the speed now, and the totals since boot. **When there's a burst of traffic (over 500 KB/s by default), the screen jumps to this page by itself**, stays while it lasts, and carries on 5 seconds after it calms down.
- **Top CPU / Top RAM**: the 3 busiest programs, like `top`. Programs with many processes (like Chromium) are added together, and Python or Node programs show their script's name.

## Apps menu (Ctrl+Alt+A)

![Apps menu](docs/apps.png)

![Utilities: menu, system monitor, Wi-Fi, Bluetooth, Sound check, AI chat, stopwatch, terminal, CPU fan, case lights](docs/utilities.png)

*Utilities: the menu, System monitor (calm, then busy and hot), Wi-Fi, Bluetooth, Sound check, AI Chat, the Stopwatch, the Terminal, CPU fan, Case lights + fans, and the end of the menu.*

**Ctrl+Alt+A** opens the **APPS** menu on the screen. So do the **Tidy OLED Apps** icon on the desktop and the remote's **Apps** button. It has seven folders:

- **Games:** all the games, with your best scores.
- **Utilities:** Doodle, Terminal, Bluetooth, **System monitor**, **CPU fan**, **Case lights + fans**, **Wi-Fi**, **Sound check**, **Clock settings**, **AI Chat**, AI on / off, Stopwatch, **Flip screen**, Screen off, **Check for updates**, **Reboot the Pi**, and Back to the pages.
  - **System monitor:** CPU, temperature, RAM and disk as bars, a graph of the last 40 seconds of CPU, and a little face that smiles when the Pi is calm, puffs when it's busy and sweats when it's hot. The yellow strip shows network up / down, the CPU clock and how long it's been on. Esc goes back.
  - **CPU fan:** [speed, test and earlier start](#cpu-fan-pi-5-sunfounder-pironman-5) for the fan on a Pi 5's fan plug.
  - **Wi-Fi:** the networks around you, strongest first, with signal bars and a lock on the ones that need a password (the one you're on is at the top, with your address). **Up / Down** and **Enter** to join; if it needs a password and isn't saved yet, type it (**Tab** shows / hides it) and press **Enter**. Networks that also send on 5 GHz show **5G**, and the top line shows the band you're on. **5** keeps the network you've picked on 5 GHz (better with a Bluetooth speaker, which uses 2.4 GHz); if there's no 5 GHz signal it switches straight back. **A** lets it use either band again. **R** looks again, **Esc** goes back. It uses NetworkManager, like the desktop's Wi-Fi icon, and the password goes straight to it (it's never shown in a command line).
  - **AI Chat:** a chat with the small AI that runs on the Pi itself: the same one as the **RPi Task Manager's F5 AI** (Ollama, and the model you picked there). Nothing you type leaves the Pi. Type your question and press **Enter**; the answer streams in, kept short to suit the little screen. **Up / Down** scroll, **Esc** stops an answer (or goes back), and typing **/new** starts a new chat. The top line shows the model and how much memory the AI is using.
  - **AI on / off:** the next line shows whether the AI is on and how much memory it's using (e.g. *Turn AI off (640MB)* or *Turn AI on*). Turning it off stops the AI engine completely, so all that memory is free for games or other programs; turn it back on here, or press Enter in AI Chat. It uses the Task Manager's own AI switch when that's installed. If the AI isn't installed yet, install it from the Task Manager (F5).
  - **Stopwatch:** run it from the keyboard. **Space** start / stop, **L** or **Enter** lap (the last two laps show in the yellow strip), **R** or **Backspace** reset, **Esc** back. It's the same stopwatch as the Stopwatch page and the remote, and it keeps running after Esc.
  - **Flip screen:** turns the picture around if your screen is mounted upside down (the same as **Ctrl+Alt+F**).
  - **Screen off:** turns the OLED off until you want it back. It stays dark through typing and the mouse, and comes back on with **F8** or **F9** (Fn+8 / Fn+9 on the Pi 400; that press only wakes it), any Tidy OLED shortcut (Ctrl+Alt+A, G, O, F4), the remote's **Screen on** button, or the button if you fitted one.
  - **Check for updates:** looks on GitHub and, if there's a newer version, installs it (the same as the remote's button).
  - **Reboot the Pi:** press Space twice (it asks "Sure?" first) so a slip doesn't reboot it.
- **MP3:** the MP3s in your Music folder, including its sub-folders. Pick one to play it, and it goes on to the next when it ends. Pause and Stop sit at the top while one plays, a note marks the song that's playing, and it shows on the Now Playing page too.
- **OPUS:** the same for your Opus files (`.opus`).
- **MIDI:** the songs in the MIDI player. Pick one to play it.
- **Pictures:** your Doodle drawings, newest first. Open one to see it full screen, use left/right for the others, and press **E** (or Space) to open it in Doodle and keep drawing.
- **Visualizer:** [six moving pictures](#shuffle-and-the-visualizer) for the music that's playing.

W/S or the arrows pick, Space or Enter opens, and Esc goes back up a folder (Esc at the top closes the menu). The mouse works too: point and click, and right-click goes back. **Ctrl+Alt+G** still goes straight to the Games folder.

## Terminal on the screen

A real bash shell on the little screen: 25 columns by 9 lines in a readable 5×7 font with real lower-case letters, a blinking cursor and a short prompt so there's room to type. Full-screen programs like `htop`, `nano` and `less` work too.

- **Pi keyboard:** **Ctrl+Alt+O** opens it and closes it again. While it's open, your typing goes to the OLED shell only.
- **Remote:** click **Terminal**, then just type in the remote window. Ctrl+V pastes, and there are buttons for Esc, Tab, Ctrl+C, Ctrl+D and the arrows.
- **Esc** leaves it when you're at the prompt (inside `nano`, `vi`, `less` and the like, Esc still goes to the program). `exit` works too.
- Linux commands are lower case (`ps`, `ls`, `dir`), but if you type `PS` or `DIR` it runs the lower-case one for you. `cls`, `ipconfig` and `tasklist` work too.
- Caps Lock always starts off when the terminal (or a game) opens, and the keyboard's light follows it.
- For safety, the terminal only works on the Pi itself. It's turned off for phones and other computers, even if you open the remote to your network.

## Games

![The games](docs/games.png)

12 games, the same ones as TidyOS Pro plus Chess, and a drawing app: **Snake**, **Blocks** (falling blocks), **Bricks**, **Missile Command**, **Minesweeper**, **2048**, **Paradrop**, **Deep Drill**, **StuntCopter**, **Checkers**, **Chess** and **Doodle**. Each game keeps its best score, and Checkers and Chess count your wins.

![More games](docs/games2.png)

Every game opens on a **start screen**: a picture of the game, your best score, how to play, and the keys that work in every game. **Space** (or Enter or a click) starts it, and Esc goes back.

![Start screens](docs/intros.png)

**Keys in every game:**
- **F6:** music play/pause. **F7:** next song. They work on whichever is on, MP3 or MIDI, and if nothing is playing yet F6 starts the music.
- **+ / −:** the Pi's sound volume. The level shows on the screen.
- **F8:** pause. **F9:** back to the menu.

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
- **Minesweeper:** Space or a click opens a square; F or a right-click plants a flag. Your first click is always safe, and opening a number whose flags are all placed opens the squares around it.
- **2048:** slide with W A S D or the arrows, or click towards a side of the board.
- **Paradrop:** A/D (or the mouse) turns the gun, and Space fires (hold it for rapid fire). Shoot the helicopters and paratroopers; four landed on one side and they storm the gun. From level 2, jets drop bombs you can shoot down.
- **Deep Drill:** W A S D digs and flies. Dig down for ore (C, I, S, G, R, E, D, M are worth more the deeper they are), mind the lava, and fly back up: at the surface your ore sells and the pod refuels and repairs. Space at the surface opens the upgrade shop.
- **StuntCopter:** fly with W A S D (or the mouse) and drop the stuntman with Space into the moving hay wagon. Landing near the middle scores more; birds join from level 2.
- **Checkers:** you're white and start at the top of the board. Pick a piece (Space or a click), then where it goes; the dots show where it can go. Jumps are a must, and kings go both ways.
- **Chess:** you're white. Pick a piece, then a square with a dot. It handles castling, en passant and promotion to a queen. **L** changes the Pi's level (1 to 3).
- **Doodle:** draw on the screen. Drag with the left mouse button to draw and the right button to rub out, or use the arrows with **Space** for the pen. **E** eraser, **B** brush size, **F** fill, **U** undo, **I** invert, **C** starts over (U brings it back), **H** shows all the keys on the screen, and **Enter saves a PNG to your Pictures folder**. The remote has buttons for all of these. Your drawing stays while the games are open.

## Music while you play (MIDI)

The remote has a **Music while you play** box. Drag MIDI files (`.mid`, `.midi`, `.kar`) from the file manager onto the remote window, or click the box to pick them. The first time you add songs they start playing right away. When a song ends the next one starts by itself, and after the last song it goes back to the first.

- **Play / Pause, back, next, Stop, Shuffle** and **Volume** are in the box. Click a song in the list to play it, and **x** removes it.
- It plays through the Pi's own sound with FluidSynth and a General MIDI sound font, so it keeps playing with the remote closed. Sound goes to the HDMI screen's speakers or to Bluetooth headphones paired with F4.
- **In a game:** **F6** (Fn+6) play / pause, **F7** (Fn+7) next song. **Anywhere:** **Ctrl+Alt+M** play / pause, **Ctrl+Alt+N** next song.
- The song name shows on the OLED's **Now playing** page.
- The songs are kept in `~/Music/MIDI`, so you can copy files in there too. You can change the folder and sound font under `[midi]` in `/etc/tidy-oled.ini`.

### MP3 and Opus

The switch at the top of the box slides between **MIDI**, **MP3** and **OPUS**. MP3 and OPUS list the files in your `~/Music` folder (and its sub-folders) with their sizes. Click one to play it; it goes on to the next by itself. Drop `.mp3` or `.opus` files on the window to add them to `~/Music`. The **Volume** slider here is the Pi's own volume. Only one kind plays at a time: starting an MP3 stops the MIDI song, and the other way round.

**Convert to Opus** (in the MP3 view) turns every MP3 into an Opus file next to it. Pick the **Size** first:

| Size | About | A 4-minute song |
|---|---|---|
| Tiny: 24 kbps, mono | 1/10 of a 256k MP3 | 0.7 MB |
| **Small: 32 kbps** (the default) | 1/8 | 1 MB |
| Medium: 48 kbps | 1/5 | 1.4 MB |
| Good: 64 kbps | 1/4 | 1.9 MB |
| Best: 96 kbps | 1/3 | 2.8 MB |

Small still sounds good on speakers and headphones; pick Good or Best if you listen closely. A bar shows how far along it is, and **Stop** stops after the current song.

- Tick **Delete the MP3 after converting (saves space)** to remove each MP3 once its Opus copy is done. An MP3 is only deleted after the Opus file has been checked to play for the same length, and the song that's playing is kept. Deleted MP3s can't be brought back, so the remote asks first.
- The song's tags (title, artist, album, track number, year) and its **album art** go into the Opus file too. Very big pictures are shrunk to 600 px so the art doesn't take up more room than the song.
- MP3s that already have an Opus copy are skipped (or, with the box ticked, just tidied away).
- **Make the Opus files smaller** (in the OPUS view) re-squeezes Opus files that are bigger than the size you picked, for example ones made at a bigger size before. Each one is only replaced if the new file is smaller and plays for the same length.
- It uses `ffmpeg`, which the installer adds. The size it starts on is `opus_bitrate` under `[mp3]` in `/etc/tidy-oled.ini`.

### Shuffle and the visualizer

**Shuffle** plays the songs in a random order (and **back** goes to the one you just heard). It's one switch for MP3, Opus and MIDI, kept for next time: the 🔀 button in the remote's music box, **Shuffle: ON / OFF** at the top of the MP3, OPUS and MIDI folders, or **S** in the visualizer.

![The six visualizer looks: bars, mirror, radial, kaleidoscope, starfield and scope](docs/visualizer.png)

**Visualizer** (Apps → Visualizer, or the top of any music folder) has the same six looks as The Shelf's: **bars** (with falling caps), **mirror**, **radial**, **kaleidoscope**, **starfield** and **scope**, moving to whatever the Pi is playing: MP3, Opus, MIDI, even a YouTube video in the browser. The song slides along the yellow strip. **Up / Down** changes the look (it remembers your favorite), **Space** play / pause, **Left / Right** last / next song, **S** shuffle, **Esc** back. It only listens to the sound while it's open.

### Now playing bar and Bluetooth speaker buttons

While any music plays (MIDI, MP3 or Opus), a bar sits at the bottom of the remote with the song's **album art**, title, artist and album, plus back, play / pause and next buttons. Click the art to see it big. The art comes from inside the song, or from a `cover.jpg` / `folder.jpg` beside it.

The **play / pause, next and back buttons on a Bluetooth speaker or headphones** work too, for MIDI, MP3 and Opus (so do the media keys on a keyboard that has them). The Pi's Bluetooth turns those buttons into a small input device, and Tidy OLED listens to it. Pair and connect the speaker with **F4**. If the buttons do nothing, turn the speaker off and on again so it reconnects after Tidy OLED has started.

### Sound check (if the music still cuts out)

**Apps → Utilities → Sound check** looks for the usual reasons music cuts out on a Pi and shows them worst first:

- **Where the sound goes:** Bluetooth, HDMI or USB.
- **Low power or a slowed-down Pi:** what the Pi's own firmware has recorded since it started. A phone charger instead of the official 5.1 V supply is a very common cause.
- **CPU temperature.**
- **Wi-Fi power saving:** the Pi 400's one radio does both Wi-Fi and Bluetooth, and while Wi-Fi naps the Bluetooth sound waits.
- **Dropouts the sound system has counted.**
- **The size of the sound system's buffer.**

**Enter** puts in the fixes it can make: Wi-Fi power saving off (kept), and a steadier buffer for the whole sound system (PipeWire's smallest buffer goes from 256 to 1024 samples, about 21 ms, set for everything, not forced on one song). **R** checks again. To undo the buffer change, delete the `50-tidy-oled-steady.conf` files under `~/.config/pipewire/`.

### If the music stutters when the Pi is busy

What Tidy OLED does for smooth MP3 / Opus:

- **The whole song is read into memory first**, so the music never waits on the SD card mid-song, and `mpv` keeps 2 seconds of sound ready ahead.
- **The player gets first call on the CPU**, like the MIDI player.
- **The CPU stays at full speed while music plays.** Normally the Pi drops to its slowest speed between bursts of work, and can be a moment late speeding up again, which an overclocked Pi does in bigger jumps. It goes back to normal 30 seconds after the music stops. Turn this off with `full_speed_cpu = no` under `[mp3]` in `/etc/tidy-oled.ini`.
- **Sound check's Enter fix** gives the whole sound system a steadier buffer, and lets 44.1 kHz songs (nearly all MP3s) play at 44.1 kHz without being converted on the way.

If it still stutters, look at the System monitor's temperature. A Pi 400 that reaches about 80 °C slows itself down; an overclock makes that come sooner.

### If the music stutters when you move the mouse

- **Bluetooth mouse + Bluetooth speaker:** the Pi 400 has one small radio for Bluetooth *and* Wi-Fi. A Bluetooth mouse sends its position many times a second, and the speaker's music has to squeeze in between, so moving the mouse makes it skip. Use a USB mouse (or a mouse with its own USB dongle), and if you can, use Ethernet instead of Wi-Fi: that frees up the radio for the speaker.
- **Sound through HDMI or USB:** this is the Pi being busy. Tidy OLED already gives the music player first call on the CPU, and since 2.7.1 it no longer wakes up for every mouse move outside the games.

## Tidy OLED Remote (the desktop icon)

The installer puts two icons on the desktop and in the menu (Accessories / System Tools): **Tidy OLED Remote**, and **Tidy OLED Apps**, which opens the apps menu on the little screen. Double-click it and a window opens that shows the screen **live, pixel for pixel** (like the screen on The Shelf's Home page), with:

- **Previous / Hold this page / Next** (or the arrow keys and Space)
- **Jump to a page**: pick any of the 22 pages from the list. Pages with nothing to show yet are greyed out.
- **Turn screen off / on**
- **Clock**: 12 or 24 hours, AM / PM, a flashing or steady colon, seconds, a zero in front, the date
- **Screen settings**: flip the screen, brightness, dim level, dim after, turn off after, night mode and hours, pixel shift
- **Check for updates** at the bottom: shows what's new, and **Update now** downloads and installs the newest version from GitHub. Progress shows on the remote and on the OLED, and Tidy OLED restarts on the new version by itself. (The installer lets Tidy OLED run only its own updater as administrator, so this needs no password.)
- **Stopwatch start / stop / reset** when you're on the stopwatch page, so you don't need a button for it
- **Music while you play**: a **MIDI | MP3 | OPUS** switch; drop files in and they play one after another, and MP3s can be turned into Opus (see below)
- **Games**, the **Terminal** and the **Pi keyboard** switch (see below)
- On a Pi 5: the **CPU fan**, and the **Pironman 5 case** lights and rear fans

It works even before the screen is wired up. The remote shows "no screen found – mirror only", and the screen is picked up by itself once it's connected. To use the remote from your phone too, set `listen = 0.0.0.0` under `[remote]` in the settings, then open `http://<pi name>.local:8099`.

![The remote](docs/remote.png)

*The remote on a Pi 5: the screen mirror, the MIDI / MP3 / OPUS music box, the games, the CPU fan, the Pironman 5 case lights and fans, and the screen settings.*

## Boot and shutdown on the screen

![Boot, ready, shutdown](docs/boot.png)

Tidy OLED starts early in the boot, so the screen scrolls the **real boot log** live: kernel messages, then every service as it starts, with an inverse `OK` tag (or a blinking `!!` if one fails). A bar along the top shows seconds since power-on and how many startup jobs are left. When the boot finishes it shows **READY**, how long it took, how many services are running (and how many failed), and the IP address. Then the pages start.

When you shut down or restart, it shows **SHUTTING DOWN** or **RESTARTING** over a log of each service stopping. Tidy OLED is one of the last things to stop, so you see almost all of it. The last picture says **Safe to switch off** or **Restarting...**. If the Pi keeps its 3.3V pin powered after it halts, that message stays up until you switch off.

## Bluetooth on the screen (F4)

Pair a Bluetooth mouse, keyboard, headphones or game controller with just the Pi 400's keyboard. No mouse is needed to click the desktop's Bluetooth icon.

- **F4** opens it. Bluetooth turns on and starts scanning, and nearby devices appear, strongest first. **C** means connected and **P** means paired.
- **Up/Down** (or W/S) picks a device, and **Enter** pairs, trusts and connects it in one go. On a paired device, Enter connects or disconnects it.
- **Delete** forgets the device, **R** scans again, and **F4** or **Esc** closes it.
- A Bluetooth keyboard that asks for a code shows it big on the screen; type it on the new keyboard, then Enter.
- The remote's **Bluetooth** button shows the same list, with Pair / Connect / Disconnect / Forget buttons.

## CPU fan (Pi 5, SunFounder Pironman 5)

![CPU fan on automatic and on low, then the case lights and the rear fans](docs/fans-lights.png)

For the fan on the Pi 5's own 4-pin fan plug: the tower cooler in SunFounder's Pironman 5 cases, the Raspberry Pi Active Cooler and others. Open **Ctrl+Alt+A**, **Utilities**, **CPU fan**, or use the **CPU fan** card in the remote.

**Not spinning?** The Pi leaves this fan off below 50°C, so a cool Pi with a still fan is normal. The line at the bottom says which it is. Press **Space** to test it.

- **Left / Right:** the speed: **AUTO**, **LOW**, **MEDIUM**, **HIGH** or **FULL**. It's a minimum: if the Pi gets hot it still speeds up by itself. It works straight away and is remembered after a restart.
- **Space:** full speed for 6 seconds, then back to normal. If it doesn't turn, the fan's plug (or the fan) is the problem, not a setting.
- **E** (twice): start the fan at 40°C instead of 50°C, with SunFounder's suggested settings. This also makes the Pi load the fan driver when it hasn't found the fan. It's written to `config.txt` (a copy is kept as `config.txt.before-tidy-fan`) and needs a reboot. **E** twice again takes it out.

The two rear case fans are separate: see the next part.

## Case lights and rear fans (SunFounder Pironman 5)

The color of the case's lights and the speed of the two rear fans, for a Pi 5 in a Pironman 5 case. Open **Ctrl+Alt+A**, **Utilities**, **Case lights + fans** and press **Space** to turn it on, or tick **Pironman 5 case** in the remote. It's off until you do, because on a Pi without this case something else may be wired to those pins.

- **Up / Down** picks a line, **Left / Right** changes it. Everything is remembered after a restart.
- **Color:** 11 colors, or any color you like in the remote. **Effect:** steady, breathe, rainbow or off. **Brightness:** 5 to 100%.
- **Rear fans:** automatic (off when cool, from 50°C up to full speed at 70°C), off, 40, 60, 80 or 100%. Both fans share one wire, so they always run at the same speed. At 75°C they go to full speed whatever you picked.
- **Fan lights:** on or off (Pironman 5 MAX). Their color is fixed.
- **Space** twice turns it all off and leaves the fans running.

SunFounder's own `pironman5` service uses the same pins, so Tidy OLED stops it while this is on, and starts it again when you turn this off. If Pironman Pilot is running the rear fans, set them back to **On/off** there first. A Pironman 5 Pro Max has more lights: set **How many case lights** to 18 in the remote. If the lights stay dark the first time, reboot once.

## Pi keyboard shortcuts

The **Keys** page (right after Status) shows all of these on one screen: the F keys on the left, the Ctrl+Alt ones on the right, and the game keys in the yellow strip. `skip = keys` leaves it out once you know them.

These work straight after installing, from any window: **F4** Bluetooth, **F7** news / stocks, **F8** hold / pause, **F9** next page, **Ctrl+Alt+G** games, **Ctrl+Alt+O** terminal, **Ctrl+Alt+M** music play / pause, **Ctrl+Alt+N** next song, **Ctrl+Alt+F** flip the screen. On the Pi 400 and 500 keyboards the F keys are on the number row, so hold **Fn** (F4 = Fn+4). While nothing is open, Tidy OLED only watches for these keys and other typing goes through untouched. While a game, the terminal or Bluetooth is open, the keyboard goes to it until you close it. To turn all of them off, use the **Pi keyboard** switch in the remote.

## F7: news and stocks

Outside a game, **F7** (Fn+7) jumps between the **news** and **stocks** pages: from any page it goes to the news, pressed again it goes to the stocks, then back to the news. The pages carry on turning from there. **Shift+F7** makes the headlines and the stock line scroll the other way (BACKWARDS / FORWARDS shows in the corner); it's remembered after a restart. In a game F7 is still *next song*.

Both pages keep their words in the blue part of the screen and show their keys in the yellow strip at the bottom: **F7** news / stocks, **F8** pause (GO ON while paused), **F9** next page, **F9 twice quickly** (or Shift+F9) previous page, and **Shift+F7** to reverse the scrolling.

Which stocks: `[stocks] symbols = ...` in the settings (CNBC symbols; `.SPX` S&P 500, `.DJI` Dow, `.IXIC` Nasdaq). `skip = stocks` leaves the page out.

## F8 and F9: buttons on the Pi 400's keyboard

F8 and F9 work as the screen's buttons, whatever window you're in:

| Key | Pages | Stopwatch page | Games |
|---|---|---|---|
| **F9** | next page | next page | back to the menu |
| **Shift+F9**, **F9 twice quickly**, or **hold F9** (half a second) | previous page | previous page | |
| **F8** | hold this page / let them turn | start / stop | pause / resume |
| **Shift+F8** | | reset | |

Either one also wakes or brightens the screen. They're left alone while the OLED terminal is open, so programs in it can use them.

## The button (does what BOOT does on the boards)

- **tap once**: hold this page (HOLD shows in the corner), tap again to let the pages turn
- **tap twice**: next page
- **stopwatch page**: hold 1 s to start or stop, hold 3 s to reset

No button? `sudo systemctl kill -s USR1 tidy-oled` goes to the next page, and `-s USR2` holds or lets go.

## Upside down? Flip it

Press **Ctrl+Alt+F** to turn the picture around, and again to turn it back. **Flip screen** is also in the Apps menu (Ctrl+Alt+A, Utilities) and in the remote under **Screen settings**. It changes straight away and is remembered after a restart.

On the yellow and blue screens the yellow strip is part of the glass, so when the screen is turned over the yellow is at the top, over the page titles, instead of at the bottom.

## Looking after the screen

OLEDs wear where pixels stay lit, so Tidy OLED looks after its screen. Everything here can be changed in the remote under **Screen settings** (brightness, daytime dim and night level sliders, dim after, turn off after, night mode and hours, pixel shift). Changes work straight away and are kept. They can also be set under `[care]` in the settings file:

- **Pixel shift:** every 3 minutes the whole picture moves by 1 pixel, cycling through 4 positions, so the lines that never move don't always wear the same pixels. It's off during games, the terminal and the boot screens.
- **Auto-dim:** after 5 minutes with nothing happening, the screen dims a little in the daytime (to 140 of 255) and right down at night. Any typing or mouse movement on the Pi, a button press, the remote, a new message, music playing or a network burst keeps it bright or brings full brightness straight back.
- **Night mode:** right down to a low level from 11pm to 7am (any press brings it back to full brightness for a minute). Set `night = off` to turn the screen off at night instead (any press lights it for a minute), or `night = no` to leave it alone.
- Full brightness is 255 (the most). Lowering it (`contrast` under `[screen]`, or the Brightness slider) makes the screen last longer, and `sleep_minutes` turns it off completely after a while.

## Settings: `/etc/tidy-oled.ini`

Screen address (0x3C / 0x3D), pages to leave out (`skip = news, world_time`), how busy the network must be to jump to its page, `driver = sh1106` for the 1.3" screens, `flip = yes` if it's upside down (or just [flip it](#upside-down-flip-it)), brightness, sleep after X minutes, the button's pin, your own latitude/longitude for weather, and The Shelf's address. After a change, run `sudo systemctl restart tidy-oled`.

## Install by hand

The one-line install at the top does all of this. To do it yourself:

```
git clone https://github.com/hardwaremack-prog/tidy-oled-pi
cd tidy-oled-pi && sudo ./install.sh
sudo reboot          # only the first time (it turns on I2C at 400 kHz)
```

It starts by itself at every boot. To check that the screen is seen, run `i2cdetect -y 1`; it should show `3c`.

## Where things come from

Weather and the 4-day graph come from Open-Meteo, and your place is found from your internet address (ipwho.is, then ipapi.co, then ip-api.com) unless you set it. The news comes from NPR, then BBC. Stock prices come from CNBC's quote service, the same as TidyOS. The song playing comes from any player `playerctl` can see (VLC, browsers, Spotify). Messages come from The Shelf's `/api/messaging/conversations`. None of these need keys.

## Check the pages without a screen

```
python3 tidy_oled.py --preview pictures
```
This saves a picture of every page into `pictures/` (it needs Pillow), using made-up numbers. `python3 docs/make_pictures.py` redraws most of the pictures on this page the same way (it also needs pyte).

Remove: `sudo ./uninstall.sh`
