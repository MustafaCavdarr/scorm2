"""Uçtan uca test: panel işlemleri + paketlerin çağırdığı API.
Çalıştırma:  python test_sunucu.py   (geçici bir SQLite veritabanı kullanır)"""
import datetime as dt
import os
import re
import sys
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp()
os.environ.update(DATABASE_URL=f"sqlite:///{tmp}/test.db", ADMIN_USER="admin", ADMIN_PASSWORD="parola123",
                  SECRET_KEY="test-anahtari", ILETISIM="info@yodea.com.tr")

from fastapi.testclient import TestClient  # noqa: E402
from app import core  # noqa: E402
from app.main import app  # noqa: E402

c = TestClient(app, follow_redirects=False)
CSV = Path(os.getenv("TEST_CSV", Path(__file__).parent.parent / "yodea_scorm" / "mulakat_teknikleri_liste.csv"))


def csrf(url="/panel/giris", cl=None):
    return re.search(r'name="csrf" value="([^"]+)"', (cl or c).get(url).text).group(1)


def kontrol(ad, kosul, detay=""):
    print(("  ✓ " if kosul else "  ✗ ") + ad + (f"  [{detay}]" if detay and not kosul else ""))
    if not kosul:
        kontrol.hata += 1
kontrol.hata = 0


def sor(anahtar, ogrenci, kurs="yetkinlik-bazli-mulakat-teknikleri"):
    return c.post("/api/v1/dogrula", json={"anahtar": anahtar, "kurs": kurs, "ogrenci": ogrenci, "kaynak": "lms"})


A, B, C_ = "a" * 32, "b" * 32, "c" * 32

print("Panel erişimi ve ilk admin")
kontrol("girişsiz /panel → girişe yönlenir", c.get("/panel").status_code == 303 and "/panel/giris" in c.get("/panel").headers["location"])
kontrol("yanlış parola reddedilir", "hatal" in (c.post("/panel/giris", data={"kullanici": "admin", "parola": "yanlis", "csrf": csrf()}, follow_redirects=True).text))
r = c.post("/panel/giris", data={"kullanici": "ADMIN", "parola": "parola123", "csrf": csrf()})
kontrol("ilk admin girer (kullanıcı adı büyük/küçük harf duyarsız)", r.status_code == 303)
kontrol("ilk girişte parola değişimi zorunlu", c.get("/panel").status_code == 303 and c.get("/panel").headers["location"] == "/panel/profil")
tp = csrf("/panel/profil")
kontrol("kısa parola reddedilir", "en az 10" in c.post("/panel/profil/parola", data={"csrf": tp, "mevcut": "parola123", "yeni": "kisa", "yeni2": "kisa"}, follow_redirects=True).text)
kontrol("yanlış mevcut parola reddedilir", "Mevcut parola hatalı" in c.post("/panel/profil/parola", data={"csrf": tp, "mevcut": "yanlis", "yeni": "Yeni-Parola-2026", "yeni2": "Yeni-Parola-2026"}, follow_redirects=True).text)
c.post("/panel/profil/parola", data={"csrf": tp, "mevcut": "parola123", "yeni": "Yeni-Parola-2026", "yeni2": "Yeni-Parola-2026"})
kontrol("parola değişince panel açılır", c.get("/panel").status_code == 200)
_x = TestClient(app, follow_redirects=False); giris_sonuc = _x.post("/panel/giris", data={"kullanici": "admin", "parola": "parola123", "csrf": csrf(cl=_x)})
kontrol("ilk (ortam değişkeni) parolası artık geçersiz", _x.get("/panel").status_code == 303 and "/panel/giris" in _x.get("/panel").headers["location"])
kontrol("CSRF'siz POST reddedilir", c.post("/panel/firma/yeni", data={"ad": "X"}).status_code == 403)

print("Firma, kurs, lisans oluşturma")
t = csrf("/panel")
c.post("/panel/firma/yeni", data={"ad": "Örnek A.Ş.", "csrf": t})
firma = c.get("/panel").text
fid = int(re.search(r"/panel/firma/(\d+)", firma).group(1))
anahtar = re.search(r'class="anahtar">(YDA-[\w-]+)<', c.get(f"/panel/firma/{fid}").text).group(1)
kontrol("firma eklendi, anahtar üretildi", anahtar.startswith("YDA-"))
with open(CSV, "rb") as f:
    r = c.post("/panel/kurs/yeni", data={"csrf": t, "ad": "", "kod": ""}, files={"dosya": (CSV.name, f, "text/csv")})
kontrol("CSV'den kurs eklendi", r.status_code == 303 and "/panel/kurs/" in r.headers["location"])
kid = int(re.search(r"/panel/kurs/(\d+)", r.headers["location"]).group(1))
kurs_sayfa = c.get(f"/panel/kurs/{kid}").text
kontrol("kurs kodu addan üretildi", "yetkinlik-bazli-mulakat-teknikleri" in kurs_sayfa)
bitis = core.ay_ekle(core.bugun(), 12)
r = c.post(f"/panel/firma/{fid}/lisans-ekle", data={"csrf": t, "kurs_id": [str(kid)], "baslangic": core.bugun().isoformat(),
                                                    "bitis": bitis.isoformat(), "adet": "2"})
kontrol("lisans eklendi", r.status_code == 303)
lid = int(re.search(r"/panel/lisans/(\d+)/guncelle", c.get(f"/panel/firma/{fid}").text).group(1))

print("Paket API'si")
r = sor(anahtar, A).json()
kontrol("geçerli lisans → ok", r["durum"] == "ok", str(r))
kontrol("video listesi geldi (8 video)", len(r.get("videolar", [])) == 8)
kontrol("Drive videosu drive=true, iframe", r["videolar"][0]["tip"] == "iframe" and r["videolar"][0]["drive"] is True)
kontrol("kalan gün ≈ 365", 360 <= r["kalanGun"] <= 366, str(r.get("kalanGun")))
kontrol("2. öğrenci → ok", sor(anahtar, B).json()["durum"] == "ok")
r = sor(anahtar, C_).json()
kontrol("3. öğrenci → adet_asildi", r["durum"] == "adet_asildi" and "(2)" in r["mesaj"], str(r))
kontrol("mevcut öğrenci tekrar girince koltuk harcamaz", sor(anahtar, A).json()["durum"] == "ok")

print("Panelden değişiklik → anında yansır")
c.post(f"/panel/lisans/{lid}/guncelle", data={"csrf": t, "baslangic": core.bugun().isoformat(), "bitis": bitis.isoformat(), "adet": "3", "aktif": "1"})
kontrol("adet 2→3 yapınca 3. öğrenci girebilir", sor(anahtar, C_).json()["durum"] == "ok")
dun = core.bugun() - dt.timedelta(days=1)
c.post(f"/panel/lisans/{lid}/guncelle", data={"csrf": t, "baslangic": (dun - dt.timedelta(days=365)).isoformat(), "bitis": dun.isoformat(), "adet": "3", "aktif": "1"})
r = sor(anahtar, A).json()
kontrol("bitiş dün olunca → suresi_doldu", r["durum"] == "suresi_doldu", str(r))
kontrol("mesaj 'lisans yenilemesi yapılmalıdır' içerir", "lisans yenilemesi yapılmalıdır" in r["mesaj"])
kontrol("süresi dolmuşta video listesi gönderilmez", "videolar" not in r)
r = c.post(f"/panel/lisans/{lid}/uzat", data={"csrf": t, "ay": "12"})
kontrol("12 ay uzatınca tekrar ok", sor(anahtar, A).json()["durum"] == "ok")
kontrol("uzatma bugünden itibaren hesaplandı (süresi dolmuşsa)", core.ay_ekle(core.bugun(), 12).isoformat() in c.get(f"/panel/firma/{fid}").text.replace("value=\"", "").replace("\"", ""))

