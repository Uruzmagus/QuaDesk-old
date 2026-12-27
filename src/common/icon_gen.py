# -*- coding: utf-8 -*-
"""
Генератор фирменных иконок QuaDesk (.ico и QPixmap/QIcon) для клиента,
центра управления и установщиков.
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def create_brand_image(variant: str = "control", size: int = 256) -> Image.Image:
    """
    Рисует фирменную иконку QuaDesk:
    - 'control': Сине-голубой градиент с сеткой 2x2 экранов и стрелкой обмена
    - 'client': Изумрудно-зеленый градиент с узлом сети и экраном
    - 'installer': Фиолетово-синий градиент с иконкой пакета установки
    """
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = int(size * 0.06)
    radius = int(size * 0.22)

    if variant == "client":
        bg_color = (16, 124, 65, 255)
        border_color = (46, 204, 113, 255)
        accent = (230, 255, 240, 255)
    elif variant == "installer":
        bg_color = (88, 66, 220, 255)
        border_color = (138, 116, 249, 255)
        accent = (240, 240, 255, 255)
    else:
        bg_color = (24, 90, 219, 255)
        border_color = (76, 154, 255, 255)
        accent = (235, 245, 255, 255)

    # Скругленный фон
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=bg_color,
        outline=border_color,
        width=max(2, int(size * 0.03)),
    )

    if variant == "control":
        # Сетка 2x2 мониторов
        m_pad = int(size * 0.20)
        gap = int(size * 0.06)
        cell = (size - 2 * m_pad - gap) // 2
        for r in range(2):
            for c in range(2):
                x0 = m_pad + c * (cell + gap)
                y0 = m_pad + r * (cell + gap)
                x1 = x0 + cell
                y1 = y0 + cell
                fill_c = accent if (r == 0 and c == 0) else (255, 255, 255, 190)
                draw.rounded_rectangle(
                    [x0, y0, x1, y1],
                    radius=max(2, int(size * 0.05)),
                    fill=fill_c,
                )
        # Центральный узел связи между мониторами
        cx, cy = size // 2, size // 2
        cr = int(size * 0.09)
        draw.ellipse([cx - cr, cy - cr, cx + cr, cy + cr], fill=(13, 17, 23, 255), outline=border_color, width=max(1, int(size * 0.025)))

    elif variant == "client":
        # Экран монитора с индикатором онлайна
        mx0, my0 = int(size * 0.20), int(size * 0.24)
        mx1, my1 = int(size * 0.80), int(size * 0.68)
        draw.rounded_rectangle(
            [mx0, my0, mx1, my1],
            radius=max(3, int(size * 0.06)),
            outline=accent,
            width=max(2, int(size * 0.055)),
        )
        # Подставка монитора
        cx = size // 2
        draw.line([cx, my1, cx, int(size * 0.78)], fill=accent, width=max(2, int(size * 0.055)))
        draw.line([int(size * 0.35), int(size * 0.78), int(size * 0.65), int(size * 0.78)], fill=accent, width=max(2, int(size * 0.055)))
        # Точка сигнала внутри экрана
        r_dot = int(size * 0.08)
        draw.ellipse([cx - r_dot, (my0 + my1) // 2 - r_dot, cx + r_dot, (my0 + my1) // 2 + r_dot], fill=(74, 246, 150, 255))

    else:
        # Иконка установщика (стрелка вниз в коробку)
        cx = size // 2
        draw.line([cx, int(size * 0.24), cx, int(size * 0.62)], fill=accent, width=max(3, int(size * 0.08)))
        draw.polygon(
            [
                (cx - int(size * 0.16), int(size * 0.50)),
                (cx + int(size * 0.16), int(size * 0.50)),
                (cx, int(size * 0.68)),
            ],
            fill=accent,
        )
        draw.rounded_rectangle(
            [int(size * 0.24), int(size * 0.72), int(size * 0.76), int(size * 0.80)],
            radius=max(2, int(size * 0.03)),
            fill=accent,
        )

    return img


def generate_ico_files(assets_dir: Path) -> dict[str, Path]:
    """Генерирует .ico файлы в папке assets и возвращает пути к ним."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    result = {}
    for variant in ("control", "client", "installer"):
        ico_path = assets_dir / f"quadesk_{variant}.ico"
        base_img = create_brand_image(variant=variant, size=256)
        base_img.save(
            ico_path,
            format="ICO",
            sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
        )
        result[variant] = ico_path
    return result
