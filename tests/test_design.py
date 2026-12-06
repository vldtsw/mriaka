"""The design system (src/mriaka/styles/design.css): every text colour must be readable on every background it is
used on, so a new palette that breaks it fails here and not on a phone; and the templates use only the scales of
spacing, text and corners."""

import itertools
import re

import pytest

from mriaka.charts import COLOURS, DESIGN_CSS, FONT, theme_colours
from mriaka.sun import NIGHT_GLOW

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
        match = re.fullmatch(r"var\(--(?:color|page)-([\w-]+)\)", value)
        assert match, value
        return tokens[match.group(1)]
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


@pytest.mark.parametrize("cell", ["day", "night"])
def test_the_chance_badge_is_readable_and_not_a_temperature(tokens: dict[str, str], cell: str) -> None:
    """The badge of Now's hours (.chance-badge): navy digits on aqua, the aqua seen on the cell, and a colour of its
    own, not the temperature blue (user, 2026-12-06)."""
    assert contrast(tokens["bg"], tokens["rain"]) >= WCAG_AA
    assert contrast(tokens["rain"], tokens[cell]) >= 3  # a shape, not text: WCAG 1.4.11
    assert tokens["rain"] != tokens["cold"]


@pytest.mark.parametrize(
    ("pill", "text", "mark"),
    [("pill-warm", "warm", "mark-warm"), ("pill-cold", "cold", "mark-cold"), ("pill-plain", "sec", None)],
)
def test_the_tomorrow_badges_are_readable(
    css: str, tokens: dict[str, str], pill: str, text: str, mark: str | None
) -> None:
    """The badges of the Tomorrow card (paper block): the text on the tint, and the arrow, snowflake or drop (a
    shape: 3:1) seen on it."""
    own = surface_colours(css, "surface-third")
    found = re.search(r"color-mix\(in srgb, var\(--color-([\w-]+)\) (\d+)%", block(css, pill))
    assert found, pill
    tint = resolve(own.get(found.group(1), f"var(--color-{found.group(1)})"), tokens)
    background = mix(tint, tokens["third"], int(found.group(2)) / 100)
    assert contrast(resolve(own[text], tokens), background) >= WCAG_AA
    if mark:
        assert contrast(resolve(own[mark], tokens), background) >= 3


@pytest.mark.parametrize("surface", SURFACES)
def test_surface_text_is_readable(css: str, tokens: dict[str, str], surface: str) -> None:
    """Every text token is set again in the block (else the light page colour would sit on a light block) and passes
    on each colour of its background: both ends of a gradient."""
    declarations = surface_colours(css, surface)
    missing = [t for t in TEXT_TOKENS if t not in declarations]
    assert not missing, f".{surface} does not set {missing}"
    match = re.search(r"background:\s*([^;]+);", block(css, surface))
    assert match, f".{surface} has no background"
    background = match.group(1)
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


WCAG_GRAPHIC = 3.0  # a graphic object (WCAG 1.4.11)


@pytest.mark.parametrize(("surface", "background"), [("surface-second", "second"), ("surface-third", "third")])
def test_the_temperature_bar_is_seen_on_its_block(
    css: str, tokens: dict[str, str], surface: str, background: str
) -> None:
    """The temperature bar (`--color-bar-*`) lies on the lavender 7 days list and on the paper Months weeks; a colour
    that names one of the block's own tokens (`var(--color-cold)`) takes the block's value, not the page's."""
    declarations = surface_colours(css, surface)

    def own(value: str) -> str:
        match = re.fullmatch(r"var\(--color-([\w-]+)\)", value.strip())
        return own(declarations[match.group(1)]) if match and match.group(1) in declarations else value

    bars = {name: resolve(own(value), tokens) for name, value in declarations.items() if name.startswith("bar-")}
    assert len(bars) == 4, bars
    low = {name: round(contrast(colour, tokens[background]), 2) for name, colour in bars.items()}
    assert min(low.values()) >= WCAG_GRAPHIC, low


def test_chart_colours_come_from_the_design(tokens: dict[str, str]) -> None:
    assert COLOURS["card"] == tokens["card"]
    assert COLOURS["line_2"] == tokens["line-2"]
    assert set(COLOURS) >= {"bg", "card", "line", "line_2", "text", "sec", "muted", "accent", "cold", "warm"}


