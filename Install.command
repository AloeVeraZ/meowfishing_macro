#!/bin/bash
# macOS, including the system Bash 3.2. Run from an extracted project folder.
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin

fail() { printf 'Install failed. %s\n' "$*" >&2; exit 1; }
[[ "$(uname -s)" == Darwin ]] || fail "Use the Windows installer on Windows."
version="$(sw_vers -productVersion)"
[[ "${version%%.*}" -ge 14 ]] || fail "Meowfishing needs macOS 14 Sonoma or newer."
[[ "$EUID" != 0 ]] || fail "Run as your Mac login without sudo."
case "${1:-}" in
    "") launch=1 ;;
    --no-launch|--update) launch=0 ;;
    *) fail "Usage: bash Install.command [--no-launch|--update]" ;;
esac

# A Terminal running under Rosetta reports x86_64 even on Apple Silicon.
cpu="$(uname -m)"
if [[ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" == 1 ]]; then
    cpu=arm64
fi
case "$cpu" in
    arm64)
        platform=aarch64
        digest=d23c2f686408b109ed02e3ad3aa23cbd7dcc2da2cc98b52a7992f1b368a74d97 ;;
    x86_64)
        platform=x86_64
        digest=d642d077d284f2cb95c9ddef23f186257f3383ea6a8d249c54cb4129f6f0a88e ;;
    *) fail "Unsupported Mac processor $cpu." ;;
esac

src="$(cd "$(dirname "$0")" && pwd -P)"
files=(Meowfishing.pyw update_check.py shorelines.npz mac_backend.py requirements-mac.txt
       Meowfishing.icns Meowfishing.png sale_replay.html)
for f in "${files[@]}"; do
    [[ -f "$src/$f" ]] || fail "Missing $f. Extract the entire project folder first."
done

apps="$HOME/Applications"
target="$apps/Meowfishing Macro.app"
marker=Contents/Resources/.meowfishing-install
mkdir -p "$apps"
if [[ -L "$target" || ( -e "$target" && ! -f "$target/$marker" ) ]]; then
    fail "There is another item at $target. Move it aside before installing."
