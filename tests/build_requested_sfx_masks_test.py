from __future__ import annotations

import sys
from pathlib import Path
from unittest import mock

from PIL import Image, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import build_requested_sfx_masks as mod


def test_resolve_vertical_glyph_with_fake_font_support() -> None:
    def fake_has(supported: set[str]):
        return lambda _font, char: char in supported

    dummy_font = object()

    # Font supports vertical presentation forms: use them upright.
    with mock.patch.object(mod, "_font_has_char", side_effect=fake_has({"\uFE19", "\uFE41", "\uFE47", "\uFE11"})):
        assert mod.resolve_vertical_glyph("…", dummy_font) == ("\uFE19", False)
        assert mod.resolve_vertical_glyph("「", dummy_font) == ("\uFE41", False)
        assert mod.resolve_vertical_glyph("［", dummy_font) == ("\uFE47", False)
        assert mod.resolve_vertical_glyph("、", dummy_font) == ("\uFE11", False)

    # Brush/design font lacks vertical presentation forms: fall back to 90 deg CW rotation.
    with mock.patch.object(mod, "_font_has_char", side_effect=fake_has({"…", "「", "［", "、", "。", "～", "―", "－"})):
        assert mod.resolve_vertical_glyph("…", dummy_font) == ("…", True)
        assert mod.resolve_vertical_glyph("「", dummy_font) == ("「", True)
        assert mod.resolve_vertical_glyph("［", dummy_font) == ("［", True)
        # Comma/period remain upright when vertical form is absent.
        assert mod.resolve_vertical_glyph("、", dummy_font) == ("、", False)
        assert mod.resolve_vertical_glyph("。", dummy_font) == ("。", False)
        # CP932 equivalents are used when primary glyph is missing.
        assert mod.resolve_vertical_glyph("〜", dummy_font) == ("～", True)
        assert mod.resolve_vertical_glyph("—", dummy_font) == ("―", True)
        assert mod.resolve_vertical_glyph("−", dummy_font) == ("－", True)

    # Characters with no vertical presentation form always rotate 90 deg CW.
    with mock.patch.object(mod, "_font_has_char", side_effect=fake_has({"ー", "〜", "～", "−", "－", "-"})):
        for ch in ("ー", "〜", "～", "−", "－", "-"):
            assert mod.resolve_vertical_glyph(ch, dummy_font) == (ch, True)

    # Normal kana and upright punctuation stay unrotated.
    with mock.patch.object(mod, "_font_has_char", side_effect=fake_has({"あ", "う", "！", "？"})):
        for ch in ("あ", "う", "！", "？"):
            assert mod.resolve_vertical_glyph(ch, dummy_font) == (ch, False)


def test_glyph_rotates_clockwise_90_degrees() -> None:
    # Draw an asymmetric L-shape (top bar + left bar) to prove rotation is 90 deg CW.
    def fake_draw_factory(image: Image.Image):
        class FakeDraw:
            def textbbox(self, xy, text, font=None, stroke_width=0):
                return (0, 0, 40, 20)

            def text(self, xy, text, font=None, fill=255, stroke_width=0, stroke_fill=255):
                x0, y0 = xy
                for x in range(x0, x0 + 40):
                    for y in range(y0, y0 + 5):
                        image.putpixel((x, y), 255)
                for x in range(x0, x0 + 5):
                    for y in range(y0, y0 + 20):
                        image.putpixel((x, y), 255)

        return FakeDraw()

    with (
        mock.patch.object(mod, "font_for", return_value=object()),
        mock.patch.object(mod, "_font_has_char", return_value=True),
        mock.patch.object(mod.ImageDraw, "Draw", side_effect=fake_draw_factory),
    ):
        horiz = mod.glyph("ー", 40, vertical=False)
        vert = mod.glyph("ー", 40, vertical=True)

    assert horiz.size == (40, 20)
    assert vert.size == (20, 40)
    # After 90 deg CW rotation: top bar moves to right edge, left bar moves to top edge.
    assert vert.getpixel((19, 39)) == 255  # bottom-right (was top-right)
    assert vert.getpixel((0, 0)) == 255    # top-left (was bottom-left)
    assert vert.getpixel((0, 39)) == 0     # bottom-left must be empty


