# Yodea Lisans Sunucusu

SCORM paketlerinin her açılışta danıştığı lisans sunucusu ve yönetim paneli.
Panelde firma, kurs, lisans süresi ve kullanıcı adedini yönetirsiniz; değişiklikler paketleri
yeniden üretmeden, bir sonraki açılışta etkili olur.

## Nasıl çalışır
1. Paket açılınca LMS'ten öğrenci kimliğini okur, **özetini (SHA-256)** alır ve sunucuya şunu gönderir:
   lisans anahtarı + kurs kodu + kimlik özeti. Ad/soyad gönderilmez.
2. Sunucu şunlara bakar: firma aktif mi, kurs yayında mı, lisans aktif ve tarih aralığında mı
   (Türkiye saatiyle, sunucu saatine göre), koltuk var mı.
3. Cevap `ok` ise video listesi de gelir (videolar pakette değil, sunucuda durur). Değilse paket Yodea
   tasarımında bir hata ekranı gösterir ("Lisans süreniz dolmuştur … lisans yenilemesi yapılmalıdır").
4. **Koltuk** = lisans süresi içinde giriş yapan farklı öğrenci. Aynı öğrenci tekrar girerse yeni
   koltuk harcamaz. Panelden tek tek koltuk serbest bırakılabilir. Adet, kullanılandan düşük
   yapılırsa mevcut kullanıcılar devam eder, yeni kullanıcı alınmaz.
5. Sunucuya ulaşılamazsa son başarılı kontrol 72 saat (paket üretirken `--tolerans-saat`) geçerli sayılır;
   sunucu açıkça "dolmuş / adet aşıldı / iptal" derse bu tolerans devreye girmez.
6. LMS öğrenci kimliği göndermezse cihaz başına rastgele bir kimlik kullanılır (panelde "Cihaz" yazar);
   bu durumda koltuk sayısı kişiyi değil tarayıcıyı sayar.

## Hızlı deneme (kendi bilgisayarınızda)
    pip install -r requirements.txt
    cp .env.example .env   # SECRET_KEY ve ilk admin için ADMIN_PASSWORD'ü doldurun
    set -a; . ./.env; set +a
    uvicorn app.main:app --port 8000
    # panel: http://localhost:8000/panel   (varsayılan SQLite: lisans.db)

## Render'da test yayını (ücretsiz, yalnızca deneme için)
Depoda `render.yaml` (Blueprint), `Dockerfile` ve `.dockerignore` hazırdır. Adımlar:
1. ZIP'i **temiz bir klasöre** çıkarın (içinde `venv`, `lisans.db`, `.env` olmasın) ve içindekileri bir GitHub deposuna (Private) yükleyin.
2. Render'da **New → Blueprint** ile depoyu seçin. Render `render.yaml`'ı okur, bir web servisi ve bir Postgres oluşturur;
   `ADMIN_PASSWORD` değerini sorar (ilk girişte değiştirilir).
3. Dağıtım bitince `https://<servis-adı>.onrender.com/health` → `{"ok":true}`; panel: `/panel`.
4. Paket adresi otomatik olarak bu `https://...onrender.com` adresi önerilir (proxy başlıkları okunur).

**Ücretsiz plan sınırları (Render dokümanına göre):** 15 dakika trafik yoksa servis uyur, uyanması yaklaşık bir dakika sürer; dosya sistemi geçicidir
(bu yüzden SQLite değil Postgres kullanılır); ücretsiz Postgres oluşturulduktan **30 gün sonra sona erer**, 14 günlük süre sonunda silinir ve yedeği yoktur.
Gerçek müşteri verisi koymayın. Paket, sunucudan 10 saniyede cevap alamazsa "ulaşılamadı + Tekrar dene" gösterir; uyuyan sunucuyu test öncesi
`/health` adresini açarak uyandırın.

## Sunucuya kurulum (tek komut)
Ubuntu 22.04/24.04 (veya Debian) bir sunucuda, ZIP'i çıkardığınız klasörde:

    sudo bash sunucu_kur.sh lisans.firmaniz.com.tr

