"""On-brand cards rendered on the phone: no model, no cloud, no tokens.

The agent writes a title and a short body; this module lays them out with the channel's own
palette and an Arabic font. Pillow with Raqm shapes Arabic correctly, so no reshaper is needed.

Layout rules learned from a real card review:
- the text block is centred as a whole (a short body used to leave a dead half-screen),
- `list` items get one gold bullet drawn by the renderer and are never double-prefixed by the
  caller, and an over-long item shrinks before it wraps,
- the footer uses a light sage: the palette sage is invisible on the deep background.
"""
from __future__ import annotations

import os
import uuid

WIDTH, HEIGHT = 1080, 1350
MARGIN = 96

DEFAULTS = {"deep": "#2A3A31", "sage": "#3E4D42", "gold": "#C5A059", "beige": "#F5F1E9"}
FOOTER_COLOR = "#D8E2DA"  # pale sage: readable on deep without shouting


def _rgb(value: str, fallback: str) -> tuple[int, int, int]:
    raw = (value or fallback).strip().lstrip("#")
    if len(raw) != 6:
        raw = fallback.lstrip("#")
    try:
        return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
    except ValueError:
        raw = fallback.lstrip("#")
        return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _palette(brand: dict | None) -> dict[str, tuple[int, int, int]]:
    colors = (brand or {}).get("palette") or {}
    return {name: _rgb(colors.get(name, ""), DEFAULTS[name]) for name in DEFAULTS}


def _font_paths() -> tuple[str, str]:
    here = os.path.dirname(os.path.abspath(__file__))
    base = os.path.join(here, "static", "fonts")
    return (os.path.join(base, "Tajawal-Regular.ttf"),
            os.path.join(base, "Tajawal-Bold.ttf"))


def available() -> bool:
    try:
        from PIL import ImageFont, features  # noqa: F401
    except Exception:
        return False
    regular, bold = _font_paths()
    return bool(os.path.isfile(regular) and os.path.isfile(bold) and features.check("raqm"))


def _wrap(draw, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in (text or "").split("\n"):
        words = paragraph.split()
        if not words:
            continue
        current = words[0]
        for word in words[1:]:
            candidate = f"{current} {word}"
            if draw.textlength(candidate, font=font, direction="rtl", language="ar") <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def _title_size(text: str) -> int:
    length = len(text or "")
    if length <= 34:
        return 84
    if length <= 58:
        return 72
    if length <= 90:
        return 60
    return 50


def _items(body: str) -> list[str]:
    """List bodies arrive as lines; strip whatever bullet the caller added."""
    out = []
    for line in (body or "").split("\n"):
        clean = line.strip().lstrip("•-—–*").strip()
        if clean:
            out.append(clean)
    return out


def render(title: str, body: str = "", kind: str = "quote", brand: dict | None = None,
           out_dir: str | None = None, width: int = WIDTH, height: int = HEIGHT) -> dict:
    """Render one card and return its path and size. Raises RuntimeError when Pillow is absent."""
    if not available():
        raise RuntimeError("Pillow with Raqm and the Tajawal fonts are required for cards")
    from PIL import Image, ImageDraw, ImageFont

    colors = _palette(brand)
    regular_path, bold_path = _font_paths()
    image = Image.new("RGB", (width, height), colors["deep"])
    draw = ImageDraw.Draw(image)

    draw.rectangle([0, height - 12, width, height], fill=colors["sage"])

    name = ((brand or {}).get("name") or "قناة التحول غير الربحي").strip()
    header_font = ImageFont.truetype(regular_path, 34)
    draw.text((width - MARGIN, 96), name, font=header_font, fill=colors["gold"],
              anchor="ra", direction="rtl", language="ar")
    draw.rectangle([width - MARGIN - 120, 146, width - MARGIN, 151], fill=colors["gold"])

    # --- title
    title = (title or "").strip()
    size = _title_size(title)
    title_font = ImageFont.truetype(bold_path, size)
    lines = _wrap(draw, title, title_font, width - 2 * MARGIN)
    while len(lines) > 4 and size > 40:
        size -= 6
        title_font = ImageFont.truetype(bold_path, size)
        lines = _wrap(draw, title, title_font, width - 2 * MARGIN)
    title_line_h = int(size * 1.35)

    # --- body
    body_font = None
    body_items: list[str] = []
    body_step = 0
    if (body or "").strip():
        if kind == "list":
            body_size = 44
            body_font = ImageFont.truetype(regular_path, body_size)
            body_items = _items(body)
            widest = max((draw.textlength(item, font=body_font, direction="rtl", language="ar")
                          for item in body_items), default=0)
            limit = width - 2 * MARGIN - 44
            while widest > limit and body_size > 32:
                body_size -= 2
                body_font = ImageFont.truetype(regular_path, body_size)
                widest = max((draw.textlength(item, font=body_font, direction="rtl",
                                              language="ar") for item in body_items), default=0)
            body_step = int(body_size * 1.55)
        else:
            body_font = ImageFont.truetype(regular_path, 42)
            body_items = _wrap(draw, body, body_font, width - 2 * MARGIN)[:6]
            body_step = 66

    title_block = title_line_h * max(1, len(lines))
    divider_block = 60 + 60 if body_items else 0          # rule + its breathing room
    body_block = body_step * len(body_items)
    total = title_block + divider_block + body_block
    # Centre inside the area above the footer so a short body cannot leave a dead band.
    area_top, area_bottom = 230, height - 200
    top = max(area_top, area_top + int((area_bottom - area_top - total) / 2))

    y = top
    # Right-aligned title: a two-line centred title reads as off-centre in Arabic, and right
    # alignment matches the header, the bullets and the reading direction.
    for index, line in enumerate(lines):
        draw.text((width - MARGIN, y + index * title_line_h + title_line_h // 2), line,
                  font=title_font, fill=colors["beige"], anchor="ra",
                  direction="rtl", language="ar")
    y += title_block

    if body_items:
        draw.rectangle([width - MARGIN - 140, y + 20, width - MARGIN, y + 26], fill=colors["gold"])
        y += 60 + 44
        for item in body_items:
            if kind == "list":
                draw.ellipse([width - MARGIN - 8, y + body_step // 2 - 8,
                              width - MARGIN + 8, y + body_step // 2 + 8], fill=colors["gold"])
                draw.text((width - MARGIN - 34, y), item, font=body_font,
                          fill=colors["beige"], anchor="ra", direction="rtl", language="ar")
            else:
                draw.text((width // 2, y + body_step // 2), item, font=body_font,
                          fill=colors["beige"], anchor="mm", direction="rtl", language="ar")
            y += body_step

    footer_font = ImageFont.truetype(regular_path, 34)
    footer = ((brand or {}).get("tagline") or "").strip() or "تحوّل إدارة المنظمات غير الربحية بالذكاء الاصطناعي"
    draw.rectangle([width // 2 - 40, height - 132, width // 2 + 40, height - 127],
                   fill=colors["gold"])
    draw.text((width // 2, height - 84), footer, font=footer_font, fill=FOOTER_COLOR,
              anchor="mm", direction="rtl", language="ar")

    target_dir = os.path.expanduser(out_dir or "~/crm/var/cards")
    os.makedirs(target_dir, exist_ok=True)
    path = os.path.join(target_dir, uuid.uuid4().hex[:12] + ".png")
    image.save(path, "PNG", optimize=True)
    return {"path": path, "width": width, "height": height,
            "bytes": os.path.getsize(path), "kind": kind, "lines": len(lines)}
