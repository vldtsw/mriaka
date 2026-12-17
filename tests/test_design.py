"""The design system (src/mriaka/styles/design.css): every text colour must be readable on every background it is
used on, so a new palette that breaks it fails here and not on a phone. A low contrast is hard to see on a
screenshot, so this is checked by numbers (WCAG 2.x). And the templates use only the scales of spacing, text and
corners."""

import itertools
import re
from collections.abc import Iterator

import pytest

from mriaka.build import weather_sky
from mriaka.charts import DESIGN_CSS, theme_colours
from mriaka.sun import NIGHT_GLOW
from mriaka.weather_codes import CODES

WCAG_AA = 4.5  # normal-size text
WCAG_GRAPHIC = 3.0  # a graphic object, such as an arrow, a badge or a bar (WCAG 1.4.11)
# The normal band and today's frame on the record scale of History must look different. Ink on navy (1.06:1) merged;
# white and gold on navy (1.82:1) were easy to tell apart.
SCALE_MARKS_APART = 1.5
TEXT_TOKENS = ("text", "sec", "muted", "accent", "cold", "warm", "warn")
SURFACES = ("surface-main", "surface-second", "surface-third")
STEPS = ("step-colder", "step-usual", "step-warmer")

Check = tuple[str, str, str, float]  # what, foreground, background, the lowest ratio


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
    """`#abcdef` or `var(--color-x)` to a hex colour."""
    value = value.strip()
    if value.startswith("var("):
        match = re.fullmatch(r"var\(--color-([\w-]+)\)", value)
        assert match, value
        return tokens[match.group(1)]
    return value


def surface_colours(css: str, surface: str) -> dict[str, str]:
    """The colours a block sets, by name: {"text": "var(--color-ink)", "muted": "#59232b", ...}."""
    return dict(re.findall(r"--color-([\w-]+):\s*([^;]+);", block(css, surface)))


def mix(top: str, bottom: str, share: float) -> str:
    """`top` over `bottom` with the opacity `share` (or a point `share` of the way from `bottom` to `top`)."""
    a, b = ([int(c[i : i + 2], 16) for i in (1, 3, 5)] for c in (top, bottom))
    return "#" + "".join(f"{round(x * share + y * (1 - share)):02x}" for x, y in zip(a, b, strict=True))


def strip_colours(stops: list[str], samples: int = 8) -> list[str]:
    """Every stop of a gradient and the colours between two stops (a card shows any part of the strip)."""
    return [mix(b, a, i / samples) for a, b in itertools.pairwise(stops) for i in range(samples)] + stops[-1:]


def page_checks(css: str, tokens: dict[str, str]) -> Iterator[Check]:
    """The page colours and the chance badge of Now's hours."""
    for bg, t in itertools.product(("bg", "card", "night"), TEXT_TOKENS):
        yield f"page {t} on {bg}", tokens[t], tokens[bg], WCAG_AA
    yield "chance badge digits", tokens["bg"], tokens["rain"], WCAG_AA
    for cell in ("card", "night"):
        yield f"chance badge on {cell}", tokens["rain"], tokens[cell], WCAG_GRAPHIC
    assert tokens["rain"] != tokens["cold"], "the chance badge has a colour of its own, not the temperature blue"


