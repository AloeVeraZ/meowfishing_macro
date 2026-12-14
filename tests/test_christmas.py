"""Test both hourly fishing modes without creating a window or starting a thread."""
from pathlib import Path
import runpy
import sys
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
macro = runpy.run_path(str(ROOT / "Meowfishing.pyw"))
App, Panel = macro["App"], macro["Panel"]
env = App.start.__globals__


def cursor(point):
    point._obj.x, point._obj.y = 480, 180
    return True


class ChristmasTests(unittest.TestCase):
    def setUp(self):
        blocked = Mock(side_effect=AssertionError("Unexpected game input or capture"))
        tk = Mock()
        tk.StringVar.return_value.get.return_value = "Ready"
        # Panel(None, ...) renders into memory. App still wires up the controls
        # and builds the real FishingRun, but neither worker can execute.
        overrides = patch.dict(
            env, tk=tk, Panel=lambda root, app: Panel(None, app),
            threading=SimpleNamespace(Event=threading.Event, Thread=lambda **kw: Mock()),
            mac_backend=SimpleNamespace(check_permissions=lambda: None, set_dock_icon=Mock()),
            roblox_window=lambda: 1, foreground=lambda: 1, minimized=lambda hwnd: False,
            bounds=lambda hwnd: (0, 0, 1280, 720), get_cursor=cursor,
            ScreenCapture=blocked, mouse=blocked, keyboard=blocked, set_cursor=blocked,
            focus=blocked, water_target=blocked, Trip=blocked, bag_count=blocked,
            rod_slot=lambda frame: True, centered_nameplate=lambda frame: True)
        overrides.start()
        self.addCleanup(overrides.stop)

    def session(self, advanced=False):
        app = App(Mock(), None)
        app.set("advanced", advanced)
        # These Advanced settings must not leak into Simple mode.
        app.set("auto_sell", True)
        app.set("biome", "Bay")
        return app

    def test_live_toggle_on_the_fishing_page_in_both_modes(self):
        for advanced in (False, True):
            with self.subTest(advanced=advanced):
                app = self.session(advanced)
                self.assertFalse(app.get("christmas"))
                app.panel.render()
                self.assertIn("christmas", app.panel.targets)
                app.panel.targets["christmas"][1]()
                app.start()
                worker, run = app.worker, app.run
                self.assertIs(run.christmas, app.christmas)
                self.assertTrue(run.christmas.is_set())
                self.assertEqual(run.simple, not advanced)
                self.assertEqual((run.fullscreen, run.approach, run.auto_aim, run.auto_sell),
                                 (advanced,) * 4)
                self.assertEqual((run.biome, run.bay),
                                 ("The beach", True) if advanced else ("Current spot", False))
                if not advanced:
                    self.assertEqual(run.aim, (.375, .25))
                app.panel.render()
                for enabled in (False, True):
                    app.panel.targets["christmas"][1]()
                    self.assertEqual(run.christmas.is_set(), enabled)
                    self.assertIs(app.worker, worker)
                    self.assertIs(app.run, run)
                worker.start.assert_called_once()
                app.halt()
                self.assertTrue(run.stop.is_set())

    def test_hour_boundary_and_five_minute_idle_cast(self):
        for advanced in (False, True):
            with self.subTest(advanced=advanced):
                app = self.session(advanced)
                app.start()
                app.set("christmas", True)
                run = app.run
                self.assertTrue(run.christmas.is_set())
                run.cast = Mock(return_value=(True, True))
                run.stop.wait = Mock(return_value=False)
                wall = SimpleNamespace(tm_hour=23, tm_min=9)
                clock = Mock(localtime=lambda: wall, monotonic=Mock(return_value=0))
                frame = object()
                with patch.dict(env, time=clock):
                    self.assertFalse(run.wait_for_lights(frame))
                    wall.tm_min = 10
                    self.assertTrue(run.wait_for_lights(frame))
                    clock.monotonic.return_value = 299
                    self.assertTrue(run.wait_for_lights(frame))
                    run.cast.assert_not_called()
                    wall.tm_min = 15
                    clock.monotonic.return_value = 300
                    self.assertTrue(run.wait_for_lights(frame))
                    run.cast.assert_called_once_with(frame)
                    self.assertTrue(run.retract_pending)
                    self.assertEqual(run.next_idle_cast, 600)
                    # Simulate a completed retrieval and the next hour.
                    run.retract_pending = False
                    wall.tm_hour = wall.tm_min = 0
                    clock.monotonic.return_value = 3000
                    self.assertFalse(run.wait_for_lights(frame))
                    self.assertIsNone(run.next_idle_cast)
                    self.assertTrue(run.check_existing)
                    run.cast.assert_called_once()

    def test_disabling_standby_resumes_simple_at_original_aim(self):
        app = self.session()
        app.start()
        run = app.run
        app.set("christmas", True)
        run.center_pointer = Mock()
        run.capture = Mock(side_effect=[object(), object()])
        run.recover_current_screen = Mock(return_value=False)
        run.travel_to_water = run.visit_stall = Mock(side_effect=AssertionError("Unexpected travel"))
        run.stop.wait = Mock(side_effect=lambda delay: app.set("christmas", False))

        def cast(frame):
            run.stop.set()
            return True, True

        run.cast = Mock(side_effect=cast)
        with patch.dict(env, time=Mock(monotonic=lambda: 0,
                                      localtime=lambda: SimpleNamespace(tm_hour=17, tm_min=30))):
            run.fish()
        self.assertEqual(run.capture.call_count, 2)
        run.cast.assert_called_once()
        self.assertIsNone(run.next_idle_cast)
        self.assertEqual(run.aim, (.375, .25))


if __name__ == "__main__":
    unittest.main(verbosity=2)
