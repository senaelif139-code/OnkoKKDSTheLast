# Yol haritası: Yazılım projesi

Etiketler: [A] Yazılım, [B] Veri ve doğrulama, [C] Klinik, literatür, etik, rapor. Birden fazla etiket birlikte çalışılan işi gösterir.
Tarihler çağrı metnine göre ayarlanacaktır. Aşağıdaki süre tahminidir (8–10 hafta).

## Faz 0: Başlangıç
- [ ] 0.1 [A+B+C] Başvuru tarihini, ana alan ve tematik alan koşullarını 2027 çağrı metninden doğrula.
- [ ] 0.2 [A+B+C] Rol dağılımını onayla.
- [ ] 0.3 [A] Git deposu ve görev panosu kur.
- [ ] 0.4 [A+B+C] Haftalık 30 dakikalık toplantı ve `KARARLAR.md` günlüğünü başlat.
- [ ] 0.5 [C] Danışman öğretmeni bilgilendir. Etik ihtiyacını (kamu verisi, anket var mı) yazılı teyit et.
- [ ] 0.6 [A+B+C] Yapay zekâ kullanım kaydını ilk günden tut.

## Faz 1: Veri ve doğrulama planı
- [ ] 1.1 [B] Veri seti adaylarını listele. EGFR, ekson, takip, RECIST ve T790M bilgisi var mı, kontrol et.
- [ ] 1.2 [B] Lisans ve kullanım koşullarını `VERI_KAYDI.md` dosyasına yaz.
- [ ] 1.3 [B] Segmentasyon, BT ve etiket eşleşmesini kontrol et. Eksik hastaları raporla.
- [ ] 1.4 [B] Değerlendirme protokolünü yaz ve kilitle: hedef değişken, hasta düzeyinde bölme, metrikler, karşılaştırma modelleri. Protokol testlerden önce yazılır.
- [ ] 1.5 [C] Klinik etiketlerin anlamını doğrula: EGFR test yöntemi, örnek tipi.

## Faz 2: Kapsam ve mimari
- [ ] 2.1 [A+B+C] MVP kapsamını ve "yapılmayacaklar" listesini onayla.
- [ ] 2.2 [A] Mimariyi çiz: veri yükleyici, öznitelik motoru, doğrulama, kural motoru, rapor, web sonuç sayfası.
- [ ] 2.3 [A] Python sürümünü ve kütüphane sürümlerini `requirements.txt` içinde sabitle.
- [ ] 2.4 [A] Kod standardı: modül açıklaması, birim testi, README.

## Faz 3: Geliştirme (MVP)
- [ ] 3.1 [A] Veri yükleyici ve doğrulayıcı.
- [ ] 3.2 [A+B] Öznitelik motoru: GLCM entropi, homojenlik, kontrast. Parametreler sabit. PyRadiomics ile karşılaştırma testi.
- [ ] 3.3 [B] Hasta düzeyinde tablo ve EGFR gruplarına göre karşılaştırma.
- [ ] 3.4 [B] Doğrulama modülü: AUC, güven aralığı, duyarlılık, özgüllük, karışıklık matrisi. Çıktı JSON.
- [ ] 3.5 [A] Delta analizi. Takip verisi yoksa modül "kapsam dışı" olarak işaretlenir.
- [ ] 3.6 [C+A] Moleküler karar kuralları (ESMO v1.4). Uyarı ve kaynak gösterimi. Doz azaltma önerisi yalnızca yan etki eşiği aşıldığında gösterilir ve yalnızca hekim kontrol eder (karar 2026-12-21).
- [ ] 3.7 [C+A] Yan etki izleme uyarıları (CTCAE eşikleri, etiket kuralları). Karar hekime ait.
- [ ] 3.8 [A] Rapor üretici (HTML veya PDF). Hasta verisi içermez.
- [ ] 3.9 [A] Web sitesindeki sonuç bölümü JSON'dan okunur. Veri seti ve sürüm bilgisi yazılır.
- [ ] 3.10 [A+B] Tek komutla çalışan demo (kamu verisiyle).

## Faz 4: Test ve performans
- [ ] 4.1 [A] Birim testleri, kritik fonksiyonlar ve kenar durumları.
- [ ] 4.2 [A] Tekrarlanabilirlik: sabit seed, aynı girdiden aynı çıktı.
- [ ] 4.3 [B] Performans testi: önceden yazılmış protokolle. Olumsuz sonuçlar da raporlanır.
- [ ] 4.4 [B] Hata analizi: yanlış sınıflandırılan vakalar, merkez farkları.
- [ ] 4.5 [C] Kullanılabilirlik değerlendirmesi: 3–5 hekim veya uzman, kısa anket. Etik izin gerekiyorsa önce alınır.
- [ ] 4.6 [B+C] Yayınlanmış AUC ve C-indeks değerleriyle karşılaştırma tablosu.

## Faz 5: Rapor, sunum, başvuru
- [ ] 5.1 [C] Proje raporu (2–20 sayfa), bölüm bölüm. Kaynakça düzeltilmiş olmalı.
- [ ] 5.2 [C] Özet (150–250 kelime).
- [ ] 5.3 [C] Bilimsel etik formu ve ilgili belgeler.
- [ ] 5.4 [A+B+C] Yapay zekâ kullanım beyanı tamamlanır.
- [ ] 5.5 [A+B+C] Jüri soruları: her üye 10 soru hazırlar ve birbirine sorar.
- [ ] 5.6 [A] Demo kaydı (yedek video) ve 5 dakikalık sunum.
- [ ] 5.7 [A+B+C] Başvuru sistemine yükleme ve kontrol listesi.

## Sürekli işler
- Her hafta `KARARLAR.md` ve görev panosu güncellenir.
- Her kod değişikliği ayrı bir commit olur.
- Hata ve sınırlılık günlüğü tutulur.

## Yapılmayacaklar
- Hasta girişi ve hasta verisi yükleme.
- Tedavi kararı. Doz kararı hekime aittir; uygulama yalnızca doz azaltma önerisi gösterir.
- Federated learning ve ekonomik tasarruf hesabı (en fazla rapor notu).
- Kanıtlanmamış iddialar: "sanal biyopsi", "entropiyle ESMO uyumu" gibi.