print("Diğer durumlar")
c.post(f"/panel/firma/{fid}/guncelle", data={"csrf": t, "ad": "Örnek A.Ş.", "notlar": ""})  # aktif işaretsiz → devre dışı
kontrol("firma devre dışı → iptal", sor(anahtar, A).json()["durum"] == "iptal")
c.post(f"/panel/firma/{fid}/guncelle", data={"csrf": t, "ad": "Örnek A.Ş.", "notlar": "", "aktif": "1"})
kontrol("firma yeniden aktif → ok", sor(anahtar, A).json()["durum"] == "ok")
kontrol("yanlış anahtar → gecersiz", sor("YDA-yanlis", A).json()["durum"] == "gecersiz")
kontrol("bilinmeyen kurs → gecersiz", sor(anahtar, A, kurs="yok").json()["durum"] == "gecersiz")
kontrol("geçersiz kimlik biçimi → 422", sor(anahtar, "ABC<script>").status_code == 422)
gelecek = core.bugun() + dt.timedelta(days=10)
c.post(f"/panel/lisans/{lid}/guncelle", data={"csrf": t, "baslangic": gelecek.isoformat(), "bitis": (gelecek + dt.timedelta(days=100)).isoformat(), "adet": "3", "aktif": "1"})
kontrol("başlangıç gelecekte → baslamadi", sor(anahtar, A).json()["durum"] == "baslamadi")
c.post(f"/panel/lisans/{lid}/guncelle", data={"csrf": t, "baslangic": core.bugun().isoformat(), "bitis": bitis.isoformat(), "adet": "2", "aktif": "1"})
kontrol("adet kullanılandan azsa mevcut kullanıcı devam eder", sor(anahtar, A).json()["durum"] == "ok")
yeni_ogr = "d" * 32
kontrol("…ama yeni kullanıcı alınmaz", sor(anahtar, yeni_ogr).json()["durum"] == "adet_asildi")
kid_k = int(re.search(rf"/panel/lisans/{lid}/kullanim/(\d+)/sil", c.get(f"/panel/firma/{fid}").text).group(1))
c.post(f"/panel/lisans/{lid}/kullanim/{kid_k}/sil", data={"csrf": t})
c.post(f"/panel/lisans/{lid}/guncelle", data={"csrf": t, "baslangic": core.bugun().isoformat(), "bitis": bitis.isoformat(), "adet": "3", "aktif": "1"})
kontrol("koltuk bırakılıp adet artınca yeni kullanıcı girer", sor(anahtar, yeni_ogr).json()["durum"] == "ok")
c.post(f"/panel/firma/{fid}/anahtar-yenile", data={"csrf": t})
kontrol("anahtar yenilenince eski anahtar geçersiz", sor(anahtar, A).json()["durum"] == "gecersiz")
kontrol("geçmiş kaydı tutuluyor", "yenilendi" in c.get(f"/panel/firma/{fid}").text)
kontrol("CORS: başka alan adından istek kabul edilir", c.options("/api/v1/dogrula", headers={"Origin": "https://lms.musteri.com", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}).headers.get("access-control-allow-origin") == "*")


print("SCORM paketi indirme (panelden)")
import io, zipfile, xml.dom.minidom
anahtar_g = re.search(r'class="anahtar">(YDA-[\w-]+)<', c.get(f"/panel/firma/{fid}").text).group(1)
r = c.get(f"/panel/firma/{fid}/paket/{lid}", params={"surum": "2004", "adres": "https://lisans.test.com"})
kontrol("paket indirilir (zip, ek olarak)", r.status_code == 200 and r.headers["content-type"] == "application/zip" and "attachment" in r.headers["content-disposition"])
z = zipfile.ZipFile(io.BytesIO(r.content)); h = z.read("index.html").decode(); man = z.read("imsmanifest.xml").decode()
xml.dom.minidom.parseString(man)
kontrol("manifest geçerli XML ve SCORM 2004", "<schemaversion>2004 4th Edition<" in man and 'scormType="sco"' in man)
kontrol("firma anahtarı, kurs kodu ve sunucu adresi pakete yazıldı", anahtar_g in h and "yetkinlik-bazli-mulakat-teknikleri" in h and "https://lisans.test.com" in h)
kontrol("video/Drive bağlantıları pakette yok", "drive.google.com" not in h)
kontrol("SCORM 1.2 sürümü de indirilir", "<schemaversion>1.2<" in zipfile.ZipFile(io.BytesIO(c.get(f"/panel/firma/{fid}/paket/{lid}", params={"surum": "1.2", "adres": "https://x.test"}).content)).read("imsmanifest.xml").decode())
kontrol("geçersiz sürüm → 422", c.get(f"/panel/firma/{fid}/paket/{lid}", params={"surum": "3.0"}).status_code == 422)
kontrol("geçersiz adres → 422", c.get(f"/panel/firma/{fid}/paket/{lid}", params={"adres": "javascript:alert(1)"}).status_code == 422)
kontrol("olmayan lisans → 404", c.get(f"/panel/firma/{fid}/paket/99999").status_code == 404)
r = c.get(f"/panel/firma/{fid}/paketler", params={"surum": "1.2", "adres": "https://x.test"})
toplu = zipfile.ZipFile(io.BytesIO(r.content))
kontrol("'tüm kurslar' zip'i her lisans için bir paket içerir", len(toplu.namelist()) == 1 and zipfile.ZipFile(io.BytesIO(toplu.read(toplu.namelist()[0]))).testzip() is None, str(toplu.namelist()))
kontrol("indirme geçmişe yazıldı", "SCORM paketi indirildi" in c.get(f"/panel/firma/{fid}").text)
kontrol("firma sayfasında indirme düğmesi var", "formaction=\"/panel/firma/%d/paket/%d\"" % (fid, lid) in c.get(f"/panel/firma/{fid}").text)
kontrol("girişsiz indirme engellenir", TestClient(app, follow_redirects=False).get(f"/panel/firma/{fid}/paket/{lid}").status_code == 303)

print("Genel paket: firma, paketin açıldığı LMS alan adından bulunur")
G = "yetkinlik-bazli-mulakat-teknikleri"
core.KOD_GIRISI = True  # bu bölümde kod ekranı açık (varsayılan kapalı; aşağıda ayrıca test edilir)
def sor_genel(origin, ogrenci="d" * 32, kod="", kurs=G):
    basliklar = {"Origin": origin} if origin else {}
    return c.post("/api/v1/dogrula", json={"anahtar": kod, "kurs": kurs, "ogrenci": ogrenci, "kaynak": "lms"}, headers=basliklar).json()
