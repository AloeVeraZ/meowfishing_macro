"""Exercise the shared bite detector with generated RGB frames and no game input."""
from pathlib import Path
import math
import runpy
import sys
import unittest
import threading
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
macro = runpy.run_path(str(ROOT / "Meowfishing.pyw"))
bite_markers = macro["bite_markers"]

CREAM, PLUM = (251, 244, 226), (42, 34, 48)
COLORS = {"dot": (139, 154, 123), "gear": (201, 116, 59), "charm": (153, 112, 208),
          "medallion": (133, 171, 224)}


def marker_frame(size, symbol, *, stem=True, origin=None, linked=False):
    """Draw a prompt at (center x, stem top), optionally with a fishing line."""
    width, height = size
    scale = height / 1080
    x, top = origin or (round(.62 * width), round(.17 * height))
    image = Image.new("RGB", size, (27, 92, 137))
    draw = ImageDraw.Draw(image)
    color = COLORS.get(symbol, COLORS["gear"])

    def point(dx, dy):
        return x + round(dx * scale), top + round(dy * scale)

    bottom = 200 if symbol == "dot" else 226
    if linked:
        # Draw behind the emblem, including on casts below the player's rod.
        draw.line([point(0, bottom + 10), (width // 2, round(height * .56))],
                  fill=(164, 218, 246), width=2)

    if stem:
        for inset, fill in [(0, CREAM), (4, PLUM), (8, color)]:
            radius = 24 - inset
            draw.rounded_rectangle([point(-radius, inset), point(radius, 144 - inset)],
                                   radius=round(radius * scale), fill=fill)

    if symbol == "dot":
        for radius, fill in [(24, CREAM), (20, PLUM), (16, color)]:
            draw.ellipse([point(-radius, 176 - radius), point(radius, 176 + radius)], fill)
    elif symbol == "gear":
        # Each tooth is individually outlined, so fragments can resemble dots.
        for angle in range(0, 360, 45):
            dx, dy = 31 * math.cos(math.radians(angle)), 31 * math.sin(math.radians(angle))
            draw.ellipse([point(dx - 9, 177 + dy), point(dx + 9, 195 + dy)],
                         fill=color, outline=PLUM, width=round(4 * scale))
        for radius, fill in [(31, PLUM), (27, (161, 61, 16)), (10, PLUM)]:
            draw.ellipse([point(-radius, 186 - radius), point(radius, 186 + radius)], fill)
    elif symbol == "medallion":
        for radius, fill in [(40, (249, 194, 67)), (34, CREAM), (10, (149, 83, 33))]:
            draw.ellipse([point(-radius, 186 - radius), point(radius, 186 + radius)], fill)
    elif symbol == "charm":
        # An angular emblem has neither a round dot nor the gear's orange fill.
        outline = [(-39, 178), (-22, 151), (22, 151), (39, 178), (0, 226)]
        draw.polygon([point(*p) for p in outline], fill=color, outline=PLUM,
                     width=round(4 * scale))
        draw.line([point(-35, 178), point(35, 178)], PLUM, width=round(4 * scale))
        draw.line([point(-16, 178), point(0, 220), point(16, 178)], PLUM,
                  width=round(4 * scale))
    return np.asarray(image), point(0, bottom)


class BiteTests(unittest.TestCase):
    def assert_marker_at(self, result, point, size):
        self.assertIsNotNone(result)
        x, y = point
        width, height = size
        self.assertAlmostEqual(result[0], x / width, delta=.008)
        self.assertAlmostEqual(result[1], y / height, delta=.014)

    def test_connected_prompt_at_each_edge_without_a_float_lock(self):
        size = (960, 540)
        for symbol in COLORS:
            for origin in ((27, 114), (928, 96), (660, 0), (822, 390)):
                with self.subTest(symbol=symbol, origin=origin):
                    rgb, point = marker_frame(size, symbol, origin=origin, linked=True)
                    self.assert_marker_at(macro["linked_bite"](rgb), point, size)

    def test_bottom_edge_does_not_discard_valid_inward_rays(self):
        # The icon ends at y=529 of 540. Some candidate rays point below
        # the screen, but the actual line runs upward toward the player.
        size = (960, 540)
        for symbol, x in (("gear", 240), ("charm", 672)):
            with self.subTest(symbol=symbol, x=x):
                rgb, point = marker_frame(size, symbol, origin=(x, 416), linked=True)
                self.assert_marker_at(macro["linked_bite"](rgb), point, size)

    def test_only_one_of_two_players_has_a_confirmed_line(self):
        size = (960, 540)
        left, point = marker_frame(size, "gear", origin=(27, 114), linked=True)
        for connected in (False, True):
            with self.subTest(other_player_connected=connected):
                other, other_point = marker_frame(size, "charm", origin=(687, 72), linked=connected)
                scene = np.concatenate((left[:, :480], other[:, 480:]), axis=1)
                self.assertEqual(len(bite_markers(scene)), 2)
                result = macro["linked_bite"](scene)
                if connected:
                    self.assertIsNone(result, "Two plausible lines require a lock to disambiguate")
                    for expected in (point, other_point):
                        anchor = (expected[0] / size[0], expected[1] / size[1] + .02)
                        self.assert_marker_at(macro["linked_bite"](scene, anchor), expected, size)
                else:
                    self.assert_marker_at(result, point, size)

    def test_marker_anchors_in_full_frame_and_local_search(self):
        for width, height in ((960, 540), (1440, 1080), (2560, 1440)):
            for symbol in COLORS:
                rgb, (x, y) = marker_frame((width, height), symbol)
                roi = (x - .07 * width, y - .40 * height, x + .07 * width, y + .05 * height)
                for broad in (False, True):
                    with self.subTest(size=(width, height), symbol=symbol, broad=broad):
                        found = bite_markers(rgb, roi if broad else None, broad=broad)
                        self.assertEqual(len(found), 1, found)
                        px, py = found[0]
                        self.assertAlmostEqual(px, x, delta=max(2, .008 * height))
                        self.assertAlmostEqual(py, y, delta=max(3, .012 * height))

    def test_stale_float_and_two_frame_confirmation(self):
        # The camera can pull sideways on a bite. A marker away from the
        # last known float needs its own line and a second matching frame.
        env = macro["FishingRun"].wait_for_bite.__globals__
        for simple, origin in ((True, None), (False, None), (True, (928, 96)), (False, (27, 114))):
            for symbol in ("gear", "charm", "medallion"):
                for persistent in (False, True):
                    with self.subTest(simple=simple, origin=origin, symbol=symbol, persistent=persistent):
                        rgb, point = marker_frame((960, 540), symbol, origin=origin)
                        self.assertIsNone(macro["linked_bite"](rgb))
                        prompt, _ = marker_frame((960, 540), symbol, origin=origin, linked=True)
                        idle, _ = marker_frame((960, 540), None, stem=False)
                        clock = SimpleNamespace(now=0.)
                        run = macro["FishingRun"](1, (.6, .4), threading.Event(), Mock(), None)
                        run.simple = simple
                        run.last_bobber = (.35, .5)
                        run.click = Mock()
                        run.active = lambda: not run.stop.is_set()
                        run.stop.wait = lambda seconds: False

                        def read():
                            clock.now += .1
                            if clock.now > 3.7:
                                run.stop.set()
                            return prompt if 2.5 <= clock.now < (3.5 if persistent else 2.6) else idle

                        blocked = Mock(side_effect=AssertionError("Unexpected system input"))
                        with patch.dict(env, ScreenCapture=lambda box: nullcontext(SimpleNamespace(read=read)),
                                        bounds=lambda _: (0, 0, 960, 540), keyboard=blocked, mouse=blocked,
                                        time=SimpleNamespace(monotonic=lambda: clock.now),
                                        rod_slot=lambda f: True, reel_positions=lambda f: None,
                                        local_bite_motion=lambda *args: False,
                                        centered_nameplate=lambda f: False):
                            result = run.wait_for_bite(5.)
                        self.assertEqual(bool(result), persistent)
                        self.assertEqual(run.click.call_count, int(persistent))
                        if persistent:
                            self.assert_marker_at(result, point, (960, 540))

    def test_isolated_components_are_not_bites(self):
        for symbol, stem in (("gear", False), ("charm", False), ("medallion", False), (None, True)):
            rgb, _ = marker_frame((1280, 720), symbol, stem=stem)
            for broad in (False, True):
                with self.subTest(symbol=symbol, stem=stem, broad=broad):
                    self.assertEqual(bite_markers(rgb, broad=broad), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
