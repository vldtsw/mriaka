"""The design system (src/mriaka/styles/design.css): every text colour must be readable on every background it is
used on, so a new palette that breaks it fails here and not on a phone."""

import re

import pytest

from mriaka.charts import COLOURS, DESIGN_CSS, FONT, theme_colours

WCAG_AA = 4.5  # normal-size text
TEXT_TOKENS = ("text", "sec", "muted", "accent", "cold", "warm", "warn")
SURFACES = ("surface-main", "surface-second", "surface-third")


def luminance(hex_colour: str) -> float:
    """The relative luminance of WCAG 2.x."""
    channels = [int(hex_colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def block(css: str, selector: str) -> str:
    """The declarations of `.selector { ... }` (the blocks have no nested braces)."""
    found = re.search(rf"\.{selector}\s*\{{([^}}]*)\}}", css)
    assert found, f".{selector} is missing in design.css"
    return found.group(1)


def resolve(value: str, tokens: dict[str, str]) -> str:
    """`#abcdef`, `var(--color-x)` or `var(--page-x)` (the page value of a colour, see :root) to a hex colour."""
    value = value.strip()
    if value.startswith("var("):
        return tokens[re.fullmatch(r"var\(--(?:color|page)-([\w-]+)\)", value).group(1)]
    return value


def surface_colours(css: str, surface: str) -> dict[str, str]:
    """The colours a block sets, by name: {"text": "var(--color-ink)", "muted": "#59232b", ...}."""
    return dict(re.findall(r"--color-([\w-]+):\s*([^;]+);", block(css, surface)))


@pytest.fixture(scope="module")
def css() -> str:
    return DESIGN_CSS.read_text()


@pytest.fixture(scope="module")
def tokens(css: str) -> dict[str, str]:
    return theme_colours(css)


@pytest.mark.parametrize("background", ["bg", "card", "day", "night"])
def test_page_text_is_readable(tokens: dict[str, str], background: str) -> None:
    low = {t: round(contrast(tokens[t], tokens[background]), 2) for t in TEXT_TOKENS}
    assert min(low.values()) >= WCAG_AA, low


@pytest.mark.parametrize("surface", SURFACES)
def test_surface_text_is_readable(css: str, tokens: dict[str, str], surface: str) -> None:
    """Every text token is set again in the block (else the light page colour would sit on a light block) and passes
    on each colour of its background: both ends of a gradient."""
    declarations = surface_colours(css, surface)
    missing = [t for t in TEXT_TOKENS if t not in declarations]
    assert not missing, f".{surface} does not set {missing}"
    background = re.search(r"background:\s*([^;]+);", block(css, surface)).group(1)
    backgrounds = [tokens[name] for name in re.findall(r"var\(--color-([\w-]+)\)", background)]
    assert backgrounds, background
    low = {(t, bg): round(contrast(resolve(declarations[t], tokens), bg), 2) for t in TEXT_TOKENS for bg in backgrounds}
    assert min(low.values()) >= WCAG_AA, {k: v for k, v in low.items() if v < WCAG_AA}


@pytest.mark.parametrize("background", ["day", "night", "card"])
def test_dark_cells_in_a_light_block_are_readable(css: str, tokens: dict[str, str], background: str) -> None:
    """`surface-dark` (the hour cells in the lavender list of 7 days) brings back every page text colour."""
    declarations = surface_colours(css, "surface-dark")
    low = {t: round(contrast(resolve(declarations[t], tokens), tokens[background]), 2) for t in TEXT_TOKENS}
    assert min(low.values()) >= WCAG_AA, low


# The normal band and today's frame on the record scale of History must look different. Ink on navy (1.06:1) merged
# (user, 2026-12-05); white and gold on navy (1.82:1) were easy to tell apart.
SCALE_MARKS_APART = 1.5


@pytest.mark.parametrize("surface", SURFACES)
def test_the_scale_marks_stand_apart(css: str, tokens: dict[str, str], surface: str) -> None:
    declarations = surface_colours(css, surface)
    normal, today = (resolve(declarations[f"scale-{k}"], tokens) for k in ("normal", "today"))
    assert contrast(normal, today) >= SCALE_MARKS_APART, (normal, today)


def test_chart_colours_come_from_the_design(tokens: dict[str, str]) -> None:
    assert COLOURS["card"] == tokens["card"]
    assert COLOURS["line_2"] == tokens["line-2"]
    assert set(COLOURS) >= {"bg", "card", "line", "line_2", "text", "sec", "muted", "accent", "cold", "warm"}


def test_chart_font_is_the_page_font() -> None:
    assert FONT.startswith("system-ui,") and "Roboto" in FONT
