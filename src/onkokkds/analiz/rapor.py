"""Demo analizinden tek sayfalık HTML raporu üretir.

Hasta verisi içermez, yalnızca toplu sayılar.
"""

from __future__ import annotations

from html import escape
from typing import Any


def _satirlar(testler: list[dict[str, Any]]) -> str:
    satirlar: list[str] = []
    for t in testler:
        satirlar.append(
            "<tr>"
            f"<td>{escape(t['alan'])}</td>"
            f"<td>{escape(t['yontem'])}</td>"
            f"<td>{t['p']:.4f}</td>"
            f"<td>{t['p_holm']:.4f}</td>"
            "</tr>"
        )
    return "\n".join(satirlar)


def _kural_satirlari(sayilar: dict[str, int]) -> str:
    if not sayilar:
        return "<tr><td colspan='2'>Eşleşen kural yok.</td></tr>"
    return "\n".join(
        f"<tr><td>{escape(kural_id)}</td><td>{adet}</td></tr>" for kural_id, adet in sayilar.items()
    )


def _kalibrasyon_satirlari(kutular: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"<tr><td>{i + 1}</td><td>{k['n']}</td><td>{k['ortalama_tahmin']}</td>"
        f"<td>{k['gozlenen_oran']}</td></tr>"
        for i, k in enumerate(kutular)
    )


def _karar_egrisi_satirlari(satirlar: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"<tr><td>{s['esik']}</td><td>{s['model']}</td><td>{s['hepsini_tedavi_et']}</td>"
        f"<td>{s['hicbirini_tedavi_etme']}</td></tr>"
        for s in satirlar
    )


def _model_yorumu(model: dict[str, Any]) -> str:
    """Brier, permütasyon ve kalibrasyon sonuçlarını sayılara bağlı bir cümleye çevirir."""
    perm_p = model["permutasyon"]["p"]
    ayrim = (
        "Gerçek etiketlerle elde edilen AUC, karıştırılmış etiketlere göre anlamlı biçimde yüksek"
        if perm_p < 0.05
        else "Gerçek etiketlerle elde edilen AUC, karıştırılmış etiketlerden anlamlı biçimde "
        "yüksek değil"
    )
    brier_durumu = "daha kötü" if model["brier"] > model["brier_referans_prevalans"] else "daha iyi"
    return (
        f"{ayrim} (p = {perm_p}). Olasılık değerleri ise kalibre değildir: Brier skoru "
        f"({model['brier']}) sabit prevalans tahmininden ({model['brier_referans_prevalans']}) "
        f"{brier_durumu}. Dengeli sınıf ağırlığı olasılıkları ortalamaya doğru çeker. Bu nedenle "
        "model yüzde risk olarak yorumlanmaz, yalnızca sıralama aracı olarak okunur."
    )


def _karar_yorumu(satirlar: list[dict[str, Any]]) -> str:
    """Karar eğrisinde modelin negatif net fayda verdiği eşikleri ve 'herkesi tedavi et'ten
    kötü olduğu eşikleri sayar."""
    negatif = [str(s["esik"]) for s in satirlar if s["model"] < 0]
    herkes_daha_iyi = [str(s["esik"]) for s in satirlar if s["model"] < s["hepsini_tedavi_et"]]
    negatif_metni = ", ".join(negatif) if negatif else "yok"
    herkes_metni = ", ".join(herkes_daha_iyi) if herkes_daha_iyi else "yok"
    cumle = f"Negatif net fayda veren eşikler: {negatif_metni}."
    if negatif:
        cumle += " Bu eşiklerde 'hiç kimseyi tedavi etme' stratejisi daha iyidir."
    return f"{cumle} 'Herkesi tedavi et' stratejisinden kötü olan eşikler: {herkes_metni}."


