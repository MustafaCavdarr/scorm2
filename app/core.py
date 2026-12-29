"""Lisans mantığı: doğrulama, koltuk sayımı, video listesi, yardımcılar."""
import calendar
import csv
import datetime as dt
import io
import json
import os
import re
import secrets
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Firma, Kullanim, Kurs, Lisans, Olay, TanimsizAlan, simdi

ILETISIM = os.getenv("ILETISIM", "info@yodea.com.tr")
UYARI_GUN = int(os.getenv("UYARI_GUN", "30"))
ORAN = float(os.getenv("TAMAMLANMA_ORANI", "0.9"))
OTO_GEC = os.getenv("OTOMATIK_GEC", "mp4")
# Tanınmayan alan adında öğrenciden lisans kodu istensin mi? Varsayılan hayır: öğrenci teknik bir ekran görmez.
KOD_GIRISI = os.getenv("KOD_GIRISI", "0") == "1"
# Birçok müşterinin paylaştığı ortak LMS/içerik alan adları (virgülle; * joker). Buralar otomatik bağlanmaz.
PAYLASILAN = [x.strip().lower() for x in os.getenv("PAYLASILAN_ALANLAR", "").split(",") if x.strip()]
TZ = ZoneInfo("Europe/Istanbul")
HASH_RE = re.compile(r"^[0-9a-f]{16,64}$")


def bugun() -> dt.date:
    """Süre kontrolü sunucu saatine (Türkiye) göre yapılır, istemci saatine değil."""
    return dt.datetime.now(TZ).date()


def anahtar_uret() -> str:
    return "YDA-" + secrets.token_urlsafe(15)


def slug(metin: str) -> str:
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    metin = metin.translate(tr).lower()
    return re.sub(r"[^a-z0-9]+", "-", metin).strip("-") or "kurs"


def ay_ekle(tarih: dt.date, ay: int) -> dt.date:
    toplam = tarih.month - 1 + ay
    yil, ayi = tarih.year + toplam // 12, toplam % 12 + 1
    gun = min(tarih.day, calendar.monthrange(yil, ayi)[1])
    return dt.date(yil, ayi, gun)


def olay(db: Session, firma_id, lisans_id, metin: str, kim: str | None = None):
    db.add(Olay(firma_id=firma_id, lisans_id=lisans_id, metin=metin, kullanici=kim))


# ---------------------------------------------------------------- video listesi

def link_sinifla(url: str):
    """(tip, gömme adresi, drive_mi)"""
    u = url.strip()
    m = (re.search(r"drive\.google\.com/file/d/([\w-]{10,})", u)
         or re.search(r"drive\.google\.com/(?:open|uc)\?(?:[^#]*&)?id=([\w-]{10,})", u))
    if m:
        return "iframe", f"https://drive.google.com/file/d/{m.group(1)}/preview", True
    m = re.search(r"(?:youtube\.com/watch\?v=|youtu\.be/)([\w-]{6,})", u)
    if m:
        return "iframe", f"https://www.youtube.com/embed/{m.group(1)}", False
    m = re.search(r"vimeo\.com/(?:video/)?(\d+)", u)
    if m:
        return "iframe", f"https://player.vimeo.com/video/{m.group(1)}", False
    if re.search(r"\.(mp4|webm|m4v)(\?.*)?$", u, re.I):
        return "video", u, False
    if u.startswith("http"):
        return "iframe", u, False
    return None, u, False


def video_url_imzala(url: str, tip: str) -> str:
    """KANCA: Süreli imzalı adres (Bunny/Cloudflare/S3) kullanacaksanız burada üretin.
    Şimdilik adres olduğu gibi döner. Drive bağlantıları süreli yapılamaz."""
    return url


