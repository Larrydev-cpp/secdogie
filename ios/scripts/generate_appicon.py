#!/usr/bin/env python3
"""Generate Apple App Store / IPA-compliant 1024x1024 opaque RGB AppIcon for rufa v1.1.

Renders the pure-black (#000000) horizontally flipped (mirrored asymmetric)
geometric Delta Δ from ``site/assets/rufa-delta.svg`` onto an opaque solid RGB
canvas (zero alpha channel — Apple rejects transparent PNG app icons), and
updates ``AccentColor`` (Electric Blue) & ``LaunchBackground`` (Dark/Light Purple)
inside ``ios/SecDogieLifeApp/Resources/Assets.xcassets``.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[2]
SVG_SRC = REPO_ROOT / "site" / "assets" / "rufa-delta.svg"
ASSETS_DIR = REPO_ROOT / "ios" / "SecDogieLifeApp" / "Resources" / "Assets.xcassets"
APPICON_DIR = ASSETS_DIR / "AppIcon.appiconset"
ACCENT_DIR = ASSETS_DIR / "AccentColor.colorset"
LAUNCH_DIR = ASSETS_DIR / "LaunchBackground.colorset"
OUT_PNG = APPICON_DIR / "AppIcon-1024.png"

# Exact geometric Delta Δ (bold right edge) in 64x64 viewBox (matching site/assets/rufa-delta.svg)
DELTA_OUTER_64 = [
    (32.0, 8.0),
    (56.0, 54.0),
    (8.0, 54.0),
]
DELTA_INNER_64 = [
    (27.1, 26.6),
    (15.2, 49.5),
    (39.0, 49.5),
]


def render_appicon_supersampled(out_png: Path) -> None:
    """Render crisp 4x-supersampled (4096 -> 1024) opaque RGB AppIcon with zero alpha."""
    ss = 4096
    # Subtle pure architectural off-white/lavender-tinted opaque ground so pure black #000000 Δ pops cleanly
    bg_rgb = (247, 245, 255)  # #F7F5FF
    img = Image.new("RGB", (ss, ss), bg_rgb)
    draw = ImageDraw.Draw(img)

    # Center the 64x64 icon with generous Apple HIG optical margin (~68% glyph scale)
    scale = (ss * 0.68) / 64.0
    offset = (ss - 64.0 * scale) * 0.5
    outer_pts = [(offset + x * scale, offset + y * scale) for (x, y) in DELTA_OUTER_64]
    inner_pts = [(offset + x * scale, offset + y * scale) for (x, y) in DELTA_INNER_64]
    draw.polygon(outer_pts, fill=(0, 0, 0))
    draw.polygon(inner_pts, fill=bg_rgb)

    final = img.resize((1024, 1024), Image.Resampling.LANCZOS).convert("RGB")
    out_png.parent.mkdir(parents=True, exist_ok=True)
    final.save(out_png, format="PNG", optimize=True)


def write_asset_catalog_json() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    APPICON_DIR.mkdir(parents=True, exist_ok=True)
    ACCENT_DIR.mkdir(parents=True, exist_ok=True)
    LAUNCH_DIR.mkdir(parents=True, exist_ok=True)

    (ASSETS_DIR / "Contents.json").write_text(
        json.dumps({"info": {"author": "xcode", "version": 1}}, indent=2) + "\n",
        encoding="utf-8",
    )

    (APPICON_DIR / "Contents.json").write_text(
        json.dumps(
            {
                "images": [
                    {
                        "filename": "AppIcon-1024.png",
                        "idiom": "universal",
                        "platform": "ios",
                        "size": "1024x1024",
                    }
                ],
                "info": {"author": "xcode", "version": 1},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # Electric Blue accent: #007BFF (light) / #00D4FF (dark)
    (ACCENT_DIR / "Contents.json").write_text(
        json.dumps(
            {
                "colors": [
                    {
                        "color": {
                            "color-space": "srgb",
                            "components": {
                                "alpha": "1.000",
                                "red": "0.000",
                                "green": "0.482",
                                "blue": "1.000",
                            },
                        },
                        "idiom": "universal",
                    },
                    {
                        "appearances": [{"appearance": "luminosity", "value": "dark"}],
                        "color": {
                            "color-space": "srgb",
                            "components": {
                                "alpha": "1.000",
                                "red": "0.000",
                                "green": "0.831",
                                "blue": "1.000",
                            },
                        },
                        "idiom": "universal",
                    },
                ],
                "info": {"author": "xcode", "version": 1},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    # Purple Fluid LaunchBackground: #0C0618 (default dark) / #EDE7FF (light)
    (LAUNCH_DIR / "Contents.json").write_text(
        json.dumps(
            {
                "colors": [
                    {
                        "color": {
                            "color-space": "srgb",
                            "components": {
                                "alpha": "1.000",
                                "red": "0.929",
                                "green": "0.906",
                                "blue": "1.000",
                            },
                        },
                        "idiom": "universal",
                    },
                    {
                        "appearances": [{"appearance": "luminosity", "value": "dark"}],
                        "color": {
                            "color-space": "srgb",
                            "components": {
                                "alpha": "1.000",
                                "red": "0.047",
                                "green": "0.024",
                                "blue": "0.094",
                            },
                        },
                        "idiom": "universal",
                    },
                ],
                "info": {"author": "xcode", "version": 1},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main() -> None:
    write_asset_catalog_json()
    render_appicon_supersampled(OUT_PNG)
    with Image.open(OUT_PNG) as check:
        assert check.size == (1024, 1024), f"Expected 1024x1024, got {check.size}"
        assert check.mode == "RGB", f"AppIcon must be opaque RGB (no alpha), got {check.mode}"
    print(f"Generated {OUT_PNG} ({OUT_PNG.stat().st_size} bytes, 1024x1024 RGB, zero alpha)")


if __name__ == "__main__":
    main()