t = csrf("/panel")
r = sor_genel("https://lms.musteri.com")
kontrol("alan adı tanımsızken 'tanimsiz_alan' döner ve kod istenir", r["durum"] == "tanimsiz_alan" and r.get("kodIste") is True and "videolar" not in r, str(r))
kontrol("tanınmayan alan adı panelde listelenir", "lms.musteri.com" in c.get("/panel").text)
kontrol("Origin 'null' (dosyadan açılış) kaydedilmez", sor_genel("null")["durum"] == "tanimsiz_alan" and "null</strong>" not in c.get("/panel").text)
alan_id = int(re.search(r"<strong>lms\.musteri\.com</strong>.*?/panel/alan/(\d+)/ata", c.get("/panel").text, re.S).group(1))
r = c.post(f"/panel/alan/{alan_id}/ata", data={"csrf": t, "firma_id": str(fid)})
kontrol("alan adı tek tıkla firmaya atanır", r.status_code == 303 and "lms.musteri.com" in c.get(f"/panel/firma/{fid}").text)
kontrol("atanınca 'tanınmayan' listesinden düşer", "<strong>lms.musteri.com</strong>" not in c.get("/panel").text)
r = sor_genel("https://lms.musteri.com")
kontrol("aynı alan adından açılan genel paket geçerli (8 video)", r["durum"] == "ok" and len(r["videolar"]) == 8, str(r.get("durum")))
kontrol("port ve büyük/küçük harf fark etmez", sor_genel("https://LMS.Musteri.com:8443")["durum"] == "ok")
kontrol("başka alan adı tanınmaz", sor_genel("https://baska.com")["durum"] == "tanimsiz_alan")
kontrol("Origin hiç yoksa (curl) kod istenir", sor_genel("")["durum"] == "tanimsiz_alan")
r = sor_genel("https://lms.musteri.com", ogrenci="e" * 32)
kontrol("genel pakette de koltuk sınırı geçerli (adet_asildi)", r["durum"] == "adet_asildi", str(r.get("durum")))
kontrol("elle girilen geçerli firma kodu, alan adı tanınmasa da çalışır", sor_genel("https://yabanci.com", kod=anahtar_g)["durum"] == "ok")
kontrol("elle girilen geçersiz kod → gecersiz", sor_genel("https://yabanci.com", kod="YDA-yanlis")["durum"] == "gecersiz")
# joker ve çakışma
r = c.post(f"/panel/firma/{fid}/guncelle", data={"csrf": t, "ad": "Örnek A.Ş.", "notlar": "", "aktif": "1", "alan_adlari": "lms.musteri.com, https://*.ornek.org/yol"})
kontrol("joker alan adı kaydedilir (protokol/yol temizlenir)", "*.ornek.org" in c.get(f"/panel/firma/{fid}").text and "/yol" not in c.get(f"/panel/firma/{fid}").text)
kontrol("*.ornek.org alt alan adını kapsar", sor_genel("https://x.ornek.org", ogrenci="d" * 32)["durum"] == "ok")
kontrol("*.ornek.org kök alan adını da kapsar", sor_genel("https://ornek.org")["durum"] == "ok")
kontrol("benzer ama farklı alan adı kapsanmaz (kotuornek.org)", sor_genel("https://kotuornek.org")["durum"] == "tanimsiz_alan")
c.post("/panel/firma/yeni", data={"csrf": t, "ad": "Diğer Firma"})
did = int(re.search(r"/panel/firma/(\d+)\">Diğer Firma", c.get("/panel").text).group(1))
r = c.post(f"/panel/firma/{did}/guncelle", data={"csrf": t, "ad": "Diğer Firma", "notlar": "", "aktif": "1", "alan_adlari": "*.musteri.com"}, follow_redirects=True)
kontrol("başka firmayla çakışan alan adı için hata gösterilir", "çakışıyor" in r.text, r.text[r.text.find("mesaj hata"):r.text.find("mesaj hata")+200])
kontrol("…ve çakışan alan adı ikinci firmaya kaydedilmez", "*.musteri.com" not in re.search(r'name="alan_adlari" value="([^"]*)"', c.get(f"/panel/firma/{did}").text).group(1))
r = c.post(f"/panel/firma/{did}/guncelle", data={"csrf": t, "ad": "Diğer Firma", "notlar": "", "aktif": "1", "alan_adlari": "geçersiz alan!"}, follow_redirects=True)
kontrol("geçersiz alan adı reddedilir", "Geçersiz alan adı" in r.text)
sor_genel("https://spam.test")
sid = int(re.search(r"<strong>spam\.test</strong>.*?/panel/alan/(\d+)/sil", c.get("/panel").text, re.S).group(1))
c.post(f"/panel/alan/{sid}/sil", data={"csrf": t})
kontrol("'Yoksay' tanınmayan kaydı siler", "spam.test" not in c.get("/panel").text)
r = c.get(f"/panel/kurs/{kid}/genel-paket", params={"surum": "1.2", "adres": "https://lisans.test.com"})
gz = zipfile.ZipFile(io.BytesIO(r.content)); gh = gz.read("index.html").decode()
kontrol("genel paket indirilir; dosya adında 'genel' var", r.status_code == 200 and "-genel-scorm12.zip" in r.headers["content-disposition"])
kontrol("genel pakette firma anahtarı yok, kurs kodu ve adres var", anahtar_g not in gh and '"anahtar": ""' in gh and G in gh and "https://lisans.test.com" in gh)
kontrol("genel pakette video bağlantısı yok", "drive.google.com" not in gh)
kontrol("kurslar sayfasında genel paket düğmesi var", "genel paket</button>" in c.get("/panel/kurslar").text)
kontrol("girişsiz genel paket indirilemez", TestClient(app, follow_redirects=False).get(f"/panel/kurs/{kid}/genel-paket").status_code == 303)

print("Kod ekranı kapalıyken ve otomatik alan adı bağlama (ilk kullanımda)")
from app.db import SessionLocal, Firma, simdi
import datetime as _dt
core.KOD_GIRISI = False
r = sor_genel("https://kod-kapali.test")
kontrol("kod ekranı kapalıyken öğrenciye kod sorulmaz (kodIste=False)", r["durum"] == "tanimsiz_alan" and r["kodIste"] is False)
kontrol("…mesaj teknik değil: 'henüz etkinleştirilmedi'", "henüz etkinleştirilmedi" in r["baslik"] and "kod" not in r["mesaj"].lower(), str(r))
def yeni_firma(ad):
    c.post("/panel/firma/yeni", data={"csrf": t, "ad": ad})
    return int(re.search(r'/panel/firma/(\d+)">' + re.escape(ad), c.get("/panel").text).group(1))
def lisansla(f_id, adet=5):
    c.post(f"/panel/firma/{f_id}/lisans-ekle", data={"csrf": t, "kurs_id": [str(kid)], "baslangic": core.bugun().isoformat(),
                                                    "bitis": core.ay_ekle(core.bugun(), 12).isoformat(), "adet": str(adet)})
