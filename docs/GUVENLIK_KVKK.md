# Güvenlik ve KVKK kontrol listesi (madde 12)

Bu liste ne yapıldığını ve ne yapılmadığını ayırır. "Kodda var" ifadesi, ilgili testlerin geçtiği anlamına gelir. Bağımsız denetim anlamına gelmez.

## Kodda var (testlerle kontrol edilir)

- Erişim kodu HMAC ile aranır, kopyası Fernet ile şifrelenir. Düz metin kod veritabanında tutulmaz.
- Hız sınırı: IP başına 5 deneme, 900 saniye. Proxy arkasında gerçek IP için `--proxy-headers` zorunlu.
- CSRF belirteci ve oturum çerezi.
- Denetim günlüğü: hekim kararları ve giriş olayları kaydedilir.
- Hasta kaydında yalnızca takma ad. Beş veya daha fazla ardışık rakam içeren ad kabul edilmez.
- Parola karması: argon2-cffi.
- Gizli anahtarlar yalnızca ortam değişkeninden okunur. Kodda ve depoda sabit anahtar yoktur.

## Bağımlılık taraması

- `pip-audit -r requirements.txt -r requirements-analiz.txt` (2026-12-22): bilinen açık bulunmadı.
- Bu tarama, taramanın yapıldığı andaki sürümler içindir. Sürüm değişirse tekrar çalıştırılır.
- **2026-12-30 istisnası: CVE-2026-137940 (pillow 13.0.0, ImageMath).** Açık, `highdicom` üzerinden gelen pillow'da bulunur ve düzeltme sürümü henüz yoktur. Pillow 12.3.0'a inmek çözüm değildir: o sürümde 43 bilinen açık vardır. Uygulama kodu PIL'i doğrudan kullanmaz ve `ImageMath` çağırmaz (`grep` ile kontrol edildi). Açık, ImageMath ile bölme ya da mod alma yapan bir uygulamada bozuk bir TIFF dosyası yüzünden çökmeye (hizmet dışı kalmaya) yol açar. CI'da `pip-audit --ignore-vuln CVE-2026-137940` ile bilerek atlanır. Bir düzeltme sürümü çıktığında istisna kaldırılır ve bağımlılık güncellenir.

## Yapılmadı (sizin ya da dış kontrol gerektirir)

- [ ] Harici penetrasyon testi. Bu bir öğrenci projesi için kapsam dışı olabilir. Ekip karar verir.
- [ ] Railway ayarları: HTTPS, ortam değişkenleri yalnızca panelde, kalıcı disk `/data`.
- [x] KVKK aydınlatma metni taslağı `/kvkk` adresinde yayınlandı (2026-12-30). Köşeli parantezli alanlar ve hukuki kontrol bekliyor.
- [~] Silme: hekim hastayı ve bağlı kayıtlarını silebilir (2026-12-30, testli). Saklama süresi ekip kararı bekliyor.
- [~] Erişilebilirlik: yapısal ve kontrast kontrolü yapıldı (2026-12-30, testli). Ekran okuyucu ve klavye ile gerçek denetim yapılmadı.
- [ ] Yük testi. Demo için gerekli değil, ama yayında kullanılacaksa yapılır.
- [~] CI: test ve biçim adımları GitHub'da geçiyor. Güvenlik taraması CVE-2026-137940 istisnasıyla yeşil beklenir. Yeni yüklemede doğrulanmalı.

## KVKK notu

- Kamu veri seti kimliksizdir. Bu veri üzerinde yapılan analiz kişisel veri işlemesi değildir (C üyesi teyit edecek).
- Hekim hesapları, parolalar ve erişim kayıtları kişisel veridir. Bunlar için aydınlatma metni gerekir.
- Hasta verisi bu sürümde girilmez. Gerçek hasta verisi ile çalışılacaksa ayrı bir değerlendirme ve etik izin gerekir.
