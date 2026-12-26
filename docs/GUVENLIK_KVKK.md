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

## Yapılmadı (sizin ya da dış kontrol gerektirir)

- [ ] Harici penetrasyon testi. Bu bir öğrenci projesi için kapsam dışı olabilir. Ekip karar verir.
- [ ] Railway ayarları: HTTPS, ortam değişkenleri yalnızca panelde, kalıcı disk `/data`.
- [ ] KVKK aydınlatma metni: hekim hesapları kişisel veridir. Metin yazılmalı ve kullanıcıya gösterilmeli.
- [ ] Veri saklama süresi ve silme prosedürü.
- [ ] Erişilebilirlik denetimi (klavye, ekran okuyucu, kontrast). Uygulama henüz denetlenmedi.
- [ ] Yük testi. Demo için gerekli değil, ama yayında kullanılacaksa yapılır.
- [ ] Mevcut CI'nin GitHub'da çalıştırılması. `.github/workflows/ci.yml` hazır.

## KVKK notu

- Kamu veri seti kimliksizdir. Bu veri üzerinde yapılan analiz kişisel veri işlemesi değildir (C üyesi teyit edecek).
- Hekim hesapları, parolalar ve erişim kayıtları kişisel veridir. Bunlar için aydınlatma metni gerekir.
- Hasta verisi bu sürümde girilmez. Gerçek hasta verisi ile çalışılacaksa ayrı bir değerlendirme ve etik izin gerekir.
