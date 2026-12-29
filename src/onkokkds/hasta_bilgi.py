"""Hasta paneli için genel yan etki bilgi sayfaları.

Bu metinler genel bilgilendirmedir. Doz, ilaç adı ve kişiye özel tavsiye içermez.
Kişiye özel karar her zaman hekime aittir.
"""

from __future__ import annotations

from dataclasses import dataclass

ACIL_NOT = (
    "Nefes darlığı, göğüs ağrısı, bilinç bulanıklığı ya da durmayan kanama gibi bir durum "
    "olursa hemen 112'yi arayın ya da en yakın acil servise gidin."
)

GENEL_UYARI = (
    "Bu sayfa tanı koymaz ve kişiye özel tedavi önermez. Sizin durumunuz için hekiminize danışın."
)


@dataclass(frozen=True)
class Konu:
    slug: str
    baslik: str
    ne_demek: str
    hemen_haber_ver: tuple[str, ...]
    genel_notlar: tuple[str, ...]


KONULAR: tuple[Konu, ...] = (
    Konu(
        slug="ishal",
        baslik="İshal",
        ne_demek=(
            "İshal, dışkının sık ve sulu olmasıdır. Tedavi sırasında bağırsakların "
            "etkilenmesiyle ortaya çıkabilir."
        ),
        hemen_haber_ver=(
            "Bir günde çok sayıda sulu dışkı",
            "Baş dönmesi, bayılma hissi ya da çok az idrar çıkması",
            "Dışkıda kan ya da siyah renk",
            "Ateşle birlikte olan ishal",
        ),
        genel_notlar=(
            "Ne kadar sıvı alacağınızı, hangi besinleri tercih edeceğinizi ve ishal için "
            "bir ilaç kullanıp kullanamayacağınızı hekiminiz belirler.",
            "Belirtilerin ne zaman başladığını ve gün içinde kaç kez olduğunu not alıp "
            "hekiminize iletmek yararlıdır.",
        ),
    ),
    Konu(
        slug="kabizlik",
        baslik="Kabızlık",
        ne_demek=("Kabızlık, dışkılamanın seyrekleşmesi ya da dışkının sert olup zor çıkmasıdır."),
        hemen_haber_ver=(
            "Birkaç gündür hiç dışkılayamama ile birlikte karın ağrısı ya da şişkinlik",
            "Kusma ile birlikte süren karın ağrısı",
            "Dışkıda kan",
        ),
        genel_notlar=(
            "Beslenme ve sıvı alımı konusunda ne yapacağınızı hekiminiz ya da "
            "diyetisyeniniz belirler.",
            "Kabızlık için ilaç kullanmadan önce hekiminize danışın.",
        ),
    ),
    Konu(
        slug="yorgunluk",
        baslik="Yorgunluk",
        ne_demek=(
            "Yorgunluk, dinlenseniz de geçmeyen bitkinlik hissidir. Tedavinin sık görülen "
            "yan etkilerinden biridir."
        ),
        hemen_haber_ver=(
            "Günlük işleri yapamayacak kadar bitkin olmak",
            "Nefes darlığı, göğüs ağrısı ya da çarpıntı",
            "Baş dönmesi ya da bayılma",
        ),
        genel_notlar=(
            "Yorgunluğun ne zaman arttığını ve neyin rahatlattığını not edip hekiminize söyleyin.",
            "Dinlenme ve aktivite planını hekiminizle birlikte belirleyin.",
        ),
    ),
    Konu(
        slug="doku-dokuntusu",
        baslik="Cilt döküntüsü",
        ne_demek=(
            "Cildin kızarması, kaşınması, kabarması ya da pullanmasıdır. Bazı tedaviler "
            "cildi etkileyebilir."
        ),
        hemen_haber_ver=(
            "Yüz, dudak ya da boğazda şişme",
            "Nefes almada güçlük",
            "Hızla yayılan döküntü ya da döküntüyle birlikte ateş",
            "Derinin soyulması ya da kanaması",
        ),
        genel_notlar=(
            "Cildi nasıl temizleyeceğiniz ve hangi krem ya da losyonu kullanabileceğiniz "
            "hekiminizle konuşulmalıdır.",
            "Güneş ışığından korunma konusunu hekiminize sorun.",
            "Döküntünün fotoğrafını çekip hekiminize göstermek, "
            "değişimi izlemeye yardımcı olabilir.",
        ),
    ),
)


def konu_bul(slug: str) -> Konu | None:
    """Adresteki konu kodunu (slug) bilgi sayfasına eşler. Bilinmeyen kod için None döner."""
    for konu in KONULAR:
        if konu.slug == slug:
            return konu
    return None
