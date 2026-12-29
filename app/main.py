"""Yodea lisans sunucusu: paketlerin çağırdığı API + yönetim paneli."""
import datetime as dt
import io
import json
import zipfile
import os
import re
import secrets
import time
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from . import core
from .auth import (DUMMY_HASH, IZINLER, ROL_ACIKLAMA, ROLLER, gecici_parola, izinli, parola_dogrula,
                   parola_hashle, parola_politikasi)
from .paket import paket_uret
from .db import (Firma, Kullanim, Kurs, Lisans, Olay, PanelKullanici, SessionLocal, TanimsizAlan, simdi,
                 tablolari_olustur)

BASE = Path(__file__).parent
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")          # paketlere yazılacak sunucu adresi
PAKET_TOLERANS = int(os.getenv("PAKET_TOLERANS_SAAT", "72"))  # sunucuya ulaşılamazsa geçerli sayılacak süre
LOGO = BASE / "static" / "yodea_logo.png"
SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY ortam değişkeni tanımlanmalı (.env.example'a bakın).")

app = FastAPI(title="Yodea Lisans Sunucusu", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, max_age=8 * 3600, same_site="lax",
                   https_only=os.getenv("HTTPS_ONLY", "0") == "1")
# Paketler müşterilerin LMS alan adlarında çalışır; API herkese açık olmak zorunda, çerez gönderilmez.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["POST", "OPTIONS"],
                   allow_headers=["Content-Type"], allow_credentials=False, max_age=86400)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
sablonlar = Jinja2Templates(directory=BASE / "templates")
sablonlar.env.filters["tarih"] = lambda d: d.strftime("%d.%m.%Y") if d else ""
sablonlar.env.filters["zaman"] = lambda d: d.strftime("%d.%m.%Y %H:%M") if d else ""

tablolari_olustur()


def ilk_admin_olustur():
    """Panelde hiç kullanıcı yoksa ADMIN_USER/ADMIN_PASSWORD ile ilk admin açılır.
    Bu parola yalnızca bir kez, ilk girişte değiştirilmek üzere kullanılır."""
    with SessionLocal() as db:
        if db.scalar(select(func.count(PanelKullanici.id))):
            return
        ad = os.getenv("ADMIN_USER", "admin").strip().lower()
        parola = os.getenv("ADMIN_PASSWORD", "")
        if not parola:
            raise RuntimeError("Panelde hiç kullanıcı yok: ilk admin için ADMIN_USER ve ADMIN_PASSWORD tanımlayın.")
        db.add(PanelKullanici(kullanici=ad, ad_soyad="Admin", parola_hash=parola_hashle(parola),
                              rol="admin", parola_degistir=True))
        core.olay(db, None, None, "İlk admin hesabı oluşturuldu.", "sistem")
        db.commit()


ilk_admin_olustur()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ============================================================== PAKETLERİN API'Sİ

class DogrulaIstek(BaseModel):
    anahtar: str = ""  # boşsa (genel paket) firma, isteğin geldiği alan adından bulunur
    kurs: str
    ogrenci: str
    kaynak: str = "lms"


_son_istekler: dict[str, list[float]] = {}


def hiz_siniri(ip: str, limit=120, pencere=60) -> bool:
    """Basit bellek içi sınır (tek süreç). Çoklu süreçte nginx/limit_req kullanın."""
    simdi_t = time.time()
    liste = [t for t in _son_istekler.get(ip, []) if simdi_t - t < pencere]
    liste.append(simdi_t)
    _son_istekler[ip] = liste
    return len(liste) <= limit