def baslat(f_id, gun="7"):
    return c.post(f"/panel/firma/{f_id}/aktivasyon", data={"csrf": t, "gun": gun}, follow_redirects=True)
def iptal(f_id):
    c.post(f"/panel/firma/{f_id}/aktivasyon-iptal", data={"csrf": t})
def alan_kutusu(f_id):
    return re.search(r'name="alan_adlari" value="([^"]*)"', c.get(f"/panel/firma/{f_id}").text).group(1)

yid = yeni_firma("Yeni Müşteri")
kontrol("lisansı olmayan firmada otomatik bağlama başlatılamaz", "Önce firmaya" in baslat(yid).text)
lisansla(yid)
r = baslat(yid)
kontrol("lisanslı firmada otomatik bağlama başlar ('Bekleniyor')", "Bekleniyor" in r.text)
r = sor_genel("https://yeni.musteri.org", ogrenci="f" * 32)
kontrol("müşterinin İLK açılışı sorunsuz: alan adı otomatik bağlandı, eğitim geldi", r["durum"] == "ok" and len(r["videolar"]) == 8, str(r.get("durum")))
kontrol("alan adı firmaya yazıldı", "yeni.musteri.org" in alan_kutusu(yid))
kontrol("pencere kapandı ('Bekleniyor' yok)", "Bekleniyor" not in c.get(f"/panel/firma/{yid}").text)
kontrol("geçmişe 'otomatik bağlandı' yazıldı (sistem)", "otomatik bağlandı" in c.get(f"/panel/firma/{yid}").text)
kontrol("bağlanan alan adı 'tanınmayan' listesinde kalmadı", "<strong>yeni.musteri.org</strong>" not in c.get("/panel").text)
r = sor_genel("https://ikinci.musteri.org")
kontrol("pencere kapandığı için sonraki yabancı alan adı bağlanmaz", r["durum"] == "tanimsiz_alan")
kontrol("aynı alan adı bir sonraki açılışta da tanınır (kalıcı)", sor_genel("https://yeni.musteri.org", ogrenci="f" * 32)["durum"] == "ok")

# belirsizlik: aynı kurs için iki firma bekliyorsa bağlanmaz
pid, qid = yeni_firma("Bekleyen P"), yeni_firma("Bekleyen Q")
lisansla(pid); lisansla(qid); baslat(pid); baslat(qid)
kontrol("iki firma bekliyorken belirsiz alan adı bağlanmaz", sor_genel("https://belirsiz.test")["durum"] == "tanimsiz_alan")
kontrol("…ve hiçbirine yazılmaz", "belirsiz.test" not in alan_kutusu(pid) + alan_kutusu(qid))
iptal(qid)
kontrol("biri iptal edince kalan tek firmaya bağlanır", sor_genel("https://belirsiz.test", ogrenci="f" * 32)["durum"] == "ok" and "belirsiz.test" in alan_kutusu(pid))

# süresi dolmuş pencere
rid = yeni_firma("Süresi Dolan"); lisansla(rid); baslat(rid)
with SessionLocal() as _db:
    _f = _db.get(Firma, rid); _f.aktivasyon_bitis = simdi() - _dt.timedelta(minutes=1); _db.commit()
kontrol("süresi dolmuş pencere bağlamaz", sor_genel("https://gecikmis.test")["durum"] == "tanimsiz_alan" and "gecikmis.test" not in alan_kutusu(rid))

# bu kurs için lisansı olmayan firma aday değildir
c.post("/panel/kurs/yeni", data={"csrf": t, "ad": "Başka Kurs", "kod": ""})
sid = yeni_firma("Başka Kurs Bekleyen"); lisansla(sid); baslat(sid)
kontrol("kursu lisanslı olmayan firmaya bağlanmaz", sor_genel("https://baska-kurs.test", kurs="baska-kurs")["durum"] == "tanimsiz_alan" and "baska-kurs.test" not in alan_kutusu(sid))
iptal(sid)

# ortak (paylaşılan) alan adları bağlanmaz
tid = yeni_firma("Ortak Alan Deneme"); lisansla(tid); baslat(tid)
core.PAYLASILAN = ["paylasilan.example"]
kontrol("paylaşılan alan adı otomatik bağlanmaz", sor_genel("https://paylasilan.example")["durum"] == "tanimsiz_alan" and "paylasilan" not in alan_kutusu(tid))
kontrol("…ama tanınmayan listesinde görünür (elle karar için)", "paylasilan.example" in c.get("/panel").text)
core.PAYLASILAN = []
kontrol("paylaşılan listesinde olmayan alan adı bağlanır", sor_genel("https://t.musteri.net", ogrenci="f" * 32)["durum"] == "ok" and "t.musteri.net" in alan_kutusu(tid))
iptal(tid)
core.KOD_GIRISI = True

print("Uyarılar ekranı")
import datetime as _d2
def lisansla_gun(f_id, gun, kurs=None, adet=5):
    bitis = core.bugun() + _d2.timedelta(days=gun)
    bas = min(core.bugun(), bitis - _d2.timedelta(days=1))
    return c.post(f"/panel/firma/{f_id}/lisans-ekle", data={"csrf": t, "kurs_id": [str(kurs or kid)], "baslangic": bas.isoformat(),
                                                           "bitis": bitis.isoformat(), "adet": str(adet)})
def ilk_lisans_id(f_id):
    return int(re.search(r"/panel/lisans/(\d+)/guncelle", c.get(f"/panel/firma/{f_id}").text).group(1))
