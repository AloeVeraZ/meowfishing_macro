"""Replay shop interactions with a virtual clock, no screen capture or input."""
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
macro = runpy.run_path(str(ROOT / "Meowfishing.pyw"))
Merchant = macro["Merchant"]
env = Merchant.__init__.__globals__


class Shop(macro["Trip"]):
    """Use Trip.wait's real polling loop against synthetic panel observations."""

    def __init__(self, *, batches=1, drop_add=0, drop_sell=0, sale_delay=0, after_sell=None):
        self.now = 0.0
        self.run = SimpleNamespace(capture=self.capture, center_pointer=Mock(), report=Mock(),
                                   stop=SimpleNamespace(wait=self.advance, is_set=lambda: False))
        self.open = self.selected = self.paused = False
        self.batches = batches
        self.drop_add = drop_add
        self.drop_sell = drop_sell
        self.sale_delay = sale_delay
        self.after_sell = after_sell
        self.tray = self.clear_at = None
        self.actions = []

    def active(self):
        return not self.paused

    def advance(self, seconds):
        self.now += seconds
        if self.now > 120:
            raise AssertionError("Shop did not finish within two simulated minutes")
        if self.clear_at is not None and self.now >= self.clear_at:
            self.batches -= 1
            self.tray = self.clear_at = None
        return False

    def step(self, key, duration, record):
        assert self.active() and not self.open and key == "e"
        self.open = True
        self.advance(duration)

    def capture(self):
        if not self.open:
            return "prompt"
        staged = self.tray is not None
        stock = self.selected and self.batches > int(staged)
        return dict(selected=self.selected, stock=stock, batch=staged, ready=staged,
                    tray_id=self.tray, scale=1.0, x=(1547, 56), tab=(660, 57),
                    add=(460, 141) if stock else None,
                    sell=(1194, 701) if self.selected else None,
                    take_back=(1460, 141) if staged else None)

    def click_point(self, point, verify):
        self.advance(.08)
        panel = self.capture()
        if not self.active() or not verify(panel):
            return False
        controls = ("x", "tab", "add", "sell", "take_back")
        name = min((n for n in controls if panel[n]),
                   key=lambda n: sum((a-b)**2 for a, b in zip(panel[n], point)))
        self.actions.append(name)
        if name == "tab":
            self.selected = True
        elif name == "add":
            if self.drop_add:
                self.drop_add -= 1
            else:
                self.tray = (bytes([self.batches]), 0)
        elif name == "sell":
            if self.after_sell == "pause":
                self.paused = True
            elif self.after_sell == "change":
                self.tray = (b"different fish", 0)
            elif self.drop_sell:
                self.drop_sell -= 1
            else:
                self.clear_at = self.now + self.sale_delay
        elif name == "take_back":
            self.tray = None
        elif name == "x":
            self.open = False
        self.advance(.074 + .34)
        return True

    def trade(self, dry_run=False):
        clock = SimpleNamespace(monotonic=lambda: self.now)
        with patch.dict(env, time=clock, stall_ui=lambda f: f if isinstance(f, dict) else None,
                        has_shop_prompt=lambda f: f == "prompt"):
            return Merchant(self).trade(dry_run=dry_run)


