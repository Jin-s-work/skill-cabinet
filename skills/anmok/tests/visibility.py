"""Static visibility decisions for standalone anmok checks."""
import unittest
from check import UnsafeCSS, text_stream


class Visibility(unittest.TestCase):
    def test_inherited_override(self):
        for style, body in [
            ("", '<p style="visibility:hidden"><b style="visibility:visible">안내</b></p>'),
            ('.parent{visibility:hidden}.label{visibility:visible}', '<p class="parent"><b class="label">안내</b></p>'),
        ]:
            with self.subTest(style=style), self.assertRaises(UnsafeCSS):
                text_stream(f"<style>{style}</style><body>{body}</body>")

    def test_unrelated_hidden_branch(self):
        page = '<body><p style="visibility:hidden">내부</p><b style="visibility:visible">안내</b></body>'
        self.assertEqual(text_stream(page), ["안내"])


if __name__ == "__main__":
    unittest.main()
