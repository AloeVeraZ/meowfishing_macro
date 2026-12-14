"""Check GitHub and install a verified update at the user’s request."""
from contextlib import suppress
from dataclasses import dataclass
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


CURRENT_VERSION = '1.5.0'
_REPO = 'AloeVeraZ/meowfishing_macro'
_SETUP = 'Meowfishing-Setup.cmd'
_LATEST = f'/repos/{_REPO}/releases/latest'
_TEMP_PREFIX = 'meowfishing-update-'
_MAX_SETUP = 128 * 1024
_TAG = re.compile(r'v(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}')


class UpdateError(RuntimeError):
    """A short message safe to display without URLs or raw server responses."""


@dataclass(frozen=True)
class Release:
    version: str
    sha256: str
    size: int

    @property
    def tag(self):
        return 'v' + self.version


def _download_path(tag):
    return f'/{_REPO}/releases/download/{tag}/{_SETUP}'


def _read(response, limit, deadline):
    length = response.getheader('Content-Length')
    if length is not None and (not re.fullmatch('[0-9]{1,10}', length) or int(length) > limit):
        raise UpdateError('GitHub returned an unexpected file size.')
    data = bytearray()
    while True:
        if time.monotonic() >= deadline:
            raise UpdateError('GitHub took too long to respond. Try again later.')
        block = response.read1(min(65536, limit + 1 - len(data)))
        if not block:
            break
        data.extend(block)
        if len(data) > limit:
            raise UpdateError('The GitHub response was too large.')
    if length is not None and int(length) != len(data):
        raise UpdateError('The GitHub response was incomplete.')
    return bytes(data)


def _fetch(tag=None):
    """No automatic redirects. Only a setup download may move to GitHub's CDN."""
    host, path, limit = 'api.github.com', _LATEST, 1024 * 1024
    headers = {'User-Agent': 'Meowfishing-Macro/' + CURRENT_VERSION}
    if tag is None:
        headers['Accept'] = 'application/vnd.github+json'
    else:
        host, path, limit = 'github.com', _download_path(tag), _MAX_SETUP
    try:
        context = ssl.create_default_context()
        # Standalone Python on macOS may lack a configured OpenSSL CA path.
        if sys.platform == 'darwin' and Path('/etc/ssl/cert.pem').is_file():
            context.load_verify_locations('/etc/ssl/cert.pem')
        deadline = time.monotonic() + 20
        while True:
            connection = http.client.HTTPSConnection(host, timeout=8, context=context)
            try:
                connection.request('GET', path, headers=headers)
                with connection.getresponse() as response:
                    if response.status == 200:
                        return _read(response, limit, deadline)
                    if response.status in (403, 429):
                        raise UpdateError('GitHub limited this request. Try again later.')
                    if host != 'github.com' or response.status not in (301, 302, 303, 307, 308):
                        raise UpdateError('GitHub could not provide the update. Try again later.')
                    cdn = urlsplit(response.getheader('Location', ''))
                    if (cdn.scheme != 'https' or cdn.netloc != 'release-assets.githubusercontent.com'
                            or not cdn.path.startswith('/github-production-release-asset/')
                            or cdn.fragment):
                        raise UpdateError('GitHub redirected to an unexpected download site.')
                    host = cdn.netloc
                    path = cdn.path + ('?' + cdn.query if cdn.query else '')
            finally:
                connection.close()
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise UpdateError('Could not connect securely to GitHub. Check your connection.') from exc