def test_callers_pass_vertical_flag() -> None:
    calls: list[tuple[str, bool]] = []
    real_glyph = mod.glyph

    def spy_glyph(text: str, size: int, vertical: bool = False) -> Image.Image:
        calls.append((text, vertical))
        return Image.new("L", (24, 24), 255)

    with mock.patch.object(mod, "glyph", side_effect=spy_glyph):
        mod.render_text("t-v", "あー", "vertical")
        assert calls and all(v is True for _, v in calls)
        calls.clear()

        mod.render_text("t-h", "あー", "horizontal")
        assert calls and all(v is False for _, v in calls)
        calls.clear()

        mod.render_clean_text("あー", "vertical")
        assert calls and all(v is True for _, v in calls)
        calls.clear()

        mod.render_clean_text("あー", "horizontal")
        assert calls and all(v is False for _, v in calls)

    assert real_glyph is mod.glyph


def test_windows_fonts_vertical_glyphs() -> None:
    def check_font(path: Path, expect_vertical_fe47: bool | None) -> None:
        if not path.exists():
            return
        font = ImageFont.truetype(str(path), 120)
        with mock.patch.object(mod, "font_for", side_effect=lambda s: ImageFont.truetype(str(path), s)):
            # Prolonged sound mark and wave dash must become taller than wide.
            for ch in ("ー", "〜", "～"):
                h_img = mod.glyph(ch, 120, vertical=False)
                v_img = mod.glyph(ch, 120, vertical=True)
                if mod._font_has_char(font, ch):
                    assert h_img.width > h_img.height, f"{path.name} {ch!r} horizontal: {h_img.size}"
                assert v_img.height > v_img.width, f"{path.name} {ch!r} vertical: {v_img.size}"

            # Ellipsis must be taller than wide vertically (either U+FE19 or rotated).
            ell_v = mod.glyph("…", 120, vertical=True)
            assert ell_v.height > ell_v.width, f"{path.name} ellipsis vertical: {ell_v.size}"

            # Corner brackets must become wider than tall (top/bottom caps) vertically.
            for ch in ("「", "」", "（", "）", "［", "］"):
                br_v = mod.glyph(ch, 120, vertical=True)
                assert br_v.width > br_v.height, f"{path.name} {ch!r} vertical: {br_v.size}"

            # Verify fallback selection for U+FE47 (［).
            resolved, rotated = mod.resolve_vertical_glyph("［", font)
            if expect_vertical_fe47 is True:
                assert (resolved, rotated) == ("\uFE47", False)
            elif expect_vertical_fe47 is False:
                assert (resolved, rotated) == ("［", True)

    fonts_dir = Path(r"C:\Windows\Fonts")
    check_font(fonts_dir / "YuGothB.ttc", expect_vertical_fe47=True)
    check_font(fonts_dir / "meiryo.ttc", expect_vertical_fe47=False)
    check_font(fonts_dir / "HGRGY.TTC", expect_vertical_fe47=False)

    # Confirm brush font HGRGY falls back to ～ instead of rendering missing 〜 tofu.
    hgrgy = fonts_dir / "HGRGY.TTC"
    if hgrgy.exists():
        font = ImageFont.truetype(str(hgrgy), 120)
        assert mod.resolve_vertical_glyph("〜", font) == ("\uFF5E", True)
        assert mod.resolve_vertical_glyph("—", font) == ("\u2015", True)


def main() -> None:
    test_resolve_vertical_glyph_with_fake_font_support()
    test_glyph_rotates_clockwise_90_degrees()
    test_callers_pass_vertical_flag()
    test_windows_fonts_vertical_glyphs()
    print("build_requested_sfx_masks vertical glyph tests: pass")


if __name__ == "__main__":
    main()
