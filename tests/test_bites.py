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


def marker_frame(size, symbol, *, stem=True):
    """Draw at a reference height of 1080, with no rod, float or HUD cues."""
    width, height = size
    scale = height / 1080
    x, top = round(.62 * width), round(.17 * height)
    image = Image.new("RGB", size, (27, 92, 137))
    draw = ImageDraw.Draw(image)
    color = COLORS.get(symbol, COLORS["gear"])

    def point(dx, dy):
        return x + round(dx * scale), top + round(dy * scale)

    if stem:
        for inset, fill in [(0, CREAM), (4, PLUM), (8, color)]:
            radius = 24 - inset
            draw.rounded_rectangle([point(-radius, inset), point(radius, 144 - inset)],
                                   radius=round(radius * scale), fill=fill)

    bottom = 226
    if symbol == "dot":
        for radius, fill in [(24, CREAM), (20, PLUM), (16, color)]:
            draw.ellipse([point(-radius, 176 - radius), point(radius, 176 + radius)], fill)
        bottom = 200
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
        for simple in (True, False):
            for symbol in ("gear", "charm", "medallion"):
                for persistent in (False, True):
                    with self.subTest(simple=simple, symbol=symbol, persistent=persistent):
                        rgb, (x, y) = marker_frame((960, 540), symbol)
                        self.assertIsNone(macro["linked_bite"](rgb))
                        image = Image.fromarray(rgb)
                        ImageDraw.Draw(image).line([(x, y), (480, 310)], fill=CREAM, width=2)
                        prompt = np.asarray(image)
                        self.assertIsNotNone(macro["linked_bite"](prompt))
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

    def test_isolated_components_are_not_bites(self):
        for symbol, stem in (("gear", False), ("charm", False), ("medallion", False), (None, True)):
            rgb, _ = marker_frame((1280, 720), symbol, stem=stem)
            for broad in (False, True):
                with self.subTest(symbol=symbol, stem=stem, broad=broad):
                    self.assertEqual(bite_markers(rgb, broad=broad), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