u10 = yeni_firma("Uyarı On"); lisansla_gun(u10, 10)
u30 = yeni_firma("Uyarı Otuz"); lisansla_gun(u30, 30)
u31 = yeni_firma("Uyarı Otuzbir"); lisansla_gun(u31, 31)
ux = yeni_firma("Uyarı Dolmuş"); lisansla_gun(ux, -5)
ukl = yeni_firma("Uyarı Pasif Lisans"); lisansla_gun(ukl, 5)
c.post(f"/panel/lisans/{ilk_lisans_id(ukl)}/guncelle", data={"csrf": t, "baslangic": core.bugun().isoformat(), "bitis": (core.bugun() + _d2.timedelta(days=5)).isoformat(), "adet": "5"})  # aktif işaretsiz = devre dışı
ufk = yeni_firma("Uyarı Pasif Firma"); lisansla_gun(ufk, 5)
c.post(f"/panel/firma/{ufk}/guncelle", data={"csrf": t, "ad": "Uyarı Pasif Firma", "notlar": "", "aktif": ""})
sy = c.get("/panel/uyarilar").text
kontrol("10 gün kalan lisans uyarıda görünür", ">Uyarı On</a>" in sy)
kontrol("tam 30 gün kalan görünür (sınır dahil)", ">Uyarı Otuz</a>" in sy)
kontrol("31 gün kalan görünmez", ">Uyarı Otuzbir</a>" not in sy)
kontrol("süresi dolmuş lisans görünür ve 'gün önce doldu' yazar", ">Uyarı Dolmuş</a>" in sy and "5 gün önce doldu" in sy)
kontrol("devre dışı lisans görünmez", ">Uyarı Pasif Lisans</a>" not in sy)
kontrol("devre dışı firma görünmez", ">Uyarı Pasif Firma</a>" not in sy)
kontrol("en acil olan başta (dolmuş → 10 gün → 30 gün)", sy.index(">Uyarı Dolmuş</a>") < sy.index(">Uyarı On</a>") < sy.index(">Uyarı Otuz</a>"))
kontrol("'Firmaya göre' ve 'Eğitime göre' bölümleri var; eğitim adı listelenir", "Firmaya göre" in sy and "Eğitime göre" in sy and "Yetkinlik Bazlı Mülakat Teknikleri" in sy)
rozet = re.search(r'Uyarılar\s*<span class="rozet kirmizi">(\d+)</span>', c.get("/panel").text)
kontrol("menüde uyarı sayısı rozeti görünür (en az 3)", bool(rozet) and int(rozet.group(1)) >= 3, str(rozet and rozet.group(1)))
r = c.post(f"/panel/lisans/{ilk_lisans_id(ux)}/uzat", data={"csrf": t, "ay": "12", "donus": "uyarilar"})
kontrol("uyarılar ekranından süre uzatılır ve aynı ekrana dönülür", r.status_code == 303 and r.headers["location"] == "/panel/uyarilar")
kontrol("uzatılan firma uyarı listesinden çıkar", ">Uyarı Dolmuş</a>" not in c.get("/panel/uyarilar").text)

print("Firma sayfası (müşteri bağlantısı)")
kid2 = int(re.search(r'/panel/kurs/(\d+)">Başka Kurs', c.get("/panel/kurslar").text).group(1))
c.post("/panel/kurs/yeni", data={"csrf": t, "ad": "Üçüncü Kurs", "kod": ""})
kid3 = int(re.search(r'/panel/kurs/(\d+)">Üçüncü Kurs', c.get("/panel/kurslar").text).group(1))
pf = yeni_firma("Portal Firması"); lisansla_gun(pf, 10); lisansla_gun(pf, 200, kurs=kid2)
anahtar_pf = re.search(r'class="anahtar">(YDA-[\w-]+)<', c.get(f"/panel/firma/{pf}").text).group(1)
kontrol("bağlantı oluşturulmadan firma sayfasında 'oluştur' düğmesi var", "Firma sayfası bağlantısı oluştur" in c.get(f"/panel/firma/{pf}").text)
c.post(f"/panel/firma/{pf}/portal", data={"csrf": t, "islem": "olustur"})
mm = re.search(r'<span class="anahtar">(http[^<]*?/musteri/([\w-]+))</span>', c.get(f"/panel/firma/{pf}").text)
kontrol("bağlantı oluşur ve panelde gösterilir", bool(mm) and len(mm.group(2)) >= 30)
tok = mm.group(2)
pk = TestClient(app, follow_redirects=False)
r = pk.get(f"/musteri/{tok}")
kontrol("firma sayfası giriş istemeden açılır", r.status_code == 200 and "Portal Firması" in r.text)
kontrol("aldığı tüm paketler listelenir (2 eğitim)", "Yetkinlik Bazlı Mülakat Teknikleri" in r.text and "Başka Kurs" in r.text)
kontrol("30 günden az kalan eğitim için uyarı görünür", "30 günden az kaldı veya doldu" in r.text and "10 gün kaldı" in r.text)
kontrol("kullanıcı sayısı (0 / 5) görünür", "0 / 5" in r.text)
kontrol("her eğitim için SCORM 1.2 ve 2004 indirme bağlantısı var", r.text.count("/paket/") >= 4)
kontrol("anahtar, başka firmalar ve öğrenci bilgisi sızmaz", "YDA-" not in r.text and "Örnek A.Ş." not in r.text and "Uyarı On" not in r.text and "Diğer Firma" not in r.text)
r = pk.get(f"/musteri/{tok}/paket/{kid}", params={"surum": "2004"})
pz = zipfile.ZipFile(io.BytesIO(r.content)); ph = pz.read("index.html").decode()
kontrol("firma sayfasından genel paket indirilir (SCORM 2004)", r.status_code == 200 and "<schemaversion>2004 4th Edition<" in pz.read("imsmanifest.xml").decode())
kontrol("indirilen pakette firma anahtarı yok (genel paket)", anahtar_pf not in ph and '"anahtar": ""' in ph)
kontrol("lisansı olmayan eğitim indirilemez (404)", pk.get(f"/musteri/{tok}/paket/{kid3}").status_code == 404)
kontrol("geçersiz sürüm → 422", pk.get(f"/musteri/{tok}/paket/{kid}", params={"surum": "9"}).status_code == 422)
kontrol("indirme firma geçmişine 'firma-sayfasi' adıyla yazılır", "firma-sayfasi" in c.get(f"/panel/firma/{pf}").text and "Firma sayfasından genel paket indirildi" in c.get(f"/panel/firma/{pf}").text)
kontrol("kısa/yanlış bağlantı → 404", pk.get("/musteri/yanlis").status_code == 404 and pk.get("/musteri/" + "x" * 32).status_code == 404)
# süresi dolmuş lisans
pdol = yeni_firma("Portal Dolmuş"); lisansla_gun(pdol, -3)
c.post(f"/panel/firma/{pdol}/portal", data={"csrf": t, "islem": "olustur"})
tok2 = re.search(r'/musteri/([\w-]+)</span>', c.get(f"/panel/firma/{pdol}").text).group(1)
r = pk.get(f"/musteri/{tok2}")
kontrol("süresi dolmuş lisans: 'Yenileme gerekli', indirme bağlantısı yok, uyarı var", "Yenileme gerekli" in r.text and "/paket/" not in r.text and "gün önce doldu" in r.text)
kontrol("süresi dolmuş lisansın paketi indirilemez (403)", pk.get(f"/musteri/{tok2}/paket/{kid}").status_code == 403)
# boş firma
pbos = yeni_firma("Portal Boş")
c.post(f"/panel/firma/{pbos}/portal", data={"csrf": t, "islem": "olustur"})
tok3 = re.search(r'/musteri/([\w-]+)</span>', c.get(f"/panel/firma/{pbos}").text).group(1)
kontrol("paketi olmayan firma sayfası boş durumu gösterir", "henüz paket tanımlanmamış" in pk.get(f"/musteri/{tok3}").text)
# yenile / kapat / devre dışı
c.post(f"/panel/firma/{pf}/portal", data={"csrf": t, "islem": "yenile"})
tok_yeni = re.search(r'/musteri/([\w-]+)</span>', c.get(f"/panel/firma/{pf}").text).group(1)
kontrol("bağlantı yenilenince eskisi geçersiz, yenisi çalışır", tok_yeni != tok and pk.get(f"/musteri/{tok}").status_code == 404 and pk.get(f"/musteri/{tok_yeni}").status_code == 200)
c.post(f"/panel/firma/{pf}/portal", data={"csrf": t, "islem": "kapat"})
kontrol("sayfa kapatılınca bağlantı çalışmaz", pk.get(f"/musteri/{tok_yeni}").status_code == 404)
c.post(f"/panel/firma/{pbos}/guncelle", data={"csrf": t, "ad": "Portal Boş", "notlar": "", "aktif": ""})
kontrol("devre dışı firmanın sayfası açılmaz", pk.get(f"/musteri/{tok3}").status_code == 404)
kontrol("geçersiz işlem → 422", c.post(f"/panel/firma/{pf}/portal", data={"csrf": t, "islem": "sil"}).status_code == 422)

