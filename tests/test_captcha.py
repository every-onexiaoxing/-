#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验证码模块测试：ddddocr 概率解析、指派、cv2 垫片、滑块匹配。

不依赖 ddddocr 模型本身（CI 未装时自动跳过相关用例）。
"""
import base64
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import numpy  # noqa: F401
    from PIL import Image, ImageDraw
    HAS_IMG = True
except Exception:
    HAS_IMG = False


@unittest.skipUnless(HAS_IMG, "numpy/Pillow not installed")
class TestWordProbs(unittest.TestCase):
    def setUp(self):
        import captcha_solver as CS
        self.CS = CS

    def test_new_format(self):
        # ddddocr 1.6: probabilities 每步 [[...]]，charset 列表
        r = {"text": "河", "charset": ["", "河", "报"],
             "probabilities": [[[0.9, 0.01, 0.02]], [[0.1, 0.8, 0.05]]],
             "confidence": 0.8}
        p = self.CS._word_probs(r, ["河", "报"])
        self.assertAlmostEqual(p["河"], 0.8)
        self.assertAlmostEqual(p["报"], 0.05)

    def test_old_format(self):
        r = {"charsets": ["", "河", "报"],
             "probability": [[0.9, 0.01, 0.02], [0.1, 0.7, 0.05]]}
        p = self.CS._word_probs(r, ["河", "报"])
        self.assertAlmostEqual(p["河"], 0.7)

    def test_plain_string(self):
        p = self.CS._word_probs("河x", ["河", "报"])
        self.assertGreater(p["河"], 0.5)
        self.assertEqual(p["报"], 0.0)

    def test_assign(self):
        score = [[0.9, 0.1, 0.2], [0.1, 0.8, 0.3]]
        self.assertEqual(self.CS.assign(score, 2, 3), (0, 1))


@unittest.skipUnless(HAS_IMG, "numpy/Pillow not installed")
class TestCv2Shim(unittest.TestCase):
    def test_shim_imdecode_resize(self):
        import captcha_solver as CS
        CS._install_cv2_shim()
        import cv2
        img = Image.new("RGB", (20, 10), (255, 0, 0))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        arr = cv2.imdecode(buf.getvalue(), cv2.IMREAD_COLOR)
        self.assertEqual(arr.shape, (10, 20, 3))
        # BGR 通道序：红色在 BGR 里是 [0,0,255]
        self.assertEqual(list(arr[0, 0]), [0, 0, 255])
        small = cv2.resize(arr, (10, 5), interpolation=cv2.INTER_LINEAR)
        self.assertEqual(small.shape, (5, 10, 3))


@unittest.skipUnless(HAS_IMG, "numpy/Pillow not installed")
class TestSlider(unittest.TestCase):
    def test_slider_locates_notch(self):
        import gxy_v6 as g
        bg = Image.new("RGB", (310, 155), (200, 220, 240))
        d = ImageDraw.Draw(bg)
        for i in range(40):
            x, y = (i * 37) % 300, (i * 53) % 140
            d.ellipse([x, y, x + 30, y + 20], fill=(i * 6 % 255, 120, 200))
        gap_x, gap_y = 180, 55
        d.rounded_rectangle([gap_x, gap_y, gap_x + 52, gap_y + 52], radius=8,
                            fill=(215, 215, 215), outline=(90, 90, 90), width=2)
        piece = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
        pd = ImageDraw.Draw(piece)
        pd.rounded_rectangle([4, 4, 56, 56], radius=8,
                             fill=(180, 90, 60, 255), outline=(60, 60, 60, 255), width=2)

        def b64(im):
            buf = io.BytesIO()
            im.save(buf, format="PNG")
            return base64.b64encode(buf.getvalue()).decode()

        import json
        point = json.loads(g.solve_slider(b64(piece), b64(bg)))
        self.assertAlmostEqual(point["x"], gap_x - 4, delta=3)


if __name__ == "__main__":
    unittest.main()
