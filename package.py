"""Build a reproducible application archive and one Windows/macOS entry script."""
from pathlib import Path
from hashlib import sha256
import gzip
import re
import sys
import tarfile
import io

# Lines beginning with : are batch labels. The here-document also keeps the
# Windows portion out of Bash's syntax checks. No system Python is required.
SETUP = r""":; set -eu
:; umask 077
:; export PATH=/usr/bin:/bin:/usr/sbin:/sbin
:; if [ "$(uname -s)" != Darwin ]; then echo 'Use Windows or macOS 14+.' >&2; exit 1; fi
:; echo "Setting up Meowfishing Macro VERSION for macOS..."
:; tmp=$(mktemp -d)
:; trap 'rm -rf -- "$tmp"' EXIT
:; curl --proto '=https' --proto-redir '=https' -fLSs --retry 3 --connect-timeout 20 -o "$tmp/package.tar.gz" 'DOWNLOAD_URL'
:; actual=$(shasum -a 256 "$tmp/package.tar.gz" | awk '{print $1}')
:; if [ "$actual" != 'DIGEST' ]; then echo 'Package checksum failed.' >&2; exit 1; fi
:; tar -xzf "$tmp/package.tar.gz" -C "$tmp"
:; /bin/bash "$tmp/Install.command" "$@"
:; exit 0
:; : <<'WINDOWS'
@echo off
setlocal EnableExtensions DisableDelayedExpansion
echo Setting up Meowfishing Macro VERSION for Windows...
set "stage=%TEMP%\meowfishing-%RANDOM%-%RANDOM%-%RANDOM%"
mkdir "%stage%" || goto :fail
set "archive=%stage%\package.tar.gz"
curl.exe --proto "=https" --proto-redir "=https" -fLSs --retry 3 --connect-timeout 20 -o "%archive%" "DOWNLOAD_URL" || goto :fail
powershell.exe -NoProfile -NonInteractive -Command "if ([BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash([IO.File]::OpenRead($env:archive))).Replace('-','') -ne 'DIGEST') {throw 'Package checksum failed'}" || goto :fail
tar.exe -xzf "%archive%" -C "%stage%" || goto :fail
set "mode="
if /i "%~1"=="--no-launch" set "mode=--no-launch"
if /i "%~1"=="--update" set "mode=--update"
pushd "%stage%" || goto :fail
call .\Install.cmd %mode%
set "result=%errorlevel%"
popd
exit /b %result%
:fail
echo Setup failed. Check your connection and try again.
if /i not "%~1"=="--no-launch" if /i not "%~1"=="--update" pause
exit /b 1
WINDOWS
"""


def build(version):
    if not re.fullmatch(r'v\d+\.\d+\.\d+', version):
        raise ValueError('Expected a tag like v1.5.0')
    source = Path(__file__).resolve().parent
    dist = source/'dist'
    dist.mkdir(exist_ok=True)
    archive = dist/'meowfishing_macro.tar.gz'
    with archive.open('wb') as file, gzip.GzipFile(filename='', fileobj=file, mode='wb', mtime=0) as stream:
        with tarfile.open(mode='w|', fileobj=stream) as tar:
            for name in ('Meowfishing.pyw','update_check.py','mac_backend.py','shorelines.npz','Install.cmd',
                         'Install.command','requirements-windows.txt','requirements-mac.txt','setup_windows.py',
                         'Meowfishing.png','Meowfishing.icns','Meowfishing.ico','sale_replay.html'):
                data = (source/name).read_bytes()
                if name.endswith(('.cmd', '.pyw', '.py', '.command', '.txt', '.html')):
                    data = data.replace(b'\r\n',b'\n')
                    if name.endswith(('.cmd','.pyw')):
                        data = data.replace(b'\n',b'\r\n')
                meta = tarfile.TarInfo(name)
                meta.mode = 0o755 if name == 'Install.command' else 0o644
                meta.size = len(data)
                tar.addfile(meta, io.BytesIO(data))
    digest = sha256(archive.read_bytes()).hexdigest()
    url = f'https://github.com/AloeVeraZ/meowfishing_macro/releases/download/{version}/{archive.name}'
    script = SETUP.replace('VERSION',version).replace('DOWNLOAD_URL',url).replace('DIGEST',digest)
    installer = dist/'Meowfishing-Setup.cmd'
    installer.write_bytes(script.encode('ascii'))
    files = [archive,installer]
    (dist/'SHA256SUMS.txt').write_bytes(''.join(
        f'{sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in files).encode('ascii'))


if __name__ == '__main__':
    build(sys.argv[1])
