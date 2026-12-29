"""app/paket.py'yi paket üretici (scorm_uretici.py) içindeki şablondan yeniden üretir.
Oynatıcı tasarımını scorm_uretici.py'de değiştirirseniz bunu çalıştırın:
    python tools/senkronla.py ../yodea_scorm/scorm_uretici.py
"""
import sys
from pathlib import Path

kaynak = Path(sys.argv[1] if len(sys.argv) > 1 else "../yodea_scorm/scorm_uretici.py").read_text(encoding="utf-8")


def kes(bas: str, son: str) -> str:
    a = kaynak.index(bas)
    return kaynak[a:kaynak.index(son, a)].rstrip() + "\n"


parcalar = [
    kes("def js_json(obj):", "\n\n\n"),
    kes('SCO_TEMPLATE = r"""', "# --------------------------------------------------------------------------\n# Manifest ve paket"),
    kes("def build_manifest", "def main():"),
]
BASLIK = '''"""SCORM paketi üretimi (panelden indirme için).
BU DOSYA ÜRETİLMİŞTİR: şablon ve manifest kodu paket üreticideki (scorm_uretici.py) ile aynıdır.
Değiştirmek için scorm_uretici.py'yi düzenleyip `python tools/senkronla.py <yol>` çalıştırın.
"""
import hashlib
import html
import io
import json
import re
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape


def slug(metin):
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return re.sub(r"[^a-z0-9]+", "-", metin.translate(tr).lower()).strip("-") or "kurs"


'''
SON = '''

def paket_uret(kurs_adi, kurs_kodu, firma_anahtar, api_adresi, surum, logo_yolu, oran=0.9, oto_gec="mp4", tolerans=72):
    """Lisanslı SCORM paketini (ZIP baytları) üretir. Videolar pakete yazılmaz."""
    logo = Path(logo_yolu)
    logo_adi = "logo" + logo.suffix.lower() if logo.exists() else None
    cfg = {"kurs": kurs_adi, "oran": oran, "surum": surum, "otoGec": oto_gec, "videolar": [], "lisans": True,
           "api": api_adresi, "anahtar": firma_anahtar, "kursKodu": kurs_kodu, "tolerans": tolerans}
    index = build_index_html(kurs_adi, cfg, logo_adi, "")
    paket_id = "YDA-" + slug(kurs_adi)[:40] + "-" + hashlib.md5((firma_anahtar + kurs_kodu).encode()).hexdigest()[:6]
    manifest = build_manifest(paket_id, kurs_adi, [{"baslik": kurs_adi, "dosya": "index.html"}],
                              [f"assets/{logo_adi}"] if logo_adi else [], surum)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("imsmanifest.xml", manifest)
        z.writestr("index.html", index)
        if logo_adi:
            z.write(logo, f"assets/{logo_adi}")
    return tampon.getvalue()
'''
Path("app/paket.py").write_text(BASLIK + "\n\n".join(parcalar) + SON, encoding="utf-8")
print("app/paket.py yazıldı")