Betik sırayla: alan adının bu sunucuya bakıp bakmadığını kontrol eder, rastgele gizli anahtarlar ve ilk admin parolası üretir
(`.env`), Docker'ı kurar, güvenlik duvarını (SSH, 80, 443) ayarlar, uygulamayı Postgres ve otomatik https ile başlatır,
hazır olunca başlangıç parolasını `.env` dosyasından siler ve her gece 03:00'te veritabanı yedeği alacak zamanlanmış görevi ekler.
Sonunda panel adresini ve geçici admin parolasını ekrana yazar. Betik, `.env` zaten varsa üzerine yazmaz.
Not: Bu betik yazıldı ve dosya üretimi denendi, ancak gerçek bir sunucuda (Docker kurulumu, https sertifikası) çalıştırılıp denenmedi.

## Kalıcı kurulum (sunucuda, Docker + Postgres + otomatik https), elle
1. Alan adınızı (ör. lisans.firmaniz.com.tr) sunucunun IP'sine yönlendirin.
2. `Caddyfile` içindeki alan adını değiştirin; `.env.example` dosyasını `.env` yapıp doldurun.
3. `docker compose up -d --build`
4. Panel: `https://alan-adiniz/panel`
Not: Docker dosyaları bu ortamda çalıştırılıp denenmedi; uygulamanın kendisi (SQLite ile) test edildi.

**Yedekleme:** `docker compose exec db pg_dump -U lisans lisans > yedek-$(date +%F).sql` (günlük çalıştırın).
**Güncelleme:** tablolar ilk açılışta otomatik oluşur; ileride tablo yapısı değişirse Alembic gibi bir
geçiş aracı gerekir.

## Genel paket (kurs başına tek paket, firmaya panelden atama)
Her firma için ayrı paket üretmek zorunda değilsiniz. **Kurslar** sayfasından kurs başına bir kez "genel paket" indirin
(içinde firma anahtarı ve video bağlantısı yoktur) ve aynı paketi tüm firmalara verin. Paket her açılışta sunucuya
**hangi alan adından açıldığını** (tarayıcının gönderdiği `Origin` başlığı) bildirir; sunucu bunu firmanın
**LMS alan adlarıyla** eşleştirip o firmanın lisansını (süre, adet) uygular.

**Önerilen akış (müşteri hiçbir şey görmez, ona bir şey iletmenize gerek yok):**
1. Firmaya lisansı ekleyin (kurs, süre, adet).
2. Firma sayfasında **"Otomatik alan adı bağlama" → Başlat** (varsayılan 7 gün). Kurslar sayfasından genel paketi indirip firmaya verin.
3. Firmadaki ilk kişi paketi LMS'inde açtığında, açıldığı alan adı **kendiliğinden o firmaya bağlanır** ve pencere kapanır; eğitim ilk açılışta sorunsuz gelir.
4. Kontrol: firma sayfasındaki "LMS alan adları" kutusunda alan adı görünür, geçmişte "otomatik bağlandı" yazar. Yanlışsa kutudan silin.

Otomatik bağlama yalnızca **bu kurs için lisanslı tek bir firmanın** penceresi açıkken çalışır; aynı kurs için iki firma bekliyorsa karışmasın diye bağlanmaz.
Pencereyi açmayı unutursanız öğrenci teknik bir ekran görmez; sade bir "Eğitim henüz etkinleştirilmedi" mesajı ve **Tekrar dene** düğmesi görür.
O alan adı Firmalar sayfasının üstünde **"Tanınmayan alan adları"** kutusunda belirir; firmayı seçip **Ata**'ya basın, öğrenci "Tekrar dene"ye basınca eğitim açılır.
(Alan adını önceden biliyorsanız firma sayfasındaki "LMS alan adları" kutusuna da yazabilirsiniz.)

`*.musteri.com` hem musteri.com'u hem tüm alt alan adlarını kapsar. Aynı alan adı iki firmaya verilemez.
Lisans kontrolü (süre, adet, iptal) anahtarlı paketle birebir aynıdır.

