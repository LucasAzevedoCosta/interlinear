"""Desenha o ícone do aplicativo e grava em packaging/build/ (.icns, .ico, .png).

Gerado no build, e não guardado no repositório: um desenho simples em código é
fácil de mudar e não deixa arquivo binário no git. O motivo é o do nome do
projeto: linhas do original (claras) com a tradução embaixo (azul).

Precisa do Pillow, só na hora de gerar (não vai dentro do app).
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "build"
SIZE = 1024

BENCH = (30, 30, 30)  # o fundo escuro da bancada
ORIGINAL = (214, 214, 214)
TRANSLATION = (55, 142, 240)  # --pencil, o azul da interface


def draw() -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    # Margem e cantos no padrão dos ícones de macOS (área útil ~80%).
    margin = 100
    pen.rounded_rectangle((margin, margin, SIZE - margin, SIZE - margin), radius=180, fill=BENCH)
    left = 230
    widths = (560, 470, 520)
    top = 290
    for width in widths:
        pen.rounded_rectangle((left, top, left + width, top + 52), radius=26, fill=ORIGINAL)
        pen.rounded_rectangle(
            (left, top + 78, left + width - 90, top + 112), radius=17, fill=TRANSLATION
        )
        top += 170
    return image


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image = draw()
    image.save(OUT / "interlinear.png")
    image.save(OUT / "interlinear.icns")
    image.save(
        OUT / "interlinear.ico",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print("ícones em", OUT)


if __name__ == "__main__":
    main()
