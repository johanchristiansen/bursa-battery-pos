"""
Modul Autentikasi & Otorisasi (RBAC) Bursa Battery POS.
- Password hashing menggunakan PBKDF2-HMAC-SHA256 (stdlib Python, tanpa dependency tambahan).
- Session token disimpan di tabel PostgreSQL `user_sessions` agar mendukung logout instan & pencabutan akses.
- Mendukung 2 role utama: 'ADMIN' (Pemilik/Kepala Toko) dan 'KASIR' (Staff Kasir).
"""

import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional, List
from fastapi import Depends, HTTPException, Request, status
from psycopg2.extras import RealDictCursor
from backend.database import get_db_conn

PBKDF2_ITERATIONS = 120_000
SESSION_TTL_HOURS = 16
VALID_ROLES = {"ADMIN", "KASIR"}


def hash_password(plain_password: str) -> str:
    """Menghasilkan hash password aman dengan random salt menggunakan PBKDF2-HMAC-SHA256."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(plain_password: str, stored_hash: str) -> bool:
    """Memverifikasi password dengan perbandingan constant-time."""
    try:
        algo, iter_str, salt_hex, hash_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def ensure_default_users() -> None:
    """Memastikan minimal akun default 'admin' dan 'kasir1' tersedia jika tabel users masih kosong."""
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT COUNT(id) AS cnt FROM users;")
            if int(cur.fetchone()["cnt"]) > 0:
                return

            admin_pwd = os.getenv("DEFAULT_ADMIN_PASSWORD", "admin123")
            kasir_pwd = os.getenv("DEFAULT_KASIR_PASSWORD", "kasir123")
            defaults = [
                ("admin", "Admin Bursa Battery", "ADMIN", admin_pwd),
                ("kasir1", "Kasir 1", "KASIR", kasir_pwd),
            ]
            for uname, fname, role, pwd in defaults:
                cur.execute("""
                    INSERT INTO users (username, full_name, role, password_hash, is_active)
                    VALUES (%s, %s, %s, %s, TRUE)
                    ON CONFLICT (username) DO NOTHING;
                """, (uname, fname, role, hash_password(pwd)))
            conn.commit()


def authenticate_user(username: str, password: str) -> Dict[str, Any]:
    """Memverifikasi kredensial login dan membuat session token baru."""
    uname = username.strip().lower()
    if not uname or not password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Username dan password wajib diisi."
        )

    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT id, username, full_name, role, password_hash, is_active
                FROM users
                WHERE LOWER(username) = %s;
            """, (uname,))
            user = cur.fetchone()

            if not user or not verify_password(password, user["password_hash"]):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Username atau password salah."
                )

            if not user["is_active"]:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Akun Anda sedang dinonaktifkan. Hubungi Admin toko."
                )

            # Bersihkan sesi kadaluarsa milik user ini
            cur.execute("DELETE FROM user_sessions WHERE user_id = %s AND expires_at < CURRENT_TIMESTAMP;", (user["id"],))

            token = secrets.token_urlsafe(32)
            expires_at = datetime.now(timezone.utc) + timedelta(hours=SESSION_TTL_HOURS)
            cur.execute("""
                INSERT INTO user_sessions (token, user_id, expires_at)
                VALUES (%s, %s, %s);
            """, (token, user["id"], expires_at))
            conn.commit()

            return {
                "token": token,
                "expires_at": expires_at,
                "user": {
                    "id": user["id"],
                    "username": user["username"],
                    "full_name": user["full_name"],
                    "role": user["role"],
                    "is_active": user["is_active"]
                }
            }


def revoke_session(token: str) -> None:
    """Menghapus sesi login (Logout)."""
    if not token:
        return
    with get_db_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_sessions WHERE token = %s;", (token,))
            conn.commit()


def _extract_token(request: Request) -> Optional[str]:
    """Mengambil token dari header Authorization: Bearer <token> atau query ?token=... (untuk download CSV)."""
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer "):
        tok = auth_header[7:].strip()
        if tok:
            return tok
    q_token = request.query_params.get("token")
    if q_token and q_token.strip():
        return q_token.strip()
    return None


def get_current_user(request: Request) -> Dict[str, Any]:
    """Dependency FastAPI: memastikan request memiliki sesi login aktif yang valid."""
    token = _extract_token(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Silakan login terlebih dahulu untuk mengakses fitur ini."
        )

    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT u.id, u.username, u.full_name, u.role, u.is_active, s.expires_at
                FROM user_sessions s
                JOIN users u ON s.user_id = u.id
                WHERE s.token = %s;
            """, (token,))
            row = cur.fetchone()

            if not row:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Sesi login tidak valid atau telah keluar. Silakan login kembali."
                )

            now_utc = datetime.now(timezone.utc)
            exp = row["expires_at"]
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)

            if exp < now_utc:
                cur.execute("DELETE FROM user_sessions WHERE token = %s;", (token,))
                conn.commit()
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Sesi login sudah berakhir. Silakan login kembali."
                )

            if not row["is_active"]:
                cur.execute("DELETE FROM user_sessions WHERE user_id = %s;", (row["id"],))
                conn.commit()
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Akun Anda telah dinonaktifkan oleh Admin."
                )

            return {
                "id": row["id"],
                "username": row["username"],
                "full_name": row["full_name"],
                "role": row["role"],
                "is_active": row["is_active"],
                "token": token
            }


def require_admin(current_user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Dependency FastAPI: membatasi akses hanya untuk role ADMIN."""
    if current_user["role"] != "ADMIN":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Akses ditolak. Fitur ini khusus untuk akun ADMIN."
        )
    return current_user