print("Alan adı doğrulaması: firma bazında seçenekli")
core.KOD_GIRISI = False
dfid = yeni_firma("Doğrulamasız Firma"); lisansla(dfid)
c.post(f"/panel/firma/{dfid}/guncelle", data={"csrf": t, "ad": "Doğrulamasız Firma", "notlar": "", "aktif": "1", "alan_adlari": "dogrulamasiz.test", "dogrulama": "alan"})
kontrol("varsayılan/açıkken kayıtlı LMS alan adı tanınır", sor_genel("https://dogrulamasiz.test", ogrenci="9" * 32)["durum"] == "ok")
anahtar_d = re.search(r'class="anahtar">(YDA-[\w-]+)<', c.get(f"/panel/firma/{dfid}").text).group(1)
baslat(dfid)  # pencere açıkken kapatılırsa bağlama yapılmamalı
c.post(f"/panel/firma/{dfid}/guncelle", data={"csrf": t, "ad": "Doğrulamasız Firma", "notlar": "", "aktif": "1", "dogrulama": "anahtar"})
html = c.get(f"/panel/firma/{dfid}").text
kontrol("kapalıyken firma sayfasında alan adı kutusu ve otomatik bağlama kutusu gizlenir", 'name="alan_adlari"' not in html and "Otomatik alan adı bağlama" not in html)
kontrol("kapatma geçmişe yazılır", "Alan adı doğrulaması kapatıldı" in html)
kontrol("kapalıyken kayıtlı alan adı genel paketi tanımaz", sor_genel("https://dogrulamasiz.test", ogrenci="9" * 32)["durum"] == "tanimsiz_alan")
kontrol("…ama firmaya özel (anahtarlı) paket her alan adında çalışır", sor_genel("https://herhangi.example", kod=anahtar_d, ogrenci="9" * 32)["durum"] == "ok")
kontrol("kapalı firmaya, açık pencere olsa da alan adı otomatik bağlanmaz", sor_genel("https://yeni-alan.test")["durum"] == "tanimsiz_alan")
kontrol("kapalı firmada otomatik bağlama başlatılamaz", "doğrulaması kapalı" in baslat(dfid).text)
panel_html = c.get("/panel").text
kontrol("'Tanınmayan alan adları' listesinde kapalı firma seçilemez", ">Doğrulamasız Firma</option>" not in panel_html and "yeni-alan.test" in panel_html)
yid_alan = int(re.search(r"<strong>yeni-alan\.test</strong>.*?/panel/alan/(\d+)/ata", panel_html, re.S).group(1))
kontrol("kapalı firmaya alan adı atanamaz", "doğrulaması kapalı" in c.post(f"/panel/alan/{yid_alan}/ata", data={"csrf": t, "firma_id": str(dfid)}, follow_redirects=True).text)
c.post(f"/panel/firma/{dfid}/portal", data={"csrf": t, "islem": "olustur"})
tokd = re.search(r'/musteri/([\w-]+)</span>', c.get(f"/panel/firma/{dfid}").text).group(1)
pk2 = TestClient(app, follow_redirects=False)
kontrol("müşteri sayfasında 'firmaya özel paket' notu görünür, alan adı uyarısı yok", "firmanıza özeldir" in pk2.get(f"/musteri/{tokd}").text and "LMS adresiniz henüz tanımlı değil" not in pk2.get(f"/musteri/{tokd}").text)
r = pk2.get(f"/musteri/{tokd}/paket/{kid}")
dz = zipfile.ZipFile(io.BytesIO(r.content)); dh = dz.read("index.html").decode()
kontrol("kapalı firma müşteri sayfasından anahtarlı paket indirir (genel değil)", r.status_code == 200 and anahtar_d in dh and "-genel-" not in r.headers["content-disposition"])
kontrol("…ve geçmişe 'firmaya özel paket' yazılır", "firmaya özel paket indirildi" in c.get(f"/panel/firma/{dfid}").text)
c.post(f"/panel/firma/{dfid}/guncelle", data={"csrf": t, "ad": "Doğrulamasız Firma", "notlar": "", "aktif": "1", "dogrulama": "alan"})
kontrol("yeniden açınca alan adı kutusu geri gelir ve önceki alan adı tanınır", "dogrulamasiz.test" in alan_kutusu(dfid) and sor_genel("https://dogrulamasiz.test", ogrenci="9" * 32)["durum"] == "ok")
kontrol("kapalıyken bağlanmamış: pencere açıkken kapatılan firmaya yeni-alan.test yazılmadı", "yeni-alan.test" not in alan_kutusu(dfid))
iptal(dfid)
core.KOD_GIRISI = True

print("Tablo biçimli eğitim atama ve toplu atama")
tf = yeni_firma("Tablo Firması")
html = c.get(f"/panel/firma/{tf}").text
kontrol("atama tablo biçiminde: tümünü seç/kaldır, sayaç ve satır başına bitiş/adet", all(x in html for x in ("data-secim-grup", "data-tumunu-sec", "data-tumunu-kaldir", "data-hepsi", "data-sayac", 'name="bitis_%d"' % kid, 'name="adet_%d"' % kid)))
kontrol("panel.js sunuluyor ve sayfaya bağlı", c.get("/static/panel.js").status_code == 200 and 'src="/static/panel.js"' in html)
bit1, bit2 = core.ay_ekle(core.bugun(), 6), core.ay_ekle(core.bugun(), 24)
c.post(f"/panel/firma/{tf}/lisans-ekle", data={"csrf": t, "kurs_id": [str(kid), str(kid2)], "baslangic": core.bugun().isoformat(),
        f"bitis_{kid}": bit1.isoformat(), f"adet_{kid}": "3", f"bitis_{kid2}": bit2.isoformat(), f"adet_{kid2}": "7"})
page = c.get(f"/panel/firma/{tf}").text
kontrol("her eğitime satıra özel bitiş tarihi uygulanır", f'name="bitis" value="{bit1.isoformat()}"' in page and f'name="bitis" value="{bit2.isoformat()}"' in page)
kontrol("her eğitime satıra özel kullanıcı adedi uygulanır (3 ve 7)", 'name="adet" min="1" value="3"' in page and 'name="adet" min="1" value="7"' in page)
r = c.post(f"/panel/firma/{tf}/lisans-ekle", data={"csrf": t, "kurs_id": [str(kid)], "baslangic": core.bugun().isoformat(), f"bitis_{kid}": bit1.isoformat(), f"adet_{kid}": "3"}, follow_redirects=True)
kontrol("zaten lisanslı eğitim atlanır ve bildirilir", "zaten vardı" in r.text)
tf2 = yeni_firma("Tablo Firması 2")
r = c.post(f"/panel/firma/{tf2}/lisans-ekle", data={"csrf": t, "kurs_id": [str(kid), str(kid2)], "baslangic": core.bugun().isoformat(),
        f"bitis_{kid}": bit1.isoformat(), f"adet_{kid}": "5", f"bitis_{kid2}": bit1.isoformat(), f"adet_{kid2}": "0"}, follow_redirects=True)
