# Kural ve eşik doğrulama tablosu (madde 6)

Bu tabloyu C üyesi doldurur. Kod tarafında her kural `dogrulandi: false` ile çalışır ve raporda taslak olarak işaretlenir. Bir satır doğrulanmadan sitede ya da raporda klinik iddia olarak kullanılmaz.

Doldurma kuralları:
- Kaynak metni kılavuzun kendisinden alın, özetten değil.
- Madde ya da sayfa numarasını yazın.
- "Sonuç" sütununa yalnızca şunlardan birini yazın: **doğrulandı**, **düzeltilmeli**, **kaldırılmalı**.
- Düzeltme gerekiyorsa yeni metni yazın. Kod tarafını ekip değiştirir.

| Kural ID | Konu | Bu kodda ne söylüyor | Kaynak (taslak) | Madde / sayfa | Doğrulayan | Tarih | Sonuç | Not |
|---|---|---|---|---|---|---|---|---|
| ESMO-EGFR-01 | EGFR pozitif adenokarsinom | Kılavuz EGFR-TKI sınıfını tedavi seçeneği olarak tanımlar. Ajan ve doz hekime aittir. | ESMO Oncogene-addicted NSCLC v1.4, EGFR bölümü | _C dolduracak_ | | | | |
| ESMO-EGFR-02 | EGFR durumu belirsiz adenokarsinom | Kılavuz sürücü mutasyon taramasını önerir. | ESMO v1.4, test önerileri | _C dolduracak_ | | | | |
| ESMO-ALK-01 | ALK pozitif | Kılavuz ALK inhibitörlerini tedavi seçeneği olarak tanımlar. | ESMO v1.4, ALK bölümü | _C dolduracak_ | | | | |
| ESMO-ALK-02 | ALK durumu belirsiz adenokarsinom | Kılavuz ALK taramasını önerir. | ESMO v1.4, test önerileri | _C dolduracak_ | | | | |
| ESMO-KRAS-01 | KRAS pozitif | Alt tip olmadan hedefli tedavi önerisi üretilmez. | ESMO v1.4, KRAS bölümü | _C dolduracak_ | | | | |
| ILAC-EGFR-01 | İlaç sınıfı önerisi, EGFR | EGFR-TKI sınıfı. Ajan ve doz yok. Kabul, reddet, ertele hekimde. | ESMO v1.4, EGFR bölümü | _C dolduracak_ | | | | Yeni kural |
| ILAC-ALK-01 | İlaç sınıfı önerisi, ALK | ALK-TKI sınıfı. Ajan ve doz yok. | ESMO v1.4, ALK bölümü | _C dolduracak_ | | | | Yeni kural |
| YAN-QTC-01 | QTc uyarısı | QTc 500 ms üstünde uyarı. Eşik taslak. | CTCAE v5.0, QTc bölümü | _C dolduracak_ | | | | Eşik 500 ms, operatör ">" |
| DOZ-QTC-01 | Doz azaltma önerisi | Mevcut doz 80 mg, önerilen basamak 40 mg. Hekim değerlendirmesi gerekir. | Tagrisso reçete bilgisi, doz azaltma bölümü | _C dolduracak_ | | | | Taslak. Ajan adı bu kuralda var, doz kodda. |

## RECIST 1.1 eşikleri (`analiz/direnc.py`)

| Eşik | Kodda | Kaynak | Madde / sayfa | Doğrulayan | Sonuç |
|---|---|---|---|---|---|
| Kısmi yanıt | Baz toplamına göre en az %30 azalma | Eisenhauer ve ark., Eur J Cancer 2009;45:228–247 | _C dolduracak_ | | |
| İlerleme | Nadir toplama göre en az %20 artış ve en az 5 mm mutlak artış | Aynı | _C dolduracak_ | | |
| Tam yanıt | Hedef lezyon toplamı 0 mm | Aynı | _C dolduracak_ | | |
| Yeni lezyon | Her zaman ilerleme | Aynı | _C dolduracak_ | | |

Kapsam dışı (kodda yok): hedef dışı lezyonlar, lenf düğümü kısa eksen kuralı (15 mm), hedef lezyon seçimi kuralları, ölçüm hatası.

## Kaynak ve rakam kontrolü (site ve rapor)

| Metin | Nerede | Kontrol edilecek |
|---|---|---|
| "Türkiye'de 2024 yılında 37.846 yeni vaka, yaklaşık yüzde 16" | Tasarım tuvali, "Neden bu çalışma" | GLOBOCAN 2024 Türkiye özetinden |
| "ESMO kılavuzu v1.4, Kasım 2026" | Tasarım tuvali, modül listesi ve kaynakça | Sürüm ve tarih |
| "Tagrisso reçete bilgisi, revizyon 09/2024" | Tasarım tuvali, kaynakça | Revizyon tarihi ve doz bilgisi |
| Kaynakça 1–14 | Tasarım tuvali | Her atıf: yazar, yıl, dergi, cilt, sayfa |