class ShopTests(unittest.TestCase):
    def test_dropped_sell(self):
        for dropped in (1, 2):
            with self.subTest(dropped=dropped):
                shop = Shop(drop_sell=dropped)
                self.assertTrue(shop.trade())
                self.assertEqual(shop.actions, ["tab", "add"] + ["sell"] * (dropped+1) + ["x"])

    def test_dropped_add_all(self):
        shop = Shop(drop_add=2)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "add", "add", "sell", "x"])

    def test_add_all_never_stages(self):
        shop = Shop(drop_add=100)
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions.count("add"), 3)
        self.assertNotIn("sell", shop.actions)

    def test_delayed_sale(self):
        shop = Shop(sale_delay=.95)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "x"])

    def test_timeout_limits_retries(self):
        shop = Shop(drop_sell=100)
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions.count("sell"), 3)
        self.assertEqual(shop.actions.count("add"), 1)

    def test_two_batches(self):
        shop = Shop(batches=2)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "add", "sell", "x"])

    def test_next_batch_after_dropped_clicks(self):
        shop = Shop(batches=2, drop_sell=2, sale_delay=.95)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell", "sell", "sell", "add", "sell", "x"])

    def test_no_fish(self):
        shop = Shop(batches=0)
        self.assertTrue(shop.trade())
        self.assertEqual(shop.actions, ["tab", "x"])

    def test_pause_prevents_further_input(self):
        shop = Shop(after_sell="pause")
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions, ["tab", "add", "sell"])

    def test_pixel_variation_allowed_only_in_names(self):
        merchant = Merchant(Shop())
        merchant.tray_id = (b"8 fish 7488", 0)
        self.assertTrue(merchant._same_tray(dict(tray_id=(b"8 fish 7488", 0b101))))
        self.assertFalse(merchant._same_tray(dict(tray_id=(b"8 fish 7489", 0))))
        self.assertFalse(merchant._same_tray(dict(tray_id=(b"8 fish 7488", 0xffff))))
        self.assertFalse(merchant._same_tray(dict(tray_id=None)))

    def test_replaced_tray_stops_retries(self):
        shop = Shop(after_sell="change")
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions.count("sell"), 1)

    def test_unrecognized_price_prevents_sell(self):
        shop = Shop()
        original = shop.capture

        def no_price():
            panel = original()
            if isinstance(panel, dict):
                panel["tray_id"] = None
            return panel

        shop.run.capture = no_price
        self.assertFalse(shop.trade())
        self.assertNotIn("sell", shop.actions)

    def test_do_not_take_over_existing_tray(self):
        shop = Shop()
        shop.tray = (b"already loaded", 0)
        self.assertFalse(shop.trade())
        self.assertEqual(shop.actions, ["tab"])

    def test_preview_never_sells(self):
        for flag in (True, None, 0):
            with self.subTest(dry_run=flag):
                shop = Shop()
                self.assertTrue(shop.trade(flag))
                self.assertEqual(shop.actions, ["tab", "add", "take_back", "x"])


class RecordingTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def timeline(self, folder):
        text = (folder / "timeline.js").read_text(encoding="utf8")
        self.assertTrue(text.startswith("window.sale=") and text.endswith(";"))
        return json.loads(text[len("window.sale="):-1])

    def test_shop_only_and_normalized_clicks(self):
        recording = macro["SaleRecording"](self.directory)
        self.assertTrue(recording.enabled)
        self.assertTrue((recording.path / "index.html").is_file())
        image = np.zeros((900, 1600, 3), dtype=np.uint8)
        recording.observe(image, force=True)
        self.assertEqual(list(recording.path.glob("*.jpg")), [])
        recording.in_shop = True
        recording.observe(image, force=True)
        recording.note("Mouse down", (1200, 225))
        recording.finish("Sale complete")
        self.assertFalse(recording.in_shop)
        recording.observe(image, force=True)
        timeline = self.timeline(recording.path)
        self.assertEqual(timeline["status"], "Sale complete")
        self.assertEqual(timeline["events"][-1]["event"], "Sale complete")
        points = [e["point"] for e in timeline["events"] if "point" in e]
        self.assertEqual(points, [[.75, .25]])
        files = list(recording.path.glob("*.jpg"))
        self.assertEqual(len(files), 1)
        with Image.open(files[0]) as saved:
            self.assertEqual(saved.size, (1280, 720))

    def test_finish_even_when_trade_raises(self):
        run = macro["FishingRun"](1, (.5, .3), threading.Event(), Mock(), None)
        run.auto_sell = True
        run.sale_progress = macro["SALE_AT"]
        run._visit_stall = Mock(side_effect=RuntimeError("interrupted"))
        with patch.dict(env, replay_root=lambda: self.directory):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                run.visit_stall()
        self.assertIsNone(run.sale_recording)
        folder, = self.directory.glob("Sale-*")
        self.assertEqual(self.timeline(folder)["status"], "Sale interrupted")
        self.assertEqual(list(folder.glob("*.jpg")), [])

    def test_only_three_owned_replays_kept(self):
        # Different timestamps keep the expected order independent of UUIDs.
        older = []
        for n in range(4):
            folder = self.directory / f"Sale-20200101-00000{n}-0123abcd"
            folder.mkdir()
            (folder / "timeline.js").touch()
            if n:
                (folder / ".sale-replay").touch()
            older.append(folder)
        newest = macro["SaleRecording"](self.directory)
        newest.finish("Sale complete")
        self.assertTrue((older[0] / "timeline.js").exists())  # No ownership marker
        self.assertFalse(older[1].exists())
        self.assertEqual({p.parent for p in self.directory.glob("Sale-*/.sale-replay")},
                         {older[2], older[3], newest.path})

    def test_frame_limit_preserves_events_without_broken_links(self):
        recording = macro["SaleRecording"](self.directory)
        recording.in_shop = True
        image = np.zeros((8, 16, 3), dtype=np.uint8)
        recording.note("Opened stall")
        for _ in range(242):
            recording.observe(image, force=True)
        recording.finish("Sale complete")
        files = sorted(p.name for p in recording.path.glob("*.jpg"))
        self.assertEqual(len(files), 240)
        self.assertEqual((files[0], files[-1]), ("00003.jpg", "00242.jpg"))
        events = self.timeline(recording.path)["events"]
        self.assertIn("Opened stall", [e["event"] for e in events])
        self.assertEqual(files, [e["frame"] for e in events if "frame" in e])