kontrol("bir satır hatalıysa hiçbiri eklenmez (hata eğitim adını söyler)", "Başka Kurs" in r.text and "adet 1 veya fazla" in r.text and "henüz lisansı yok" in c.get(f"/panel/firma/{tf2}").text)
r = c.post(f"/panel/firma/{tf2}/lisans-ekle", data={"csrf": t, "baslangic": core.bugun().isoformat()}, follow_redirects=True)
kontrol("hiç eğitim seçilmezse uyarı verilir", "En az bir eğitim seçin" in r.text)

tb1, tb2 = yeni_firma("Toplu Bir"), yeni_firma("Toplu İki")
ta = c.get("/panel/toplu-atama").text
kontrol("toplu atama sayfası iki tablo ve ikişer 'tümünü seç/kaldır' içerir", ta.count("data-tumunu-sec") == 2 and ta.count("data-tumunu-kaldir") == 2 and ta.count("data-hepsi") == 2)
kontrol("etkin firmalar listelenir, devre dışı firma listelenmez", "Toplu Bir" in ta and "Toplu İki" in ta and "Uyarı Pasif Firma" not in ta)
r = c.post("/panel/toplu-atama", data={"csrf": t, "firma_id": [str(tb1), str(tb2)], "kurs_id": [str(kid), str(kid2)], "baslangic": core.bugun().isoformat(),
        "bitis": bit2.isoformat(), "adet": "4"}, follow_redirects=True)
kontrol("2 firma × 2 eğitim = 4 lisans eklenir", "2 firma × 2 eğitim: 4 lisans eklendi" in r.text, r.text[r.text.find("mesaj"):r.text.find("mesaj") + 160])
kontrol("lisanslar firmalara yazıldı (adet 4)", "Başka Kurs" in c.get(f"/panel/firma/{tb1}").text and 'name="adet" min="1" value="4"' in c.get(f"/panel/firma/{tb2}").text)
r = c.post("/panel/toplu-atama", data={"csrf": t, "firma_id": [str(tb1), str(tb2)], "kurs_id": [str(kid), str(kid2)], "baslangic": core.bugun().isoformat(), "bitis": bit2.isoformat(), "adet": "4"}, follow_redirects=True)
kontrol("tekrar atanınca olanlar atlanır, bildirilir", "0 lisans eklendi" in r.text and "4 firma/eğitim çifti zaten vardı" in r.text)
kontrol("firma veya eğitim seçilmezse hata", "En az bir firma ve bir eğitim" in c.post("/panel/toplu-atama", data={"csrf": t, "firma_id": [str(tb1)], "baslangic": core.bugun().isoformat(), "bitis": bit2.isoformat(), "adet": "4"}, follow_redirects=True).text)
kontrol("geçersiz adet reddedilir", "Adet 1 veya fazla" in c.post("/panel/toplu-atama", data={"csrf": t, "firma_id": [str(tb1)], "kurs_id": [str(kid)], "baslangic": core.bugun().isoformat(), "bitis": bit2.isoformat(), "adet": "0"}, follow_redirects=True).text)
kontrol("toplu atama geçmişe yazılır", "toplu atama" in c.get(f"/panel/firma/{tb1}").text)

print("Çok kullanıcılı panel: roller, izinler, oturumlar")
import app.main as m
def yeni_istemci():
    return TestClient(app, follow_redirects=False)
def giris(cl, kul, parola):
    return cl.post("/panel/giris", data={"kullanici": kul, "parola": parola, "csrf": csrf(cl=cl)})
def gecici(html):
    return re.search(r'class="anahtar" style="font-size:20px">([^<]+)<', html).group(1)
t = csrf("/panel")
r = c.post("/panel/kullanici/yeni", data={"csrf": t, "kullanici": "ayse", "ad_soyad": "Ayşe Yılmaz", "rol": "yonetici", "parola": ""})
kontrol("admin kullanıcı ekler, geçici parola bir kez gösterilir", r.status_code == 200 and len(gecici(r.text)) >= 10)
gp = gecici(r.text)
kontrol("geçersiz kullanıcı adı reddedilir", "3–40" in c.post("/panel/kullanici/yeni", data={"csrf": t, "kullanici": "Ay Şe", "rol": "yonetici"}, follow_redirects=True).text)
kontrol("kullanıcı adını içeren parola reddedilir", "kullanıcı adını" in c.post("/panel/kullanici/yeni", data={"csrf": t, "kullanici": "mehmet", "rol": "admin", "parola": "Mehmet-Guclu-1"}, follow_redirects=True).text)
ay = yeni_istemci()
kontrol("yönetici geçici parolayla girer", giris(ay, "ayse", gp).status_code == 303)
kontrol("…ama önce parolasını değiştirmek zorunda", ay.get("/panel").headers.get("location") == "/panel/profil")
ta = csrf("/panel/profil", ay)
ay.post("/panel/profil/parola", data={"csrf": ta, "mevcut": gp, "yeni": "Kendi-Gizli-Parola-9", "yeni2": "Kendi-Gizli-Parola-9"})
kontrol("…değiştirince panel açılır", ay.get("/panel").status_code == 200)
ta = csrf("/panel", ay)

