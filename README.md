# <img src="Meowfishing.png" width="56" alt=""> Meowfishing Macro

[**Download the installer**](https://github.com/AloeVeraZ/meowfishing_macro/releases/latest/download/Meowfishing-Setup.cmd) · [Release notes and checksums](https://github.com/AloeVeraZ/meowfishing_macro/releases/latest) · [Install checks](https://github.com/AloeVeraZ/meowfishing_macro/actions/workflows/install.yml)

**F8** starts fishing in Roblox. **F9** stops. Switch away from the game to pause.

## Install

Download **Meowfishing-Setup.cmd** once. The same file works on both systems and selects the native build automatically. You need an internet connection. Setup installs its own Python and libraries in your account. No separate Python install, administrator access or sudo is required.

| Device | How to run the downloaded file | Where to find the app |
| --- | --- | --- |
| Windows 10 or 11, x64 or ARM64 | Double-click **Meowfishing-Setup.cmd** | Start menu and optional desktop shortcut |
| macOS 14+, Apple Silicon or Intel | In Terminal run `bash ~/Downloads/Meowfishing-Setup.cmd` | `~/Applications/Meowfishing Macro.app` |

**Choose Yes at the desktop prompt** to add a shortcut with the fishing cat icon. Pressing Enter selects Yes. Choose No to skip it. If you already have a shortcut from setup, it keeps working after an update.

On Mac, allow **Accessibility** and **Screen Recording** for the app when prompted and reopen it. Keep the entire game on one display. Use **Fn+F8** and **Fn+F9** if your keyboard uses the function row for media controls. If macOS restricts key monitoring, use the panel buttons.

A 32-bit Windows shell on a 64-bit PC selects the native runtime. [Roblox requires 64-bit Windows](https://en.help.roblox.com/hc/en-us/articles/203312800-Computer-Hardware-Operating-System-Requirements), so setup stops on a 32-bit OS.

<details>
<summary>Install from a terminal without downloading by hand</summary>

Windows PowerShell

```powershell
$setup = Join-Path $env:TEMP ("Meowfishing-" + [guid]::NewGuid() + ".cmd")
curl.exe -fsSL -o $setup https://github.com/AloeVeraZ/meowfishing_macro/releases/latest/download/Meowfishing-Setup.cmd
if ($LASTEXITCODE -eq 0) { & $setup }
```

macOS Terminal

```bash
setup=$(mktemp) && curl -fsSL -o "$setup" https://github.com/AloeVeraZ/meowfishing_macro/releases/latest/download/Meowfishing-Setup.cmd && bash "$setup"
```

The readable [setup script template](package.py) checks the downloaded package against a pinned SHA-256 digest. The OS installers verify the standalone Python archive and use hashed package locks. For a source checkout, run `Install.cmd` on Windows or `bash Install.command` on Mac from the extracted folder.

</details>

## Start fishing

| Simple | Advanced |
| --- | --- |
| ![Simple controls](docs/Simple.png) | ![Advanced controls](docs/Advanced.png) |
| Stand by the water, point at a clear casting spot and press **F8**. Casting, hooking, reeling and collection repeat at that aim point. | Choose a shore in **Locations**. The macro adjusts the game view toward 16:9, travels, aims and recovers from misses. |

Simple leaves movement and camera controls alone. Press **F9** before changing aim or modes. **Activity** shows recent events. Leave Roblox visible, focused and unobstructed. The app stops when the game closes and does not reconnect to a disconnected server.

### Christmas mode

In **Simple** or **Advanced**, open **Fishing** and turn on **Christmas mode**. The switch starts off, works during a run and keeps its setting when you switch modes. The macro fishes for the first ten minutes of each hour on your computer's clock. After that it makes a short standby cast every five minutes until the next hour. Turn it off to resume continuous fishing. Simple keeps your chosen spot and aim throughout.

### Bite prompts

Both modes scan the entire Roblox game window on every rod. The macro checks the whole view for likely outlines, verifies their shapes at native resolution, and keeps watching near the last known float between scans. A line near the edge can still match when part of the search area falls outside the window. Keep the prompt visible and Roblox focused. It looks for the exclamation stem above an ordinary dot, gear or charm. The detector uses the outline and position of the lower symbol instead of relying on a particular rod name or icon color. It checks for a second matching frame before hooking a visible prompt. If the camera shifts, it can use the line to find the prompt again.

### Advanced options

- **Auto sell is off by default.** Turning it on can permanently sell **every eligible fish**, including fish already in the bag. Protect anything you want to keep before enabling it.
- The macro checks the bag before casting. It uses 900 fish as an early threshold, watches for a count that stops growing over five catches, and keeps a fallback catch counter. The threshold is not a measured inventory limit.
- It normally travels to Ice Lake, verifies the shop, uses **Select all** (or **Add all**) and **Sell batch**, then returns to your chosen shore. **Current spot** returns to the area's usual shore after selling. Choose **Bay** for that side of the beach. If the tray state is uncertain, check the shop before restarting.
- **Open crates** keeps the loop going through crate prompts.

### If a route gets stuck

Advanced mode reads the Travel map again after a teleport. If it loses the route, cannot equip the rod, encounters a fishing error or repeatedly fails to catch anything, it travels through **Town** and back to your selected shore. **Activity** shows each attempt. Two attempts are available between catches. If both fail, the macro stops so it won't teleport indefinitely.

- **Creek woods** checks the bridge entrance before crossing. **Bay** uses The beach as its travel destination and walks to the Bay side.
- When fishing in **Town**, the reset goes through The marsh because the game disables travel to your current location.
- With **Current spot**, a reset first identifies the current area on Travel and returns to its usual shore. Choose a named location to guarantee the intended destination.
- **F9** cancels recovery. Switching away from Roblox pauses input. Simple mode never travels. If a sale is interrupted with the tray open, check the shop before restarting.

### If the title screen returns

After at least one catch in an Advanced session, the macro checks for the game's title and **Play** button if the hotbar disappears. It verifies the screen again before clicking, tries at most twice and stops if the hotbar never returns. It never relaunches Roblox or clicks a Roblox disconnect prompt.

After Play, a named location sends you back to that shore. With **Current spot**, a respawn can put you in a different area. The macro checks the Travel map and uses that area's usual shore. Choose **The marsh** in Locations if you want to return there even after a respawn. Simple mode never clicks Play. Title recovery has been tested on simulated layouts and still needs a live title-screen test.

### Checking an auto sale

If a shop button misses a click, the macro checks the shop again before retrying. It makes up to three attempts per button. A second Sell click requires an unchanged tray header, matching first-row names and an enabled button. When the shop asks for confirmation, the macro checks the fish count and price against the tray and verifies the Sell button after the hover animation. If the tray changes unexpectedly, the macro stops and shows the last step in **Activity**.

With Auto sell enabled, the app saves a local event log for each sale attempt. It takes snapshots of the visible game area during the sale trip, from the Travel check through the shop interaction. Keep Roblox unobstructed. Overlays, chat and player names visible there may be included. No replay is uploaded. Simple mode and ordinary fishing do not record replays.

Open **Activity → Sale replays**, open the newest dated folder and double-click **index.html**. Use **Previous** and **Next** to check the click positions and the game's response. An attempt interrupted before the first game frame may have only an event log.

The app keeps the last three attempts, with up to 240 images per attempt. To remove a recording, delete its dated folder. You can also remove the entire Sales folder after closing the app.

- Windows stores the recordings in `%LOCALAPPDATA%\MeowfishingMacro\Sales`.
- macOS stores them in `~/Library/Application Support/MeowfishingMacro/Sales`.

## Updates and removal

The **MEOWFISHING** logo checks the latest stable GitHub release at startup and every six hours. It shows your installed version. Click the logo to check again or install an available update.

- **Green · Up to date** means the installed version is current.
- **Red · Update needed** means a newer version is available. Click and confirm to stop fishing, verify the installer against GitHub's SHA-256 digest, and install it. The app reopens without starting a fishing session. Press **F8** when ready.
- **Amber · Check failed** means the latest version could not be verified. Click to retry or wait for the next automatic check in 30 minutes.

Checks run in the background and do not send game screenshots or fishing logs. Installation requires your confirmation. If you still have a version before 1.5.0, run the [latest installer](https://github.com/AloeVeraZ/meowfishing_macro/releases/latest/download/Meowfishing-Setup.cmd) once to get the update button. Use the same installer to recover from a failed update.

On Mac, remove the optional Desktop link separately when uninstalling. On Windows, remove the app's shortcuts and its folder at `%LOCALAPPDATA%\Programs\MeowfishingMacro` to uninstall. On macOS, remove `~/Applications/Meowfishing Macro.app`. The Mac launcher writes startup errors to `~/Library/Logs/Meowfishing Macro.log`.

## Verification

The [running-baseline tag](https://github.com/AloeVeraZ/meowfishing_macro/tree/running-baseline) preserves the original Windows program and shoreline data byte for byte. The cross-platform release shares the fishing engine and adds a native macOS adapter. The macro uses visible game frames and keyboard and mouse input. Use it only where automation is allowed.

[GitHub Actions](https://github.com/AloeVeraZ/meowfishing_macro/actions/workflows/install.yml) exercises native installs, panel rendering, mode selection and shoreline loading on all four targets. Those checks do not run Roblox. Live fishing was tested on Windows x64. Gameplay on Windows ARM64 and macOS still needs live testing.

For maintainers, `python build_icons.py` compiles the SVG into PNG, ICNS and ICO resources using `resvg-py`. Running `python package.py v1.5.0` creates the universal launcher, application archive and checksums in `dist/`. Publish all three together under the matching tag. Update `setup.sha256` to the launcher's digest for the published-install check.
