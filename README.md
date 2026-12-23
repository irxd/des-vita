# DeS for PS Vita

The tutorial level of **Demon's Souls**, running on a **PS Vita** at 30 fps. It is a new engine written for the Vita that plays the data of your own game disc.

> [!IMPORTANT]
> **What this repository has:** the [web converter](https://irxd.github.io/des-vita/) with its source code, and the app itself (`DeS_Demo.vpk`) on the [Releases](https://github.com/irxd/des-vita/releases/latest) page.
>
> **What it does not have:**
> - **The engine's source code.** It is not public yet and will be published later.
> - **Any game files.** You need your own copy of the game; the converter makes the data files from it, in your browser.

**Watch the trailer:**

<p align="center"><a href="https://youtu.be/1rtqQcBVqhw"><img src="docs/trailer.jpg" width="640" alt="Trailer: DeS Demo, Demon's Souls tutorial level on PS Vita"></a></p>

<p align="center">
<img src="docs/screenshots/1-hero.png" width="270" alt="The knight on the bridge"> <img src="docs/screenshots/5-vanguard.png" width="270" alt="Fighting the Vanguard"> <img src="docs/screenshots/6-dragon-god.png" width="270" alt="The Dragon God">
<img src="docs/screenshots/2-create.png" width="270" alt="Character creation"> <img src="docs/screenshots/3-fight.png" width="270" alt="A fight in the ruins"> <img src="docs/screenshots/4-fog.png" width="270" alt="A fight beside a fog gate">
<img src="docs/screenshots/7-wall.png" width="270" alt="The view from the wall"> <img src="docs/screenshots/8-archstone.png" width="270" alt="The archstone"> <img src="docs/screenshots/9-destroyed.png" width="270" alt="The Demon Was Destroyed">
</p>

All pictures are from a real PS Vita.

**In the demo:** character creation, the whole tutorial with its fights, the Vanguard, the Dragon God, and four saved games. The full game is planned: its heaviest areas are already being benchmarked on the Vita, and the real development starts next year.

## Setup

### What you need

- **The game:** your own disc of the US version, **BLUS30443**, as a decrypted `.iso` or as a folder with `PS3_GAME` in it. Other versions do not work yet.
- **A PC** with Chrome or Edge and at least 8 GB of memory.
- **A PS Vita with HENkaku or Ensō**, VitaShell, and about 500 MB free on the memory card.
- **`libshacccg.suprx`** on the Vita. If other 3D homebrew already runs, you have it.

Tested on a PS Vita Slim with firmware 3.65. You do not need to overclock. Other models and firmwares should work but are not tested.

### 1. Get libshacccg.suprx (skip if you have it)

Install [ShaRKBR33D](https://www.gamebrew.org/wiki/ShaRKBR33D_Vita) with VitaShell, start it and let it finish. The file must end up here: `ur0:data/libshacccg.suprx`.

If that does not work, see [other ways to get it](https://consolemods.org/wiki/Vita:Installing_Libshacccg.suprx).

### 2. Make the data files on your PC

1. Open the **[web converter](https://irxd.github.io/des-vita/)** in Chrome or Edge.
2. Choose your ISO, or the game folder. You do not need to unpack the ISO.
3. Press **Convert** and choose where to save the files. It takes about 5 to 10 minutes; keep the tab open.

You get a folder `data` with a folder `desvita_demo` in it. If you chose the zip, unzip it first. Nothing is uploaded: everything happens on your PC.

### 3. Copy them to the Vita

1. Open VitaShell and press SELECT to connect over USB. (If SELECT starts FTP, change it to USB in VitaShell's settings with START.)
2. Copy the folder `data` to the top of the memory card and let it merge with the `data` folder that is there.

The files must be here: `ux0:data/desvita_demo/`. For example, `ux0:data/desvita_demo/title.dui`.

### 4. Install the app

1. Download `DeS_Demo.vpk` from the [Releases](https://github.com/irxd/des-vita/releases/latest) page and copy it to the Vita.
2. In VitaShell, select it, press the confirm button and accept the question about extended permissions.
3. Start **DeS**. The first start takes about half a minute longer than later ones.

## Controls

**○ confirms and ✕ goes back** in menus.

The app sees which of the two it runs on. The tutorial's messages and the menus then name the right buttons. On a PS TV the triggers, △ and R3 do what they do on the PS3.

| What it does | PS Vita | PS TV |
|---|---|---|
| Move / camera | Left stick / right stick | Left stick / right stick |
| Attack | R | R1 |
| Strong attack | △ | R2 |
| Guard | L | L1 |
| Parry | L + △ | L2 |
| Lock on, let go | Tap the screen | R3 (press the right stick) |
| Another target while locked on | Right stick | Right stick |
| Hold the weapon in one hand or both | D-pad left, short | △ |
| Change the left hand's weapon | D-pad left, long | D-pad left |
| Change the right hand's weapon | D-pad right | D-pad right |
| Next spell / next item | D-pad up / down | D-pad up / down |
| Roll, step back; hold to run | ✕ | ✕ |
| Open, talk, pick up | ○ | ○ |
| Use the item | □ | □ |
| Menu; also skips a scene | START | START |
| Other page of the menu | L / R | L2 / R2 |

## If something goes wrong

| What you see | What to do |
|---|---|
| "Game data not found" on the Vita | The files are in the wrong folder, or some are missing. Check that `ux0:data/desvita_demo/title.dui` is there (not `ux0:data/data/desvita_demo/`), and copy them again. |
| "libshacccg.suprx not found" on the Vita | Do step 1. |
| The converter cannot read your ISO | The message says why. What always works: open the ISO on your computer (on Windows, double-click it), then choose the folder with `PS3_GAME` in it. |
| The converter says "files are missing" | The dump is not complete, or it is not BLUS30443. |
| The converter says "still encrypted" | Decrypt the ISO first; the converter cannot do that. [How to decrypt a PS3 ISO](https://consolemods.org/wiki/PS3:Decrypting_PS3_ISOs) |
| The converter stops, or the tab crashes | The browser ran out of memory. Close other tabs, or use [the slower way](https://irxd.github.io/des-vita/?workers=1) that needs less. |

Something else? [Open an issue](https://github.com/irxd/des-vita/issues) with your Vita model, its firmware, what you did, and the file `ux0:data/desvita_demo/desvita.log`.

**Updating:** install the new VPK over the old one. Your saved games stay. The release notes say if you must convert again.

**Removing:** delete the app and the folder `ux0:data/desvita_demo/`. Your saved games are in that folder too.

## Questions

**Can you send me the converted files?** No, and please do not share yours. They are made from the game.

**Does it work on PS TV?** It should, but I haven't tried it on a real PS TV yet. It has its own controls for a DualShock 3 or 4, see [Controls](#controls). A PS TV cannot connect to the PC over USB, so copy the files with VitaShell's FTP. If you try it, please [tell me how it went](https://github.com/irxd/des-vita/issues).

## Run the converter on your own PC

`python -m http.server` in `docs/`, then open `http://localhost:8000`. The page still loads Pyodide and ffmpeg.wasm from a public server.

## Thanks and licences

The converter in this repository is under the [MIT licence](LICENSE). The licence does not cover the app, the screenshots or anything of the game.

- [demons-souls-recomp](https://github.com/timboat/demons-souls-recomp) by timboat (MIT): its readers for the game's file formats are used in the converter (`docs/converter/souls_formats.py`, licence beside it), and it was the reference for how the game behaves.
- The app uses [vitaGL](https://github.com/Rinnegatamante/vitaGL) and [vitaShaRK](https://github.com/Rinnegatamante/vitaShaRK) by Rinnegatamante, [SceShaccCgExt](https://github.com/bythos14/SceShaccCgExt) by bythos14, and others. The full list, licences and sources are with each release.
- The converter uses [Pyodide](https://pyodide.org) (MPL 2.0), [NumPy](https://numpy.org) (BSD), [Pillow](https://python-pillow.org) (MIT-CMU), [python-lz4](https://github.com/python-lz4/python-lz4) (BSD) and [ffmpeg.wasm](https://github.com/ffmpegwasm/ffmpeg.wasm) (MIT; its core is GPL 2.0 or later).

Unofficial fan project, not affiliated with or endorsed by the makers of the game. If you like it, buy the game.
