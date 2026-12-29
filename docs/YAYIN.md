# Yayın rehberi (demo)

**Durum:** Demo. Yalnızca kamu veri setleri kullanılır. Gerçek hasta verisi girilmez. Adres duyurulmaz, yalnızca takım ve danışman erişir. Arama motorları dizinlemez (`noindex`, `robots.txt`).

## 1. Hesap ve ücret (ekipten bir kişi yapar)
- Railway hesabı açılır, Hobby planı seçilir (aylık 5 $ abonelik + kullanım).
- Ödeme ve hesap sahibi ekipte bellidir ve `docs/KARARLAR.md` dosyasına yazılır.

## 2. Gizli anahtarlar (bir kez)
Anahtarları kendi bilgisayarınızda üretin. Değerleri yalnızca Railway'in ortam değişkenleri (Variables) bölümüne yapıştırın. Sohbete, git'e ya da bir dosyaya yazmayın.

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # OKKDS_SECRET_KEY için
python -c "import secrets; print(secrets.token_urlsafe(48))"   # OKKDS_CODE_HMAC_KEY için (farklı bir değer)
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"   # OKKDS_FERNET_KEY için
```

Değişkenler:
- `OKKDS_SECRET_KEY`
- `OKKDS_CODE_HMAC_KEY`
- `OKKDS_FERNET_KEY`
- `OKKDS_KURULUM_KODU` (ilk hekim hesabını siteden açmak için. En az 16 karakter olmalı. Ekip kendisi belirler, sohbete yazılmaz. İlk hekim açıldıktan sonra sayfa kapanır, değişkeni silmek isteğe bağlıdır.)

`OKKDS_ENVIRONMENT=prod` ve `OKKDS_DATABASE_URL=sqlite:////data/onkokkds.db` değerleri Dockerfile içinde zaten tanımlıdır.

**Dikkat:** Bu anahtarları yayından sonra değiştirmeyin.
- `OKKDS_FERNET_KEY` değişirse kayıtlı erişim kodları çözülemez. Hekimler kodları yeniden üretmek zorunda kalır.
- `OKKDS_CODE_HMAC_KEY` değişirse mevcut kodlar eşleşmez ve hasta girişi çalışmaz. Kodlar yeniden üretilir.
- `OKKDS_SECRET_KEY` değişirse açık oturumlar kapanır. Bu en az zararlı olanıdır.

## 3. Kalıcı disk (zorunlu)
Railway'de servise bir volume ekleyin ve bağlama yolunu `/data` yapın. Arayüzdeki menü adları değişebilir. Bu adım yapılmazsa veritabanı her yeni yayında silinir.

## 4. Yayın
- **Seçenek A:** Kodu GitHub'a yükleyip Railway'de bu depoyu bağlayın. Depo oluşturma kararı ekipte alınır.
- **Seçenek B:** Railway CLI ile proje klasöründen `railway up` komutu çalıştırılır.

Commit ve push işlemleri ekip kararıdır. Bu rehber onları otomatik yapmaz.

## 5. İlk kurulum kontrolü
- [ ] Ana sayfa açılıyor.
- [ ] `/robots.txt` adresi `Disallow: /` döndürüyor.
- [ ] Hekim hesabı siteden açıldı:
  1. Railway'de servisin Variables bölümüne `OKKDS_KURULUM_KODU` adıyla, en az 16 karakterlik bir kod ekleyin.
  2. Railway yeniden yayınlanana kadar bekleyin (Deployments ekranında "Success" görünmeli).
  3. Tarayıcıda `/doktor/kurulum` adresini açın.
  4. Kurulum kodunu, hekim e-postasını, ad soyadı ve parolayı girip "Hesabı aç" düğmesine basın.
  5. `/doktor/giris` adresinden az önce açtığınız hesapla giriş yapın.
  Kurulum kodu ve parola sohbete, git'e ya da bir dosyaya yazılmaz.
- [ ] Kamu veri ve sonuç dosyaları siteye yüklendi:
  1. Railway'de Variables bölümüne `OKKDS_KAMU_KLINIK_CSV` adıyla `/data/klinik.csv` değerini ekleyin.
  2. Aynı bölüme `OKKDS_SONUC_DIZINI` adıyla `/data/sonuclar` değerini ekleyin.
  3. Yeni yayın "Success" olunca hekim hesabıyla giriş yapın ve `/doktor/veri-yukle` adresini açın.
  4. Kamu klinik CSV dosyasını ve analiz.json dosyasını seçip "Yükle" deyin.
  Bu dosyalar yalnızca kamu veri setidir. Gerçek hasta verisi yüklenmez.
- [ ] Hekim girişi, takma ad oluşturma, kodu gösterme ve yenileme çalışıyor.
- [ ] Hasta kodu ile giriş çalışıyor. Yanlış kod genel hata mesajı veriyor.
- [ ] Yayın günlüğünde (Railway Deploy Logs) hata yok.

## 6. Yayın sonrası kurallar
- Gerçek hasta verisi girilmez. Sayfadaki uyarı bu kuralı hatırlatır.
- Hekim hesapları yalnızca ekip tarafından açılır. Herkese açık kayıt yoktur.
- Adres sosyal medyada ya da başka bir yerde paylaşılmaz.

## Bilinen sınırlar
- Hız sınırlayıcı bellekte tutulur. Tek bir kopya (instance) çalıştırılmalıdır. Railway'de yatay ölçekleme açmayın.
- Otomatik yedek yoktur. Veritabanı dosyasının periyodik kopyası ayrı bir adım olarak planlanmalı.
- Ücretli plan sürekli ücret çıkarır. Sunumdan sonra kapatılacaksa plan iptal edilir.

## 7. Kamu verisi ve analiz sonuçları
Imaj `data/` ve `results/` klasörlerini içermez (`.dockerignore`). Yayında bu dosyalar volume üzerinden verilir:
1. Demoyu yerelde çalıştırın: `python -m onkokkds.analiz.demo --csv data/raw/klinik.csv --cikti results`.
2. `results/analiz.json` ve `results/rapor.html` dosyalarını ve kamu CSV'sini volume'a (`/data`) kopyalayın.
3. Railway değişkenleri: `OKKDS_KAMU_KLINIK_CSV=/data/klinik.csv`, `OKKDS_SONUC_DIZINI=/data/sonuclar`.
Kamu CSV'si hasta verisi değildir, ama yine de yalnızca kamu veri setinin dosyası yüklenir.