def _sagkalim_bolumu(s: dict[str, Any]) -> str:
    def aralik(v: dict[str, Any]) -> str:
        not_ = "" if v["guvenilir"] else " (risk sayısı düşük, güvenilir değil)"
        return f"{v['s']} ({v['alt']}–{v['ust']}), takipteki n = {v['n_risk']}{not_}"

    satirlar = []
    for ad, g in s["gruplar"].items():
        medyan = (
            "ulaşılmadı" if g["medyan_sagkalim_yil"] is None else f"{g['medyan_sagkalim_yil']} yıl"
        )
        sk = g["sagkalim"]
        satirlar.append(
            f"<tr><td>{escape(ad)}</td><td>{g['n']}</td><td>{g['olay']}</td>"
            f"<td>{medyan}</td><td>{g['medyan_takip_yil']} yıl</td>"
            f"<td>{aralik(sk['1_yil'])}</td><td>{aralik(sk['3_yil'])}</td>"
            f"<td>{aralik(sk['5_yil'])}</td></tr>"
        )
    p = s["log_rank_p"]
    if p is None:
        anlam = "Log-rank testi hesaplanamadı, bir grupta olay yok."
        p_metni = "hesaplanamadı"
    else:
        anlam = (
            "Gruplar arasında istatistiksel olarak anlamlı fark var."
            if p < 0.05
            else "Gruplar arasında istatistiksel olarak anlamlı fark gözlenmedi."
        )
        p_metni = str(p)
    return f"""<h2>Sağkalım (adenokarsinom, EGFR durumuna göre)</h2>
<p>{escape(s["yontem"])}. Takip tanımı: {escape(s["takip_tanimi"])}</p>
<table>
<tr><th>Grup</th><th>n</th><th>Olay</th><th>Medyan sağkalım</th><th>Medyan takip</th><th>1 yıl (%95 GA)</th><th>3 yıl (%95 GA)</th><th>5 yıl (%95 GA)</th></tr>
{"".join(satirlar)}
</table>
<p>Log-rank p = {p_metni}. {anlam} Takip eksik olduğu için dışlanan vaka: {s["dislanan_takip_eksik"]}.</p>
<p class="uyari">{escape(s["not"])}</p>

"""


def _hesaplanamadi(sonuc: dict[str, Any]) -> bool:
    return sonuc.get("durum") == "hesaplanamadi"


def _neden_bolumu(baslik: str, sonuc: dict[str, Any]) -> str:
    return (
        f'<h3>{escape(baslik)}</h3>\n<p class="uyari">Hesaplanamadı: {escape(sonuc["neden"])}</p>\n'
    )


def _merkez_bolumu(m: dict[str, Any]) -> str:
    baslik = "Merkezler arası doğrulama (aynı kamu veri seti, iki merkez)"
    if _hesaplanamadi(m):
        return _neden_bolumu(baslik, m)

    def yon_satiri(s: dict[str, Any]) -> str:
        alt, ust = s["auc_guven_araligi_95"]
        return (
            f"<tr><td>{escape(s['yon'])}</td><td>{s['egitim_n']}</td><td>{s['test_n']}</td>"
            f"<td>{s['test_pozitif']}</td><td>{s['auc']} ({alt}–{ust})</td>"
            f"<td>{s['brier']} / {s['brier_referans_prevalans']}</td></tr>"
        )

    return f"""<h3>{escape(baslik)}</h3>
<p>{escape(m["yontem"])}</p>
<table>
<tr><th>Yön</th><th>Eğitim n</th><th>Test n</th><th>Test pozitif</th><th>AUC (%95 GA)</th><th>Brier model / referans</th></tr>
{yon_satiri(m["ileri"])}
{yon_satiri(m["geri"])}
</table>
<p class="uyari">{escape(m["not"])}</p>
"""


def _cv_bolumu(cv: dict[str, Any]) -> str:
    baslik = "Tekrarlı çapraz doğrulama"
    if _hesaplanamadi(cv):
        return _neden_bolumu(baslik, cv)
    return f"""<h3>{baslik}</h3>
<p>{cv["tekrar"]} farklı bölünmede ortalama AUC {cv["ortalama_auc"]} (standart sapma {cv["standart_sapma"]}, aralık {cv["en_dusuk"]}–{cv["en_yuksek"]}). {escape(cv["not"])}</p>
"""