def surface_checks(css: str, tokens: dict[str, str]) -> Iterator[Check]:
    """Every text token on each colour of a block's background (both ends of a gradient), the marks of the record
    scale, the Tomorrow badges and the temperature bar."""
    for surface in SURFACES:
        own = surface_colours(css, surface)
        missing = [t for t in TEXT_TOKENS if t not in own]
        assert not missing, f".{surface} does not set {missing}: the light page colour would sit on a light block"
        background = re.search(r"background:\s*([^;]+);", block(css, surface))
        assert background, f".{surface} has no background"
        backgrounds = [tokens[name] for name in re.findall(r"var\(--color-([\w-]+)\)", background.group(1))]
        assert backgrounds, background.group(1)
        for t, bg in itertools.product(TEXT_TOKENS, backgrounds):
            yield f"{surface} {t} on {bg}", resolve(own[t], tokens), bg, WCAG_AA
        normal, today = (resolve(own[f"scale-{k}"], tokens) for k in ("normal", "today"))
        yield f"{surface} scale marks", normal, today, SCALE_MARKS_APART

    third = surface_colours(css, "surface-third")
    pills: tuple[tuple[str, str, str | None], ...] = (
        ("pill-warm", "warm", "mark-warm"),
        ("pill-cold", "cold", "mark-cold"),
        ("pill-plain", "sec", None),
    )
    for pill, text, mark in pills:
        found = re.search(r"color-mix\(in srgb, var\(--color-([\w-]+)\) (\d+)%", block(css, pill))
        assert found, pill
        tint = resolve(third.get(found.group(1), f"var(--color-{found.group(1)})"), tokens)
        tinted = mix(tint, tokens["third"], int(found.group(2)) / 100)
        yield f"{pill} text", resolve(third[text], tokens), tinted, WCAG_AA
        if mark:
            yield f"{pill} {mark}", resolve(third[mark], tokens), tinted, WCAG_GRAPHIC

    # The hours of a day (macro day_curve) on Now's paper and on the lavender 7 days list: the text, the chance digits
    # and the curve on the block's panel and on the night over it.
    def ink_share(selector: str) -> float:
        found = re.search(r"color-mix\(in srgb, var\(--color-ink\) (\d+)%", block(css, selector))
        return int(found.group(1)) / 100 if found else 0.0  # `background: none`: no panel

    for surface, prefix in (("surface-third", ""), ("surface-second", "surface-second .")):
        own = surface_colours(css, surface)

        def token(name: str, own: dict[str, str] = own) -> str:
            match = re.fullmatch(r"var\(--color-([\w-]+)\)", own[name].strip())
            return token(match.group(1)) if match and match.group(1) in own else resolve(own[name], tokens)

        block_bg = tokens[surface.removeprefix("surface-")]
        panel = mix(tokens["ink"], block_bg, ink_share(f"{prefix}curve-panel"))
        for bg in (panel, mix(tokens["ink"], panel, ink_share(f"{prefix}curve-night"))):
            for t in (*TEXT_TOKENS, "chance"):
                yield f"{surface} hours {t} on {bg}", token(t), bg, WCAG_AA
            yield f"{surface} curve on {bg}", token("curve"), bg, WCAG_GRAPHIC

    for surface, bg in (("surface-second", "second"), ("surface-third", "third")):
        own = surface_colours(css, surface)

        def in_block(value: str, own: dict[str, str] = own) -> str:
            # A colour that names one of the block's own tokens takes the block's value, not the page's.
            match = re.fullmatch(r"var\(--color-([\w-]+)\)", value.strip())
            return in_block(own[match.group(1)]) if match and match.group(1) in own else value

        bars = {name: resolve(in_block(value), tokens) for name, value in own.items() if name.startswith("bar-")}
        assert len(bars) == 4, bars
        for name, colour in bars.items():
            # The 7 days columns are much lighter near 0 °C on purpose (design.css .surface-second): the values stand
            # at the bar's ends.
            if surface == "surface-second" and name.endswith("-near"):
                continue
            yield f"{surface} {name}", colour, tokens[bg], WCAG_GRAPHIC


def sky_checks(css: str, tokens: dict[str, str]) -> Iterator[Check]:
    """The main block on each step of the 45-day card of Months, Now's weather block on each sky,
    and the sun card on its whole strip, also under the night's rose glow at its strongest (sun.NIGHT_GLOW)."""
    main = surface_colours(css, "surface-main")
    for step in STEPS:
        own = surface_colours(css, step)
        text = main | {k: v for k, v in own.items() if not k.startswith("main-")}
        for end in (own["main-from"], own["main-to"]):
            for t in TEXT_TOKENS:
                yield f"{step} {t} on {end}", resolve(text[t], tokens), end, WCAG_AA

    # Now's weather block: every sky build.weather_sky can give (a missing class would leave the block without a
    # background), its text on both colours and on the step pill's tint of that text.
    light, dark = surface_colours(css, "surface-sky"), surface_colours(css, "surface-sky-dark")
    for day, code in itertools.product((True, False), CODES):
        sky, *more = weather_sky(code, day).split()
        text = light | dark if more else light
        stops = re.findall(r"--sky-(?:top|low):\s*(#[0-9a-f]{6})", block(css, sky))
        assert len(stops) == 2, sky
        for end in stops:
            for t in TEXT_TOKENS:
                yield f"{sky} {t} on {end}", resolve(text[t], tokens), end, WCAG_AA
            yield f"{sky} pill on {end}", text["sec"], mix(text["text"], end, 0.12), WCAG_AA

    # The Tomorrow card on its warm and cold paper: the text, the chance digits of the opened hours (on the 2 % ink
    # panel and the night over it) and the badges' text on their tints.
    third = surface_colours(css, "surface-third")
    for tint in ("tomorrow-warmer", "tomorrow-colder"):
        own = third | surface_colours(css, tint)
        paper = own["third"]
        panel = mix(tokens["ink"], paper, 0.02)
        for bg, t in itertools.product((paper, panel, mix(tokens["ink"], panel, 0.02)), (*TEXT_TOKENS, "chance")):
            yield f"{tint} {t} on {bg}", resolve(own[t], tokens), bg, WCAG_AA
        for word, tint_of, share in (("warm", "scale-warm", 0.16), ("cold", "scale-cold", 0.14), ("sec", "ink", 0.08)):
            badge = mix(resolve(own.get(tint_of, f"var(--color-{tint_of})"), tokens), paper, share)
            yield f"{tint} badge {word}", resolve(own[word], tokens), badge, WCAG_AA

    for sky, layer in (("sky-day", r"\.sky-card"), ("sky-night", r"\.sky-card::before")):
        rule = re.search(rf"{layer}\s*\{{([^}}]*)\}}", css)
        assert rule, f"no {layer} rule"
        stops = re.findall(r"#[0-9a-f]{6}", rule.group(1))
        glow = re.search(r"rgb\((\d+) (\d+) (\d+) / var\(--glow\)\)", rule.group(1))
        assert len(stops) >= 5 and (sky == "sky-day") != bool(glow)  # the glow is on the night strip only
        backgrounds = strip_colours(stops)
        if glow:
            rose = "#" + "".join(f"{int(c):02x}" for c in glow.groups())
            backgrounds += [mix(rose, bg, NIGHT_GLOW) for bg in backgrounds]
        text = surface_colours(css, sky)
        for t, bg in itertools.product(("text", "sec", "muted"), backgrounds):
            yield f"{sky} {t} on {bg}", resolve(text[t], tokens), bg, WCAG_AA


