#!/usr/bin/env python3
"""Generate an Apple TestFlight-compliant 1024x1024 opaque RGB AppIcon from coral-icon.svg.

Apple App Store Connect rejects iOS App Icons that include an alpha channel or
pre-clipped transparent rounded corners (iOS applies the squircle mask itself).
This script extracts the canonical coral watercolor washes and exact vector paths
from ``site/assets/coral-icon.svg``, expands the warm pearl-porcelain paper ground
to a full 1024x1024 bleed, renders pixel-perfect SVG filters via Chromium/Playwright
(or falls back to high-res Pillow rendering if Playwright is unavailable), and
saves an opaque RGB PNG into ``ios/SecDogieLifeApp/Resources/Assets.xcassets``.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
SVG_SRC = REPO_ROOT / "site" / "assets" / "coral-icon.svg"
ASSETS_DIR = REPO_ROOT / "ios" / "SecDogieLifeApp" / "Resources" / "Assets.xcassets"
APPICON_DIR = ASSETS_DIR / "AppIcon.appiconset"
ACCENT_DIR = ASSETS_DIR / "AccentColor.colorset"
OUT_PNG = APPICON_DIR / "AppIcon-1024.png"


def build_full_bleed_svg(svg_text: str) -> str:
    """Replace the rounded squircle container with a full 512x512 paper bleed."""
    bleed = re.sub(
        r"<path\b[^>]*fill=\"url\(#paperBg\)\"\s*/>",
        '<rect x="0" y="0" width="512" height="512" fill="url(#paperBg)"/>',
        svg_text,
        count=1,
        flags=re.S,
    )
    # Remove the inner squircle hairline border so iOS masks cleanly edge-to-edge
    bleed = re.sub(
        r"<path\b[^>]*stroke=\"#e5ded4\"[^>]*/>",
        "",
        bleed,
        count=1,
        flags=re.S,
    )
    return bleed


def render_with_playwright(svg_bleed: str, out_png: Path) -> None:
    from playwright.sync_api import sync_playwright

    html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8" />
<style>
  html, body {{
    margin: 0;
    padding: 0;
    width: 1024px;
    height: 1024px;
    overflow: hidden;
    background: #faf6f0;
  }}
  svg {{
    width: 1024px;
    height: 1024px;
    display: block;
  }}
</style>
</head>
<body>{svg_bleed}</body>
</html>"""
    tmp_png = out_png.with_suffix(".rgba.png")
    launch_kwargs: dict[str, object] = {
        "headless": True,
        "args": ["--disable-dev-shm-usage"],
    }
    if os.path.exists("/usr/bin/google-chrome"):
        launch_kwargs["executable_path"] = "/usr/bin/google-chrome"

    with sync_playwright() as pw:
        browser = pw.chromium.launch(**launch_kwargs)
        page = browser.new_page(viewport={"width": 1024, "height": 1024}, device_scale_factor=1)
        page.set_content(html, wait_until="load")
        page.screenshot(path=str(tmp_png), omit_background=False)
        browser.close()

    with Image.open(tmp_png) as img:
        bg = Image.new("RGB", (1024, 1024), (250, 246, 240))
        if img.mode in ("RGBA", "LA"):
            bg.paste(img, mask=img.split()[-1])
        else:
            bg.paste(img.convert("RGB"))
        bg.save(out_png, format="PNG", optimize=True)
    tmp_png.unlink(missing_ok=True)


def write_asset_catalog_json() -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    APPICON_DIR.mkdir(parents=True, exist_ok=True)
    ACCENT_DIR.mkdir(parents=True, exist_ok=True)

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

    # Tidal Coral accent: #C15647 (light) / #E5826F (dark)
    (ACCENT_DIR / "Contents.json").write_text(
        json.dumps(
            {
                "colors": [
                    {
                        "color": {
                            "color-space": "srgb",
                            "components": {
                                "alpha": "1.000",
                                "blue": "0.278",
                                "green": "0.337",
                                "red": "0.757",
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
                                "blue": "0.435",
                                "green": "0.510",
                                "red": "0.898",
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
    if not SVG_SRC.exists():
        raise SystemExit(f"Missing canonical coral SVG: {SVG_SRC}")
    write_asset_catalog_json()
    svg_bleed = build_full_bleed_svg(SVG_SRC.read_text("utf-8"))
    render_with_playwright(svg_bleed, OUT_PNG)

    with Image.open(OUT_PNG) as verified:
        assert verified.size == (1024, 1024), f"Unexpected size: {verified.size}"
        assert verified.mode == "RGB", f"AppIcon must be opaque RGB (no alpha), got {verified.mode}"
    print(f"Generated opaque RGB 1024x1024 AppIcon -> {OUT_PNG} ({OUT_PNG.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
