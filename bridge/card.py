"""On-brand cards rendered on the phone: no model, no cloud, no tokens.

The agent writes a title and a short body; this module lays them out with the channel's own
palette and an Arabic font. Pillow with Raqm shapes Arabic correctly, so no reshaper is needed.
"""
from __future__ import annotations

import os
import uuid

WIDTH, HEIGHT = 1080, 1350
MARGIN = 96

DEFAULTS = {"deep": "#2A3A31", "sage": "#3E4D42", "gold": "#C5A059", "beige": "#F5F1E9"}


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

    # A quiet sage band at the bottom keeps the card from reading as a blank rectangle.
    draw.rectangle([0, height - 12, width, height], fill=colors["sage"])

    # Header: channel name (right) over a short gold rule.
    name = ((brand or {}).get("name") or "قناة التحول غير الربحي").strip()
    header_font = ImageFont.truetype(regular_path, 34)
    draw.text((width - MARGIN, 96), name, font=header_font, fill=colors["gold"],
              anchor="ra", direction="rtl", language="ar")
    draw.rectangle([width - MARGIN - 120, 146, width - MARGIN, 151], fill=colors["gold"])

    # Title: the only thing that must survive a thumbnail.
    title = (title or "").strip()
    size = _title_size(title)
    title_font = ImageFont.truetype(bold_path, size)
    lines = _wrap(draw, title, title_font, width - 2 * MARGIN)
    while len(lines) > 4 and size > 40:
        size -= 6
        title_font = ImageFont.truetype(bold_path, size)
        lines = _wrap(draw, title, title_font, width - 2 * MARGIN)
    line_height = int(size * 1.35)
    block_height = line_height * len(lines)
    title_top = int(height * 0.30)
    for index, line in enumerate(lines):
        draw.text((width // 2, title_top + index * line_height + line_height // 2), line,
                  font=title_font, fill=colors["beige"], anchor="mm",
                  direction="rtl", language="ar")

    cursor = title_top + block_height + 60

    body_lines: list[str] = []
    if (body or "").strip():
        draw.rectangle([width // 2 - 70, cursor, width // 2 + 70, cursor + 6], fill=colors["gold"])
        cursor += 60
        body_font = ImageFont.truetype(regular_path, 40 if kind != "list" else 44)
        body_lines = _wrap(draw, body, body_font, width - 2 * MARGIN)
        while len(body_lines) > 7 and cursor + len(body_lines) * 62 > height - 220:
            break
        step = 62
        for index, line in enumerate(body_lines):
            y = cursor + index * step
            if y > height - 190:
                break
            prefix = "•  " if kind == "list" else ""
            draw.text((width // 2, y), f"{prefix}{line}", font=body_font,
                      fill=colors["beige"], anchor="ma", direction="rtl", language="ar")
        cursor += min(len(body_lines), 7) * step

    # Footer: the promise, small and quiet.
    footer_font = ImageFont.truetype(regular_path, 28)
    footer = ((brand or {}).get("tagline") or "").strip() or "تحوّل إدارة المنظمات غير الربحية بالذكاء الاصطناعي"
    draw.text((width // 2, height - 78), footer, font=footer_font, fill=colors["sage"],
              anchor="mm", direction="rtl", language="ar")
    draw.rectangle([width // 2 - 40, height - 130, width // 2 + 40, height - 125],
                   fill=colors["gold"])

    target_dir = os.path.expanduser(out_dir or "~/crm/var/cards")
    os.makedirs(target_dir, exist_ok=True)
    path = os.path.join(target_dir, uuid.uuid4().hex[:12] + ".png")
    image.save(path, "PNG", optimize=True)
    return {"path": path, "width": width, "height": height,
            "bytes": os.path.getsize(path), "kind": kind, "lines": len(lines)}