# --- LAYANAN CRUD MANAJEMEN PENGGUNA (KHUSUS ADMIN) ---

def list_users_service() -> List[Dict[str, Any]]:
    with get_db_conn() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT id, username, full_name, role, is_active, created_at, updated_at
                FROM users
                ORDER BY CASE WHEN role = 'ADMIN' THEN 0 ELSE 1 END, id ASC;
            """)
            return cur.fetchall()


def create_user_service(username: str, full_name: str, role: str, password: str) -> Dict[str, Any]:
    uname = username.strip().lower()
    fname = full_name.strip()
    role_clean = role.strip().upper()

    if len(uname) < 3 or " " in uname:
        raise HTTPException(status_code=400, detail="Username minimal 3 karakter dan tanpa spasi.")
    if len(fname) < 2:
        raise HTTPException(status_code=400, detail="Nama lengkap minimal 2 karakter.")
    if role_clean not in VALID_ROLES:
        raise HTTPException(status_code=400, detail="Role harus 'ADMIN' atau 'KASIR'.")
    if len(password) < 4:
        raise HTTPException(status_code=400, detail="Password minimal 4 karakter.")

    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            cur.execute("SELECT id FROM users WHERE LOWER(username) = %s;", (uname,))
            if cur.fetchone():
                raise HTTPException(status_code=400, detail=f"Username '{uname}' sudah digunakan.")

            cur.execute("""
                INSERT INTO users (username, full_name, role, password_hash, is_active)
                VALUES (%s, %s, %s, %s, TRUE)
                RETURNING id, username, full_name, role, is_active, created_at, updated_at;
            """, (uname, fname, role_clean, hash_password(password)))
            new_user = cur.fetchone()
            conn.commit()
            return new_user
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def update_user_service(
    target_user_id: int,
    acting_admin_id: int,
    full_name: Optional[str] = None,
    role: Optional[str] = None,
    password: Optional[str] = None,
    is_active: Optional[bool] = None
) -> Dict[str, Any]:
    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            cur.execute("SELECT id, username, full_name, role, is_active FROM users WHERE id = %s FOR UPDATE;", (target_user_id,))
            target = cur.fetchone()
            if not target:
                raise HTTPException(status_code=404, detail="Akun pengguna tidak ditemukan.")

            # Cegah Admin menonaktifkan atau menurunkan role dirinya sendiri
            if target_user_id == acting_admin_id:
                if is_active is False:
                    raise HTTPException(status_code=400, detail="Tidak dapat menonaktifkan akun Anda sendiri.")
                if role is not None and role.strip().upper() != "ADMIN":
                    raise HTTPException(status_code=400, detail="Tidak dapat mengubah role akun Anda sendiri menjadi KASIR.")

            updates = []
            params = []

            if full_name is not None:
                fname = full_name.strip()
                if len(fname) < 2:
                    raise HTTPException(status_code=400, detail="Nama lengkap minimal 2 karakter.")
                updates.append("full_name = %s")
                params.append(fname)

            if role is not None:
                role_clean = role.strip().upper()
                if role_clean not in VALID_ROLES:
                    raise HTTPException(status_code=400, detail="Role harus 'ADMIN' atau 'KASIR'.")
                updates.append("role = %s")
                params.append(role_clean)

            if password is not None and password != "":
                if len(password) < 4:
                    raise HTTPException(status_code=400, detail="Password baru minimal 4 karakter.")
                updates.append("password_hash = %s")
                params.append(hash_password(password))

            if is_active is not None:
                updates.append("is_active = %s")
                params.append(is_active)

            if not updates:
                raise HTTPException(status_code=400, detail="Tidak ada perubahan data pengguna.")

            updates.append("updated_at = CURRENT_TIMESTAMP")
            params.append(target_user_id)

            cur.execute(
                f"UPDATE users SET {', '.join(updates)} WHERE id = %s "
                f"RETURNING id, username, full_name, role, is_active, created_at, updated_at;",
                params
            )
            updated = cur.fetchone()

            # Jika akun dinonaktifkan atau password diganti, cabut seluruh sesi aktif user tersebut
            if is_active is False or (password is not None and password != ""):
                cur.execute("DELETE FROM user_sessions WHERE user_id = %s;", (target_user_id,))

            conn.commit()
            return updated
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()


def delete_user_service(target_user_id: int, acting_admin_id: int) -> Dict[str, Any]:
    if target_user_id == acting_admin_id:
        raise HTTPException(status_code=400, detail="Tidak dapat menghapus akun yang sedang Anda gunakan.")

    with get_db_conn() as conn:
        cur = conn.cursor(cursor_factory=RealDictCursor)
        try:
            cur.execute("SELECT id, username, role FROM users WHERE id = %s;", (target_user_id,))
            target = cur.fetchone()
            if not target:
                raise HTTPException(status_code=404, detail="Akun pengguna tidak ditemukan.")

            if target["role"] == "ADMIN":
                cur.execute("SELECT COUNT(id) AS cnt FROM users WHERE role = 'ADMIN' AND is_active = TRUE AND id <> %s;", (target_user_id,))
                if int(cur.fetchone()["cnt"]) == 0:
                    raise HTTPException(status_code=400, detail="Minimal harus tersisa satu akun ADMIN aktif.")

            cur.execute("DELETE FROM users WHERE id = %s;", (target_user_id,))
            conn.commit()
            return {"status": "success", "message": f"Akun '{target['username']}' berhasil dihapus."}
        except Exception:
            conn.rollback()
            raise
        finally:
            cur.close()

