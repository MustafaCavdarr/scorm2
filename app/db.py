"""Veritabanı modelleri. Varsayılan SQLite; DATABASE_URL ile Postgres'e geçilir."""
import datetime as dt
import os

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Integer, String, Text,
                        UniqueConstraint, create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./lisans.db")
for eski in ("postgres://", "postgresql://"):
    if DATABASE_URL.startswith(eski):
        DATABASE_URL = "postgresql+psycopg://" + DATABASE_URL[len(eski):]

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {},
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def simdi():
    """UTC, saat dilimsiz (SQLite ile uyumlu)."""
    return dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Firma(Base):
    __tablename__ = "firmalar"
    id: Mapped[int] = mapped_column(primary_key=True)
    ad: Mapped[str] = mapped_column(String(200), unique=True)
    anahtar: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    notlar: Mapped[str] = mapped_column(Text, default="")
    alan_adlari: Mapped[str] = mapped_column(Text, default="")  # firmanın LMS alan adları (virgülle; *.ornek.com jokeri)
    alan_dogrulama: Mapped[bool] = mapped_column(Boolean, default=True)  # True: genel paket, LMS alan adıyla doğrulanır; False: firmaya özel (anahtarlı) paket
    portal_token: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)  # müşteri sayfası bağlantısı
    aktivasyon_bitis: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)  # açıksa: ilk tanınmayan alan adı bu firmaya otomatik bağlanır
    olusturma: Mapped[dt.datetime] = mapped_column(DateTime, default=simdi)
    lisanslar: Mapped[list["Lisans"]] = relationship(back_populates="firma", cascade="all, delete-orphan")


class Kurs(Base):
    __tablename__ = "kurslar"
    id: Mapped[int] = mapped_column(primary_key=True)
    kod: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    ad: Mapped[str] = mapped_column(String(300))
    videolar_json: Mapped[str] = mapped_column(Text, default="[]")
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)