@pytest.fixture(scope="module")
def tokens() -> dict[str, str]:
    return theme_colours(DESIGN_CSS.read_text())


def test_every_colour_is_readable_on_its_background(tokens: dict[str, str]) -> None:
    css = DESIGN_CSS.read_text()
    checks = [*page_checks(css, tokens), *surface_checks(css, tokens), *sky_checks(css, tokens)]
    low = {what: round(contrast(fg, bg), 2) for what, fg, bg, limit in checks if contrast(fg, bg) < limit}
    assert not low, low


# The scales of the design system (the comments of @theme in design.css): every margin, padding and gap, every text
# size, weight and corner in the templates comes from them. Without this test the scales drifted twice in one day
# (2026-12-07: `text-lg`, `gap-1.5`); before it existed: 9 spacing steps, 7 corners, 4 weights and a `text-[11px]`.
TEMPLATES = DESIGN_CSS.parent.parent / "templates"
BUILD_PY = DESIGN_CSS.parent.parent / "build.py"
SPACING = re.compile(r"-?(?:[mp][trblxy]?|gap(?:-[xy])?|space-[xy])-(.+)")
SPACING_STEPS = {"0", "0.5", "1", "2", "3", "4", "6", "auto", "gutter", "title", "stack", "section"}
TEXT_SIZES = {"xs", "sm", "base", "lg", "xl", "8xl"}
WEIGHTS = {"normal", "semibold"}
CORNERS = {"full", "card", "hero", "chip", "mark", "none"}
# Geometry, not spacing: each value is measured, and a step of the scale would put the thing off by that much.
SPACING_EXCEPTIONS = {
    "py-1.5": "the detail rows of Now on a short screen: 4 px lower in all, room for a longer line on an iPhone app",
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
    rules: tuple[tuple[re.Pattern[str], set[str]], ...] = (
        (SPACING, SPACING_STEPS),
        (re.compile(r"text-(\[.*\]|xs|sm|base|lg|\d?xl)"), TEXT_SIZES),
        (re.compile(r"font-(thin|extralight|light|normal|medium|semibold|bold|extrabold|black)"), WEIGHTS),
        (re.compile(r"rounded(?:-[trblse]{1,2})?(?:-(.+))?"), CORNERS),
    )
    off = []
    for c in sorted(classes):
        for pattern, allowed in rules:
            if found := pattern.fullmatch(c):
                if found.group(1) not in allowed and c not in SPACING_EXCEPTIONS:
                    off.append(c)
                break
    return off


def test_the_templates_keep_the_scales() -> None:
    classes = template_classes()
    assert not off_scale(classes), "off the scales of design.css @theme"
    assert set(SPACING_EXCEPTIONS) <= classes, "an exception that no template uses any more: remove it"
    # The check itself: what the templates had before the scales (2026-12-05) is refused.
    before = {"mt-2.5", "gap-[3px]", "text-[11px]", "font-medium", "rounded-2xl", "rounded"}
    assert off_scale(before) == sorted(before)
