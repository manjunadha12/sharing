"""Generate crisp studio logo and multi-size Windows .ico files for TeacherStudio and StudentStudio."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
ASSETS_DIR.mkdir(parents=True, exist_ok=True)


def _draw_badge(bg_top: tuple[int, int, int], bg_bot: tuple[int, int, int], accent: tuple[int, int, int], symbol: str) -> Image.Image:
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded square gradient
    for y in range(size):
        t = y / (size - 1)
        r = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
        g = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
        b = int(bg_top[2] * (1 - t) + bg_bot[2] * t)
        draw.line([(0, y), (size, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle([24, 24, size - 24, size - 24], radius=104, fill=255)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)

    od = ImageDraw.Draw(out)
    od.rounded_rectangle([28, 28, size - 28, size - 28], radius=100, outline=accent, width=16)

    # Code bracket glyph
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/consolab.ttf", 210)
    except Exception:
        font = ImageFont.load_default()
    bbox = od.textbbox((0, 0), symbol, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    od.text(((size - tw) / 2, (size - th) / 2 - 22), symbol, fill=(255, 255, 255, 255), font=font)

    # Accent pen line underneath
    od.rounded_rectangle([140, 380, 372, 404], radius=12, fill=accent)
    return out


def main() -> None:
    teacher_img = _draw_badge((30, 58, 138), (15, 23, 42), (96, 165, 250), "<T>")
    student_img = _draw_badge((6, 95, 70), (15, 23, 42), (74, 222, 128), "<S>")
    logo_img = _draw_badge((37, 99, 235), (15, 23, 42), (250, 204, 21), "</>")

    sizes = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    teacher_img.save(ASSETS_DIR / "teacher_icon.ico", format="ICO", sizes=sizes)
    student_img.save(ASSETS_DIR / "student_icon.ico", format="ICO", sizes=sizes)
    logo_img.resize((256, 256), Image.Resampling.LANCZOS).save(ASSETS_DIR / "logo.png", format="PNG")
    print(f"Generated icons and logo in {ASSETS_DIR}")


if __name__ == "__main__":
    main()