def check_latest() -> Release | None:
    """Return a newer stable release, or None when the app is up to date."""
    try:
        info = json.loads(_fetch())
    except (ValueError, RecursionError) as exc:
        raise UpdateError('GitHub returned unreadable release details.') from exc
    if (not isinstance(info, dict) or type(info.get('draft')) is not bool
            or type(info.get('prerelease')) is not bool):
        raise UpdateError('GitHub returned invalid release details.')
    if info['draft'] or info['prerelease']:
        return None
    tag = info.get('tag_name')
    if not isinstance(tag, str) or not _TAG.fullmatch(tag):
        raise UpdateError('The release version could not be verified.')
    if tuple(map(int, tag[1:].split('.'))) <= tuple(map(int, CURRENT_VERSION.split('.'))):
        return None
    assets = info.get('assets')
    if not isinstance(assets, list):
        raise UpdateError('The release has no setup file.')
    matches = [a for a in assets if isinstance(a, dict) and a.get('name') == _SETUP]
    if len(matches) != 1:
        raise UpdateError('The release must have exactly one setup file.')
    asset = matches[0]
    size, digest = asset.get('size'), asset.get('digest')
    if (asset.get('state') != 'uploaded'
            or asset.get('browser_download_url') != 'https://github.com' + _download_path(tag)
            or type(size) is not int or not 0 < size <= _MAX_SETUP
            or not isinstance(digest, str) or not re.fullmatch('sha256:[0-9a-f]{64}', digest)):
        raise UpdateError('GitHub could not verify the setup file.')
    return Release(tag[1:], digest[7:], size)


def prepare_update(release: Release) -> Path:
    """Recheck the offer, verify in memory and return the path for the caller."""
    latest = check_latest()
    if latest is None or latest != release:
        raise UpdateError('The release changed. Check for updates again.')
    data = _fetch(latest.tag)
    if len(data) != latest.size or hashlib.sha256(data).hexdigest() != latest.sha256:
        raise UpdateError('Setup failed verification. Nothing was installed.')
    path = None
    try:
        path = Path(tempfile.mkdtemp(prefix=_TEMP_PREFIX)) / _SETUP
        with path.open('xb') as script:
            script.write(data)
        return path
    except OSError as exc:
        if path is not None:
            cleanup_update(path)
        raise UpdateError('Could not save the update. Check available disk space.') from exc


def cleanup_update(path: Path):
    """Remove just the staged file and empty directory after setup exits."""
    path = Path(path)
    folder = path.parent
    if (path.name != _SETUP or not folder.name.startswith(_TEMP_PREFIX)
            or folder.parent != Path(tempfile.gettempdir()) or folder.is_symlink()
            or (sys.platform == 'win32' and folder.is_junction())):
        return
    with suppress(OSError):
        path.unlink(missing_ok=True)
        folder.rmdir()

def install_update(release):
    """Run the pinned setup in a private directory, returning a local launch command."""
    script = prepare_update(release)
    try:
        if sys.platform == 'darwin':
            command = ['/bin/bash', _SETUP, '--update']
            flags = 0
        else:
            # Pass only constant arguments to cmd, even when TEMP contains metacharacters.
            command = [str(Path(os.environ['SystemRoot']) / 'System32' / 'cmd.exe'),
                       '/d', '/c', _SETUP, '--update']
            flags = subprocess.CREATE_NO_WINDOW
        proc = subprocess.run(command, cwd=script.parent, check=True,
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, creationflags=flags, timeout=900)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError('Setup did not finish. Check your connection and free disk space.') from exc
    finally:
        cleanup_update(script)

    if sys.platform == 'darwin':
        bundle = Path.home() / 'Applications' / 'Meowfishing Macro.app'
        if not (bundle / 'Contents' / 'Resources' / '.meowfishing-install').is_file():
            raise UpdateError('Could not find the updated application.')
        return ['/usr/bin/open', '-n', str(bundle)], bundle.parent

    # Accept only the build name emitted after shortcut and package verification.
    names = re.findall(rb'^MEOWFISHING_BUILD=(build-[0-9]{1,5}-[0-9]{1,5})\r?$', proc.stdout, re.M)
    if len(names) != 1:
        raise UpdateError('Could not confirm the Windows installation.')
    base = (Path(os.environ['LOCALAPPDATA']) / 'Programs' / 'MeowfishingMacro').resolve()
    target = (base / names[0].decode('ascii')).resolve()
    python = target / 'python' / 'pythonw.exe'
    app = target / 'Meowfishing.pyw'
    if (target.parent != base or not (target / '.installed').is_file() or
            not python.is_file() or not app.is_file()):
        raise UpdateError('Could not verify the new installation folder.')
    return [str(python), '-I', '-B', str(app)], target