def _alt_grup_bolumu(alt: dict[str, Any]) -> str:
    baslik = "Alt gruplar (keşifsel)"
    if _hesaplanamadi(alt):
        return _neden_bolumu(baslik, alt)
    parcalar = [f"<h3>{baslik}</h3>"]
    for ad, etiket in (("merkez", "Merkez"), ("cinsiyet", "Cinsiyet"), ("sigara", "Sigara")):
        satirlar = []
        for g in alt[ad]:
            if g["auc"] is None:
                deger = "hesaplanmadı (sınıf sayısı düşük)"
            else:
                alt_s, ust_s = g["auc_guven_araligi_95"]
                deger = f"{g['auc']} ({alt_s}–{ust_s})"
            satirlar.append(
                f"<tr><td>{escape(g['grup'])}</td><td>{g['n']}</td><td>{g['pozitif']}</td>"
                f"<td>{deger}</td></tr>"
            )
        parcalar.append(
            f"<h4>{etiket}</h4><table><tr><th>Grup</th><th>n</th><th>Pozitif</th>"
            f"<th>AUC (%95 GA)</th></tr>{''.join(satirlar)}</table>"
        )
    parcalar.append(f'<p class="uyari">{escape(alt["not"])}</p>')
    return "\n".join(parcalar)


def _eksik_bolumu(eksik: dict[str, Any]) -> str:
    baslik = "Eksik veri duyarlılığı"
    if _hesaplanamadi(eksik):
        return _neden_bolumu(baslik, eksik)
    tam = eksik["birincil_tam_vaka"]
    gen = eksik["genisletilmis"]
    sayi = eksik["eksik_alan_sayilari"]
    return f"""<h3>{baslik}</h3>
<p>Dışlanan vaka: {eksik["dislanan"]} (eksik yaş {sayi["yas"]}, cinsiyet {sayi["cinsiyet"]}, sigara {sayi["sigara"]}).</p>
<table>
<tr><th>Analiz</th><th>n</th><th>AUC (%95 GA)</th></tr>
<tr><td>Birincil (tam klinik vakalar)</td><td>{tam["n"]}</td><td>{tam["auc"]} ({tam["auc_guven_araligi_95"][0]}–{tam["auc_guven_araligi_95"][1]})</td></tr>
<tr><td>Genişletilmiş: {escape(gen["yontem"])}</td><td>{gen["n"]}</td><td>{gen["auc"]} ({gen["auc_guven_araligi_95"][0]}–{gen["auc_guven_araligi_95"][1]})</td></tr>
</table>
<p class="uyari">{escape(eksik["not"])}</p>
"""


def _kesifsel_bolumu(kes: dict[str, Any]) -> str:
    baslik = "Keşifsel kalibrasyon (protokol dışı)"
    if _hesaplanamadi(kes):
        return _neden_bolumu(baslik, kes)
    return f"""<h3>{baslik}</h3>
<p class="uyari">{escape(kes["etiket"])} Sınıf ağırlığı yok. AUC {kes["auc"]}, Brier {kes["brier"]} (referans {kes["brier_referans_prevalans"]}).</p>
"""


def _bt_bolumu(bt: dict[str, Any]) -> str:
    return f"<h3>BT artımlı değer</h3>\n<p>{escape(bt['neden'])}</p>\n"


def _ek_dogrulama_bolumu(ek: dict[str, Any]) -> str:
    """Ek doğrulama bölümü. Veri bir analizi desteklemiyorsa o analizin nedenini yazar."""
    giris = (
        "<h2>Ek doğrulama (sağlamlık kontrolleri ve keşifsel analizler)</h2>\n"
        '<p class="note">Birincil protokol değişmedi. Aşağıdaki analizler protokole ek olarak '
        "yapılmıştır.</p>\n"
    )
    bolumler = [
        _merkez_bolumu(ek["merkezler_arasi"]),
        _cv_bolumu(ek["tekrarli_cv"]),
        _alt_grup_bolumu(ek["alt_gruplar"]),
        _eksik_bolumu(ek["eksik_veri"]),
        _kesifsel_bolumu(ek["kesifsel_kalibrasyon"]),
        _bt_bolumu(ek["artimli_deger"]),
    ]
    return giris + "\n".join(bolumler)


