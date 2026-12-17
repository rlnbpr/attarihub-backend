"""تولید تصاویر محصول (SVG) برای ۷ محصول نمونه AttariHub.

اجرا از پوشه back-end:
    python scripts/generate_product_images.py

خروجی: front-end/src/assets/products/<slug>.svg
تصاویر، تصویرسازی اختصاصی و بدون کپی‌رایت خارجی هستند (ظرف + برچسب فارسی + موتیف مادهٔ اصلی).
"""

import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[2] / "front-end" / "src" / "assets" / "products"
FONT = "Vazirmatn, Tahoma, Arial, sans-serif"


def flower(cx, cy, r, petal, center, petals=6):
    parts = []
    for i in range(petals):
        ang = i * 360 / petals
        parts.append(
            f'<ellipse cx="{cx}" cy="{cy - r * 0.62:.1f}" rx="{r * 0.42:.1f}" ry="{r * 0.68:.1f}" '
            f'fill="{petal}" opacity="0.92" transform="rotate({ang:.0f} {cx} {cy})"/>'
        )
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * 0.34:.1f}" fill="{center}"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="{r * 0.16:.1f}" fill="#5b4326" opacity="0.75"/>')
    return "".join(parts)


def leaf(cx, cy, length, angle, fill="#7fae7a"):
    return (
        f'<path d="M {cx} {cy} Q {cx + length * 0.5:.0f} {cy - length * 0.32:.0f} '
        f'{cx + length:.0f} {cy} Q {cx + length * 0.5:.0f} {cy + length * 0.32:.0f} {cx} {cy} Z" '
        f'fill="{fill}" transform="rotate({angle} {cx} {cy})"/>'
    )


def motif(kind, x, y):
    """موتیف مادهٔ اصلی کنار ظرف؛ x,y مرکز تقریبی موتیف."""
    if kind == "gon":
        return (
            f'<path d="M {x} {y + 55} Q {x - 6} {y} {x} {y - 52}" stroke="#74966d" stroke-width="5" fill="none" stroke-linecap="round"/>'
            + leaf(x - 4, y + 18, 46, 215)
            + flower(x, y - 18, 30, "#fff7d6", "#e8b64c")
            + flower(x - 30, y + 22, 20, "#ffffff", "#d9a441", petals=5)
            + flower(x + 32, y + 26, 22, "#fdf0bd", "#d9a441", petals=5)
        )
    if kind == "multi":
        return "".join(
            [
                flower(x - 38, y + 10, 26, "#f2a9c4", "#f7d774"),
                flower(x + 6, y - 22, 32, "#b7c8ec", "#f2c94c"),
                flower(x + 42, y + 18, 24, "#f6c177", "#8a5a2b"),
                flower(x - 8, y + 34, 20, "#cfe3b8", "#e8b64c", petals=5),
                leaf(x - 44, y + 38, 48, 205, "#8ab17f"),
                leaf(x + 22, y + 44, 44, -18, "#7fae7a"),
            ]
        )
    if kind == "poppy":
        return "".join(
            [
                f'<ellipse cx="{x - 20}" cy="{y + 2}" rx="34" ry="40" fill="#d64541" transform="rotate(-24 {x - 20} {y})"/>',
                f'<ellipse cx="{x + 20}" cy="{y + 2}" rx="34" ry="40" fill="#e05a4e" transform="rotate(24 {x + 20} {y})"/>',
                f'<ellipse cx="{x}" cy="{y - 14}" rx="30" ry="36" fill="#c73e3a"/>',
                f'<circle cx="{x}" cy="{y + 8}" r="17" fill="#3c2b2b"/>',
                f'<circle cx="{x - 7}" cy="{y + 3}" r="3" fill="#e9d8a6"/><circle cx="{x + 6}" cy="{y + 10}" r="3" fill="#e9d8a6"/><circle cx="{x + 2}" cy="{y - 2}" r="3" fill="#e9d8a6"/>',
                f'<path d="M {x} {y + 26} Q {x + 4} {y + 52} {x} {y + 66}" stroke="#74966d" stroke-width="5" fill="none"/>',
            ]
        )
    if kind == "mint":
        return "".join(
            [
                f'<path d="M {x - 34} {y + 52} Q {x} {y - 10} {x + 30} {y - 54}" stroke="#5f8f5a" stroke-width="5" fill="none" stroke-linecap="round"/>',
                leaf(x - 6, y + 22, 52, 200, "#86b57d"),
                leaf(x + 2, y - 4, 54, -12, "#74996d"),
                leaf(x + 10, y - 30, 46, 195, "#9cc48f"),
                leaf(x + 18, y - 48, 42, -20, "#86b57d"),
            ]
        )
    if kind == "rose":
        return "".join(
            [
                f'<circle cx="{x}" cy="{y}" r="40" fill="#e58aa5"/>',
                f'<path d="M {x - 28} {y - 8} Q {x - 6} {y - 36} {x + 24} {y - 16} Q {x + 36} {y + 10} {x + 8} {y + 24} Q {x - 22} {y + 26} {x - 28} {y - 8} Z" fill="#d96c8d"/>',
                f'<path d="M {x - 14} {y - 4} Q {x + 2} {y - 20} {x + 16} {y - 2} Q {x + 14} {y + 14} {x - 4} {y + 14} Q {x - 16} {y + 10} {x - 14} {y - 4} Z" fill="#c94f78"/>',
                f'<path d="M {x - 5} {y + 2} Q {x + 8} {y - 8} {x + 12} {y + 4} Q {x + 6} {y + 12} {x - 3} {y + 10} Z" fill="#b23a63"/>',
                leaf(x - 38, y + 34, 48, 205, "#7fae7a"),
                leaf(x + 10, y + 40, 44, -16, "#8ab17f"),
            ]
        )
    if kind == "apple":
        return "".join(
            [
                f'<path d="M {x} {y - 36} C {x - 38} {y - 58} {x - 58} {y - 20} {x - 52} {y + 12} C {x - 46} {y + 40} {x - 20} {y + 52} {x} {y + 52} C {x + 20} {y + 52} {x + 46} {y + 40} {x + 52} {y + 12} C {x + 58} {y - 20} {x + 38} {y - 58} {x} {y - 36} Z" fill="#c0392b"/>',
                f'<path d="M {x} {y - 34} Q {x + 4} {y - 52} {x + 16} {y - 58}" stroke="#6d4c2f" stroke-width="6" fill="none" stroke-linecap="round"/>',
                leaf(x + 14, y - 56, 44, -24, "#7fae7a"),
                f'<ellipse cx="{x - 18}" cy="{y - 12}" rx="9" ry="16" fill="#ffffff" opacity="0.35" transform="rotate(-18 {x - 18} {y - 12})"/>',
            ]
        )
    if kind == "quince":
        return "".join(
            [
                f'<path d="M {x} {y - 52} C {x - 30} {y - 30} {x - 14} {y - 6} {x - 34} {y + 18} '
                f'C {x - 50} {y + 38} {x - 22} {y + 62} {x} {y + 60} '
                f'C {x + 22} {y + 62} {x + 50} {y + 38} {x + 34} {y + 18} '
                f'C {x + 14} {y - 6} {x + 30} {y - 30} {x} {y - 52} Z" fill="#dcb84e"/>',
                f'<path d="M {x} {y - 52} Q {x + 3} {y - 66} {x + 14} {y - 72}" stroke="#6d4c2f" stroke-width="6" fill="none" stroke-linecap="round"/>',
                leaf(x + 12, y - 72, 42, -22, "#8ab17f"),
                f'<ellipse cx="{x - 16}" cy="{y + 8}" rx="8" ry="18" fill="#ffffff" opacity="0.4" transform="rotate(-16 {x - 16} {y + 8})"/>',
            ]
        )
    return ""