def test_chart_font_is_the_page_font() -> None:
    assert FONT.startswith("system-ui,") and "Roboto" in FONT


def mix(top: str, bottom: str, share: float) -> str:
    """`top` over `bottom` with the opacity `share` (or a point `share` of the way from `bottom` to `top`)."""
    a, b = ([int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in (top, bottom))
    return "#" + "".join(f"{round(x * share + y * (1 - share)):02x}" for x, y in zip(a, b, strict=True))


def strip_colours(stops: list[str], samples: int = 8) -> list[str]:
    """Every stop of a gradient and the colours between two stops (a card shows any part of the strip)."""
    return [mix(b, a, i / samples) for a, b in itertools.pairwise(stops) for i in range(samples)] + stops[-1:]


STEPS = ("step-much-colder", "step-colder", "step-usual", "step-warmer", "step-much-warmer")


@pytest.mark.parametrize("step", STEPS)
def test_the_weather_block_is_readable_on_every_step(css: str, tokens: dict[str, str], step: str) -> None:
    """A step (build.anomaly_step) changes the gradient of `surface-main` and may set its own text colours (the cold
    steps: a slate blue muted): every text colour of the block on that step must pass on both ends, and the pill's
    ink on the pill (the ink at 10 % over the block)."""
    own = surface_colours(css, step)
    text = surface_colours(css, "surface-main") | {k: v for k, v in own.items() if not k.startswith("main-")}
    ends = [own[f"main-{end}"] for end in ("from", "to")]
    low = {(t, bg): round(contrast(resolve(text[t], tokens), bg), 2) for t in TEXT_TOKENS for bg in ends}
    low |= {("pill", end): round(contrast(tokens["ink"], mix(tokens["ink"], end, 0.10)), 2) for end in ends}
    assert min(low.values()) >= WCAG_AA, {k: v for k, v in low.items() if v < WCAG_AA}


@pytest.mark.parametrize(("sky", "layer"), [("sky-day", r"\.sky-card"), ("sky-night", r"\.sky-card::before")])
def test_the_sun_card_text_is_readable_on_its_whole_strip(
    css: str, tokens: dict[str, str], sky: str, layer: str
) -> None:
    """The text of the sun card on every colour of its strip: ink on the day strip, white on the night strip, also
    under the night's rose glow at its strongest (sun.NIGHT_GLOW)."""
    match = re.search(rf"{layer}\s*\{{([^}}]*)\}}", css)
    assert match, f"no {layer} rule"
    declarations = match.group(1)
    stops = re.findall(r"#[0-9a-f]{6}", declarations)
    backgrounds = strip_colours(stops)
    glow = re.search(r"rgb\((\d+) (\d+) (\d+) / var\(--glow\)\)", declarations)
    if glow:
        rose = "#" + "".join(f"{int(c):02x}" for c in glow.groups())
        backgrounds += [mix(rose, bg, NIGHT_GLOW) for bg in backgrounds]
    text = surface_colours(css, sky)
    low = {
        (t, bg): round(contrast(resolve(text[t], tokens), bg), 2)
        for t in ("text", "sec", "muted")
        for bg in backgrounds
    }
    assert min(low.values()) >= WCAG_AA, {k: v for k, v in low.items() if v < WCAG_AA}
    assert len(stops) >= 5 and (sky == "sky-day") != bool(glow)  # the glow is on the night strip only


# The scales of the design system (the comments of @theme in design.css): every margin, padding and gap, every text
# size, weight and corner in the templates comes from them, so a page cannot drift by a pixel here and there again
# (before this test: 9 spacing steps, 7 corners, 4 weights and a `text-[11px]` that the docs had already forbidden).
TEMPLATES = DESIGN_CSS.parent.parent / "templates"
BUILD_PY = DESIGN_CSS.parent.parent / "build.py"
SPACING = re.compile(r"-?(?:[mp][trblxy]?|gap(?:-[xy])?|space-[xy])-(.+)")
SPACING_STEPS = {"0", "0.5", "1", "2", "3", "4", "6", "auto", "gutter", "title", "stack", "section"}
TEXT_SIZES = {"xs", "sm", "base", "xl", "8xl"}
WEIGHTS = {"normal", "semibold"}
CORNERS = {"full", "card", "hero", "chip", "mark", "none"}
# Geometry, not spacing: each value is measured, and a step of the scale would put the thing off by that much.
SPACING_EXCEPTIONS = {
    "pr-[0.05em]": "gives back the letter spacing after the last sign of the big temperature (Now)",
    "-ml-[0.07em]": "takes back the empty edge of the minus of Space Grotesk, so the temperature is centred (Now)",
    "pb-[env(safe-area-inset-bottom)]": "the phone's safe area under the bottom menu",
    "pb-[13px]": "16 px from the baseline of the x-axis labels to the bottom of a chart card (the `chart` macro)",
}


def template_classes() -> set[str]:
    """Every word that can be a class in the templates (Jinja comments left out) and in the strings of build.py,
    without its variant prefix (`max-[400px]:gap-x-1` -> `gap-x-1`)."""
    texts = [re.sub(r"\{#.*?#\}", "", path.read_text(), flags=re.DOTALL) for path in TEMPLATES.glob("*.j2")]
    texts += re.findall(r'"([^"\n]*)"', BUILD_PY.read_text())
    return {word.rsplit(":", 1)[-1] for text in texts for word in re.findall(r"[^\s\"'{}]+", text)}


def off_scale(classes: set[str]) -> list[str]:
    """The classes whose spacing, text size, weight or corner is not on the scales of design.css."""
    off = []
    for c in sorted(classes):
        if spacing := SPACING.fullmatch(c):
            ok = spacing.group(1) in SPACING_STEPS or c in SPACING_EXCEPTIONS
        elif size := re.fullmatch(r"text-(\[.*\]|xs|sm|base|lg|\d?xl)", c):
            ok = size.group(1) in TEXT_SIZES
        elif weight := re.fullmatch(r"font-(thin|extralight|light|normal|medium|semibold|bold|extrabold|black)", c):
            ok = weight.group(1) in WEIGHTS
        elif corner := re.fullmatch(r"rounded(?:-[trblse]{1,2})?(?:-(.+))?", c):
            ok = corner.group(1) in CORNERS
        else:
            continue
        if not ok:
            off.append(c)
    return off


def test_the_templates_keep_the_scales() -> None:
    classes = template_classes()
    assert not off_scale(classes), "off the scales of design.css @theme"
    assert set(SPACING_EXCEPTIONS) <= classes, "an exception that no template uses any more: remove it"
    # The check itself: what the templates had before the scales (2026-12-05) is refused.
    before = {"mt-2.5", "pb-3.5", "gap-[3px]", "-mr-2.5", "text-[11px]", "font-medium", "font-bold"}
    before |= {"rounded-2xl", "rounded-md", "rounded-[3.5px]", "rounded"}
    assert off_scale(before) == sorted(before)
    assert not off_scale({"mx-gutter", "mt-stack", "px-title", "-mt-1", "gap-x-1", "text-xs", "rounded-chip"})


def test_the_spacing_roles_do_not_clash_with_tailwind_classes(css: str) -> None:
    """Tailwind makes `inline-<role>` (a width), `size-<role>`, ... from every --spacing-<role>: a role named after a
    keyword of a static class changes that class (a role "block" made `inline-block` 8 px wide, 2026-12-05)."""
    roles = set(re.findall(r"--spacing-([\w-]+):", css))
    keywords = {"block", "flex", "grid", "table", "contents", "hidden", "inline", "flow-root", "list-item", "auto"}
    keywords |= {"full", "screen", "none", "px", "min", "max", "fit", "dvh", "svh", "lvh"}
    assert roles == SPACING_STEPS - {"0", "0.5", "1", "2", "3", "4", "6", "auto"}
    assert not roles & keywords


def test_the_number_font_is_only_for_numbers() -> None:
    """A column of values holds words too ("as usual", "no data"): they stay in the text font."""
    from mriaka.build import value_font

    assert [value_font(t) for t in ("+1.3°", "−2 mm", "as usual", "no data")] == ["num", "num", "", ""]