**Sınırlar (önemli):**
- **İlk açan kazanır:** Otomatik bağlama, pencere açıkken ilk açılan alan adını firmaya bağlar. Pencereyi paketi teslim etmeden hemen
  önce açın, kısa tutun ve bağlanan alan adını kontrol edin. Pencere ilk bağlamadan sonra kapanır; müşterinin birden fazla alan adı
  varsa (ör. hem LMS hem içerik alan adı) diğerlerini firma sayfasından elle ekleyin.
- Alan adı, paketin **çalıştığı** adrestir (LMS'in içeriği sunduğu alan adı). Müşteri kendi alan adında barındırıyorsa
  (Moodle vb.) sorunsuzdur. LMS içeriği birçok müşterinin paylaştığı **ortak bir alan adından** sunuyorsa (bazı SaaS LMS'ler,
  SCORM Cloud gibi test siteleri) bağlamak başka müşterilere de yayılır: bu alan adlarını `.env` içindeki
  `PAYLASILAN_ALANLAR` listesine yazın (otomatik bağlanmaz, Tanınmayan listesinde elle karar verirsiniz). Paket dosyadan açılırsa
  (`null` kaynak) firma ayırt edilemez. Bu durumlar için firmaya özel (anahtarlı) paket kullanın veya `KOD_GIRISI=1` yapın:
  öğrenciden lisans kodu (firma sayfasındaki `YDA-…` anahtarı) istenir; kod o tarayıcıda hatırlanır.
- `Origin` başlığını tarayıcıdaki kod değiştiremez, ama sunucuya doğrudan (curl gibi bir araçla) istek atan biri istediği
  değeri gönderebilir. Alan adı eşleme bir güvenlik duvarı değil, **lisans atama kolaylığıdır**; süre ve adet sınırı yine
  geçerlidir. Videoların korunması için yine imzalı video adresleri gerekir (aşağıda).
- Aynı öğrenci hem genel hem anahtarlı paketle girerse iki koltuk sayılabilir (kimlik özeti farklı tuzlanır).
- Komut satırı: `python scorm_uretici.py liste.csv --api-adresi https://... --genel`

## Uyarılar ekranı
Panelde **Uyarılar** (menüde kırmızı sayı rozetiyle): lisans süresi **30 günden az kalan** (`UYARI_GUN`, varsayılan 30) veya **dolmuş** eğitimleri
hem **firmaya göre** hem **eğitime göre** listeler; en acil olan başta. Her satırdan "Süreyi uzat" ile yenileyebilirsiniz.
Yalnızca etkin firma ve etkin lisanslar sayılır (devre dışı bırakılanlar uyarı üretmez).

## Firma sayfası (müşteri bağlantısı)
Firma sayfasında **"Firma sayfası bağlantısı oluştur"**: `https://sunucunuz/musteri/<uzun-gizli-kod>` adresi üretilir. Bu bağlantıyı firmaya iletin;
firma **giriş yapmadan** kendi aldığı tüm paketleri (eğitimler), lisans süresini, kalan günü, kullanıcı sayısını görür, süresi 30 günden az kalan
veya dolmuş eğitimler için uyarı görür ve **genel paketleri** (SCORM 1.2 / 2004) indirir. Süresi dolmuş lisansın paketi indirilemez ("Yenileme gerekli").
Firma sayfası; lisans anahtarını, öğrenci bilgilerini ve diğer firmaları göstermez. İndirmeler geçmişe "firma-sayfasi" adıyla yazılır.
**Bağlantıyı bilen herkes sayfayı görebilir**, bu yüzden yalnızca firmaya iletin; sızarsa "Bağlantıyı yenile" ile eskisini geçersiz kılın veya "Sayfayı kapat" deyin.
Devre dışı bırakılan firmanın sayfası açılmaz.

## Alan adı doğrulaması (firma bazında seçilir)
Firma sayfasındaki firma bilgileri kutusunda **"Alan adı doğrulaması"** seçilir:
- **Açık (varsayılan) — genel paket:** tüm firmalara aynı paket verilir, firma paketin açıldığı LMS alan adından tanınır.
- **Kapalı — firmaya özel paket:** lisans anahtarı pakete gömülüdür, LMS alan adından bağımsız çalışır. Alan adı tanımlanmaz, otomatik bağlama
  ve "Tanınmayan alan adları" ataması bu firma için kapalıdır; firmanın genel paketi **çalışmaz**. Müşteri sayfasından indirilen paket de firmaya özeldir.
  Ortak veya değişken LMS adreslerinde (ör. test siteleri, bazı SaaS LMS'ler) bunu seçin. Anahtar pakete gömülü olduğundan paketi başkasına veren
  firmanın kullanımı yine koltuk adediyle sınırlanır.

Modu değiştirmek daha önce dağıtılmış **anahtarlı** paketleri etkilemez; **genel** paket ise yalnızca mod açıkken o firmayı tanır.

## Eğitim atama (tablo)
- **Firma sayfası → "Eğitim (lisans) ata":** eğitimler tablo halinde; **Tümünü seç / Tümünü kaldır**, her satırda ayrı bitiş ve kullanıcı adedi,
  üstteki değerleri "Seçililere uygula". Bir satır hatalıysa hiçbiri eklenmez.
- **Toplu lisans atama** (Firmalar veya Kurslar sayfasındaki düğme): birden fazla firma × birden fazla eğitim, aynı süre ve adetle. Zaten lisansı
  olan çiftler atlanır, mevcut lisanslar değişmez.

## Panel kullanıcıları ve roller
Panele birden fazla kişi girebilir; her kişinin kendi kullanıcı adı ve parolası vardır.

| İşlem | Yönetici | Admin |
|---|:--:|:--:|
| Firmaları ve lisansları görme | ✓ | ✓ |
| Firma ekleme/düzenleme/devre dışı bırakma | ✓ | ✓ |
| Lisans ekleme, süre uzatma, adet/tarih değiştirme, koltuk bırakma | ✓ | ✓ |
| Kursları görme | ✓ | ✓ |
| SCORM paketi indirme (firma sayfasından) | ✓ | ✓ |
| Uyarılar ekranını görme, süre uzatma | ✓ | ✓ |
| Firma sayfası (müşteri bağlantısı) oluşturma/yenileme/kapatma | ✓ | ✓ |
| Kurs ekleme, video listesini değiştirme (tüm müşterileri etkiler) | – | ✓ |
| Firma anahtarını yenileme (eski paketleri bozar) | – | ✓ |
| Panel kullanıcılarını yönetme, etkinlik günlüğünü görme | – | ✓ |

İzinler `app/auth.py` içindeki `IZINLER` tablosunda tek yerde tanımlıdır; değiştirmek için orayı düzenleyin.

- **İlk kurulum:** `.env` içindeki `ADMIN_USER`/`ADMIN_PASSWORD` ile ilk admin açılır ve ilk girişte parolasını
  değiştirmek zorundadır. Sonrasında bu iki değişkenin etkisi kalmaz.
- **Yeni kullanıcı:** Admin, Kullanıcılar sayfasından ekler. Parola boş bırakılırsa otomatik üretilir ve
  yalnızca bir kez gösterilir; kullanıcı ilk girişte kendi parolasını belirler.
- **Parola kuralı:** en az 10 karakter, kullanıcı adını içermemeli, çok kolay olmamalı. Parolalar scrypt ile
  özetlenerek saklanır (düz metin tutulmaz).
- **Anında etki:** Bir kullanıcıyı devre dışı bırakmak, rolünü değiştirmek veya parolasını sıfırlamak açık
  oturumlarını hemen kapatır.
- **Güvenlik önlemleri:** Admin kendi rolünü/durumunu değiştiremez, son aktif admin kapatılamaz. Kullanıcı adı
  başına 5 hatalı girişten sonra 10 dakika kilitlenir (IP başına sınır 30'dur).
- **Kim ne yaptı:** Her lisans/firma işlemi işlemi yapanın adıyla firma geçmişine ve Günlük sayfasına yazılır
  (girişler, parola değişimleri ve kullanıcı yönetimi dahil).
- Daha önce kurulmuş bir veritabanı varsa ilk açılışta gerekli tablo/sütun otomatik eklenir.
- Çift aşamalı doğrulama (2FA) ve parolayı e-postayla sıfırlama yoktur; parolası unutulan kullanıcı için
  admin parola sıfırlar.

## Günlük kullanım
1. Panel → Kurslar → "Yeni kurs": paket üreticinin CSV'sini yükleyin (kurs adı ve videolar gelir).
   Kurs kodu adından üretilir ve paketin kullandığı koddur.
2. Panel → Firmalar → firma ekleyin; firma sayfasında **lisans anahtarı** görünür.
3. Firma sayfasında "Lisans ekle": kurs(lar), başlangıç, bitiş, kullanıcı adedi.
4. **SCORM paketini panelden indirin:** firma sayfasında "SCORM paketi indir" bölümünden sürümü (1.2 / 2004) seçin,
   kursun düğmesine basın (veya "Tüm kurslar" ile hepsini tek ZIP'te alın). Paket o firmanın anahtarıyla üretilir.
   "Sunucu adresi" kutusuna müşterinin LMS'inin ulaşacağı **https** adresi yazılır (`.env` içindeki `PUBLIC_URL`
   varsayılan olur). `localhost` adresiyle üretilen paketler yalnızca sizin bilgisayarınızda çalışır.
   Komut satırı da (`scorm_uretici.py --lisansli …`) hâlâ kullanılabilir.

5. Yenileme: firma sayfasında "Süreyi uzat" (veya bitiş tarihini elle değiştirin). Anasayfada
   30 gün içinde bitecek lisanslar uyarı kutusunda listelenir.

## Güvenlik ve sınırlar (önemli)
- **Drive bağlantıları süreli olamaz.** Video adresleri sunucuda durur ve yalnızca lisans geçerliyse
  verilir, ama bir kullanıcı Drive adresini kaydederse o adres lisans bittikten sonra da çalışır.
  Güçlü koruma için süreli imzalı .mp4 adresleri veren bir CDN (Bunny, Cloudflare, S3) kullanın ve
  `app/core.py` içindeki `video_url_imzala()` kancasında adresleri imzalayın.
- **Lisans anahtarı pakete gömülüdür.** Firma paketi başkalarına dağıtırsa onlar da kullanabilir;
  koltuk sayısı bunu sınırlar. Şüphe halinde firma sayfasından "Anahtarı yenile" ile eski
  paketler çalışmaz hale gelir (paketleri yeniden üretmeniz gerekir).
- **Müşterinin LMS'i** sunucunuzun alan adına https isteklerine izin vermelidir (güvenlik duvarı/CSP).
- **KVKK:** Sunucu yalnızca kimlik özeti, giriş zamanları ve sayıları saklar; ad saklanmaz. Yine de
  müşteri sözleşmelerinizde lisans doğrulaması için bu veriyi işlediğinizi belirtin.
- Giriş ve API hız sınırları bellekte ve tek süreç içindir; birden fazla sunucu/süreç çalıştırırsanız
  sınırı nginx/Caddy tarafında uygulayın.

## Güncelleme (kendi bilgisayarınızdaki kurulum)
Sunucuyu durdurun (Ctrl+C), yeni ZIP'in içindekileri aynı klasörün üzerine çıkarıp "değiştir" deyin, sunucuyu yeniden başlatın.
Veriler `lisans.db` dosyasındadır; ZIP içinde olmadığı için silinmez (yine de önce kopyasını alın).

## Paket tasarımı
`app/paket.py` paket üreticideki (scorm_uretici.py) şablondan **üretilmiş** bir dosyadır. Oynatıcı tasarımını
scorm_uretici.py'de değiştirirseniz `python tools/senkronla.py ../yodea_scorm/scorm_uretici.py` ile güncelleyin.

## Test
    python test_sunucu.py   # panel + API senaryolarını geçici veritabanıyla çalıştırır
