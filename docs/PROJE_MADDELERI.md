# Proje maddeleri ve durumları

Durum etiketleri: **[Var]** tamamlandı ve test edildi, **[Kısmen]** kod ya da bir parça var, eksik kısım yazılı, **[Başlamadı]**, **[Ekip kararı]** karar bekliyor.

Son güncelleme: 2026-12-22. Son çalıştırma: 127 test geçti, 2 atlandı (gerçek SEG ve klinik CSV testleri ortam değişkeni ister). ruff ve biçim kontrolü temiz. pip-audit: bilinen açık yok.

Birincilik için kritik maddeler: 2, 3, 4-5, 6, 14. Diğerleri destekleyici.

| No | Madde | Durum | Bugünkü kanıt / eksik |
|---|---|---|---|
| 1 | Klinik EGFR modeli (adenokarsinom, n=152) | [Var] | AUC 0,72 (%95 GA 0,63–0,81). Permütasyon p=0,005. Tekrarlı CV (10 bölünme) ortalama AUC 0,70, standart sapma 0,015. Alt gruplar keşifsel. Bu veri setinde dışlanan vaka yok. Kalibrasyon zayıf (Brier 0,213, sabit prevalans 0,203). Dış doğrulama yok. |
| 2 | Merkezler arası doğrulama (Stanford → VA) | [Var] | Stanford'da eğitildi, VA'da test edildi: AUC 0,72 (%95 GA 0,48–0,90; test n=57, pozitif 8). Ters yön VA → Stanford: AUC 0,53 (%95 GA 0,40–0,66). Model bir merkezden diğerine aktarılamıyor. Her iki merkez aynı kamu veri setinden. Tam dış doğrulama değil. |
| 3 | Sağkalım ve nüks analizi | [Var] | Kaplan–Meier, Greenwood GA, log-rank (p = 0,066, anlamlı değil). Takip ameliyat tarihinden. 5 yıllık EGFR pozitif tahmini güvenilir değil (takipteki n = 8). |
| 4 | BT işleme (DICOM CT + SEG, 144 hasta) | [Kısmen] | `analiz/goruntu.py`: CT serisi okuma, HU dönüşümü, birinci derece ve 2B GLCM öznitelikleri. Eklendi: tek seri ve eksenel yön kontrolü, segment adına göre seçim (tüm segmentler birleştirilmez), eksik CT dilimi kontrolü. Sentetik testler geçti. Gerçek BT ile tam hat henüz çalıştırılmadı. Drive örneğinde bir maskenin CT serisi boş görünüyor ve tek segmentin adı "Heart". |
| 5 | BT özellikleri ve artımlı değer (klinik + BT) | [Kısmen] | `artimli_deger` hazır: aynı CV bölünmeleri, eşleştirilmiş bootstrap farkı. Sentetik testler geçti. Gerçek BT verisi bekleniyor. 4'e bağlı. |
| 6 | Kılavuz kuralları (ESMO taslak) | [Kısmen] | 7 kural (5 kılavuz kuralı, 2 ilaç sınıfı kuralı). Hepsi `dogrulandi: false`. Kaynak doğrulama tablosu `docs/KURAL_DOGRULAMA.md`'de, C üyesini bekliyor. |
| 7 | İlaç önerisi ve hekim kararı | [Kısmen] | İlaç sınıfı önerileri eklendi (ILAC-EGFR-01, ILAC-ALK-01). Yalnızca sınıf düzeyinde: ajan, doz ve tedavi sırası yok. Kabul, reddet, ertele kararı ve denetim izi çalışıyor. Önerinin doğruluğu ölçülmedi (gelecek çalışma). |
| 8 | Doz azaltma ve QTc yan etki | [Kısmen] | Mekanizma var, eşik taslak. Kamu veride QTc yok, bu nedenle tetiklenmez. Yol haritası çelişkisi açık (`docs/CELISKILER.md`). |
| 9 | Direnç takibi (RECIST 1.1) | [Kısmen] | `analiz/direnc.py`: hedef lezyon toplamıyla CR, PR, SD, PD; nadirden %20 ve 5 mm artış kuralı; yeni lezyon. Testler geçti. Deneysel simülasyon `analiz/simulasyon.py` etiketli, klinik iddia yok. Hedef dışı lezyon, lenf düğümü kuralı ve gerçek seri BT verisi yok. |
| 10 | Hekim karar kaydı ve denetim izi | [Var] | Test edildi. Gerçek hekim kullanımı yok. |
| 11 | Web sitesi (sonuçlar, doktor paneli, kamu vakaları) | [Var] | Sonuçlar sayfasına ek doğrulama, yöntem durumu ve keşifsel uyarılar eklendi. Hasta paneli boş. Tasarım tuvaliyle birleştirme kararı ekipte. |
| 12 | Yazılım kalitesi | [Kısmen] | Testler, ruff, biçim kontrolü ve tekrarlanabilir demo var. CI dosyası hazır (`.github/workflows/ci.yml`), GitHub'da henüz çalıştırılmadı. KVKK ve erişilebilirlik denetimi yapılmadı (`docs/GUVENLIK_KVKK.md`). |
| 13 | Dokümantasyon ve tutarlılık | [Ekip kararı] | Çelişkiler listelendi (`docs/CELISKILER.md`): yol haritasında üç, tasarım tuvalinde beş (tuvalin içeriği `project/Piece-v2b7.dc.html` dosyasında). Ekip kararı bekleniyor. |
| 14 | Rapor, özet, sunum, jüri soruları | [Başlamadı] | Rapor ekip tarafından yazılacak. `results/rakamlar.md` tek sayı kaynağı olarak hazır. HTML raporunda ek doğrulama bölümü var. |
| 15 | Etik ve başvuru belgeleri | [Kısmen] | Yapay zekâ beyanı var. Etik karar taslağı `docs/ETIK_TASLAK.md`. Anket yapılacaksa etik izin gerekebilir. |

