"""
Privacy Filter — cek apakah window/tab aktif mengandung konten sensitif.
Jika iya, NAIRA TIDAK boleh nyeletuk/bereaksi secara proaktif.

Kategori yang diblokir:
- Login / autentikasi (password, sign in, OTP, 2FA)
- Perbankan & finansial (bank, transfer, rekening, kartu kredit)
- Halaman pribadi (email inbox, DM, settings akun)
- Halaman admin/dashboard sensitif

Cara kerja: cek window title string terhadap daftar keyword.
Tidak ada screenshot, tidak ada capture — hanya baca judul window.
"""
from __future__ import annotations
import re
from typing import Optional

# ── Keyword yang trigger privacy mode ────────────────────────────────────────
# Lowercase semua — matching case-insensitive
_PRIVACY_KEYWORDS: list[str] = [
    # Auth & login
    "login", "log in", "sign in", "signin", "masuk", "daftar",
    "password", "kata sandi", "sandi",
    "otp", "verifikasi", "verification", "two-factor", "2fa",
    "forgot password", "lupa password", "reset password",
    "register", "registrasi", "create account", "buat akun",
    "authentication", "authenticate",

    # Banking & financial
    "bank", "banking", "mobile banking", "internet banking",
    "transfer", "rekening", "tabungan", "saldo",
    "kartu kredit", "credit card", "debit",
    "atm", "mandiri", "bca", "bni", "bri", "cimb", "danamon",
    "gopay", "ovo", "dana", "shopeepay", "linkaja",
    "paypal", "stripe", "payment", "checkout", "pembayaran",
    "invoice", "tagihan", "billing",

    # Personal / private
    "inbox", "pesan masuk", "dm", "direct message",
    "settings", "pengaturan", "profil",
    "my account", "akun saya", "account settings",
    "privacy settings", "security", "keamanan",

    # Admin / sensitive pages
    "admin", "dashboard", "cpanel", "phpmyadmin",
    "secret", "confidential", "private",
    "ssh", "terminal", "cmd", "powershell",   # command line apps
    "wallet", "crypto", "metamask", "binance", "tokocrypto",
]

# ── Keyword yang TIDAK diblokir walau mirip ───────────────────────────────────
# (whitelist override — jika window title mengandung ini, tetap aman)
_SAFE_OVERRIDES: list[str] = [
    "youtube",       # youtube banking video = OK
    "wikipedia",
    "github.com",    # github.com domain in title = safe (but 'sign in' still blocks)
    "stackoverflow",
    "twitch.tv",
    "reddit.com",
]

# ── Regex compiled untuk performa ─────────────────────────────────────────────
_PRIVACY_PATTERN = re.compile(
    "|".join(re.escape(kw) for kw in _PRIVACY_KEYWORDS),
    re.IGNORECASE,
)
_SAFE_PATTERN = re.compile(
    "|".join(re.escape(kw) for kw in _SAFE_OVERRIDES),
    re.IGNORECASE,
)


def is_sensitive_context(
    window_title: Optional[str],
    process_name: Optional[str] = None,
) -> bool:
    """
    Return True jika konteks window dianggap sensitif/private.
    Kalau True → perception loop HARUS skip, tidak boleh nyeletuk.
    """
    if not window_title:
        return False

    title = window_title.strip()

    # Whitelist override dulu — kalau ada keyword aman, langsung False
    if _SAFE_PATTERN.search(title):
        return False

    # Cek apakah ada privacy keyword di title
    if _PRIVACY_PATTERN.search(title):
        return True

    # Cek process name tambahan (terminal, dll)
    if process_name:
        proc = process_name.lower()
        sensitive_procs = {"cmd.exe", "powershell.exe", "wt.exe", "windowsterminal.exe",
                           "putty.exe", "kitty.exe", "openssh.exe"}
        if proc in sensitive_procs:
            return True

    return False


def get_privacy_reason(window_title: Optional[str], process_name: Optional[str] = None) -> str:
    """Kembalikan alasan kenapa window dianggap sensitif (untuk logging)."""
    if not window_title:
        return ""
    match = _PRIVACY_PATTERN.search(window_title)
    if match:
        return f"keyword '{match.group()}' di window title"
    if process_name and process_name.lower() in {"cmd.exe", "powershell.exe", "wt.exe"}:
        return f"process sensitif: {process_name}"
    return ""
