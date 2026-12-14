"""Exercise both modes without game input, screen capture, or global hotkeys."""
import hashlib
from pathlib import Path
import platform
import runpy
import sys
import tkinter as tk
import unittest
from unittest.mock import Mock, patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
m = runpy.run_path(str(root / 'Meowfishing.pyw'))
env = m['App'].__init__.__globals__


class Preview(m['App']):
    def listen_hotkeys(self):
        pass


class Checks(unittest.TestCase):
    def test_icons(self):
        from PIL import Image
        with Image.open(root / "Meowfishing.ico") as icon:
            self.assertTrue({(16, 16), (32, 32), (48, 48), (256, 256)} <= icon.info["sizes"])
        with Image.open(root / "Meowfishing.icns") as icon, Image.open(root / "Meowfishing.png") as dock:
            self.assertEqual(icon.size, (1024, 1024))
            self.assertEqual(icon.convert("RGBA").tobytes(), dock.convert("RGBA").tobytes())

    def test_maps(self):
        digest = hashlib.sha256((root/'shorelines.npz').read_bytes()).hexdigest()
        self.assertEqual(digest, '6739cb788eb5870189742a7d9af8ef229177337dd4aa25cd8590c1fe9d3680ad')
        data = m['shore_data']()
        for steps, label, aim in m['ROUTES'].values():
            self.assertIn('ready_'+label, data)
            self.assertTrue(steps)

    def test_update_button(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        updates = m['update_check']
        release = updates.Release('1.6.0', '0' * 64, 100)
        self.assertEqual(app.panel._hit(32, 37), 'update')
        launched = Mock()
        # Run only the short mocked work item here, so there is no network or setup.
        with patch('threading.Thread.start', lambda thread: thread.run()), \
                patch.object(updates, 'check_latest', side_effect=[
                    updates.UpdateError('No network'), None, release]), \
                patch.object(updates, 'install_update', return_value=(['app'],root)) as install, \
                patch.object(m['messagebox'], 'askyesno', side_effect=[False, True]), \
                patch.object(m['subprocess'], 'Popen', launched):
            for expected in ('offline', 'current', 'available'):
                app.panel.targets['update'][1]()
                self.assertEqual(app.update_state, 'checking')
                self.assertNotIn('update', app.panel.targets)
                app.poll()
                self.assertEqual(app.update_state, expected)
                install.assert_not_called()
            app.panel.targets['update'][1]()
            install.assert_not_called()
            launched.assert_not_called()
            with patch.object(app, 'close') as close:
                app.panel.targets['update'][1]()
                self.assertEqual(app.update_state, 'installing')
                self.assertNotIn('update', app.panel.targets)
                app.poll()
                install.assert_called_once_with(release)
                launched.assert_called_once_with(['app'], cwd=root)
                close.assert_called_once()

    def test_modes(self):
        window = tk.Tk()
        window.withdraw()
        app = Preview(window, None)
        self.addCleanup(app.close)
        if sys.platform == 'darwin':
            dock = m['mac_backend'].AppKit.NSApplication.sharedApplication().applicationIconImage()
            self.assertTrue(dock.isValid())
        panel = app.panel
        self.assertNotIn('Locations', panel.targets)
        self.assertFalse(app.get('christmas'))
        panel.targets['christmas'][1]()
        self.assertTrue(app.get('christmas'))
        self.assertFalse(app.get('auto_sell'))
        panel._mode(True)
        self.assertIn('auto_sell', panel.targets)
        self.assertTrue(app.christmas.is_set())
        panel._switch_tab('Locations')
        for location in m['BIOMES']:
            panel._location(location)
            self.assertEqual(app.get('biome'),location)
        panel._location('The marsh')
        panel._toggle('auto_sell')
        panel._switch_tab('Activity')
        panel.refresh()
        # Never dispatch the worker or touch the desktop during CI.
        with patch.dict(env, roblox_window=lambda: 37, foreground=lambda: 0, focus=lambda hwnd: None), \
                patch('threading.Thread.start'):
            if sys.platform == 'darwin':
                with patch.object(m['mac_backend'], 'check_permissions', return_value=None):
                    self.compare_modes(app)
            else:
                self.compare_modes(app)

    def compare_modes(self, app):
        app.start()
        self.assertTrue(app.run.auto_sell and app.run.christmas.is_set())
        self.assertEqual(app.run.biome, 'The marsh')
        app.halt()
        self.assertTrue(app.run.stop.is_set())
        app.worker = None
        app.panel._mode(False)
        app.start()
        self.assertTrue(app.run.simple)
        self.assertEqual(app.run.biome, 'Current spot')
        self.assertFalse(any([app.run.approach, app.run.auto_aim, app.run.auto_sell,
                              app.run.fullscreen]))
        self.assertTrue(app.run.christmas.is_set())
        app.panel.targets['christmas'][1]()
        self.assertFalse(app.run.christmas.is_set())
        app.halt()
        app.worker = None

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS only')
    def test_mac_api(self):
        backend = m['mac_backend']
        self.assertTrue(backend.AX.AXIsProcessTrustedWithOptions)
        self.assertTrue(backend.Q.CGPreflightScreenCaptureAccess)
        self.assertTrue(backend.SC.SCScreenshotManager)
        self.assertTrue(backend.SC.SCStreamConfiguration.alloc().init().setSourceRect_)
        self.assertTrue(backend.AppKit.NSRunningApplication)


if __name__ == '__main__':
    print(platform.platform(), platform.machine(), 'Tk', tk.TkVersion)
    unittest.main(verbosity=2)
