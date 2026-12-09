"""
Generator Perintah ESC/POS untuk Struk Kasir Bursa Battery.
Mendukung kertas 58mm (32 kolom) dan 80mm (48 kolom), logo bitmap,
nomor seri aki fisik, masa garansi resmi, barcode Code128, dan pemotong kertas otomatis.
"""

import os
from typing import Dict, Any, Optional
from datetime import datetime
from backend.hardware.image_processor import convert_image_to_escpos
from backend.config import STORE_NAME, STORE_TAGLINE, STORE_ADDRESS, STORE_PHONE


def build_receipt_escpos(
    receipt_data: Dict[str, Any],
    logo_path: Optional[str] = None,
    paper_width_mm: int = 58,
    open_drawer: bool = True
) -> bytes:
    """
    Menghasilkan byte array ESC/POS mentah untuk dikirim langsung ke printer thermal kasir.
    paper_width_mm: 58 (32 karakter/baris) atau 80 (48 karakter/baris).
    """
    col_width = 32 if paper_width_mm == 58 else 48
    logo_dot_width = 384 if paper_width_mm == 58 else 512

    ESC = b'\x1b'
    GS = b'\x1d'

    buf = bytearray()

    # 1. Inisialisasi printer
    buf.extend(ESC + b'@')

    # 2. Buka laci kasir jika diaktifkan (ESC p 0 25 250)
    if open_drawer:
        buf.extend(ESC + b'p\x00\x19\xfa')

    # 3. Cetak Logo jika file ada
    if logo_path and os.path.exists(logo_path):
        try:
            logo_bytes = convert_image_to_escpos(logo_path, target_width=logo_dot_width)
            buf.extend(ESC + b'a\x01')  # Rata tengah
            buf.extend(logo_bytes)
            buf.extend(b'\n')
        except Exception as e:
            # Fallback jika gambar gagal diproses: lanjutkan cetak teks
            print(f"[WARN] Gagal memuat logo struk: {e}")

    # 4. Header Toko
    buf.extend(ESC + b'a\x01')  # Rata tengah
    buf.extend(ESC + b'!\x30')  # Double height + Double width
    buf.extend(f"{STORE_NAME}\n".encode('ascii', errors='ignore'))
    buf.extend(ESC + b'!\x00')  # Reset font normal
    buf.extend(f"{STORE_TAGLINE}\n".encode('ascii', errors='ignore'))
    buf.extend(f"{STORE_ADDRESS}\n".encode('ascii', errors='ignore'))
    buf.extend(f"Telp: {STORE_PHONE}\n".encode('ascii', errors='ignore'))
    buf.extend((b'-' * col_width) + b'\n')

    # 5. Info Nota Transaksi
    buf.extend(ESC + b'a\x00')  # Rata kiri
    created_at = receipt_data.get("created_at")
    if isinstance(created_at, datetime):
        dt_str = created_at.strftime("%d/%m/%Y %H:%M:%S")
    else:
        dt_str = str(created_at) if created_at else datetime.now().strftime("%d/%m/%Y %H:%M:%S")

    buf.extend(f"No. Nota : {receipt_data['invoice_number']}\n".encode('ascii', errors='ignore'))
    buf.extend(f"Waktu    : {dt_str}\n".encode('ascii', errors='ignore'))
    buf.extend(f"Kasir    : {receipt_data.get('cashier_name', 'Kasir')}\n".encode('ascii', errors='ignore'))
    if receipt_data.get("customer_phone"):
        buf.extend(f"No. HP   : {receipt_data['customer_phone']}\n".encode('ascii', errors='ignore'))
    buf.extend((b'-' * col_width) + b'\n')

    # 6. Rincian Item Belanja
    items = receipt_data.get("items", [])
    for item in items:
        name = item.get("name", "Produk")
        qty = item.get("quantity", 1)
        price = int(float(item.get("unit_price", 0)))
        subtotal = int(float(item.get("subtotal", qty * price)))
        serial_number = item.get("serial_number")
        warranty = item.get("warranty_months", 0)

        # Baris 1: Nama produk
        buf.extend(f"{name}\n".encode('ascii', errors='ignore'))

        # Baris 2: Qty x Harga ....... Subtotal (Rata Kanan)
        qty_price_str = f" {qty}x Rp {price:,}"
        subtotal_str = f"Rp {subtotal:,}"
        spacing = col_width - len(qty_price_str) - len(subtotal_str)
        line = f"{qty_price_str}{' ' * max(1, spacing)}{subtotal_str}\n"
        buf.extend(line.encode('ascii', errors='ignore'))

        # Baris 3: No Seri Aki & Garansi jika ada
        if serial_number:
            warranty_text = f"Garansi {warranty} Bln" if warranty > 0 else "Non-Garansi"
            sn_line = f"  SN: {serial_number} ({warranty_text})\n"
            buf.extend(sn_line.encode('ascii', errors='ignore'))

    buf.extend((b'-' * col_width) + b'\n')

    # 7. Total Pembayaran
    def make_summary_row(label: str, amount: float, bold: bool = False) -> bytes:
        amt_str = f"Rp {int(amount):,}"
        space = col_width - len(label) - len(amt_str)
        row = f"{label}{' ' * max(1, space)}{amt_str}\n"
        res = bytearray()
        if bold:
            res.extend(ESC + b'E\x01')  # Bold ON
        res.extend(row.encode('ascii', errors='ignore'))
        if bold:
            res.extend(ESC + b'E\x00')  # Bold OFF
        return bytes(res)

    total_amount = float(receipt_data.get("total_amount", 0))
    cash_paid = float(receipt_data.get("cash_paid", total_amount))
    change_due = float(receipt_data.get("change_due", 0))
    method = receipt_data.get("payment_method", "CASH")

    buf.extend(make_summary_row("TOTAL AKHIR", total_amount, bold=True))
    buf.extend(make_summary_row(f"Bayar ({method})", cash_paid))
    buf.extend(make_summary_row("Kembalian", change_due))
    buf.extend((b'=' * col_width) + b'\n')

    # 8. Footer & Syarat Garansi
    buf.extend(ESC + b'a\x01')  # Rata tengah
    buf.extend(b"Simpan struk ini sebagai BUKTI GARANSI RESMI\n")
    buf.extend(b"Klaim garansi wajib membawa struk & aki fisik\n")
    buf.extend(b"Terima kasih atas kepercayaan Anda!\n\n")

    # 9. Barcode Nomor Nota (Code128) untuk scan cepat klaim garansi
    inv_str = receipt_data["invoice_number"]
    buf.extend(GS + b'h\x32')      # Tinggi barcode 50 dots
    buf.extend(GS + b'w\x02')      # Lebar modul 2
    buf.extend(GS + b'H\x02')      # Teks HRI di bawah barcode
    buf.extend(GS + b'f\x00')      # Font HRI A
    # Perintah Code128: GS k 73 len(data) {B data (Code Set B untuk alfanumerik)
    inv_bytes = inv_str.encode('ascii', errors='ignore')
    code128_payload = b'{B' + inv_bytes
    code128_cmd = GS + b'k\x49' + bytes([len(code128_payload)]) + code128_payload
    buf.extend(code128_cmd)

    # 10. Feed dan Potong Kertas Otomatis (GS V 66 0)
    buf.extend(b'\n\n\n\n')
    buf.extend(GS + b'V\x42\x00')

    return bytes(buf)


