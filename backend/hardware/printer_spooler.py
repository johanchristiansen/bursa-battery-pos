"""
Spooler Printer Hardware untuk Bursa Battery POS.
Mendukung:
1. Windows RAW Spooler (win32print) untuk printer thermal USB tanpa dialog OS.
2. Network LAN / WiFi Printer (Socket Raw Port 9100).
3. Virtual / Preview Mode jika printer fisik belum terpasang.
"""

import os
import socket
from typing import List, Dict, Any, Optional

try:
    import win32print
    WIN32PRINT_AVAILABLE = True
except ImportError:
    WIN32PRINT_AVAILABLE = False


def list_system_printers() -> List[Dict[str, Any]]:
    """Mendapatkan daftar printer yang terinstal pada sistem operasi Windows."""
    if not WIN32PRINT_AVAILABLE:
        return [{"name": "VIRTUAL_PREVIEW", "is_default": True, "type": "Virtual"}]

    printers = []
    default_printer = None
    try:
        default_printer = win32print.GetDefaultPrinter()
    except Exception:
        pass

    try:
        enum_flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
        for p_info in win32print.EnumPrinters(enum_flags):
            p_name = p_info[2]
            printers.append({
                "name": p_name,
                "is_default": (p_name == default_printer),
                "type": "Windows Spooler"
            })
    except Exception as e:
        print(f"[ERROR] Gagal memuat daftar printer Windows: {e}")

    # Selalu sertakan opsi Virtual Preview untuk simulasi
    printers.append({
        "name": "VIRTUAL_PREVIEW",
        "is_default": (len(printers) == 0),
        "type": "Virtual Screen Preview"
    })
    return printers


def print_to_windows_printer(printer_name: str, raw_bytes: bytes, doc_name: str = "Bursa Battery Nota") -> Dict[str, Any]:
    """Mengirim byte mentah ESC/POS langsung ke Windows Print Spooler (RAW Datatype)."""
    if not WIN32PRINT_AVAILABLE:
        raise RuntimeError("Modul win32print tidak tersedia di lingkungan ini.")

    h_printer = win32print.OpenPrinter(printer_name)
    try:
        h_job = win32print.StartDocPrinter(h_printer, 1, (doc_name, None, "RAW"))
        win32print.StartPagePrinter(h_printer)
        win32print.WritePrinter(h_printer, raw_bytes)
        win32print.EndPagePrinter(h_printer)
        win32print.EndDocPrinter(h_printer)
        return {
            "status": "success",
            "message": f"Struk berhasil dikirim ke printer '{printer_name}'",
            "job_id": h_job,
            "bytes_sent": len(raw_bytes)
        }
    finally:
        win32print.ClosePrinter(h_printer)


def print_to_network_printer(ip_address: str, raw_bytes: bytes, port: int = 9100, timeout: int = 5) -> Dict[str, Any]:
    """Mengirim byte mentah ESC/POS melalui koneksi socket TCP LAN / WiFi (Port default 9100)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((ip_address, port))
        sock.sendall(raw_bytes)
        return {
            "status": "success",
            "message": f"Struk berhasil dikirim ke printer jaringan ({ip_address}:{port})",
            "bytes_sent": len(raw_bytes)
        }
    except Exception as e:
        raise RuntimeError(f"Gagal mengirim ke printer jaringan {ip_address}:{port} - {e}")
    finally:
        sock.close()


def dispatch_print_job(
    raw_bytes: bytes,
    target_printer: Optional[str] = None,
    network_ip: Optional[str] = None,
    save_preview_path: Optional[str] = None
) -> Dict[str, Any]:
    """
    Dispatcher utama pencetakan:
    - Jika network_ip diberikan: kirim via LAN.
    - Jika target_printer adalah nama printer Windows nyata: kirim via Windows Spooler RAW.
    - Jika target_printer adalah 'VIRTUAL_PREVIEW' atau target kosong/gagal: simpan ke file binary .bin.
    """
    # 1. Simpan salinan binary ke file jika diminta
    if save_preview_path:
        os.makedirs(os.path.dirname(os.path.abspath(save_preview_path)), exist_ok=True)
        with open(save_preview_path, "wb") as f:
            f.write(raw_bytes)

    # 2. Prioritas Network LAN
    if network_ip and network_ip.strip():
        try:
            return print_to_network_printer(network_ip.strip(), raw_bytes)
        except Exception as e:
            return {
                "status": "warning",
                "message": f"Printer jaringan '{network_ip.strip()}' tidak dapat diakses ({e}). Struk dialihkan ke Virtual Preview.",
                "bytes_sent": len(raw_bytes),
                "is_virtual": True
            }

    # 3. Windows Spooler jika printer dipilih dan bukan virtual
    if target_printer and target_printer != "VIRTUAL_PREVIEW":
        try:
            return print_to_windows_printer(target_printer, raw_bytes)
        except Exception as e:
            # Jika printer fisik offline atau error, fallback ke mode virtual agar transaksi tidak macet
            return {
                "status": "warning",
                "message": f"Printer '{target_printer}' tidak dapat diakses ({e}). Struk dialihkan ke Virtual Preview.",
                "bytes_sent": len(raw_bytes),
                "is_virtual": True
            }

    # 4. Mode Virtual Preview
    return {
        "status": "success",
        "message": "Struk kasir siap dicetak (Mode Virtual Preview).",
        "bytes_sent": len(raw_bytes),
        "is_virtual": True
    }