def rakam_tablosu(analiz: dict[str, Any]) -> str:
    """Rapor metni için tek kaynak. Raporda geçen her sayı bu tablodan alınır."""
    model = analiz["temel_model"]
    ek = analiz["ek_dogrulama"]
    sag = analiz["sagkalim"]
    cv = ek["tekrarli_cv"]
    m = ek["merkezler_arasi"]
    ileri = m.get("ileri", {})
    geri = m.get("geri", {})
    satirlar = [
        ("Vaka sayısı", analiz["klinik_ozet"]["kayit_sayisi"]),
        ("Temel model n (adenokarsinom, tam klinik)", model["n"]),
        ("Temel model AUC", model["auc"]),
        ("Temel model %95 GA", model["auc_guven_araligi_95"]),
        ("Permütasyon p", model["permutasyon"]["p"]),
        ("Brier (model)", model["brier"]),
        ("Brier (sabit prevalans)", model["brier_referans_prevalans"]),
        ("Tekrarlı CV ortalama AUC", cv.get("ortalama_auc", "—")),
        ("Tekrarlı CV standart sapma", cv.get("standart_sapma", "—")),
        ("Merkez Stanford→VA AUC", ileri.get("auc", "—")),
        ("Merkez Stanford→VA %95 GA", ileri.get("auc_guven_araligi_95", "—")),
        ("Merkez VA→Stanford AUC", geri.get("auc", "—")),
        ("Merkez VA→Stanford %95 GA", geri.get("auc_guven_araligi_95", "—")),
        ("Log-rank p", sag["log_rank_p"]),
    ]
    satir_metni = "\n".join(f"| {ad} | {deger} |" for ad, deger in satirlar)
    return (
        "# Rapor rakamları\n\n"
        "Bu tablo results/analiz.json'dan üretilmiştir. Raporda geçen her sayı buradan alınmalıdır.\n\n"
        "| Ölçüt | Değer |\n|---|---|\n"
        f"{satir_metni}\n"
    )


def html_rapor(analiz: dict[str, Any]) -> str:
    meta = analiz["meta"]
    grup = analiz["egfr_karsilastirma"]
    model = analiz["temel_model"]
    kurallar = analiz["kurallar"]
    yan = analiz["yan_etki"]
    sinirliliklar = "\n".join(f"<li>{escape(s)}</li>" for s in analiz["sinirliliklar"])
    ci_alt, ci_ust = model["auc_guven_araligi_95"]

    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex, nofollow">