def generate_text_receipt(receipt_data: Dict[str, Any], paper_width_mm: int = 58) -> str:
    """
    Menghasilkan tampilan teks nota yang rapi untuk ditampilkan di layar preview kasir.
    """
    col_width = 32 if paper_width_mm == 58 else 48
    sep_single = "-" * col_width
    sep_double = "=" * col_width

    lines = []
    lines.append(STORE_NAME.center(col_width))
    lines.append(STORE_TAGLINE.center(col_width))
    lines.append(STORE_ADDRESS.center(col_width))
    lines.append(f"Telp: {STORE_PHONE}".center(col_width))
    lines.append(sep_single)

    created_at = receipt_data.get("created_at")
    dt_str = created_at.strftime("%d/%m/%Y %H:%M:%S") if isinstance(created_at, datetime) else str(created_at)
    lines.append(f"No. Nota : {receipt_data['invoice_number']}")
    lines.append(f"Waktu    : {dt_str}")
    lines.append(f"Kasir    : {receipt_data.get('cashier_name', 'Kasir')}")
    if receipt_data.get("customer_phone"):
        lines.append(f"No. HP   : {receipt_data['customer_phone']}")
    lines.append(sep_single)

    items = receipt_data.get("items", [])
    for item in items:
        name = item.get("name", "Produk")
        qty = item.get("quantity", 1)
        price = int(float(item.get("unit_price", 0)))
        subtotal = int(float(item.get("subtotal", qty * price)))
        serial_number = item.get("serial_number")
        warranty = item.get("warranty_months", 0)

        lines.append(name)
        qty_price_str = f" {qty}x Rp {price:,}"
        subtotal_str = f"Rp {subtotal:,}"
        space = col_width - len(qty_price_str) - len(subtotal_str)
        lines.append(f"{qty_price_str}{' ' * max(1, space)}{subtotal_str}")

        if serial_number:
            w_text = f"Garansi {warranty} Bln" if warranty > 0 else "Non-Garansi"
            lines.append(f"  SN: {serial_number} ({w_text})")

    lines.append(sep_single)

    def summary_line(label: str, val: float):
        v_str = f"Rp {int(val):,}"
        sp = col_width - len(label) - len(v_str)
        return f"{label}{' ' * max(1, sp)}{v_str}"

    total_amount = float(receipt_data.get("total_amount", 0))
    cash_paid = float(receipt_data.get("cash_paid", total_amount))
    change_due = float(receipt_data.get("change_due", 0))
    method = receipt_data.get("payment_method", "CASH")

    lines.append(summary_line("TOTAL AKHIR", total_amount))
    lines.append(summary_line(f"Bayar ({method})", cash_paid))
    lines.append(summary_line("Kembalian", change_due))
    lines.append(sep_double)

    lines.append("Simpan struk ini sebagai BUKTI".center(col_width))
    lines.append("GARANSI RESMI AKI".center(col_width))
    lines.append("Klaim garansi wajib bawa fisik aki".center(col_width))
    lines.append(f"[* BARCODE: {receipt_data['invoice_number']} *]".center(col_width))
    lines.append(sep_single)

    return "\n".join(lines)