class HudTests(unittest.TestCase):
    def test_only_mask_visible_player_list(self):
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame[48:210, 1070:1265] = (243, 230, 200)
        frame[117:126, 1120:1132] = frame[284:293, 795:807] = (202, 128, 72)
        floats = macro["bobber_blobs"](frame)
        self.assertEqual(len(floats), 1)
        self.assertAlmostEqual(floats[0][0], 801/1280)
        frame[48:210, 1070:1265] = 0
        frame[117:126, 1120:1132] = (202, 128, 72)
        self.assertEqual(len(macro["bobber_blobs"](frame)), 2)

    def test_marsh_recovery_uses_shaded_water(self):
        frame = np.zeros((540, 960, 3), dtype=np.uint8)
        frame[110:230, 270:506] = (54, 68, 58)
        target = macro["water_target"](frame, retry=True)
        self.assertIsNotNone(target)
        self.assertTrue(270 < 960*target[0] < 506 and 110 < 540*target[1] < 230)
        self.assertIsNone(macro["water_target"](frame))

    def test_shifted_tab_pair_needs_both_labels(self):
        ink = np.zeros((100, 1604), dtype=bool)
        for name, left in (("Buy", 450), ("Sell", 707)):
            bits = bytes.fromhex(macro["_STALL_WORDS"][name])
            pixel = np.unpackbits(np.frombuffer(bits, dtype=np.uint8)).reshape(8,24)
            ink[42:66, left:left+48] = np.repeat(np.repeat(pixel, 2, axis=1), 3, axis=0)
        self.assertEqual(macro["_sell_tab_center"](ink), 731)
        ink[:, :600] = False
        self.assertIsNone(macro["_sell_tab_center"](ink))


class RecoveryTests(unittest.TestCase):
    def test_saved_scene_without_target_reacquires_water(self):
        run = macro["FishingRun"](1, (.5, .3), threading.Event(), Mock(), None)
        run.recovery_attempts = 1
        run.last_target = None
        frame = np.zeros((100, 160, 3), dtype=np.uint8)
        run.known_spot = macro["fishing_view"](frame)
        with patch.dict(env, water_target=lambda _, **kwargs: (.65, .4)):
            self.assertFalse(run.recover_spot(frame))
        self.assertEqual(run.aim, (.65, .4))
        self.assertIsNone(run.known_spot)
        self.assertIsNone(run.last_target)


if __name__ == "__main__":
    unittest.main(verbosity=2)