# yönetici yapabilir
r = ay.post("/panel/firma/yeni", data={"csrf": ta, "ad": "Ayşe'nin Firması"})
kontrol("yönetici firma ekleyebilir", r.status_code == 303)
afid = int(re.search(r"/panel/firma/(\d+)", r.headers["location"]).group(1))
r = ay.post(f"/panel/firma/{afid}/lisans-ekle", data={"csrf": ta, "kurs_id": [str(kid)], "baslangic": core.bugun().isoformat(), "bitis": core.ay_ekle(core.bugun(), 6).isoformat(), "adet": "5"})
kontrol("yönetici lisans ekleyebilir", r.status_code == 303 and "Örnek A.Ş." not in r.text)
alid = int(re.search(r"/panel/lisans/(\d+)/guncelle", ay.get(f"/panel/firma/{afid}").text).group(1))
kontrol("yönetici süre uzatabilir", ay.post(f"/panel/lisans/{alid}/uzat", data={"csrf": ta, "ay": "6"}).status_code == 303)
kontrol("yönetici SCORM paketi indirebilir", ay.get(f"/panel/firma/{afid}/paket/{alid}", params={"surum": "1.2", "adres": "https://x.test"}).status_code == 200)
kontrol("yönetici genel paketi de indirebilir", ay.get(f"/panel/kurs/{kid}/genel-paket", params={"surum": "2004", "adres": "https://x.test"}).status_code == 200)
kontrol("yönetici tanınmayan alan adını atayabilir (firma_yaz)", ay.post("/panel/alan/99999/sil", data={"csrf": ta}).status_code == 303)
kontrol("yönetici uyarılar ekranını görür", ay.get("/panel/uyarilar").status_code == 200)
kontrol("yönetici toplu atama sayfasını görür", ay.get("/panel/toplu-atama").status_code == 200)
kontrol("yönetici firma sayfası bağlantısı oluşturabilir", ay.post(f"/panel/firma/{afid}/portal", data={"csrf": ta, "islem": "olustur"}).status_code == 303)
kontrol("yönetici otomatik bağlamayı başlatıp iptal edebilir", ay.post(f"/panel/firma/{afid}/aktivasyon", data={"csrf": ta, "gun": "3"}).status_code == 303 and ay.post(f"/panel/firma/{afid}/aktivasyon-iptal", data={"csrf": ta}).status_code == 303)
# yönetici yapamaz
kontrol("yönetici kullanıcı sayfasını göremez (403)", ay.get("/panel/kullanicilar").status_code == 403)
kontrol("yönetici günlüğü göremez (403)", ay.get("/panel/gunluk").status_code == 403)
kontrol("yönetici kurs ekleyemez (403)", ay.post("/panel/kurs/yeni", data={"csrf": ta, "ad": "Yeni Kurs"}).status_code == 403)
kontrol("yönetici kursu düzenleyemez (403)", ay.post(f"/panel/kurs/{kid}/guncelle", data={"csrf": ta, "ad": "x", "videolar": ""}).status_code == 403)
kontrol("yönetici anahtarı yenileyemez (403)", ay.post(f"/panel/firma/{afid}/anahtar-yenile", data={"csrf": ta}).status_code == 403)
kontrol("yönetici kendini admin yapamaz (403)", ay.post("/panel/kullanici/1/guncelle", data={"csrf": ta, "rol": "admin", "aktif": "1"}).status_code == 403)
kontrol("kurs listesi görünür ama düzenleme formu yok", "Yeni kurs" not in ay.get("/panel/kurslar").text and "<textarea" not in ay.get(f"/panel/kurs/{kid}").text)
kontrol("firma sayfasında 'Anahtarı yenile' düğmesi yok", "Anahtarı yenile" not in ay.get(f"/panel/firma/{afid}").text)
kontrol("geçmişte işlemi yapan görünür (ayse)", "ayse" in c.get(f"/panel/firma/{afid}").text)
g = c.get("/panel/gunluk")
kontrol("admin günlükte giriş ve işlemleri görür", g.status_code == 200 and "Giriş yaptı" in g.text and "ayse" in g.text)

# admin kısıtları ve oturum kontrolü
kontrol("admin kendi rolünü düşüremez", (c.post("/panel/kullanici/1/guncelle", data={"csrf": t, "rol": "yonetici", "aktif": ""}), c.get("/panel/kullanicilar").status_code)[1] == 200)
ay_id = int(re.search(r"/panel/kullanici/(\d+)/guncelle[^>]*>(?:(?!</form>).)*value=\"Ayşe Yılmaz\"", c.get("/panel/kullanicilar").text, re.S).group(1))
c.post(f"/panel/kullanici/{ay_id}/guncelle", data={"csrf": t, "ad_soyad": "Ayşe Yılmaz", "rol": "yonetici", "aktif": ""})
kontrol("devre dışı bırakılan kullanıcının açık oturumu anında düşer", ay.get("/panel").status_code == 303 and "/panel/giris" in ay.get("/panel").headers["location"])
_d = yeni_istemci(); giris(_d, "ayse", "Kendi-Gizli-Parola-9")
kontrol("devre dışı kullanıcı doğru parolayla bile giremez", _d.get("/panel").status_code == 303 and "/panel/giris" in _d.get("/panel").headers["location"])
c.post(f"/panel/kullanici/{ay_id}/guncelle", data={"csrf": t, "ad_soyad": "Ayşe Yılmaz", "rol": "yonetici", "aktif": "1"})
ay2 = yeni_istemci()
kontrol("yeniden etkinleştirilince tekrar girebilir", giris(ay2, "ayse", "Kendi-Gizli-Parola-9").headers["location"] == "/panel" and ay2.get("/panel").status_code == 200)
r = c.post(f"/panel/kullanici/{ay_id}/parola-sifirla", data={"csrf": t, "parola": ""})
gp2 = gecici(r.text)
kontrol("parola sıfırlanınca açık oturum düşer", ay2.get("/panel").status_code == 303)
ay3 = yeni_istemci(); giris(ay3, "ayse", "Kendi-Gizli-Parola-9")
kontrol("eski parola çalışmaz", ay3.get("/panel").status_code == 303 and "/panel/giris" in ay3.get("/panel").headers["location"])
ay3 = yeni_istemci(); giris(ay3, "ayse", gp2)
kontrol("sıfırlanan parola geçerli ama değişim zorunlu", ay3.get("/panel").headers.get("location") == "/panel/profil")

# ikinci admin: rol devri
r = c.post("/panel/kullanici/yeni", data={"csrf": t, "kullanici": "mehmet", "ad_soyad": "Mehmet", "rol": "admin", "parola": "Guclu-Parola-77"})
kontrol("parolayı elle yazarak kullanıcı eklenir", r.status_code == 303)
me = yeni_istemci(); giris(me, "mehmet", "Guclu-Parola-77")
tm = csrf("/panel/profil", me)
me.post("/panel/profil/parola", data={"csrf": tm, "mevcut": "Guclu-Parola-77", "yeni": "Ozel-Gizli-Sifre-5", "yeni2": "Ozel-Gizli-Sifre-5"})
kontrol("ikinci admin kullanıcı yönetebilir", me.get("/panel/kullanicilar").status_code == 200)
tm = csrf("/panel", me)
me.post("/panel/kullanici/1/guncelle", data={"csrf": tm, "rol": "yonetici", "aktif": "1"})
kontrol("ikinci admin ilk admini yöneticiye düşürünce onun oturumu hemen kapanır", c.get("/panel/kullanicilar").status_code == 303)
_a = yeni_istemci(); giris(_a, "admin", "Yeni-Parola-2026")
kontrol("düşürülen kullanıcı artık yönetici yetkisinde (kullanıcı sayfası 403)", _a.get("/panel/kullanicilar").status_code == 403 and _a.get("/panel").status_code == 200)

# kaba kuvvet kilidi
m._basarisiz.clear()
x = yeni_istemci()
for _ in range(5):
    giris(x, "mehmet", "yanlis-parola")
r = x.get(giris(x, "mehmet", "Ozel-Gizli-Sifre-5").headers["location"])
kontrol("5 hatalı denemeden sonra doğru parola bile geçici olarak engellenir", "Çok fazla hatalı deneme" in x.get("/panel/giris").text or "Çok fazla" in r.text)
m._basarisiz.clear()

print("\nSONUÇ:", "TÜM TESTLER GEÇTİ" if kontrol.hata == 0 else f"{kontrol.hata} TEST BAŞARISIZ")
sys.exit(1 if kontrol.hata else 0)
