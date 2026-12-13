"""Second stage, executed by the verified native Python from Install.cmd."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import sysconfig
import tkinter as tk

SOURCE = Path(__file__).resolve().parent


def smoke_test(directory):
    module = runpy.run_path(str(directory / "Meowfishing.pyw"))
    if not module["shore_data"]():
        raise RuntimeError("No shoreline data")

    class Preview(module["App"]):
        def listen_hotkeys(self):
            pass

    window = tk.Tk()
    window.withdraw()
    try:
        app = Preview(window, None)
        app.panel._mode(True)
        app.panel._switch_tab("Locations")
        app.panel.refresh()
        window.update_idletasks()
    finally:
        window.destroy()


def install():
    path, arch, option = sys.argv[1:]
    if option not in ("", "--no-launch"):
        raise SystemExit("Use Install.cmd [--no-launch]")
    target = Path(path).resolve()
    base = (Path(os.environ["LOCALAPPDATA"]) / "Programs" / "MeowfishingMacro").resolve()
    if target.parent != base or Path(sys.executable).resolve() != target / "python" / "python.exe":
        raise RuntimeError("Unexpected installation folder")
    if sysconfig.get_platform() != {"ARM64": "win-arm64", "AMD64": "win-amd64"}[arch.upper()]:
        raise RuntimeError("Wrong Python architecture")
    pip = [sys.executable, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check"]
    subprocess.run(pip + ["install", "--only-binary=:all:", "--require-hashes", "--no-input",
                          "--no-compile", "--no-warn-script-location", "-r", str(SOURCE / "requirements-windows.txt")], check=True)
    subprocess.run(pip + ["check"], check=True)
    for name in ("Meowfishing.pyw", "shorelines.npz"):
        shutil.copyfile(SOURCE / name, target / name)
    smoke_test(target)
    print("Panel and shoreline data verified.")
    pythonw = target / "python" / "pythonw.exe"
    script = target / "Meowfishing.pyw"
    if not pythonw.exists():
        raise RuntimeError("Python GUI executable missing")
    if option == "--no-launch":
        print("Test install complete:", target)
        return
    # Publish shortcuts only after the new version passes its self-test.
    ps = r"""
$ErrorActionPreference='Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($place in 'Programs','Desktop') {
    $folder = [Environment]::GetFolderPath($place)
    if (-not $folder) {continue}
    $link = Join-Path $folder 'Meowfishing Macro.lnk'
    $shortcut = $shell.CreateShortcut($link)
    if ((Test-Path -LiteralPath $link) -and
        -not $shortcut.TargetPath.StartsWith($env:MFBase + '\', [StringComparison]::OrdinalIgnoreCase)) {
        Write-Host "Keeping your existing shortcut at $link"
        $link = Join-Path $folder 'Meowfishing Macro (GitHub).lnk'
        $shortcut = $shell.CreateShortcut($link)
        if ((Test-Path -LiteralPath $link) -and
            -not $shortcut.TargetPath.StartsWith($env:MFBase + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw 'An unrelated shortcut already uses the GitHub name.'
        }
    }
    $shortcut.TargetPath = $env:MFPython
    $shortcut.Arguments = '-I -B ' + [char]34 + $env:MFScript + [char]34
    $shortcut.WorkingDirectory = $env:MFTarget
    $shortcut.Save()
    Write-Host "Created $link"
}
"""
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                   check=True, env=dict(os.environ, MFBase=str(base), MFPython=str(pythonw),
                                        MFScript=str(script), MFTarget=str(target)))
    (target / ".installed").touch()
    print("Installed:", target)
    subprocess.Popen([str(pythonw), "-I", "-B", str(script)], cwd=target)
    # Only prune our own older installations. Locked files are left for a later update.
    for other in base.glob("build-*-*"):
        if (other != target and other.is_dir() and not other.is_junction()
                and not other.is_symlink() and other.resolve().parent == base
                and (other / ".installed").is_file()):
            try:
                shutil.rmtree(other)
            except OSError:
                print("Old install still in use:", other)


if __name__ == "__main__":
    install()
