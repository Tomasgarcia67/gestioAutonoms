"""
create_icon.py — Genera assets/smartinvoice.ico
Executa: python create_icon.py
"""
from PIL import Image, ImageDraw, ImageFont
import os

def crear_ico():
    mides = [16, 32, 48, 256]
    imatges = []

    for mida in mides:
        img = Image.new("RGBA", (mida, mida), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        marge = max(1, mida // 16)
        draw.ellipse([marge, marge, mida - marge, mida - marge],
                     fill=(14, 165, 233))

        cx = mida // 2
        cy = int(mida * 0.42)
        w  = int(mida * 0.44)
        h  = int(mida * 0.36)
        draw.rounded_rectangle(
            [cx - w, cy - h, cx + w, cy + h],
            radius=max(1, mida // 10),
            fill=(255, 255, 255)
        )

        ull_r = max(1, mida // 18)
        ull_y = cy - int(mida * 0.05)
        for ull_x in [cx - int(mida * 0.13), cx + int(mida * 0.13)]:
            draw.ellipse([ull_x - ull_r, ull_y - ull_r,
                          ull_x + ull_r, ull_y + ull_r],
                         fill=(14, 165, 233))

        boca_y = cy + int(mida * 0.1)
        draw.line([cx - int(mida * 0.12), boca_y,
                   cx + int(mida * 0.12), boca_y],
                  fill=(79, 70, 229), width=max(1, mida // 24))

        ant_y_base = cy - h
        draw.line([cx, ant_y_base, cx, ant_y_base - int(mida * 0.12)],
                  fill=(255, 255, 255), width=max(1, mida // 24))
        ant_r = max(1, mida // 20)
        draw.ellipse([cx - ant_r, ant_y_base - int(mida * 0.12) - ant_r,
                      cx + ant_r, ant_y_base - int(mida * 0.12) + ant_r],
                     fill=(255, 255, 255))

        if mida >= 48:
            try:
                font = ImageFont.truetype("arial.ttf", max(8, int(mida * 0.18)))
            except Exception:
                font = ImageFont.load_default()
            draw.text((cx, cy + int(mida * 0.26)), "SI",
                      fill=(255, 255, 255), font=font, anchor="mm")

        imatges.append(img)

    os.makedirs("assets", exist_ok=True)
    imatges[0].save(
        "assets/smartinvoice.ico",
        format="ICO",
        sizes=[(m, m) for m in mides],
        append_images=imatges[1:]
    )
    print("[+] Icona generada: assets/smartinvoice.ico")

if __name__ == "__main__":
    criar_ico()
