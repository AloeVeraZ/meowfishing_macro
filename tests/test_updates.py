"""Offline update checks. No real installer, network access or process launch."""
import hashlib
import io
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import update_check as updates


BODY = b'Harmless test bytes'
SHA256 = hashlib.sha256(BODY).hexdigest()
SETUP = 'Meowfishing-Setup.cmd'
REPO = 'AloeVeraZ/meowfishing_macro'
CDN = 'https://release-assets.githubusercontent.com/github-production-release-asset/1/sample?token=123'


def details(tag='v1.10.0', **overrides):
    asset = dict(name=SETUP, size=len(BODY), digest='sha256:' + SHA256, state='uploaded',
                 browser_download_url=f'https://github.com/{REPO}/releases/download/{tag}/{SETUP}')
    data = dict(tag_name=tag, draft=False, prerelease=False, assets=[asset])
    data.update(overrides)
    return data


class Response(io.BytesIO):
    def __init__(self, body=b'', status=200, **headers):
        super().__init__(body)
        self.status, self.headers = status, headers

    def getheader(self, name, default=None):
        return self.headers.get(name, default)


class Updates(unittest.TestCase):
    def setUp(self):
        network = patch.object(updates.http.client, 'HTTPSConnection')
        self.connect = network.start()
        self.addCleanup(network.stop)
        self.response = self.connect.return_value.getresponse
        self.release = updates.Release('1.10.0', SHA256, len(BODY))
        self.metadata = json.dumps(details()).encode()
        current = patch.object(updates, 'CURRENT_VERSION', '1.5.0')
        current.start()
        self.addCleanup(current.stop)

    def test_valid_setup_and_cleanup(self):
        redirect = Response(status=302, Location=CDN)
        self.response.side_effect = [Response(self.metadata), Response(self.metadata), redirect,
                                     Response(BODY, **{'Content-Length': str(len(BODY))})]
        offer = updates.check_latest()
        self.assertEqual(offer, self.release)
        self.assertEqual(offer.tag, 'v1.10.0')
        path = updates.prepare_update(offer)
        self.addCleanup(updates.cleanup_update, path)
        self.assertEqual(path.name, SETUP)
        self.assertEqual(path.read_bytes(), BODY)
        self.assertEqual([c.args[0] for c in self.connect.call_args_list],
                         ['api.github.com', 'api.github.com', 'github.com',
                          'release-assets.githubusercontent.com'])
        self.assertEqual([c.args[1] for c in self.connect.return_value.request.call_args_list],
                         [f'/repos/{REPO}/releases/latest'] * 2 +
                         [f'/{REPO}/releases/download/v1.10.0/{SETUP}',
                          '/github-production-release-asset/1/sample?token=123'])
        for call in self.connect.call_args_list:
            context = call.kwargs['context']
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(context.check_hostname)
            self.assertGreater(call.kwargs['timeout'], 0)
        updates.cleanup_update(path)
        self.assertFalse(path.parent.exists())

    def test_ignore_older_current_draft_and_preview(self):
        for info in (details('v1.4.11'), details('v1.5.0'), details(draft=True),
                     details('v2.0.0-beta', prerelease=True)):
            with self.subTest(info=info):
                self.response.return_value = Response(json.dumps(info).encode())
                self.assertIsNone(updates.check_latest())

    def test_reject_malformed_tags(self):
        for tag in ('1.10.0', 'v2.0', 'v2.00.0', 'v2.0.0/../', 'v2.0.0&echo', None):
            with self.subTest(tag=tag), self.assertRaises(updates.UpdateError):
                self.response.return_value = Response(json.dumps(details(tag)).encode())
                updates.check_latest()

    def test_exact_verified_asset_required(self):
        asset = details()['assets'][0]
        changes = [dict(name='wrong.cmd'), dict(browser_download_url='https://example.org/' + SETUP),
                   dict(state='new'), dict(digest=None), dict(digest='md5:' + SHA256),
                   dict(size=True), dict(size=0), dict(size=updates._MAX_SETUP + 1)]
        for assets in [[], [asset, asset]] + [[asset | change] for change in changes]:
            with self.subTest(assets=assets), self.assertRaises(updates.UpdateError):
                self.response.return_value = Response(json.dumps(details(assets=assets)).encode())
                updates.check_latest()

    def test_metadata_cannot_redirect(self):
        self.response.return_value = Response(status=302, Location=CDN)
        with self.assertRaises(updates.UpdateError):
            updates.check_latest()
        self.assertEqual(self.connect.call_count, 1)

    def test_forbid_redirects_outside_release_cdn(self):
        for location in (CDN.replace('https:', 'http:'), CDN.replace('.com/', '.com.evil/'),
                         CDN.replace('//', '//user@'), CDN.replace('.com/', '.com:9000/'),
                         'file:///tmp/file', 'https://github.com/other'):
            with self.subTest(location=location), self.assertRaises(updates.UpdateError):
                self.response.side_effect = [Response(self.metadata), Response(status=302, Location=location)]
                updates.prepare_update(self.release)

    def test_reject_tampering_or_changed_release_before_writing(self):
        for responses in ([Response(json.dumps(details('v1.11.0')).encode())],
                          [Response(self.metadata), Response(BODY.upper())],
                          [Response(self.metadata), Response(BODY[:-1])],
                          [Response(self.metadata), Response(b'x' * (updates._MAX_SETUP + 1))]):
            with self.subTest(responses=responses), patch.object(tempfile, 'mkdtemp') as create:
                self.response.side_effect = responses
                with self.assertRaises(updates.UpdateError):
                    updates.prepare_update(self.release)
                create.assert_not_called()

    def test_bad_response_or_timeout(self):
        for response in (Response(b'{'), Response(b'[]'), Response(status=429), Response(status=404),
                         Response(b'{}', **{'Content-Length': '5'}),
                         Response(**{'Content-Length': '99999999'}), TimeoutError()):
            with self.subTest(response=response), self.assertRaises(updates.UpdateError):
                self.response.side_effect = [response]
                updates.check_latest()

    def test_failed_write_removes_staging_directory(self):
        self.response.side_effect = [Response(self.metadata), Response(BODY)]
        with tempfile.TemporaryDirectory() as root, patch.object(tempfile, 'tempdir', root):
            with patch.object(Path, 'open', side_effect=OSError), self.assertRaises(updates.UpdateError):
                updates.prepare_update(self.release)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_cleanup_leaves_other_files_alone(self):
        with tempfile.TemporaryDirectory() as root:
            unrelated = Path(root) / SETUP
            unrelated.write_bytes(BODY)
            updates.cleanup_update(unrelated)
            self.assertEqual(unrelated.read_bytes(), BODY)