@app.post("/api/v1/dogrula")
def dogrula(istek: DogrulaIstek, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    if not hiz_siniri(ip):
        return JSONResponse({"durum": "yavas", "baslik": "Çok fazla istek",
                             "mesaj": "Lütfen birkaç dakika sonra tekrar deneyin."}, status_code=429)
    if not core.HASH_RE.match(istek.ogrenci) or istek.kaynak not in ("lms", "cihaz"):
        raise HTTPException(422, "Geçersiz istek")
    return core.dogrula(db, istek.anahtar.strip(), istek.kurs.strip(), istek.ogrenci, istek.kaynak,
                        request.headers.get("origin", ""))


@app.get("/health")
def saglik():
    return {"ok": True}


# ============================================================== PANEL: oturum

def csrf_token(request: Request) -> str:
    if "csrf" not in request.session:
        request.session["csrf"] = secrets.token_urlsafe(24)
    return request.session["csrf"]


def sayfa(request: Request, ad: str, **baglam):
    u = getattr(request.state, "kullanici", None)
    if u and not u.parola_degistir:
        with SessionLocal() as _db:
            baglam["uyari_sayisi"] = len(core.uyari_listesi(_db, kullanim=False))
    baglam.update(request=request, csrf=csrf_token(request), bugun=core.bugun(), kullanici=u,
                  izin=lambda eylem: bool(u and izinli(u.rol, eylem)), roller=ROLLER,
                  mesaj=request.session.pop("mesaj", None), hata=request.session.pop("hata", None))
    return sablonlar.TemplateResponse(request, ad, baglam)


def kullanici_yukle(request: Request):
    """Oturumdaki kullanıcıyı her istekte veritabanından okur: devre dışı bırakma, rol değişimi ve
    parola sıfırlama açık oturumlarda anında etkili olur."""
    uid = request.session.get("uid")
    if not uid:
        return None
    with SessionLocal() as db:
        u = db.get(PanelKullanici, uid)
    if not u or not u.aktif or u.oturum_no != request.session.get("on"):
        request.session.clear()
        return None
    return u


PAROLA_SAYFALARI = ("/panel/profil", "/panel/profil/parola", "/panel/cikis")


def giris_gerekli(request: Request):
    u = kullanici_yukle(request)
    if not u:
        raise HTTPException(303, headers={"Location": "/panel/giris"})
    request.state.kullanici = u
    if u.parola_degistir and request.url.path not in PAROLA_SAYFALARI:
        raise HTTPException(303, headers={"Location": "/panel/profil"})


def izin_gerekli(eylem: str):
    def kontrol(request: Request, _=Depends(giris_gerekli)):
        if not izinli(request.state.kullanici.rol, eylem):
            raise HTTPException(403, "Bu işlem için yetkiniz yok.")
    return Depends(kontrol)


def kaydet(db: Session, request: Request, firma_id, lisans_id, metin: str):
    """Geçmişe, işlemi yapan kullanıcının adıyla birlikte yazar."""
    core.olay(db, firma_id, lisans_id, metin, request.state.kullanici.kullanici)


@app.exception_handler(403)
async def yasak(request: Request, exc: HTTPException):
    if request.url.path.startswith(("/panel", "/musteri")):
        yanit = sayfa(request, "hata.html", baslik="Yetkiniz yok", mesaj=str(exc.detail))
        yanit.status_code = 403
        return yanit
    return JSONResponse({"detail": exc.detail}, status_code=403)


@app.exception_handler(404)
async def bulunamadi(request: Request, exc: HTTPException):
    if request.url.path.startswith(("/panel", "/musteri")):
        yanit = sayfa(request, "hata.html", baslik="Sayfa bulunamadı",
                      mesaj="Bu adres geçerli değil veya kaldırılmış olabilir.")
        yanit.status_code = 404
        return yanit
    return JSONResponse({"detail": getattr(exc, "detail", "Not Found")}, status_code=404)


def csrf_kontrol(request: Request, csrf: str = Form("")):
    if not secrets.compare_digest(csrf, request.session.get("csrf", "x")):
        raise HTTPException(403, "Oturum doğrulaması başarısız, sayfayı yenileyin.")


def git(adres: str, mesaj: str | None = None, hata: str | None = None, request: Request | None = None):
    if request is not None:
        if mesaj:
            request.session["mesaj"] = mesaj
        if hata:
            request.session["hata"] = hata
    return RedirectResponse(adres, status_code=303)


_basarisiz: dict[str, list[float]] = {}


def kilitli(anahtar: str, limit: int = 5) -> bool:
    """Son 10 dakikadaki hatalı deneme sayısı limite ulaştıysa True.
    Kullanıcı adı başına 5; IP başına 30 (aynı ofis ağındaki kişiler birbirini kilitlemesin)."""
    _basarisiz[anahtar] = [t for t in _basarisiz.get(anahtar, []) if time.time() - t < 600]
    return len(_basarisiz[anahtar]) >= limit


def basarisiz_kaydet(*anahtarlar: str):
    for a in anahtarlar:
        _basarisiz.setdefault(a, []).append(time.time())


@app.get("/", include_in_schema=False)
def kok():
    return RedirectResponse("/panel", status_code=303)


@app.get("/panel/giris", response_class=HTMLResponse)
def giris_sayfasi(request: Request):
    if kullanici_yukle(request):
        return git("/panel")
    return sayfa(request, "giris.html")


@app.post("/panel/giris")
def giris(request: Request, kullanici: str = Form(...), parola: str = Form(...), csrf: str = Form(""),
          db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    ad = kullanici.strip().lower()
    if kilitli("ip:" + ip, 30) or kilitli("k:" + ad, 5):
        return git("/panel/giris", hata="Çok fazla hatalı deneme. 10 dakika sonra tekrar deneyin.", request=request)
    u = db.scalar(select(PanelKullanici).where(PanelKullanici.kullanici == ad))
    parola_ok = parola_dogrula(parola, u.parola_hash if u else DUMMY_HASH)  # kullanıcı yoksa da aynı süre
    csrf_ok = secrets.compare_digest(csrf, request.session.get("csrf", "x"))
    if not (u and u.aktif and parola_ok and csrf_ok):
        basarisiz_kaydet("ip:" + ip, "k:" + ad)
        return git("/panel/giris", hata="Kullanıcı adı veya parola hatalı.", request=request)
    request.session.clear()
    request.session["uid"], request.session["on"] = u.id, u.oturum_no
    u.son_giris = simdi()
    core.olay(db, None, None, "Giriş yaptı.", u.kullanici)
    db.commit()
    _basarisiz.pop("k:" + ad, None)
    return git("/panel")


@app.post("/panel/cikis", dependencies=[Depends(csrf_kontrol)])
def cikis(request: Request):
    request.session.clear()
    return git("/panel/giris")


# ---------------------------------------------------------------- profil / parola

@app.get("/panel/profil", response_class=HTMLResponse, dependencies=[Depends(giris_gerekli)])
def profil(request: Request):
    return sayfa(request, "profil.html", rol_aciklama=ROL_ACIKLAMA)


@app.post("/panel/profil/parola", dependencies=[Depends(giris_gerekli), Depends(csrf_kontrol)])
def parola_degistir(request: Request, mevcut: str = Form(...), yeni: str = Form(...), yeni2: str = Form(...),
                    db: Session = Depends(get_db)):
    u = db.get(PanelKullanici, request.state.kullanici.id)
    anahtar = f"p:{u.id}"
    if kilitli(anahtar):
        return git("/panel/profil", hata="Çok fazla hatalı deneme. 10 dakika sonra tekrar deneyin.", request=request)
    if not parola_dogrula(mevcut, u.parola_hash):
        basarisiz_kaydet(anahtar)
        return git("/panel/profil", hata="Mevcut parola hatalı.", request=request)
    if yeni != yeni2:
        return git("/panel/profil", hata="Yeni parola iki kez aynı yazılmalı.", request=request)
    if yeni == mevcut:
        return git("/panel/profil", hata="Yeni parola eskisiyle aynı olamaz.", request=request)
    sorun = parola_politikasi(yeni, u.kullanici)
    if sorun:
        return git("/panel/profil", hata=sorun, request=request)
    u.parola_hash = parola_hashle(yeni)
    u.parola_degistir = False
    u.oturum_no += 1  # diğer cihazlardaki oturumlar düşer
    core.olay(db, None, None, "Parolasını değiştirdi.", u.kullanici)
    db.commit()
    request.session["on"] = u.oturum_no
    return git("/panel", mesaj="Parolanız değiştirildi.", request=request)


# ---------------------------------------------------------------- kullanıcı yönetimi (admin)

KULLANICI_RE = re.compile(r"^[a-z0-9._-]{3,40}$")


def kullanici_getir(db: Session, kid: int) -> PanelKullanici:
    u = db.get(PanelKullanici, kid)
    if not u:
        raise HTTPException(404, "Kullanıcı bulunamadı")
    return u


def aktif_admin_sayisi(db: Session) -> int:
    return db.scalar(select(func.count(PanelKullanici.id)).where(
        PanelKullanici.rol == "admin", PanelKullanici.aktif.is_(True))) or 0


@app.get("/panel/kullanicilar", response_class=HTMLResponse, dependencies=[izin_gerekli("kullanici_yonet")])
def kullanicilar(request: Request, db: Session = Depends(get_db)):
    liste = db.scalars(select(PanelKullanici).order_by(PanelKullanici.kullanici)).all()
    return sayfa(request, "kullanicilar.html", liste=liste, rol_aciklama=ROL_ACIKLAMA)


@app.post("/panel/kullanici/yeni", dependencies=[izin_gerekli("kullanici_yonet"), Depends(csrf_kontrol)])
def kullanici_ekle(request: Request, kullanici: str = Form(...), ad_soyad: str = Form(""), rol: str = Form("yonetici"),
                   parola: str = Form(""), db: Session = Depends(get_db)):
    ad = kullanici.strip().lower()
    if not KULLANICI_RE.match(ad):
        return git("/panel/kullanicilar", hata="Kullanıcı adı 3–40 karakter; küçük harf, rakam, nokta, tire veya alt çizgi içerebilir.",
                   request=request)
    if rol not in ROLLER:
        return git("/panel/kullanicilar", hata="Geçersiz rol.", request=request)
    if db.scalar(select(PanelKullanici).where(PanelKullanici.kullanici == ad)):
        return git("/panel/kullanicilar", hata="Bu kullanıcı adı zaten var.", request=request)
    uretilen = not parola.strip()
    yeni = parola.strip() or gecici_parola(ad)
    if not uretilen:
        sorun = parola_politikasi(yeni, ad)
        if sorun:
            return git("/panel/kullanicilar", hata=sorun, request=request)
    u = PanelKullanici(kullanici=ad, ad_soyad=ad_soyad.strip(), parola_hash=parola_hashle(yeni), rol=rol,
                       parola_degistir=True)
    db.add(u)
    core.olay(db, None, None, f"Kullanıcı eklendi: {ad} ({ROLLER[rol]}).", request.state.kullanici.kullanici)
    db.commit()
    if uretilen:
        return sayfa(request, "parola_goster.html", hedef=u, parola=yeni)
    return git("/panel/kullanicilar", mesaj=f"{ad} eklendi. İlk girişte parolasını değiştirmesi istenecek.", request=request)


@app.post("/panel/kullanici/{kid}/guncelle", dependencies=[izin_gerekli("kullanici_yonet"), Depends(csrf_kontrol)])
def kullanici_guncelle(request: Request, kid: int, ad_soyad: str = Form(""), rol: str = Form(""),
                       aktif: str = Form(""), db: Session = Depends(get_db)):
    hedef, ben = kullanici_getir(db, kid), request.state.kullanici
    yeni_rol = rol if rol in ROLLER else hedef.rol
    yeni_aktif = aktif == "1"
    if hedef.id == ben.id:  # kendi rolünü/durumunu değiştiremez (kendini kilitlemesin)
        yeni_rol, yeni_aktif = hedef.rol, hedef.aktif
    elif hedef.rol == "admin" and hedef.aktif and (yeni_rol != "admin" or not yeni_aktif) and aktif_admin_sayisi(db) <= 1:
        return git("/panel/kullanicilar", hata="Son aktif admin düşürülemez veya devre dışı bırakılamaz.", request=request)
    degisim = []
    if yeni_rol != hedef.rol:
        degisim.append(f"rol {ROLLER[hedef.rol]} → {ROLLER[yeni_rol]}")
    if yeni_aktif != hedef.aktif:
        degisim.append("etkinleştirildi" if yeni_aktif else "devre dışı bırakıldı")
    if degisim:
        hedef.oturum_no += 1  # açık oturumları düşür
    hedef.rol, hedef.aktif = yeni_rol, yeni_aktif
    if ad_soyad.strip() != hedef.ad_soyad:
        hedef.ad_soyad = ad_soyad.strip()
        degisim.append("ad soyad güncellendi")
    if degisim:
        core.olay(db, None, None, f"Kullanıcı {hedef.kullanici}: " + "; ".join(degisim) + ".", ben.kullanici)
    db.commit()
    return git("/panel/kullanicilar", mesaj="Kullanıcı güncellendi.", request=request)


@app.post("/panel/kullanici/{kid}/parola-sifirla", dependencies=[izin_gerekli("kullanici_yonet"), Depends(csrf_kontrol)])
def parola_sifirla(request: Request, kid: int, parola: str = Form(""), db: Session = Depends(get_db)):
    hedef, ben = kullanici_getir(db, kid), request.state.kullanici
    if hedef.id == ben.id:
        return git("/panel/kullanicilar", hata="Kendi parolanızı Profil sayfasından değiştirin.", request=request)
    uretilen = not parola.strip()
    yeni = parola.strip() or gecici_parola(hedef.kullanici)
    if not uretilen:
        sorun = parola_politikasi(yeni, hedef.kullanici)
        if sorun:
            return git("/panel/kullanicilar", hata=sorun, request=request)
    hedef.parola_hash = parola_hashle(yeni)
    hedef.parola_degistir = True
    hedef.oturum_no += 1  # açık oturumları düşür
    core.olay(db, None, None, f"Kullanıcı {hedef.kullanici}: parola sıfırlandı.", ben.kullanici)
    db.commit()
    if uretilen:
        return sayfa(request, "parola_goster.html", hedef=hedef, parola=yeni)
    return git("/panel/kullanicilar", mesaj="Parola sıfırlandı. Kullanıcı ilk girişte değiştirecek.", request=request)


@app.get("/panel/gunluk", response_class=HTMLResponse, dependencies=[izin_gerekli("kullanici_yonet")])
def gunluk(request: Request, db: Session = Depends(get_db)):
    olaylar = db.scalars(select(Olay).order_by(Olay.zaman.desc()).limit(300)).all()
    firmalar = {f.id: f.ad for f in db.scalars(select(Firma)).all()}
    return sayfa(request, "gunluk.html", olaylar=olaylar, firmalar=firmalar)


# ============================================================== PANEL: firmalar

@app.get("/panel", response_class=HTMLResponse, dependencies=[Depends(giris_gerekli)])
def firmalar(request: Request, db: Session = Depends(get_db)):
    liste = db.scalars(select(Firma).order_by(Firma.ad)).all()
    satirlar, yaklasan = [], []
    for f in liste:
        durumlar = []
        for l in f.lisanslar:
            etiket, sinif, kalan = core.lisans_durumu(l)
            durumlar.append((l, etiket, sinif, kalan))
            if l.aktif and f.aktif and kalan <= core.UYARI_GUN:
                yaklasan.append((f, l, etiket, sinif, kalan))
        satirlar.append((f, durumlar))
    yaklasan.sort(key=lambda x: x[4])
    tanimsiz = db.scalars(select(TanimsizAlan).order_by(TanimsizAlan.son.desc())).all()
    return sayfa(request, "firmalar.html", satirlar=satirlar, yaklasan=yaklasan, uyari_gun=core.UYARI_GUN,
                 tanimsiz=tanimsiz, firma_secenekleri=[f for f in liste if f.aktif and f.alan_dogrulama])


@app.post("/panel/firma/yeni", dependencies=[izin_gerekli("firma_yaz"), Depends(csrf_kontrol)])
def firma_ekle(request: Request, ad: str = Form(...), db: Session = Depends(get_db)):
    ad = ad.strip()
    if not ad:
        return git("/panel", hata="Firma adı boş olamaz.", request=request)
    if db.scalar(select(Firma).where(Firma.ad == ad)):
        return git("/panel", hata="Bu adla bir firma zaten var.", request=request)
    f = Firma(ad=ad, anahtar=core.anahtar_uret())
    db.add(f)
    db.flush()
    kaydet(db, request, f.id, None, "Firma oluşturuldu.")
    db.commit()
    return git(f"/panel/firma/{f.id}", mesaj="Firma eklendi.", request=request)


def firma_getir(db: Session, firma_id: int) -> Firma:
    f = db.get(Firma, firma_id)
    if not f:
        raise HTTPException(404, "Firma bulunamadı")
    return f


@app.get("/panel/firma/{firma_id}", response_class=HTMLResponse, dependencies=[Depends(giris_gerekli)])
def firma_detay(request: Request, firma_id: int, db: Session = Depends(get_db)):
    f = firma_getir(db, firma_id)
    kurslar = db.scalars(select(Kurs).order_by(Kurs.ad)).all()
    lisansli = {l.kurs_id for l in f.lisanslar}
    satirlar = []
    for l in sorted(f.lisanslar, key=lambda x: x.kurs.ad):
        etiket, sinif, kalan = core.lisans_durumu(l)
        satirlar.append({"l": l, "etiket": etiket, "sinif": sinif, "kalan": kalan,
                         "kullanilan": core.kullanilan(db, l.id), "kullanimlar": sorted(
                             l.kullanimlar, key=lambda k: k.son_giris, reverse=True)})
    olaylar = db.scalars(select(Olay).where(Olay.firma_id == f.id).order_by(Olay.zaman.desc()).limit(30)).all()
    adres, adres_uyari = paket_adres_bilgisi(request)
    aktivasyon_acik = bool(f.aktivasyon_bitis and f.aktivasyon_bitis > simdi())
    portal_url = f"{adres}/musteri/{f.portal_token}" if f.portal_token else ""
    return sayfa(request, "firma.html", f=f, satirlar=satirlar, olaylar=olaylar, paket_adres=adres, adres_uyari=adres_uyari,
                 aktivasyon_acik=aktivasyon_acik, portal_url=portal_url,
                 eklenebilir=[k for k in kurslar if k.id not in lisansli], video_sayilari=video_sayilari(kurslar),
                 varsayilan_bitis=core.ay_ekle(core.bugun(), 12))


@app.post("/panel/firma/{firma_id}/guncelle", dependencies=[izin_gerekli("firma_yaz"), Depends(csrf_kontrol)])
def firma_guncelle(request: Request, firma_id: int, ad: str = Form(...), notlar: str = Form(""),
                   aktif: str = Form(""), alan_adlari: str | None = Form(None), dogrulama: str | None = Form(None),
                   db: Session = Depends(get_db)):
    f = firma_getir(db, firma_id)
    yeni_aktif = aktif == "1"
    degisim = []
    if ad.strip() and ad.strip() != f.ad:
        if db.scalar(select(Firma).where(Firma.ad == ad.strip(), Firma.id != f.id)):
            return git(f"/panel/firma/{f.id}", hata="Bu adla başka bir firma var.", request=request)
        degisim.append(f"Ad: {f.ad} → {ad.strip()}")
        f.ad = ad.strip()
    if yeni_aktif != f.aktif:
        degisim.append("Firma etkinleştirildi." if yeni_aktif else "Firma devre dışı bırakıldı.")
        f.aktif = yeni_aktif
    f.notlar = notlar
    if dogrulama in ("alan", "anahtar"):
        yeni_mod = dogrulama == "alan"
        if yeni_mod != f.alan_dogrulama:
            f.alan_dogrulama = yeni_mod
            degisim.append("Alan adı doğrulaması " + ("açıldı (genel paket, LMS alan adıyla)." if yeni_mod
                                                      else "kapatıldı (firmaya özel paket, anahtarla)."))
    if alan_adlari is not None:  # alan boş gönderilirse alan adları temizlenir; hiç gönderilmezse dokunulmaz
        try:
            yeni = core.alanlari_ayikla(alan_adlari)
        except ValueError as e:
            return git(f"/panel/firma/{f.id}", hata=str(e), request=request)
        cakisma = alan_cakismasi(db, yeni, f.id)
        if cakisma:
            return git(f"/panel/firma/{f.id}", hata=cakisma, request=request)
        eski = core.alanlari_oku(f.alan_adlari)
        if yeni != eski:
            f.alan_adlari = ",".join(yeni)
            degisim.append(f"LMS alan adları: {', '.join(eski) or '—'} → {', '.join(yeni) or '—'}.")
            temizle_tanimsiz(db, yeni)
    if degisim:
        kaydet(db, request, f.id, None, " ".join(degisim))
    db.commit()
    return git(f"/panel/firma/{f.id}", mesaj="Firma bilgileri kaydedildi.", request=request)


@app.post("/panel/firma/{firma_id}/anahtar-yenile", dependencies=[izin_gerekli("anahtar_yenile"), Depends(csrf_kontrol)])
def anahtar_yenile(request: Request, firma_id: int, db: Session = Depends(get_db)):
    f = firma_getir(db, firma_id)
    f.anahtar = core.anahtar_uret()
    kaydet(db, request, f.id, None, "Lisans anahtarı yenilendi (eski anahtarla üretilmiş paketler artık çalışmaz).")
    db.commit()
    return git(f"/panel/firma/{f.id}", mesaj="Yeni anahtar üretildi. Bu firmaya ait paketleri yeniden üretmeniz gerekir.",
               request=request)


@app.post("/panel/firma/{firma_id}/lisans-ekle", dependencies=[izin_gerekli("lisans_yaz"), Depends(csrf_kontrol)])
async def lisans_ekle(request: Request, firma_id: int, db: Session = Depends(get_db)):
    """Seçilen eğitimlere lisans ekler. Her eğitim için satıra özel bitiş/adet (bitis_<id>, adet_<id>) verilebilir;
    verilmezse formdaki ortak bitis/adet kullanılır. Hepsi önce doğrulanır: biri hatalıysa hiçbiri eklenmez."""
    f = firma_getir(db, firma_id)
    geri = f"/panel/firma/{f.id}"
    form = await request.form()
    kurs_idler = [int(x) for x in form.getlist("kurs_id") if str(x).isdigit()]
    if not kurs_idler:
        return git(geri, hata="En az bir eğitim seçin.", request=request)
    try:
        baslangic = dt.date.fromisoformat(form.get("baslangic") or core.bugun().isoformat())
    except ValueError:
        return git(geri, hata="Başlangıç tarihi geçersiz.", request=request)
    plan = []
    for kid in kurs_idler:
        kurs = db.get(Kurs, kid)
        if not kurs:
            continue
        try:
            bitis = dt.date.fromisoformat(form.get(f"bitis_{kid}") or form.get("bitis", ""))
            adet = int(form.get(f"adet_{kid}") or form.get("adet", "0"))
        except ValueError:
            return git(geri, hata=f"'{kurs.ad}' için bitiş tarihi veya kullanıcı adedi geçersiz.", request=request)
        if adet < 1 or bitis < baslangic:
            return git(geri, hata=f"'{kurs.ad}': adet 1 veya fazla, bitiş başlangıçtan sonra olmalı.", request=request)
        plan.append((kurs, bitis, adet))
    eklenen = var = 0
    for kurs, bitis, adet in plan:
        if db.scalar(select(Lisans).where(Lisans.firma_id == f.id, Lisans.kurs_id == kurs.id)):
            var += 1
            continue
        l = Lisans(firma_id=f.id, kurs_id=kurs.id, baslangic=baslangic, bitis=bitis, adet=adet)
        db.add(l)
        db.flush()
        kaydet(db, request, f.id, l.id, f"Lisans eklendi: {kurs.ad}, {adet} kullanıcı, "
                                       f"{baslangic:%d.%m.%Y} – {bitis:%d.%m.%Y}.")
        eklenen += 1
    db.commit()
    mesaj = f"{eklenen} lisans eklendi." + (f" {var} eğitimde bu firmanın lisansı zaten vardı, atlandı." if var else "")
    return git(geri, mesaj=mesaj, request=request)


def lisans_getir(db: Session, lisans_id: int) -> Lisans:
    l = db.get(Lisans, lisans_id)
    if not l:
        raise HTTPException(404, "Lisans bulunamadı")
    return l


@app.post("/panel/lisans/{lisans_id}/guncelle", dependencies=[izin_gerekli("lisans_yaz"), Depends(csrf_kontrol)])
def lisans_guncelle(request: Request, lisans_id: int, baslangic: str = Form(...), bitis: str = Form(...),
                    adet: int = Form(...), aktif: str = Form(""), db: Session = Depends(get_db)):
    l = lisans_getir(db, lisans_id)
    try:
        yb, ys = dt.date.fromisoformat(baslangic), dt.date.fromisoformat(bitis)
    except ValueError:
        return git(f"/panel/firma/{l.firma_id}", hata="Tarih geçersiz.", request=request)
    if adet < 1 or ys < yb:
        return git(f"/panel/firma/{l.firma_id}", hata="Adet 1 veya fazla, bitiş başlangıçtan sonra olmalı.", request=request)
    kullanilan = core.kullanilan(db, l.id)
    degisim = []
    if ys != l.bitis:
        degisim.append(f"Bitiş: {l.bitis:%d.%m.%Y} → {ys:%d.%m.%Y}")
    if yb != l.baslangic:
        degisim.append(f"Başlangıç: {l.baslangic:%d.%m.%Y} → {yb:%d.%m.%Y}")
    if adet != l.adet:
        degisim.append(f"Adet: {l.adet} → {adet}")
    if (aktif == "1") != l.aktif:
        degisim.append("Lisans etkinleştirildi." if aktif == "1" else "Lisans devre dışı bırakıldı.")
    l.baslangic, l.bitis, l.adet, l.aktif = yb, ys, adet, aktif == "1"
    if degisim:
        kaydet(db, request, l.firma_id, l.id, f"{l.kurs.ad}: " + "; ".join(degisim))
    db.commit()
    uyari = ""
    if adet < kullanilan:
        uyari = f" Not: şu an {kullanilan} kullanıcı koltuk kaplıyor; yeni kullanıcılar kabul edilmez, mevcutlar devam eder."
    return git(f"/panel/firma/{l.firma_id}", mesaj="Lisans güncellendi, paketlere hemen yansır." + uyari, request=request)


@app.post("/panel/lisans/{lisans_id}/uzat", dependencies=[izin_gerekli("lisans_yaz"), Depends(csrf_kontrol)])
def lisans_uzat(request: Request, lisans_id: int, ay: int = Form(12), donus: str = Form(""), db: Session = Depends(get_db)):
    """Yenileme: süre, bitiş ve bugünden hangisi geç ise ondan itibaren uzatılır."""
    l = lisans_getir(db, lisans_id)
    if not 1 <= ay <= 120:
        return git(f"/panel/firma/{l.firma_id}", hata="Ay sayısı 1–120 arasında olmalı.", request=request)
    eski = l.bitis
    l.bitis = core.ay_ekle(max(l.bitis, core.bugun()), ay)
    l.aktif = True
    kaydet(db, request, l.firma_id, l.id, f"{l.kurs.ad}: yenilendi (+{ay} ay), bitiş {eski:%d.%m.%Y} → {l.bitis:%d.%m.%Y}")
    db.commit()
    hedef = "/panel/uyarilar" if donus == "uyarilar" else f"/panel/firma/{l.firma_id}"
    return git(hedef, mesaj=f"Süre uzatıldı. Yeni bitiş: {l.bitis:%d.%m.%Y}", request=request)


@app.post("/panel/lisans/{lisans_id}/kullanim/{kullanim_id}/sil",
          dependencies=[izin_gerekli("lisans_yaz"), Depends(csrf_kontrol)])
def koltuk_birak(request: Request, lisans_id: int, kullanim_id: int, db: Session = Depends(get_db)):
    k = db.get(Kullanim, kullanim_id)
    l = lisans_getir(db, lisans_id)
    if k and k.lisans_id == l.id:
        db.delete(k)
        kaydet(db, request, l.firma_id, l.id, f"{l.kurs.ad}: bir koltuk serbest bırakıldı.")
        db.commit()
    return git(f"/panel/firma/{l.firma_id}", mesaj="Koltuk serbest bırakıldı.", request=request)


# ============================================================== PANEL: toplu lisans atama

def video_sayilari(kurslar) -> dict:
    return {k.id: len(json.loads(k.videolar_json or "[]")) for k in kurslar}


@app.get("/panel/toplu-atama", response_class=HTMLResponse, dependencies=[izin_gerekli("lisans_yaz")])
def toplu_atama_sayfasi(request: Request, db: Session = Depends(get_db)):
    firmalar = db.scalars(select(Firma).where(Firma.aktif.is_(True)).order_by(Firma.ad)).all()
    kurslar = db.scalars(select(Kurs).where(Kurs.aktif.is_(True)).order_by(Kurs.ad)).all()
    return sayfa(request, "toplu_atama.html", firmalar=firmalar, kurslar=kurslar, video_sayilari=video_sayilari(kurslar),
                 lisans_sayilari={f.id: len(f.lisanslar) for f in firmalar}, varsayilan_bitis=core.ay_ekle(core.bugun(), 12))


@app.post("/panel/toplu-atama", dependencies=[izin_gerekli("lisans_yaz"), Depends(csrf_kontrol)])
async def toplu_atama(request: Request, db: Session = Depends(get_db)):
    """Seçilen her firmaya seçilen her eğitim için aynı süre ve adetle lisans ekler (olanları atlar)."""
    geri = "/panel/toplu-atama"
    form = await request.form()
    firma_idler = [int(x) for x in form.getlist("firma_id") if str(x).isdigit()]
    kurs_idler = [int(x) for x in form.getlist("kurs_id") if str(x).isdigit()]
    if not firma_idler or not kurs_idler:
        return git(geri, hata="En az bir firma ve bir eğitim seçin.", request=request)
    try:
        baslangic = dt.date.fromisoformat(form.get("baslangic") or core.bugun().isoformat())
        bitis = dt.date.fromisoformat(form.get("bitis", ""))
        adet = int(form.get("adet", "0"))
    except ValueError:
        return git(geri, hata="Tarih veya kullanıcı adedi geçersiz.", request=request)
    if adet < 1 or bitis < baslangic:
        return git(geri, hata="Adet 1 veya fazla, bitiş başlangıçtan sonra olmalı.", request=request)
    firmalar = [f for f in (db.get(Firma, i) for i in firma_idler) if f and f.aktif]
    kurslar = [k for k in (db.get(Kurs, i) for i in kurs_idler) if k]
    eklenen = var = 0
    for f in firmalar:
        for k in kurslar:
            if db.scalar(select(Lisans).where(Lisans.firma_id == f.id, Lisans.kurs_id == k.id)):
                var += 1
                continue
            l = Lisans(firma_id=f.id, kurs_id=k.id, baslangic=baslangic, bitis=bitis, adet=adet)
            db.add(l)
            db.flush()
            kaydet(db, request, f.id, l.id, f"Lisans eklendi (toplu atama): {k.ad}, {adet} kullanıcı, "
                                           f"{baslangic:%d.%m.%Y} – {bitis:%d.%m.%Y}.")
            eklenen += 1
    db.commit()
    mesaj = f"{len(firmalar)} firma × {len(kurslar)} eğitim: {eklenen} lisans eklendi" + \
            (f", {var} firma/eğitim çifti zaten vardı (atlandı)." if var else ".")
    return git(geri, mesaj=mesaj, request=request)


# ============================================================== PANEL: uyarılar ekranı

@app.get("/panel/uyarilar", response_class=HTMLResponse, dependencies=[Depends(giris_gerekli)])
def uyarilar(request: Request, db: Session = Depends(get_db)):
    liste = core.uyari_listesi(db)
    firma_gruplari: dict[int, dict] = {}
    kurs_gruplari: dict[int, dict] = {}
    for u in liste:  # liste kalan güne göre sıralı: en acil grup önce gelir
        firma_gruplari.setdefault(u["f"].id, {"f": u["f"], "satirlar": []})["satirlar"].append(u)
        kurs_gruplari.setdefault(u["k"].id, {"k": u["k"], "satirlar": []})["satirlar"].append(u)
    return sayfa(request, "uyarilar.html", liste=liste, firma_gruplari=list(firma_gruplari.values()),
                 kurs_gruplari=list(kurs_gruplari.values()), uyari_gun=core.UYARI_GUN,
                 dolmus=sum(1 for u in liste if u["kalan"] < 0), yaklasan=sum(1 for u in liste if u["kalan"] >= 0))


# ============================================================== MÜŞTERİ SAYFASI (gizli bağlantıyla, girişsiz)

def portal_firma(request: Request, db: Session, token: str) -> Firma:
    ip = request.client.host if request.client else "?"
    if not hiz_siniri("portal:" + ip, limit=60):
        raise HTTPException(429, "Çok fazla istek. Lütfen biraz sonra tekrar deneyin.")
    f = db.scalar(select(Firma).where(Firma.portal_token == token)) if len(token) >= 20 else None
    if not f or not f.aktif:
        raise HTTPException(404, "Sayfa bulunamadı")
    return f


def portal_durumu(l: Lisans) -> dict:
    gun = core.bugun()
    etiket, sinif, kalan = core.lisans_durumu(l, gun)
    etkin = l.aktif and l.baslangic <= gun <= l.bitis and l.kurs.aktif
    return {"l": l, "etiket": etiket, "sinif": sinif, "kalan": kalan, "etkin": etkin,
            "uyari": l.aktif and gun >= l.baslangic and kalan <= core.UYARI_GUN}


@app.get("/musteri/{token}", response_class=HTMLResponse)
def musteri_sayfasi(request: Request, token: str, db: Session = Depends(get_db)):
    f = portal_firma(request, db, token)
    satirlar = []
    for l in sorted(f.lisanslar, key=lambda x: x.kurs.ad):
        d = portal_durumu(l)
        d["kullanilan"] = core.kullanilan(db, l.id)
        satirlar.append(d)
    return sayfa(request, "portal.html", f=f, satirlar=satirlar, uyarilar=[s for s in satirlar if s["uyari"]],
                 token=token, iletisim=core.ILETISIM, alanlar=core.alanlari_oku(f.alan_adlari), uyari_gun=core.UYARI_GUN,
                 aktivasyon_acik=bool(f.aktivasyon_bitis and f.aktivasyon_bitis > simdi()))


@app.get("/musteri/{token}/paket/{kurs_id}")
def musteri_paket(request: Request, token: str, kurs_id: int, surum: str = "1.2", db: Session = Depends(get_db)):
    """Firmanın kendi sayfasından GENEL paketi indirmesi (içinde firma anahtarı yoktur)."""
    f = portal_firma(request, db, token)
    l = next((x for x in f.lisanslar if x.kurs_id == kurs_id), None)
    if not l:
        raise HTTPException(404, "Sayfa bulunamadı")
    if surum not in ("1.2", "2004"):
        raise HTTPException(422, "Sürüm 1.2 veya 2004 olmalı")
    if not portal_durumu(l)["etkin"]:
        raise HTTPException(403, f"Bu eğitimin lisansı şu an etkin değil; yenileme için {core.ILETISIM} ile iletişime geçin.")
    adres = PUBLIC_URL or str(request.base_url).rstrip("/")
    if f.alan_dogrulama:  # genel paket: firma, LMS alan adından tanınır
        veri = paket_uret(l.kurs.ad, l.kurs.kod, "", adres, surum, LOGO, core.ORAN, core.OTO_GEC, PAKET_TOLERANS)
        ad, tur = f"{l.kurs.kod}-genel-scorm{'2004' if surum == '2004' else '12'}.zip", "genel paket"
    else:  # alan adı doğrulaması kapalı: firmaya özel (anahtarlı) paket
        veri = paket_uret(l.kurs.ad, l.kurs.kod, f.anahtar, adres, surum, LOGO, core.ORAN, core.OTO_GEC, PAKET_TOLERANS)
        ad, tur = paket_dosya_adi(l.kurs, f, surum), "firmaya özel paket"
    core.olay(db, f.id, l.id, f"Firma sayfasından {tur} indirildi: {l.kurs.ad} (SCORM {surum}).", "firma-sayfasi")
    db.commit()
    return zip_yaniti(veri, ad)


# ============================================================== PANEL: LMS alan adları (genel paket)

def alan_cakismasi(db: Session, desenler: list[str], firma_id: int) -> str | None:
    """Aynı alan adı iki firmaya atanamaz (genel paket hangi firma olduğunu bundan çıkarır)."""
    for diger in db.scalars(select(Firma).where(Firma.id != firma_id, Firma.alan_adlari != "")):
        for d in desenler:
            for o in core.alanlari_oku(diger.alan_adlari):
                if d == o or core.alan_eslesir(o, d.lstrip("*.")) or core.alan_eslesir(d, o.lstrip("*.")):
                    return f"'{d}' alan adı '{diger.ad}' firmasındaki '{o}' ile çakışıyor."
    return None


def temizle_tanimsiz(db: Session, desenler: list[str]):
    """Firmaya atanan alan adlarını 'tanınmayan' listesinden düşer."""
    for t in db.scalars(select(TanimsizAlan)).all():
        if any(core.alan_eslesir(d, t.alan) for d in desenler):
            db.delete(t)


@app.post("/panel/firma/{firma_id}/portal", dependencies=[izin_gerekli("firma_yaz"), Depends(csrf_kontrol)])
def portal_islem(request: Request, firma_id: int, islem: str = Form(...), db: Session = Depends(get_db)):
    """Müşteri sayfası bağlantısını oluşturur, yeniler (eskisi geçersiz olur) veya kapatır."""
    f = firma_getir(db, firma_id)
    if islem in ("olustur", "yenile"):
        f.portal_token = secrets.token_urlsafe(24)
        kaydet(db, request, f.id, None, "Firma sayfası bağlantısı " + ("oluşturuldu." if islem == "olustur" else "yenilendi (eski bağlantı geçersiz)."))
        mesaj = "Firma sayfası bağlantısı hazır. Bağlantıyı yalnızca firmaya iletin."
    elif islem == "kapat":
        f.portal_token = None
        kaydet(db, request, f.id, None, "Firma sayfası bağlantısı kapatıldı.")
        mesaj = "Firma sayfası kapatıldı; eski bağlantı artık açılmaz."
    else:
        raise HTTPException(422, "Geçersiz işlem")
    db.commit()
    return git(f"/panel/firma/{f.id}", mesaj=mesaj, request=request)


@app.post("/panel/firma/{firma_id}/aktivasyon", dependencies=[izin_gerekli("firma_yaz"), Depends(csrf_kontrol)])
def aktivasyon_baslat(request: Request, firma_id: int, gun: int = Form(7), db: Session = Depends(get_db)):
    """Pencere açıkken, bu firmanın lisanslı bir kursunu açan İLK tanınmayan alan adı firmaya otomatik bağlanır."""
    f = firma_getir(db, firma_id)
    if not 1 <= gun <= 30:
        return git(f"/panel/firma/{f.id}", hata="Gün sayısı 1–30 arasında olmalı.", request=request)
    if not f.alan_dogrulama:
        return git(f"/panel/firma/{f.id}", hata="Bu firmada alan adı doğrulaması kapalı; otomatik bağlama kullanılamaz.", request=request)
    if not f.lisanslar:
        return git(f"/panel/firma/{f.id}", hata="Önce firmaya en az bir kurs lisansı ekleyin.", request=request)
    f.aktivasyon_bitis = simdi() + dt.timedelta(days=gun)
    kaydet(db, request, f.id, None, f"İlk kullanımda otomatik alan adı bağlama başlatıldı ({gun} gün).")
    db.commit()
    return git(f"/panel/firma/{f.id}", mesaj=f"Otomatik bağlama {gun} gün boyunca açık. Müşteri genel paketi ilk açtığında alan adı bu firmaya bağlanır.",
               request=request)


@app.post("/panel/firma/{firma_id}/aktivasyon-iptal", dependencies=[izin_gerekli("firma_yaz"), Depends(csrf_kontrol)])
def aktivasyon_iptal(request: Request, firma_id: int, db: Session = Depends(get_db)):
    f = firma_getir(db, firma_id)
    if f.aktivasyon_bitis:
        f.aktivasyon_bitis = None
        kaydet(db, request, f.id, None, "Otomatik alan adı bağlama iptal edildi.")
        db.commit()
    return git(f"/panel/firma/{f.id}", mesaj="Otomatik bağlama kapatıldı.", request=request)


@app.post("/panel/alan/{alan_id}/ata", dependencies=[izin_gerekli("firma_yaz"), Depends(csrf_kontrol)])
def alan_ata(request: Request, alan_id: int, firma_id: int = Form(...), db: Session = Depends(get_db)):
    t, f = db.get(TanimsizAlan, alan_id), db.get(Firma, firma_id)
    if not t or not f:
        return git("/panel", hata="Alan adı veya firma bulunamadı.", request=request)
    if not f.alan_dogrulama:
        return git("/panel", hata=f"'{f.ad}' firmasında alan adı doğrulaması kapalı; önce firma sayfasından açın.", request=request)
    mevcut = core.alanlari_oku(f.alan_adlari)
    cakisma = alan_cakismasi(db, [t.alan], f.id)
    if cakisma:
        return git("/panel", hata=cakisma, request=request)
    if t.alan not in mevcut:
        f.alan_adlari = ",".join(mevcut + [t.alan])
    kaydet(db, request, f.id, None, f"LMS alan adı atandı: {t.alan}.")
    db.delete(t)
    db.commit()
    return git(f"/panel/firma/{f.id}", mesaj=f"{t.alan} bu firmaya atandı; bu alan adından açılan genel paketler artık bu firmanın lisansını kullanır.",
               request=request)


@app.post("/panel/alan/{alan_id}/sil", dependencies=[izin_gerekli("firma_yaz"), Depends(csrf_kontrol)])
def alan_sil(request: Request, alan_id: int, db: Session = Depends(get_db)):
    t = db.get(TanimsizAlan, alan_id)
    if t:
        db.delete(t)
        db.commit()
    return git("/panel", mesaj="Kayıt silindi.", request=request)


# ============================================================== PANEL: SCORM paketi indirme

def paket_adres_bilgisi(request: Request):
    """Pakete yazılacak sunucu adresi önerisi ve varsa uyarı metni."""
    adres = PUBLIC_URL or str(request.base_url).rstrip("/")
    yerel = any(x in adres for x in ("localhost", "127.0.0.1"))
    uyari = ("Bu adres yalnızca bu bilgisayarda çalışır. Müşteriye vereceğiniz paketler için kutuya sunucunuzun internet adresini yazın."
             if yerel else
             "Bu adres http:// ile başlıyor; çoğu LMS https olmayan isteklere izin vermez. Mümkünse https:// kullanın."
             if adres.startswith("http://") else "")
    return adres, uyari


def paket_adresi(request: Request, istenen: str) -> str:
    adres = (istenen or PUBLIC_URL or str(request.base_url)).strip().rstrip("/")
    if not re.match(r"^https?://[^\s/]+(:\d+)?(/\S*)?$", adres):
        raise HTTPException(422, "Sunucu adresi geçersiz (örn. https://lisans.firmaniz.com.tr)")
    return adres


def paket_dosya_adi(kurs: Kurs, firma: Firma, surum: str) -> str:
    return f"{kurs.kod}-{core.slug(firma.ad)}-scorm{'2004' if surum == '2004' else '12'}.zip"


def zip_yaniti(veri: bytes, ad: str) -> Response:
    return Response(veri, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{ad}"'})


@app.get("/panel/firma/{firma_id}/paket/{lisans_id}", dependencies=[izin_gerekli("paket_uret")])
def paket_indir(request: Request, firma_id: int, lisans_id: int, surum: str = "1.2", adres: str = "",
                db: Session = Depends(get_db)):
    f, l = firma_getir(db, firma_id), lisans_getir(db, lisans_id)
    if l.firma_id != f.id:
        raise HTTPException(404, "Lisans bulunamadı")
    if surum not in ("1.2", "2004"):
        raise HTTPException(422, "Sürüm 1.2 veya 2004 olmalı")
    adres = paket_adresi(request, adres)
    veri = paket_uret(l.kurs.ad, l.kurs.kod, f.anahtar, adres, surum, LOGO, core.ORAN, core.OTO_GEC, PAKET_TOLERANS)
    kaydet(db, request, f.id, l.id, f"SCORM paketi indirildi: {l.kurs.ad} (SCORM {surum}, adres {adres}).")
    db.commit()
    return zip_yaniti(veri, paket_dosya_adi(l.kurs, f, surum))


@app.get("/panel/kurs/{kurs_id}/genel-paket", dependencies=[izin_gerekli("paket_uret")])
def genel_paket_indir(request: Request, kurs_id: int, surum: str = "1.2", adres: str = "", db: Session = Depends(get_db)):
    """Firma anahtarı içermeyen GENEL paket: bir kez üretilir, tüm firmalara verilebilir. Firma, paketin açıldığı
    LMS alan adından (panelde firmaya tanımlı) ya da girilen lisans kodundan sunucuda bulunur."""
    k = kurs_getir(db, kurs_id)
    if surum not in ("1.2", "2004"):
        raise HTTPException(422, "Sürüm 1.2 veya 2004 olmalı")
    adres = paket_adresi(request, adres)
    veri = paket_uret(k.ad, k.kod, "", adres, surum, LOGO, core.ORAN, core.OTO_GEC, PAKET_TOLERANS)
    kaydet(db, request, None, None, f"Genel SCORM paketi indirildi: {k.ad} (SCORM {surum}, adres {adres}).")
    db.commit()
    return zip_yaniti(veri, f"{k.kod}-genel-scorm{'2004' if surum == '2004' else '12'}.zip")


@app.get("/panel/firma/{firma_id}/paketler", dependencies=[izin_gerekli("paket_uret")])
def paketler_indir(request: Request, firma_id: int, surum: str = "1.2", adres: str = "", db: Session = Depends(get_db)):
    """Firmanın tüm lisanslı kursları için paketleri tek ZIP içinde verir."""
    f = firma_getir(db, firma_id)
    if surum not in ("1.2", "2004"):
        raise HTTPException(422, "Sürüm 1.2 veya 2004 olmalı")
    if not f.lisanslar:
        return git(f"/panel/firma/{f.id}", hata="Bu firmanın henüz lisansı yok.", request=request)
    adres = paket_adresi(request, adres)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_STORED) as z:
        for l in sorted(f.lisanslar, key=lambda x: x.kurs.ad):
            z.writestr(paket_dosya_adi(l.kurs, f, surum),
                       paket_uret(l.kurs.ad, l.kurs.kod, f.anahtar, adres, surum, LOGO, core.ORAN, core.OTO_GEC, PAKET_TOLERANS))
    kaydet(db, request, f.id, None, f"Tüm SCORM paketleri indirildi ({len(f.lisanslar)} kurs, SCORM {surum}, adres {adres}).")
    db.commit()
    return zip_yaniti(tampon.getvalue(), f"{core.slug(f.ad)}-tum-paketler-scorm{'2004' if surum == '2004' else '12'}.zip")


# ============================================================== PANEL: kurslar

@app.get("/panel/kurslar", response_class=HTMLResponse, dependencies=[Depends(giris_gerekli)])
def kurslar(request: Request, db: Session = Depends(get_db)):
    liste = db.scalars(select(Kurs).order_by(Kurs.ad)).all()
    adres, adres_uyari = paket_adres_bilgisi(request)
    return sayfa(request, "kurslar.html", kurslar=liste, paket_adres=adres, adres_uyari=adres_uyari,
                 sayilar={k.id: len(json.loads(k.videolar_json or "[]")) for k in liste})


@app.post("/panel/kurs/yeni", dependencies=[izin_gerekli("kurs_yaz"), Depends(csrf_kontrol)])
async def kurs_ekle(request: Request, ad: str = Form(""), kod: str = Form(""),
                    dosya: UploadFile | None = File(None), db: Session = Depends(get_db)):
    videolar, csv_kurs = [], ""
    if dosya and dosya.filename:
        try:
            csv_kurs, videolar = core.csv_oku(await dosya.read())
        except ValueError as e:
            return git("/panel/kurslar", hata=str(e), request=request)
    ad = ad.strip() or csv_kurs
    if not ad:
        return git("/panel/kurslar", hata="Kurs adı gerekli (ya da CSV'de 'kurs' sütunu dolu olmalı).", request=request)
    kod = core.slug(kod.strip() or ad)
    if db.scalar(select(Kurs).where(Kurs.kod == kod)):
        return git("/panel/kurslar", hata=f"'{kod}' kodlu bir kurs zaten var.", request=request)
    k = Kurs(ad=ad, kod=kod, videolar_json=json.dumps(videolar, ensure_ascii=False))
    db.add(k)
    db.commit()
    return git(f"/panel/kurs/{k.id}", mesaj=f"Kurs eklendi (kod: {kod}, {len(videolar)} video).", request=request)


def kurs_getir(db: Session, kurs_id: int) -> Kurs:
    k = db.get(Kurs, kurs_id)
    if not k:
        raise HTTPException(404, "Kurs bulunamadı")
    return k


@app.get("/panel/kurs/{kurs_id}", response_class=HTMLResponse, dependencies=[Depends(giris_gerekli)])
def kurs_detay(request: Request, kurs_id: int, db: Session = Depends(get_db)):
    k = kurs_getir(db, kurs_id)
    videolar = json.loads(k.videolar_json or "[]")
    return sayfa(request, "kurs.html", k=k, metin=core.videolari_metne(videolar), sayi=len(videolar))


@app.post("/panel/kurs/{kurs_id}/guncelle", dependencies=[izin_gerekli("kurs_yaz"), Depends(csrf_kontrol)])
def kurs_guncelle(request: Request, kurs_id: int, ad: str = Form(...), videolar: str = Form(""),
                  aktif: str = Form(""), db: Session = Depends(get_db)):
    k = kurs_getir(db, kurs_id)
    k.ad = ad.strip() or k.ad
    k.aktif = aktif == "1"
    k.videolar_json = json.dumps(core.metinden_videolar(videolar), ensure_ascii=False)
    db.commit()
    return git(f"/panel/kurs/{k.id}", mesaj="Kurs kaydedildi. Değişiklik paketlere hemen yansır.", request=request)


@app.post("/panel/kurs/{kurs_id}/csv", dependencies=[izin_gerekli("kurs_yaz"), Depends(csrf_kontrol)])
async def kurs_csv(request: Request, kurs_id: int, dosya: UploadFile = File(...), db: Session = Depends(get_db)):
    k = kurs_getir(db, kurs_id)
    try:
        _, videolar = core.csv_oku(await dosya.read())
    except ValueError as e:
        return git(f"/panel/kurs/{k.id}", hata=str(e), request=request)
    k.videolar_json = json.dumps(videolar, ensure_ascii=False)
    db.commit()
    return git(f"/panel/kurs/{k.id}", mesaj=f"CSV'den {len(videolar)} video yüklendi.", request=request)