class Lisans(Base):
    """Bir firmanın bir kurs için lisansı. Yenileme = bitiş tarihini uzatmak."""
    __tablename__ = "lisanslar"
    __table_args__ = (UniqueConstraint("firma_id", "kurs_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    firma_id: Mapped[int] = mapped_column(ForeignKey("firmalar.id"))
    kurs_id: Mapped[int] = mapped_column(ForeignKey("kurslar.id"))
    baslangic: Mapped[dt.date] = mapped_column(Date)
    bitis: Mapped[dt.date] = mapped_column(Date)
    adet: Mapped[int] = mapped_column(Integer)
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    firma: Mapped[Firma] = relationship(back_populates="lisanslar")
    kurs: Mapped[Kurs] = relationship()
    kullanimlar: Mapped[list["Kullanim"]] = relationship(back_populates="lisans", cascade="all, delete-orphan")


class Kullanim(Base):
    """Lisans koltuğu: bir öğrenci (kimliğin özeti) bir koltuk kaplar."""
    __tablename__ = "kullanimlar"
    __table_args__ = (UniqueConstraint("lisans_id", "ogrenci_hash"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    lisans_id: Mapped[int] = mapped_column(ForeignKey("lisanslar.id"), index=True)
    ogrenci_hash: Mapped[str] = mapped_column(String(64))
    kaynak: Mapped[str] = mapped_column(String(10), default="lms")  # lms | cihaz
    ilk_giris: Mapped[dt.datetime] = mapped_column(DateTime, default=simdi)
    son_giris: Mapped[dt.datetime] = mapped_column(DateTime, default=simdi)
    giris_sayisi: Mapped[int] = mapped_column(Integer, default=1)
    lisans: Mapped[Lisans] = relationship(back_populates="kullanimlar")


class PanelKullanici(Base):
    """Panele giren kişiler. Roller: admin, yonetici (izinler app/auth.py'de)."""
    __tablename__ = "panel_kullanicilari"
    id: Mapped[int] = mapped_column(primary_key=True)
    kullanici: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    ad_soyad: Mapped[str] = mapped_column(String(120), default="")
    parola_hash: Mapped[str] = mapped_column(String(300))
    rol: Mapped[str] = mapped_column(String(20), default="yonetici")
    aktif: Mapped[bool] = mapped_column(Boolean, default=True)
    parola_degistir: Mapped[bool] = mapped_column(Boolean, default=False)  # sonraki girişte parola değiştirmek zorunda
    oturum_no: Mapped[int] = mapped_column(Integer, default=1)  # artınca açık oturumlar düşer
    olusturma: Mapped[dt.datetime] = mapped_column(DateTime, default=simdi)
    son_giris: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)


class TanimsizAlan(Base):
    """Genel paket bir firmaya bağlı olmayan bir alan adından açıldı; panelde firmaya atanabilir."""
    __tablename__ = "tanimsiz_alanlar"
    id: Mapped[int] = mapped_column(primary_key=True)
    alan: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    kurs_kodu: Mapped[str] = mapped_column(String(100), default="")
    ilk: Mapped[dt.datetime] = mapped_column(DateTime, default=simdi)
    son: Mapped[dt.datetime] = mapped_column(DateTime, default=simdi)
    sayi: Mapped[int] = mapped_column(Integer, default=1)


class Olay(Base):
    """Panelde yapılan değişikliklerin geçmişi (yenileme, adet değişimi vb.)."""
    __tablename__ = "olaylar"
    id: Mapped[int] = mapped_column(primary_key=True)
    zaman: Mapped[dt.datetime] = mapped_column(DateTime, default=simdi)
    firma_id: Mapped[int | None] = mapped_column(ForeignKey("firmalar.id"), nullable=True, index=True)
    lisans_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    metin: Mapped[str] = mapped_column(Text)
    kullanici: Mapped[str | None] = mapped_column(String(60), nullable=True)  # işlemi yapan panel kullanıcısı


def baglanti_bekle(deneme: int = 30, bekleme: float = 2.0):
    """Veritabanı henüz hazır değilse (platform ikisini aynı anda başlatabilir) en fazla ~1 dakika bekler."""
    import time
    from sqlalchemy import text
    for i in range(deneme):
        try:
            with engine.connect() as k:
                k.execute(text("SELECT 1"))
            return
        except Exception:
            if i == deneme - 1:
                raise
            time.sleep(bekleme)


def tablolari_olustur():
    baglanti_bekle()
    Base.metadata.create_all(engine)
    # Eski kurulumlar için küçük geçiş: olaylar.kullanici sütunu sonradan eklendi.
    from sqlalchemy import inspect, text
    sutunlar = {c["name"] for c in inspect(engine).get_columns("olaylar")}
    if "kullanici" not in sutunlar:
        with engine.begin() as bag:
            bag.execute(text("ALTER TABLE olaylar ADD COLUMN kullanici VARCHAR(60)"))
    firma_sutunlari = {c["name"] for c in inspect(engine).get_columns("firmalar")}
    if "alan_adlari" not in firma_sutunlari:
        with engine.begin() as bag:
            bag.execute(text("ALTER TABLE firmalar ADD COLUMN alan_adlari TEXT DEFAULT ''"))
    if "aktivasyon_bitis" not in firma_sutunlari:
        with engine.begin() as bag:
            bag.execute(text("ALTER TABLE firmalar ADD COLUMN aktivasyon_bitis TIMESTAMP"))
    if "alan_dogrulama" not in firma_sutunlari:
        acik = "TRUE" if engine.dialect.name == "postgresql" else "1"
        with engine.begin() as bag:
            bag.execute(text(f"ALTER TABLE firmalar ADD COLUMN alan_dogrulama BOOLEAN DEFAULT {acik}"))
            bag.execute(text(f"UPDATE firmalar SET alan_dogrulama = {acik} WHERE alan_dogrulama IS NULL"))
    if "portal_token" not in firma_sutunlari:
        with engine.begin() as bag:
            bag.execute(text("ALTER TABLE firmalar ADD COLUMN portal_token VARCHAR(64)"))
            bag.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_firmalar_portal_token ON firmalar (portal_token)"))