<title>OnkoKKDS demo raporu</title>
<style>
body {{ font-family: system-ui, sans-serif; max-width: 860px; margin: 2rem auto; padding: 0 1rem; color: #1d2330; line-height: 1.5; }}
table {{ border-collapse: collapse; width: 100%; margin: .5rem 0 1.25rem; }}
th, td {{ border: 1px solid #c9d1de; padding: .4rem .6rem; text-align: left; font-size: .95rem; }}
th {{ background: #eef2f7; }}
.uyari {{ background: #fff6e0; border-left: 4px solid #c98a00; padding: .6rem .9rem; }}
code {{ font-size: .9em; }}
</style>
</head>
<body>
<h1>OnkoKKDS demo raporu</h1>
<p class="uyari">Bu bir araştırma prototipi çıktısıdır. Tedavi, tanı veya doz kararı değildir.</p>

<h2>Veri ve sürüm</h2>
<table>
<tr><th>Veri seti</th><td>{escape(meta["veri_seti"])}</td></tr>
<tr><th>Vaka sayısı</th><td>{analiz["klinik_ozet"]["kayit_sayisi"]}</td></tr>
<tr><th>CSV SHA-256</th><td><code>{escape(meta["csv_sha256"])}</code></td></tr>
<tr><th>Tohum</th><td>{meta["tohum"]}</td></tr>
<tr><th>Kural sürümü</th><td>{escape(meta["kural_surumu"])}</td></tr>
</table>

<h2>EGFR karşılaştırması (adenokarsinom)</h2>
<p>Pozitif n = {grup["pozitif_n"]}, negatif n = {grup["negatif_n"]}. Düzeltme: {escape(grup["duzeltme"])}.</p>
<table>
<tr><th>Değişken</th><th>Yöntem</th><th>p</th><th>p (Holm)</th></tr>
{_satirlar(grup["testler"])}
</table>

<h2>Klinik temel model</h2>
<p>{escape(model["yontem"])}. Hedef: {escape(model["hedef"])}.</p>
<table>
<tr><th>AUC</th><td>{model["auc"]}</td></tr>
<tr><th>%95 güven aralığı</th><td>{ci_alt} – {ci_ust}</td></tr>
<tr><th>Duyarlılık (eşik {model["metrikler"]["esik"]})</th><td>{model["metrikler"]["duyarlilik"]}</td></tr>
<tr><th>Özgüllük (eşik {model["metrikler"]["esik"]})</th><td>{model["metrikler"]["ozgulluk"]}</td></tr>
<tr><th>Permütasyon testi p değeri</th><td>{model["permutasyon"]["p"]} ({model["permutasyon"]["permutasyon_sayisi"]} karıştırma; {escape(model["permutasyon"]["yontem"])})</td></tr>
<tr><th>Brier skoru (model)</th><td>{model["brier"]}</td></tr>
<tr><th>Brier referansı (sabit prevalans tahmini)</th><td>{model["brier_referans_prevalans"]}</td></tr>
</table>
<p class="uyari">{_model_yorumu(model)}</p>

<h3>Kalibrasyon (beş eşit grup)</h3>
<table>
<tr><th>Grup</th><th>n</th><th>Ortalama tahmin</th><th>Gözlenen oran</th></tr>
{_kalibrasyon_satirlari(model["kalibrasyon"])}
</table>

<h3>Karar eğrisi (net fayda)</h3>
<table>
<tr><th>Eşik</th><th>Model</th><th>Herkesi tedavi et</th><th>Hiç kimseyi tedavi etme</th></tr>
{_karar_egrisi_satirlari(model["karar_egrisi"])}
</table>
<p>{_karar_yorumu(model["karar_egrisi"])}</p>
<p>{escape(model["not"])}</p>

{_sagkalim_bolumu(analiz["sagkalim"])}
{_ek_dogrulama_bolumu(analiz["ek_dogrulama"])}
<h2>Kural önerileri</h2>
<p>Vakaların {kurallar["en_az_bir_oneri_olan_vaka"]} / {kurallar["vaka_sayisi"]} tanesinde en az bir öneri var.
Kural sürümü: {escape(kurallar["surum"])}</p>
<table>
<tr><th>Kural</th><th>Eşleşme sayısı</th></tr>
{_kural_satirlari(kurallar["kural_sayilari"])}
</table>

<h2>Yan etki ölçümleri</h2>
<p>Ölçüm türleri: {escape(", ".join(yan["olcum_turleri"]))}. Ölçülmedi: {yan["olculmedi_sayisi"]}.</p>
<p>{escape(yan["not"])}</p>

<h2>Delta ve görüntü analizi</h2>
<p>Delta: {escape(analiz["delta"]["durum"])}. {escape(analiz["delta"].get("neden", ""))}</p>
<p>Görüntü öznitelikleri: {escape(analiz["goruntu_ozellikleri"]["durum"])}. {escape(analiz["goruntu_ozellikleri"]["neden"])}</p>

<h2>Sınırlılıklar</h2>
<ul>
{sinirliliklar}
</ul>
</body>
</html>
"""