def jar(spec, uid):
    lid = spec["lid"]
    return f"""
    <rect x="308" y="168" width="184" height="36" rx="11" fill="{lid}"/>
    <path d="M325 172v28M350 172v28M375 172v28M400 172v28M425 172v28M450 172v28M475 172v28" stroke="#00000022" stroke-width="5"/>
    <rect x="326" y="202" width="148" height="22" fill="url(#g{uid})" opacity="0.85"/>
    <rect x="272" y="222" width="256" height="268" rx="30" fill="url(#g{uid})" stroke="#00000018" stroke-width="2"/>
    <rect x="296" y="244" width="30" height="190" rx="15" fill="#ffffff" opacity="0.38"/>
    <rect x="492" y="250" width="12" height="120" rx="6" fill="#ffffff" opacity="0.18"/>
    <rect x="287" y="312" width="226" height="126" rx="12" fill="#FFF9EC" stroke="{spec['accent']}" stroke-width="3"/>
    <text x="400" y="364" text-anchor="middle" font-family="{FONT}" font-size="{31 if len(spec['name']) <= 9 else 26}" font-weight="800" fill="#343B35">{spec['name']}</text>
    <text x="400" y="396" text-anchor="middle" font-family="{FONT}" font-size="18" fill="#73796f">{spec['subtitle']}</text>
    <line x1="345" y1="412" x2="455" y2="412" stroke="{spec['accent']}" stroke-width="3" stroke-linecap="round"/>
    """


