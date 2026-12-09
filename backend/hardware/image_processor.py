"""
Pengolah gambar untuk printer thermal ESC/POS.
Mengonversi logo (PNG/JPG) menjadi format Raster Bit Image (GS v 0) 1-bit monokrom.
"""

import os
from PIL import Image, ImageOps


def convert_image_to_escpos(image_path: str, target_width: int = 384) -> bytes:
    """
    Mengonversi gambar menjadi perintah ESC/POS Raster Bit Image (GS v 0).
    target_width: 384 dot untuk kertas 58mm, 512 atau 576 dot untuk kertas 80mm.
    """
    if not os.path.exists(image_path):
        raise FileNotFoundError(f"File gambar tidak ditemukan: {image_path}")

    # Pastikan target_width kelipatan 8
    target_width = (target_width // 8) * 8

    # 1. Buka gambar dan tangani transparansi alpha
    img = Image.open(image_path)
    if img.mode in ('RGBA', 'LA'):
        background = Image.new('RGB', img.size, (255, 255, 255))
        background.paste(img, mask=img.split()[-1])
        img = background
    else:
        img = img.convert('RGB')

    # 2. Resize proporsional
    aspect_ratio = img.height / img.width
    target_height = int(target_width * aspect_ratio)
    img_resized = img.resize((target_width, target_height), Image.Resampling.LANCZOS)

    # 3. Konversi ke 1-bit Monokrom (Floyd-Steinberg dithering menjaga detail gradasi)
    mono = img_resized.convert('1')
    pixels = mono.load()

    # 4. Bangun perintah ESC/POS: GS v 0 m xL xH yL yH d1...dk
    # xL, xH = lebar dalam byte (target_width / 8)
    # yL, yH = tinggi dalam dot
    x_bytes = target_width // 8
    xl = x_bytes % 256
    xh = x_bytes // 256
    yl = target_height % 256
    yh = target_height // 256

    header = bytearray(b'\x1dv0\x00')
    header.append(xl)
    header.append(xh)
    header.append(yl)
    header.append(yh)

    bitmap_data = bytearray()
    for y in range(target_height):
        for x_byte_idx in range(x_bytes):
            byte_val = 0
            for bit_idx in range(8):
                x = x_byte_idx * 8 + bit_idx
                # Di PIL mode '1': 0 = hitam (burn), 255 = putih (blank)
                if pixels[x, y] == 0:
                    byte_val |= (1 << (7 - bit_idx))
            bitmap_data.append(byte_val)

    return bytes(header + bitmap_data)