def sure_dk_oku(deger) -> float:
    try:
        return float(str(deger).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def video_listesi(kurs: Kurs) -> list[dict]:
    cikti = []
    for v in json.loads(kurs.videolar_json or "[]"):
        tip, url, drive = link_sinifla(v.get("link", ""))
        if tip is None:
            continue
        dk = sure_dk_oku(v.get("sure_dk"))
        cikti.append({
            "baslik": v.get("baslik", ""), "tip": tip, "url": video_url_imzala(url, tip),
            "drive": drive, "egitmen": v.get("egitmen", ""), "aciklama": v.get("aciklama", ""),
            "minSn": int(round(dk * 60 * ORAN)) if dk > 0 else 60,
            "tamSn": int(round(dk * 60)) if dk > 0 else 0,
        })
    return cikti


# CSV (scorm_uretici.py ile aynı sütunlar) ve metin kutusu biçimi ------------------

SUTUN_ESLEME = {
    "baslik": ["baslik", "başlık", "title", "egitim", "eğitim", "video"],
    "link": ["link", "url", "drive_url", "drive", "baglanti", "bağlantı", "video_url"],
    "egitmen": ["egitmen", "eğitmen", "instructor"],
    "sure_dk": ["sure_dk", "süre_dk", "sure", "süre", "duration_min", "dakika"],
    "aciklama": ["aciklama", "açıklama", "description", "ozet", "özet"],
    "kurs": ["kurs", "kurs_adi", "kurs_adı", "course", "paket"],
}


def csv_oku(icerik: bytes):
    """CSV'den (kurs_adi, [video, ...]) listesi döner; ilk kursun videoları alınır."""
    metin = icerik.decode("utf-8-sig")
    satirlar = metin.splitlines()
    if not satirlar:
        raise ValueError("Dosya boş.")
    try:
        lehce = csv.Sniffer().sniff(satirlar[0], delimiters=",;\t")
    except csv.Error:
        lehce = csv.excel
    okuyucu = csv.DictReader(io.StringIO(metin), dialect=lehce)
    kol = {}
    for anahtar, takma in SUTUN_ESLEME.items():
        for baslik in okuyucu.fieldnames or []:
            if baslik.strip().lower().replace(" ", "_") in takma:
                kol[anahtar] = baslik
                break
    if "baslik" not in kol or "link" not in kol:
        raise ValueError("CSV'de 'baslik' ve 'link' sütunları olmalı.")
    videolar, kurs_adi = [], ""
    for r in okuyucu:
        al = lambda k: (r.get(kol[k], "") or "").strip() if k in kol else ""
        if not al("baslik") and not al("link"):
            continue
        kurs_adi = kurs_adi or al("kurs")
        videolar.append({"baslik": al("baslik"), "link": al("link"), "egitmen": al("egitmen"),
                         "sure_dk": al("sure_dk"), "aciklama": al("aciklama")})
    return kurs_adi, videolar


def videolari_metne(videolar: list[dict]) -> str:
    return "\n".join(" | ".join([v.get("baslik", ""), v.get("link", ""), str(v.get("sure_dk", "")),
                                 v.get("egitmen", ""), v.get("aciklama", "")]) for v in videolar)


def metinden_videolar(metin: str) -> list[dict]:
    """Her satır: baslik | link | sure_dk | egitmen | aciklama"""
    cikti = []
    for satir in metin.splitlines():
        if not satir.strip():
            continue
        p = [x.strip() for x in satir.split("|")] + [""] * 5
        cikti.append({"baslik": p[0], "link": p[1], "sure_dk": p[2], "egitmen": p[3], "aciklama": p[4]})
    return cikti


# ---------------------------------------------------------------- lisans durumu

def lisans_durumu(l: Lisans, gun: dt.date | None = None):
    """Panel rozeti için: (etiket, css_sinifi, kalan_gun)"""
    gun = gun or bugun()
    kalan = (l.bitis - gun).days
    if not l.aktif:
        return "Devre dışı", "gri", kalan
    if gun < l.baslangic:
        return "Başlamadı", "mavi", kalan
    if kalan < 0:
        return "Süresi doldu", "kirmizi", kalan
    if kalan <= UYARI_GUN:
        return f"{kalan} gün kaldı", "turuncu", kalan
    return "Aktif", "yesil", kalan


def uyari_listesi(db: Session, kullanim: bool = True) -> list[dict]:
    """Süresi dolmuş veya UYARI_GUN günden az kalmış lisanslar (yalnızca etkin firma ve etkin lisanslar).
    En acil olan (süresi en önce dolan/dolmuş) başta."""
    gun = bugun()
    satirlar = []
    for l in db.scalars(select(Lisans).where(Lisans.aktif.is_(True))).all():
        if not l.firma.aktif or gun < l.baslangic:
            continue
        etiket, sinif, kalan = lisans_durumu(l, gun)
        if kalan > UYARI_GUN:
            continue
        satirlar.append({"l": l, "f": l.firma, "k": l.kurs, "kalan": kalan, "etiket": etiket, "sinif": sinif,
                         "kullanilan": kullanilan(db, l.id) if kullanim else None})
    satirlar.sort(key=lambda x: (x["kalan"], x["f"].ad, x["k"].ad))
    return satirlar


def kullanilan(db: Session, lisans_id: int) -> int:
    return db.scalar(select(func.count(Kullanim.id)).where(Kullanim.lisans_id == lisans_id)) or 0


# ---------------------------------------------------------------- doğrulama

# ---------------------------------------------------------------- LMS alan adı eşleme (genel paket)

ALAN_RE = re.compile(r"^(\*\.)?([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z0-9-]+$|^localhost$")


def host_al(origin: str) -> str:
    """Tarayıcının gönderdiği Origin başlığından alan adı (küçük harf, portsuz). Yoksa ''.
    Origin başlığını tarayıcı içindeki kod değiştiremez; bu yüzden paketin gerçekten nerede açıldığını gösterir."""
    if not origin or origin.strip().lower() == "null":
        return ""
    m = re.match(r"^[a-z][a-z0-9+.-]*://([^/:?#]+)", origin.strip().lower())
    return m.group(1) if m else ""


def alan_eslesir(desen: str, host: str) -> bool:
    """'lms.ornek.com' tam eşleşir; '*.ornek.com' hem ornek.com'u hem tüm alt alan adlarını kapsar."""
    if desen.startswith("*."):
        taban = desen[2:]
        return host == taban or host.endswith("." + taban)
    return host == desen


def alanlari_oku(metin: str) -> list[str]:
    return [x for x in (metin or "").split(",") if x]


def alanlari_ayikla(metin: str) -> list[str]:
    """Panelden gelen serbest metni (virgül/boşluk/satır ayrımlı, https:// ve yol/port olabilir) temiz listeye çevirir."""
    cikti: list[str] = []
    for parca in re.split(r"[,\s;]+", (metin or "").strip().lower()):
        if not parca:
            continue
        parca = re.sub(r"^[a-z][a-z0-9+.-]*://", "", parca).split("/")[0].split(":")[0]
        if not ALAN_RE.match(parca):
            raise ValueError(f"Geçersiz alan adı: {parca}")
        if parca not in cikti:
            cikti.append(parca)
    return cikti


def firma_coz(db: Session, anahtar: str, origin: str):
    """Firmayı anahtardan (anahtarlı paket / elle girilen kod) ya da paketin açıldığı alan adından bulur."""
    if anahtar:
        return db.scalar(select(Firma).where(Firma.anahtar == anahtar))
    host = host_al(origin)
    if host:
        for f in db.scalars(select(Firma).where(Firma.alan_adlari != "", Firma.alan_dogrulama.is_(True))):
            if any(alan_eslesir(d, host) for d in alanlari_oku(f.alan_adlari)):
                return f
    return None


def otomatik_bagla(db: Session, origin: str, kurs_kod: str):
    """Aktivasyon penceresi açık TEK firma varsa (ve bu kurs için lisansı varsa) ilk tanınmayan alan adını ona bağlar.
    Birden fazla aday varsa belirsiz olduğundan bağlanmaz. Bağlanınca pencere kapanır."""
    host = host_al(origin)
    if not host or any(alan_eslesir(d, host) for d in PAYLASILAN):
        return None
    kurs = db.scalar(select(Kurs).where(Kurs.kod == kurs_kod))
    if not kurs or not kurs.aktif:
        return None
    adaylar = db.scalars(
        select(Firma).join(Lisans, Lisans.firma_id == Firma.id)
        .where(Firma.aktif.is_(True), Firma.alan_dogrulama.is_(True), Firma.aktivasyon_bitis.is_not(None),
               Firma.aktivasyon_bitis > simdi(),
               Lisans.kurs_id == kurs.id).distinct()).all()
    if len(adaylar) != 1:
        return None
    f = adaylar[0]
    mevcut = alanlari_oku(f.alan_adlari)
    if host not in mevcut:
        f.alan_adlari = ",".join(mevcut + [host])
    f.aktivasyon_bitis = None
    satir = db.scalar(select(TanimsizAlan).where(TanimsizAlan.alan == host))
    if satir:
        db.delete(satir)
    olay(db, f.id, None, f"LMS alan adı ilk kullanımda otomatik bağlandı: {host} (kurs: {kurs.ad}). "
                         f"Yanlışsa firma sayfasındaki 'LMS alan adları' kutusundan kaldırın.", "sistem")
    db.commit()
    return f


def tanimsiz_kaydet(db: Session, host: str, kurs_kod: str):
    if not host:
        return
    satir = db.scalar(select(TanimsizAlan).where(TanimsizAlan.alan == host))
    if satir:
        satir.son, satir.sayi, satir.kurs_kodu = simdi(), satir.sayi + 1, kurs_kod[:100]
    elif (db.scalar(select(func.count(TanimsizAlan.id))) or 0) < 500:  # tablo şişirilmesin
        db.add(TanimsizAlan(alan=host[:255], kurs_kodu=kurs_kod[:100]))
    db.commit()


def _hata(durum: str, baslik: str, mesaj: str) -> dict:
    return {"durum": durum, "baslik": baslik, "mesaj": mesaj}


def dogrula(db: Session, anahtar: str, kurs_kod: str, ogrenci: str, kaynak: str, origin: str = "") -> dict:
    """Paketin her açılışta çağırdığı karar noktası. Panelde yapılan değişiklikler
    anında burada etkili olur; pakette hiçbir şey değişmez."""
    ic = f"Lütfen {ILETISIM} ile iletişime geçin."
    firma = firma_coz(db, anahtar, origin)
    if not firma and not anahtar:
        firma = otomatik_bagla(db, origin, kurs_kod)  # aktivasyon penceresi açık tek firma varsa ona bağlanır
    if not firma:
        if anahtar:
            return _hata("gecersiz", "Lisans anahtarı geçersiz",
                         f"Bu eğitim paketinin lisans bilgisi tanınmıyor. {ic}")
        # Genel paket, firmaya bağlı olmayan bir alan adından açıldı: panelde atanabilsin diye kaydet.
        tanimsiz_kaydet(db, host_al(origin), kurs_kod)
        if KOD_GIRISI:
            r = _hata("tanimsiz_alan", "Lisans kodu gerekli",
                      f"Bu eğitim, kullandığınız sistemle henüz ilişkilendirilmemiş. Firmanızın lisans kodunu girin "
                      f"veya {ic.lower().replace('lütfen ', '')}")
        else:
            r = _hata("tanimsiz_alan", "Eğitim henüz etkinleştirilmedi",
                      f"Bu eğitim kullandığınız sistem için henüz etkinleştirilmemiş. Lütfen birkaç dakika sonra tekrar "
                      f"deneyin; sorun sürerse {ILETISIM} ile iletişime geçin.")
        r["kodIste"] = KOD_GIRISI
        return r
    if not firma.aktif:
        return _hata("iptal", "Lisans devre dışı", f"Bu firmanın lisansı devre dışı bırakılmıştır. {ic}")
    kurs = db.scalar(select(Kurs).where(Kurs.kod == kurs_kod))
    if not kurs or not kurs.aktif:
        return _hata("gecersiz", "Eğitim bulunamadı", f"Bu eğitim şu anda yayında değil. {ic}")
    lisans = db.scalar(select(Lisans).where(Lisans.firma_id == firma.id, Lisans.kurs_id == kurs.id)
                       .with_for_update())
    if not lisans:
        return _hata("lisans_yok", "Bu eğitim için lisans bulunamadı",
                     f"Firmanız için bu eğitime ait bir lisans tanımlı değil. {ic}")
    if not lisans.aktif:
        return _hata("iptal", "Lisans devre dışı", f"Bu eğitimin lisansı devre dışı bırakılmıştır. {ic}")
    gun = bugun()
    if gun < lisans.baslangic:
        return _hata("baslamadi", "Lisans henüz başlamadı",
                     f"Lisansınız {lisans.baslangic.strftime('%d.%m.%Y')} tarihinde başlayacak.")
    if gun > lisans.bitis:
        return _hata("suresi_doldu", "Lisans süreniz dolmuştur",
                     f"Eğitime devam edebilmek için lisans yenilemesi yapılmalıdır. {ic}")

    # Koltuk: aynı öğrenci tekrar girerse yeni koltuk harcamaz.
    var = db.scalar(select(Kullanim).where(Kullanim.lisans_id == lisans.id, Kullanim.ogrenci_hash == ogrenci))
    if var:
        var.son_giris = simdi()
        var.giris_sayisi += 1
    else:
        if kullanilan(db, lisans.id) >= lisans.adet:
            return _hata("adet_asildi", "Lisans kullanıcı sayısına ulaşıldı",
                         f"Bu eğitim için tanımlı kullanıcı sayısı ({lisans.adet}) dolmuştur. "
                         f"Ek lisans için {ILETISIM} ile iletişime geçin.")
        db.add(Kullanim(lisans_id=lisans.id, ogrenci_hash=ogrenci, kaynak=kaynak))
    db.commit()
    return {"durum": "ok", "bitis": lisans.bitis.isoformat(), "kalanGun": (lisans.bitis - gun).days,
            "videolar": video_listesi(kurs), "oran": ORAN, "otoGec": OTO_GEC}