fi
stage="$(mktemp -d "$apps/.meowfishing.XXXXXXXX")"
cleanup() {
    if [[ -d "$stage/previous" && ! -e "$target" ]]; then
        mv "$stage/previous" "$target" || return 1
    fi
    if [[ "$stage" == "$apps"/.meowfishing.???????? ]]; then
        rm -rf -- "$stage"
    fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

bundle="$stage/Meowfishing Macro.app"
resources="$bundle/Contents/Resources"
mkdir -p "$bundle/Contents/MacOS" "$resources"
for f in "${files[@]}"; do
    cp "$src/$f" "$resources/$f"
done
printf 'Installing Meowfishing Macro for macOS %s…\n' "$cpu"
release=20261211
url="https://github.com/astral-sh/python-build-standalone/releases/download/$release"
archive="cpython-3.12.16%2B$release-$platform-apple-darwin-install_only.tar.gz"
curl --proto '=https' --proto-redir '=https' --fail --show-error --location --retry 3 \
    --connect-timeout 20 --output "$stage/runtime.tar.gz" "$url/$archive"
actual="$(shasum -a 256 "$stage/runtime.tar.gz" | awk '{print $1}')"
[[ "$actual" == "$digest" ]] || fail "Python download failed SHA-256 verification. Try again."
tar -xzf "$stage/runtime.tar.gz" -C "$resources"

py="$resources/python/bin/python3.12"
export TCL_LIBRARY="$resources/python/lib/tcl9.0"
export TK_LIBRARY="$resources/python/lib/tk9.0"
printf 'Installing Python packages…\n'
"$py" -I -m pip --isolated --disable-pip-version-check install --only-binary=:all: \
    --require-hashes --no-input --no-compile -r "$resources/requirements-mac.txt"
"$py" -I -m pip --isolated --disable-pip-version-check check
"$py" -I -B - "$resources" "$cpu" <<'PY'
import platform, runpy, sys, tkinter
from pathlib import Path

root = Path(sys.argv[1])
if platform.machine() != sys.argv[2]:
    raise SystemExit("Incorrect Python architecture.")
sys.path.insert(0, str(root))
app = runpy.run_path(str(root / "Meowfishing.pyw"))
if not app["shore_data"]():
    raise SystemExit("Shoreline data is missing.")
# Render the actual panel without registering hotkeys or opening Roblox.
window = tkinter.Tk()
window.withdraw()
try:
    class Preview(app["App"]):
        def listen_hotkeys(self):
            pass

    ui = Preview(window, None)
    window.update_idletasks()
    print("Tk", window.tk.call("package", "provide", "Tk"), "panel check passed")
finally:
    window.destroy()
PY

cat > "$bundle/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleIdentifier</key><string>io.github.meowfishing.macro</string>
  <key>CFBundleName</key><string>Meowfishing Macro</string>
  <key>CFBundleExecutable</key><string>Meowfishing</string>
  <key>CFBundleIconFile</key><string>Meowfishing.icns</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleVersion</key><string>9</string>
  <key>CFBundleShortVersionString</key><string>1.5.0</string>
  <key>LSMinimumSystemVersion</key><string>14.0</string>
  <key>NSHighResolutionCapable</key><true/>
</dict>
</plist>
PLIST
plutil -lint "$bundle/Contents/Info.plist" >/dev/null
launcher="$bundle/Contents/MacOS/Meowfishing"
cat > "$launcher" <<'LAUNCH'
#!/bin/bash
set -eu
cd -P "$(dirname "$0")/../Resources"
export TCL_LIBRARY="$PWD/python/lib/tcl9.0"
export TK_LIBRARY="$PWD/python/lib/tk9.0"
mkdir -p "$HOME/Library/Logs"
exec "$PWD/python/bin/python3.12" -E -s -B "$PWD/Meowfishing.pyw" \
    >"$HOME/Library/Logs/Meowfishing Macro.log" 2>&1
LAUNCH
chmod 755 "$launcher"
touch "$bundle/$marker"

offer_shortcut() {
    "$1/Contents/Resources/python/bin/python3.12" -I -B - "$1" "$launch" <<'PY'
import plistlib
import sys
import tempfile
from pathlib import Path

import AppKit
from Foundation import NSDesktopDirectory, NSSearchPathForDirectoriesInDomains, NSUserDomainMask

bundle = Path(sys.argv[1])
contents = bundle / "Contents"
info = plistlib.loads((contents / "Info.plist").read_bytes())
icon_path = contents / "Resources" / info["CFBundleIconFile"]
app = AppKit.NSApplication.sharedApplication()
app.setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
icon = AppKit.NSImage.alloc().initWithContentsOfFile_(str(icon_path))
if not icon or not icon.isValid():
    raise SystemExit("Could not read the Meowfishing app icon.")

def make_shortcut(desktop):
    # A link follows the app's icon and the same installation path across updates.
    # Never replace other items, including broken links.
    for name in (bundle.name, "Meowfishing Macro (Shortcut).app"):
        link = desktop / name
        try:
            link.symlink_to(bundle, target_is_directory=True)
        except FileExistsError:
            if not link.is_symlink() or link.readlink() != bundle:
                continue
        return link
    raise FileExistsError("Both desktop shortcut names are already taken.")

alert = AppKit.NSAlert.alloc().init()
alert.setIcon_(icon)
alert.setMessageText_("Add Meowfishing Macro to your Desktop?")
alert.setInformativeText_("The app will stay in your Applications folder either way.")
alert.addButtonWithTitle_("Yes").setKeyEquivalent_("\r")
alert.addButtonWithTitle_("No").setKeyEquivalent_("\x1b")
if sys.argv[2] == "0":
    # No real Desktop access or modal dialog during automated checks.
    with tempfile.TemporaryDirectory() as folder:
        desktop = Path(folder)
        link = make_shortcut(desktop)
        assert link.samefile(bundle) and make_shortcut(desktop) == link
        link.unlink()
        link.write_text("unrelated")
        assert make_shortcut(desktop).samefile(bundle)
        assert link.read_text() == "unrelated"
    print("App icon, Desktop prompt and shortcut checks passed")
else:
    app.activateIgnoringOtherApps_(True)
    if alert.runModal() == AppKit.NSAlertFirstButtonReturn:
        paths = NSSearchPathForDirectoriesInDomains(NSDesktopDirectory, NSUserDomainMask, True)
        print("Desktop shortcut:", make_shortcut(Path(paths[0])))
PY
}

# Existing Desktop links already point at the final bundle path on update.
if [[ "${1:-}" == --no-launch ]]; then offer_shortcut "$bundle"; fi
if [[ -d "$target" ]]; then mv "$target" "$stage/previous"; fi
mv "$bundle" "$target"
printf 'Installed %s\n' "$target"
if [[ "$launch" == 1 ]]; then
    offer_shortcut "$target" || printf 'Desktop shortcut unavailable. Open the app in %s.\n' "$apps" >&2
    printf 'On first use, macOS may ask for Screen Recording and Accessibility access.\n'
    open "$target"
fi