## Madde 1 ve 2 için bu turda yapılanlar (2026-12-22)

- Permütasyon testi (200 karıştırma, fold ortalaması AUC): gözlenen 0,711, karıştırılmış ortalama 0,496, p = 0,005.
- Brier skoru: model 0,2128, sabit prevalans 0,2029. Model bu ölçüte göre daha kötü.
- Kalibrasyon tablosu: en düşük grupta tahmin 0,23, gözlenen 0,10. En yüksek grupta tahmin 0,77, gözlenen 0,57. Olasılıklar aşırı değerlere doğru itilmiş.
- Karar eğrisi: model 0,1 eşiğinde "herkesi tedavi et" ile aynı, 0,2 ve 0,3 eşiklerinde biraz üstünde, 0,4 ve 0,5 eşiklerinde negatif.
- Tekrarlı CV: 10 bölünmede ortalama AUC 0,70, standart sapma 0,015. Tek bölünmedeki 0,72 bölünme tesadüfüne kısmen bağlı.
- Merkezler arası: Stanford → VA AUC 0,72, VA → Stanford AUC 0,53. Ters yön zayıf. Bu bulgu raporda olduğu gibi yazılır.
- Alt gruplar (keşifsel): Stanford 0,67, VA 0,74. Kadın 0,66, erkek 0,73. Sigara grupları arasında AUC 0,52 ile 0,60 arasında. Güvenilir değerlendirme için örneklem küçük.
- Eksik veri: EGFR bilinen adenokarsinomların klinik alanları tamdır. Dışlanan vaka yok. Duyarlılık analizi birincil sonucu aynen verdi.
- Keşifsel kalibrasyon (protokol dışı, sınıf ağırlığı yok): Brier 0,179, referans 0,203. Kalibrasyon sorununun büyük olasılıkla dengeli sınıf ağırlığından geldiğini düşündürüyor. Bu bir keşif. Protokol değiştirilmedi.
- Protokol değiştirilmedi. Dengeli sınıf ağırlığı protokolde kilitli.

## Karar: 15 maddenin tamamı yapılacak (2026-12-22)