def bottle(spec, uid):
    return f"""
    <rect x="368" y="138" width="64" height="40" rx="9" fill="{spec['lid']}"/>
    <path d="M368 178h64v52c0 26 10 38 34 52 20 12 28 24 28 46v152c0 16-12 26-28 26H334c-16 0-28-10-28-26V328c0-22 8-34 28-46 24-14 34-26 34-52z" fill="url(#g{uid})" stroke="#00000018" stroke-width="2"/>
    <path d="M338 316c-14 8-20 16-20 34v130c0 10 8 16 18 16h128c10 0 18-6 18-16V350c0-18-6-26-20-34z" fill="#ffffff" opacity="0.10"/>
    <rect x="330" y="250" width="18" height="150" rx="9" fill="#ffffff" opacity="0.35"/>
    <rect x="315" y="344" width="170" height="118" rx="12" fill="#FFF9EC" stroke="{spec['accent']}" stroke-width="3"/>
    <text x="400" y="392" text-anchor="middle" font-family="{FONT}" font-size="{25 if len(spec['name']) <= 10 else 21}" font-weight="800" fill="#343B35">{spec['name']}</text>
    <text x="400" y="422" text-anchor="middle" font-family="{FONT}" font-size="16" fill="#73796f">{spec['subtitle']}</text>
    <line x1="360" y1="438" x2="440" y2="438" stroke="{spec['accent']}" stroke-width="3" stroke-linecap="round"/>
    """


def svg(spec, uid):
    container = bottle(spec, uid) if spec["kind"] == "bottle" else jar(spec, uid)
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 600" width="800" height="600" role="img" aria-label="{spec['name']}">
  <title>{spec['name']} — AttariHub</title>
  <defs>
    <linearGradient id="g{uid}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="{spec['c1']}"/>
      <stop offset="1" stop-color="{spec['c2']}"/>
    </linearGradient>
    <radialGradient id="bg{uid}" cx="0.5" cy="0.38" r="0.75">
      <stop offset="0" stop-color="#FFFDF6"/>
      <stop offset="1" stop-color="{spec['bg']}"/>
    </radialGradient>
  </defs>
  <rect width="800" height="600" fill="url(#bg{uid})"/>
  <circle cx="400" cy="300" r="235" fill="{spec['accent']}" opacity="0.13"/>
  <circle cx="120" cy="110" r="7" fill="{spec['accent']}" opacity="0.55"/>
  <circle cx="690" cy="150" r="9" fill="{spec['accent']}" opacity="0.45"/>
  <circle cx="650" cy="90" r="5" fill="{spec['accent']}" opacity="0.6"/>
  <circle cx="150" cy="200" r="5" fill="{spec['accent']}" opacity="0.5"/>
  {motif(spec['motif'], 168, 438)}
  {motif(spec['motif'], 632, 438)}
  <ellipse cx="400" cy="512" rx="215" ry="26" fill="#3a3428" opacity="0.14"/>
  {container}
  <text x="400" y="562" text-anchor="middle" font-family="{FONT}" font-size="17" fill="#8a8474">AttariHub</text>
</svg>
"""


PRODUCTS = [
    # slug, name, subtitle, kind, c1, c2, lid, bg, accent, motif
    dict(slug="asal-gon", name="عسل گون", subtitle="عسل طبیعی تک‌گل", kind="jar",
         c1="#F3C65C", c2="#D99A2B", lid="#8A5A2B", bg="#FBF3DE", accent="#D9A441", motif="gon"),
    dict(slug="asal-chehel-giyah", name="عسل چهل گیاه", subtitle="عسل طبیعی چندگل", kind="jar",
         c1="#D99A3D", c2="#9C5F1B", lid="#6B4420", bg="#F7EDD8", accent="#B07A2E", motif="multi"),
    dict(slug="asal-khashkhash", name="عسل خشخاش", subtitle="عسل تیرهٔ گیاهی", kind="jar",
         c1="#A85D32", c2="#6E3418", lid="#4E2A18", bg="#F5E7DC", accent="#A85D42", motif="poppy"),
    dict(slug="sharbat-sekanjebin", name="شربت سکنجبین", subtitle="سرکه و عسل", kind="bottle",
         c1="#A9BD6B", c2="#6E8B3F", lid="#5C4A2A", bg="#EEF3DF", accent="#7FA05A", motif="mint"),
    dict(slug="sharbat-jallab", name="شربت جلاب", subtitle="گلاب و زعفران", kind="bottle",
         c1="#D98A4B", c2="#9C4A1F", lid="#7A3B22", bg="#F9EBDD", accent="#C46A3A", motif="rose"),
    dict(slug="rob-sib", name="رب سیب", subtitle="عصاره غلیظ سیب", kind="jar",
         c1="#C0392B", c2="#7E2118", lid="#5B2A20", bg="#F8E8E0", accent="#C0392B", motif="apple"),
    dict(slug="rob-beh", name="رب به", subtitle="عصاره غلیظ به", kind="jar",
         c1="#D9A441", c2="#9A6B1A", lid="#6B4E22", bg="#F7EFDA", accent="#C79A35", motif="quince"),
]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for i, spec in enumerate(PRODUCTS, start=1):
        path = OUT / f"{spec['slug']}.svg"
        path.write_text(svg(spec, i), encoding="utf-8")
        print(f"{path.name}  ({path.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
