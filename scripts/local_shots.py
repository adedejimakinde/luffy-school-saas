"""Cut the Ibadan school website page's two screenshots (`website.local.SHOTS`).

    python scripts/local_shots.py desk.png phone.png static/website/shots/

`desk.png` and `phone.png` are full-page shots, at twice the pixels, of the sales
demo's website home page (`manage.py crestfield create`, renamed "Crestfield
College (Demo)" as `scripts/landing_shots.mjs` says), at 1280 x 800 and 390 x 844.
Each is cut to the sections with no photo and no address: the header, the facts,
the admissions panel and the Check a result button, stacked, then saved as WebP
at 1x and 2x. The band offsets are in CSS pixels and were read from the page on
6 December 2026; a theme change moves them.
"""

import sys

from PIL import Image

DESK_BANDS = [(0, 68), (722, 1026), (2419, 2715), (3095, 3183)]
PHONE_BANDS = [(0, 68), (833, 1265), (2781, 3073), (3632, 3708)]


def stack(source, bands, width):
    image = Image.open(source).convert("RGB")
    parts = [image.crop((0, top * 2, width * 2, bottom * 2)) for top, bottom in bands]
    out = Image.new("RGB", (width * 2, sum(p.height for p in parts)), "white")
    y = 0
    for part in parts:
        out.paste(part, (0, y))
        y += part.height
    return out


def main(desk, phone, target):
    for image, name, width in (
        (stack(desk, DESK_BANDS, 1280), "ibadan-website-desk", 640),
        (stack(phone, PHONE_BANDS, 390), "ibadan-website-phone", 300),
    ):
        for scale in (1, 2):
            size = width * scale
            out = image.resize((size, round(image.height * size / image.width)), Image.LANCZOS)
            out.save(f"{target.rstrip('/')}/{name}-{size}.webp", "WEBP", quality=78, method=6)


if __name__ == "__main__":
    main(*sys.argv[1:4])
