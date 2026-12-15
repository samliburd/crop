"""Static UI asset checks: theme coverage and the no-external-requests rule."""

from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "src" / "crop" / "static"


def _read(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def test_every_palette_has_swatch_light_and_dark_tokens() -> None:
    """Each swatch in the Appearance dialog must have generated themes in both modes."""
    html, css, js = _read("index.html"), _read("themes.css"), _read("theme.js")
    swatches = set(re.findall(r'class="theme-swatch"[^>]*data-palette="(\w+)"', html))
    declared = set(re.findall(r"'(\w+)'", re.search(r"const PALETTES = \[(.*?)\]", js, re.S).group(1)))  # type: ignore[union-attr]
    assert swatches == declared and len(swatches) >= 5

    for palette in swatches:
        assert f'.theme-swatch[data-palette="{palette}"]' in css
        assert f':root[data-palette="{palette}"][data-mode="light"]' in css
        if palette != "lavender":  # lavender + dark is the hand-tuned base set in styles.css
            assert f':root[data-palette="{palette}"][data-mode="dark"]' in css


def test_generated_themes_define_every_token_the_base_theme_does() -> None:
    """A palette that omitted a token would silently inherit the lavender value."""
    base = set(re.findall(r"--(md-sys-color-[\w-]+):", _read("styles.css").split("/* M3 Typography")[0]))
    block = re.search(r':root\[data-palette="blue"\]\[data-mode="light"\] \{(.*?)\}', _read("themes.css"), re.S)
    assert block is not None
    generated = set(re.findall(r"--(md-sys-color-[\w-]+):", block.group(1)))
    assert base <= generated, f"missing: {sorted(base - generated)}"


def test_ui_assets_make_no_external_requests() -> None:
    """AGENTS.md: no CDN scripts, remote fonts or other network URLs in the UI sources."""
    for name in ("index.html", "styles.css", "themes.css", "app.js", "theme.js", "theme_boot.js"):
        for url in re.findall(r"https?://[^\s\"')]+", _read(name)):
            assert url.startswith("http://www.w3.org/2000/svg"), f"{name} references {url}"