Başvuru ve aşama tarihleri çağrı sayfasında yayınlanmamış. Plan göreli haftalarla yazıldı. Tarih öğrenilince kırpılır.

Kural: Bir madde kesinlik kapısını geçmezse raporda "gelecek çalışma" olur ve iddia edilmez.
Kapı: veri kaynağı, geçen test, güven aralıklı sayılar, sınırlılık metni, üç üyenin açıklayabilmesi.

## Sizin yapmanız gerekenler

**Veri (B):**
- TCIA'dan NSCLC-Radiogenomics CT ve SEG dosyalarını indirin. `data/raw/` altına koyun. Git'e eklemeyin. Dosyalar DICOM kalır, NIfTI'ye çevrilmez.
- Drive örneğinde R01-087 hastasının maskesi var, ama maskenin bağlı olduğu "5-THIN CHEST LUNG-26564" klasörü boş. Bu hastanın CT serisini bulup yükleyin. Her hasta için yalnızca eksenel ince kesit CT serisi ayrı bir klasörde olsun.
- Maskenin segment adını 3D Slicer'da kontrol edin. Örnekte tek segmentin adı "Heart". Tümör segmentinin etiketini (ör. "Tumor") bulun.
- İlk gerçek çalıştırmayı yapın. Kod şu hataları verir: "birden fazla CT serisi", "eksenel değil", "görüntü yönü farklı", "referans vermiyor", "etiketli segment yok". Hata mesajını aynen bize gönderin.

**Klinik (C):**
- `docs/KURAL_DOGRULAMA.md` tablosunu doldurun: 7 kural, RECIST eşikleri, QTc eşiği, doz azaltma. Kaynak madde numaralarını ESMO v1.4 ve CTCAE v5.0 metninden yazın.
- Etik kararını verin: anket yapılacak mı? `docs/ETIK_TASLAK.md`.
- Kaynakça ve rakamlar (GLOBOCAN, ESMO tarihi, Tagrisso reçete bilgisi) kontrol edilecek. Doğrulanmadan sitede yayınlanmasın.

**Ekip:**
- `docs/CELISKILER.md` içindeki çelişkilere karar verin. Yol haritası 3.6, "hasta girişi", "sanal biyopsi" ve tasarım tuvalindeki "doz önermez" cümlesi.
- VA → Stanford sonucunun (AUC 0,53) raporda nasıl yazılacağına karar verin. Önerim: olduğu gibi yazılsın.
- Kalibrasyon bulgusunun keşifsel olarak raporlanmasını onaylayın.

**Site (sizin kararlarınız):**
- Tasarım tuvali ana site mi, yoksa yalnızca tanıtım sayfası mı? Repodaki uygulama ile nasıl birleşecek?
- Hasta paneli içeriği, sayfa metinleri, ekip bölümündeki isimler ve roller.
- Tuvaldeki "Uygulama doz önermez" cümlesi ve footer'daki TÜBİTAK 2204-A notu.

**Yayın (sizin hesabınız):**
- Railway hesabı, gizli anahtarlar ve `docs/YAYIN.md` adımları. Anahtarları sohbete yazmayın.
- Depoda henüz commit yok. GitHub'a göndermek için onay verirseniz commit atarım.

**Rapor (madde 14, sizin yazımınız):**
- Her sayıyı `results/rakamlar.md` dosyasından alın.
- Sınırlar: rapor 2–20 sayfa, özet 150–250 kelime, başlık en fazla 15 kelime, anahtar kelime en fazla 5.
- Jüri sunumu: her slayt en fazla 8 satır. Her üye 10 jüri sorusu hazırlar.

## Açık riskler

- Dış doğrulama yok. Hiçbir performans iddiası yapılmaz.
- Merkezler arası ters yön zayıf. Model genellenebilirliği sınırlı.
- Kalibrasyon sorunu protokol içinde çözülmedi. Keşif olarak yazılacak.
- Görüntü tabanlı analiz gerçek veriyle henüz çalıştırılmadı.
- RECIST ve yan etki eşikleri kaynaktan doğrulanmadı.
