"""Parola özetleme, roller ve izinler."""
import base64
import hashlib
import hmac
import os
import secrets

N, R, P = 2 ** 14, 8, 1  # scrypt maliyeti (~16 MB bellek)


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def parola_hashle(parola: str) -> str:
    tuz = os.urandom(16)
    h = hashlib.scrypt(parola.encode(), salt=tuz, n=N, r=R, p=P, dklen=32)
    return f"scrypt${N}${R}${P}${_b64(tuz)}${_b64(h)}"


def parola_dogrula(parola: str, kayit: str) -> bool:
    try:
        _, n, r, p, tuz, h = kayit.split("$")
        beklenen = base64.b64decode(h)
        denenen = hashlib.scrypt(parola.encode(), salt=base64.b64decode(tuz), n=int(n), r=int(r), p=int(p),
                                 dklen=len(beklenen))
        return hmac.compare_digest(denenen, beklenen)
    except Exception:
        return False


DUMMY_HASH = parola_hashle("kullanici-yoksa-sure-farki-olmasin")  # bilinmeyen kullanıcıda da aynı süre harcansın

ZAYIF = {"1234567890", "12345678901", "password12", "parola1234", "qwertyuiop", "1q2w3e4r5t"}


def parola_politikasi(parola: str, kullanici: str = "") -> str | None:
    """Sorun varsa Türkçe mesaj, yoksa None."""
    if len(parola) < 10:
        return "Parola en az 10 karakter olmalı."
    if kullanici and kullanici.lower() in parola.lower():
        return "Parola kullanıcı adını içermemeli."
    if parola.lower() in ZAYIF or len(set(parola)) < 5:
        return "Parola çok kolay tahmin ediliyor, daha güçlü bir parola seçin."
    return None


def gecici_parola(kullanici: str = "") -> str:
    while True:
        p = secrets.token_urlsafe(9)
        if parola_politikasi(p, kullanici) is None:
            return p


# --------------------------------------------------------------- roller ve izinler
ROLLER = {"admin": "Admin", "yonetici": "Yönetici"}

IZINLER = {
    "firma_yaz": {"admin", "yonetici"},        # firma ekleme/düzenleme/devre dışı bırakma
    "lisans_yaz": {"admin", "yonetici"},       # lisans ekleme, süre/adet değiştirme, yenileme, koltuk bırakma
    "paket_uret": {"admin", "yonetici"},       # firma için SCORM paketi indirme
    "kurs_yaz": {"admin"},                     # kurs ekleme, video listesini değiştirme (tüm müşterileri etkiler)
    "anahtar_yenile": {"admin"},               # firma lisans anahtarını yenileme (eski paketleri bozar)
    "kullanici_yonet": {"admin"},              # panel kullanıcıları, etkinlik günlüğü
}

ROL_ACIKLAMA = {
    "admin": "Her şey: kullanıcı yönetimi, kurs ve video listesi, anahtar yenileme, etkinlik günlüğü; "
             "ayrıca yöneticinin yapabildiği her şey.",
    "yonetici": "Firma ve lisans işlemleri (ekleme, süre uzatma, adet değiştirme, koltuk bırakma). "
                "Kursları yalnızca görüntüler.",
}


def izinli(rol: str, eylem: str) -> bool:
    return rol in IZINLER.get(eylem, set())
