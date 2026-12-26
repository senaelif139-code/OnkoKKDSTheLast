# OnkoKKDS: Akciğer kanserinde tümör heterojenliği ve tedavi direnci için karar destek yazılımı

Bu depo, TÜBİTAK 2204-A Lise Öğrencileri Araştırma Projeleri Yarışması için hazırlanan yazılım projesini içerir.

**Durum:** Araştırma prototipi. Tıbbi tanı, tedavi veya ilaç kararı için kullanılmaz.

## Ekip
- A: Yazılım, mimari, web sitesi
- B: Veri ve doğrulama
- C: Klinik bilgi, literatür, etik, rapor

## Klasörler
- `docs/`: yol haritası, karar günlüğü, yapay zekâ kullanım beyanı, veri kaydı
- `src/onkokkds/`: uygulama kodu
- `tests/`: birim testleri
- `data/`: yalnızca kamu veri setlerinin kayıtları. Ham veri git'e eklenmez.
- `results/`: üretilen sonuç dosyaları

## Kurulum ve çalıştırma

Gereksinim: Python 3.12 (hedef sürüm). Geliştirme ortamında Python 3.13 ile test edildi.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pip install -e .                   # paketi src/ klasöründen yerel olarak kurar
cp .env.example .env               # Geliştirme için değerleri olduğu gibi bırakabilirsiniz
python -m onkokkds.cli init-db
python -m onkokkds.cli create-doctor --email hekim@ornek.com --name "Dr. Ad Soyad"
uvicorn onkokkds.asgi:app --reload
```

Tarayıcıda `http://127.0.0.1:8000` adresini açın.

Testler:

```bash
pytest
```

Üretim ortamında `OKKDS_ENVIRONMENT=prod` ayarlanır. Bu durumda gizli anahtarlar en az 32 karakter ve varsayılan olmayan değerler olmalı, `OKKDS_FERNET_KEY` tanımlı olmalıdır. Aksi halde uygulama başlamaz.

## Yayın
Demo yayını ve anahtar yönetimi için `docs/YAYIN.md` dosyasına bakın.

## Bölüm 0 kapsamı (uygulama altyapısı)
- Hekim hesabı (argon2 parola karması), hasta kaydı (yalnızca takma ad).
- Erişim kodu: `OKKDS-XXXXXX`, 90 gün geçerli. Kod düz metin olarak veritabanında tutulmaz. Hekim, kodu görüntülediğinde bu işlem denetim kaydına yazılır.
- Kod yenilendiğinde eski kod ve bağlı hasta oturumu anında geçersiz olur.
- IP başına hız sınırı, genel hata mesajı, CSRF koruması, her hasta verisi için hekim sahiplik kontrolü.
- Denetim günlüğü (`audit_log`).

## Kurallar
- Gerçek hasta verisi bu depoya eklenmez.
- Her karar `docs/KARARLAR.md` dosyasına yazılır.
- Yapay zekâ kullanımı `docs/YAPAY_ZEKA_BEYANI.md` dosyasına kaydedilir.
- Her üye kendi modülünü anlatabilmelidir.

## Analiz ve demo (Bölüm 3)

Kamu veri setinin klinik etiket dosyasını (NSCLC-Radiogenomics, TCIA) indirip `data/raw/klinik.csv` olarak koyun. Dosya git'e eklenmez.

```bash
pip install -r requirements-analiz.txt
python -m onkokkds.analiz.demo --csv data/raw/klinik.csv --cikti results
```

Çıktılar `results/analiz.json` ve `results/rapor.html` dosyalarına yazılır. Aynı girdi aynı çıktıyı üretir.

Web sayfaları:
- `/sonuclar`: demo sonuçları ve sınırlılıklar. Herkese açıktır, yalnızca toplu sayılar içerir.
- `/doktor/kamu-vakalari`: kamu veri setinin vakaları. Hekim giriş yapar, kural önerilerini görür ve kararını kaydeder.

Tanı, tedavi veya doz kararı için kullanılmaz. Kural metinleri ve yan etki eşikleri henüz kaynaktan doğrulanmamıştır (`dogrulandi: false`).

## Bölüm 3 durumu

| Parça | Durum |
|---|---|
| Klinik CSV doğrulama ve yükleme | Hazır, gerçek kamu verisiyle test edildi |
| EGFR gruplarının karşılaştırması (Holm düzeltmeli) | Hazır |
| Klinik temel model (adenokarsinom, çapraz doğrulama, bootstrap GA) | Hazır, dış doğrulama yok |
| Moleküler kural motoru | Hazır, kural metinleri taslak |
| Yan etki eşikleri ve doz azaltma önerisi | Mekanizma hazır, eşikler taslak. Kamu verisinde ölçüm yok, bu nedenle tetiklenmez |
| Delta analizi | Kod hazır, takip verisi olmadığı için kapsam dışı |
| GLCM doku öznitelikleri (entropi, homojenlik, kontrast) | Kod ve birim testleri hazır. BT görüntüleri ekipte indirilince çalışır |
| Demo ve HTML rapor | Hazır |