class InstallUpdate(unittest.TestCase):
    """Exercise both platforms without depending on the host's operating system."""

    def setUp(self):
        self.release = updates.Release('1.10.0', SHA256, len(BODY))
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.setup = self.root / 'temp & other %files%' / SETUP
        self.target = self.root / 'Programs' / 'MeowfishingMacro' / 'build-123-456'
        self.bundle = self.root / 'Applications' / 'Meowfishing Macro.app'
        self.files = {self.target / '.installed', self.target / 'python' / 'pythonw.exe',
                      self.target / 'Meowfishing.pyw',
                      self.bundle / 'Contents' / 'Resources' / '.meowfishing-install'}
        self.enterContext(patch.object(Path, 'home', return_value=self.root))
        self.enterContext(patch.object(Path, 'is_file', autospec=True, side_effect=self.files.__contains__))
        self.enterContext(patch.object(updates, 'os', Mock(environ={
            'SystemRoot': str(self.root / 'Windows'), 'LOCALAPPDATA': str(self.root)})))
        self.runtime = self.enterContext(patch.object(updates, 'sys', Mock(platform='win32')))
        self.enterContext(patch.object(subprocess, 'CREATE_NO_WINDOW', 0x08000000, create=True))
        self.prepare = self.enterContext(patch.object(updates, 'prepare_update', return_value=self.setup))
        self.cleanup = self.enterContext(patch.object(updates, 'cleanup_update'))
        self.run = self.enterContext(patch.object(subprocess, 'run'))
        self.run.return_value.stdout = b'Updated shortcut\r\nMEOWFISHING_BUILD=build-123-456\r\n'
        self.launch = self.enterContext(patch.object(subprocess, 'Popen', side_effect=AssertionError))
        self.enterContext(patch.object(updates, '_fetch', side_effect=AssertionError))

    def tearDown(self):
        self.launch.assert_not_called()

    def assert_setup_only(self, command, flags):
        self.prepare.assert_called_once_with(self.release)
        self.run.assert_called_once_with(command, cwd=self.setup.parent, check=True,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, creationflags=flags, timeout=900)
        self.cleanup.assert_called_once_with(self.setup)

    def test_windows_returns_verified_local_launch_command(self):
        command, folder = updates.install_update(self.release)
        cmd = self.root / 'Windows' / 'System32' / 'cmd.exe'
        self.assert_setup_only([str(cmd), '/d', '/c', SETUP, '--update'], 0x08000000)
        self.assertEqual(folder, self.target)
        self.assertEqual(command, [str(folder / 'python' / 'pythonw.exe'), '-I', '-B',
                                   str(folder / 'Meowfishing.pyw')])

    def test_mac_returns_local_bundle(self):
        self.runtime.platform = 'darwin'
        self.run.return_value.stdout = b'Installed\n'
        command, folder = updates.install_update(self.release)
        self.assert_setup_only(['/bin/bash', SETUP, '--update'], 0)
        self.assertEqual(folder, self.bundle.parent)
        self.assertEqual(command, ['/usr/bin/open', '-n', str(self.bundle)])

    def test_windows_requires_one_valid_build(self):
        marker = self.run.return_value.stdout
        for output in (b'', b'MEOWFISHING_BUILD=../build-123-456\n', marker * 2,
                       b'MEOWFISHING_BUILD=build-123-456 & other\n',
                       b'MEOWFISHING_BUILD=build-999-111\n'):
            with self.subTest(output=output):
                self.run.return_value.stdout = output
                self.run.reset_mock()
                self.cleanup.reset_mock()
                with self.assertRaises(updates.UpdateError):
                    updates.install_update(self.release)
                self.run.assert_called_once()
                self.cleanup.assert_called_once_with(self.setup)

    def test_missing_installation_files_on_either_platform(self):
        for missing in tuple(self.files):
            with self.subTest(missing=missing):
                self.runtime.platform = 'darwin' if self.bundle in missing.parents else 'win32'
                self.files.remove(missing)
                self.run.reset_mock()
                self.cleanup.reset_mock()
                with self.assertRaises(updates.UpdateError):
                    updates.install_update(self.release)
                self.files.add(missing)
                self.run.assert_called_once()
                self.cleanup.assert_called_once_with(self.setup)

    def test_setup_errors_clean_up_and_never_relaunch(self):
        for platform in ('darwin', 'win32'):
            for error in (OSError(), subprocess.CalledProcessError(1, SETUP),
                          subprocess.TimeoutExpired(SETUP, 900)):
                with self.subTest(platform=platform, error=error):
                    self.runtime.platform = platform
                    self.run.reset_mock()
                    self.cleanup.reset_mock()
                    self.run.side_effect = error
                    with self.assertRaises(updates.UpdateError):
                        updates.install_update(self.release)
                    self.run.assert_called_once()
                    self.cleanup.assert_called_once_with(self.setup)

    def test_failed_verification_never_runs_setup(self):
        self.prepare.side_effect = updates.UpdateError('Setup failed verification.')
        with self.assertRaises(updates.UpdateError):
            updates.install_update(self.release)
        self.run.assert_not_called()
        self.cleanup.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
