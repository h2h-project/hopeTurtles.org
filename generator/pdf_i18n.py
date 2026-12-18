"""Translations for the carpenter-sheet PDFs of the rear fin, ballast, head fin
and sail apparatus (the 6FC Ecojoiner sheet keeps its own keyed table,
objects/ecojoiner_6fc.py::PDF_STRINGS).

Strings are keyed by their English template, so a writer reads naturally:

    L = translator(inputs)
    L("Bottle diameter: {v}mm", v=84)

A template missing from STRINGS, or a language missing from its entry, falls
back to English, so an untranslated line can never break a sheet. Units (mm),
bolt callouts (M3/M5/M6), the ⌀ sign and file formats (SVG/DXF) are not
translated. SVG/DXF part labels stay English everywhere (they are machine
layer names, as on the 6FC exports); only the PDF is localised.

Where the 6FC sheet already translates a phrase ("Input variables",
"Bottle diameter", the fit-connection names), the same wording is used here.
The Indonesian and Turkish text was written without a native-speaker review.
"""
from __future__ import annotations

from typing import Callable, Dict

SUPPORTED_PDF_LANGS = ("en", "id", "tr")

# Arvo (the title font) has no glyphs for Turkish ş/ğ/İ -- same rule as
# objects/ecojoiner_6fc.py::TITLE_FONT_UNSUPPORTED_LANGS.
TITLE_FONT_UNSUPPORTED_LANGS = {"tr"}


def pdf_lang(inputs) -> str:
    lang = (getattr(inputs, "lang", "en") or "en").lower()
    return lang if lang in SUPPORTED_PDF_LANGS else "en"


def title_font_for(lang: str, title_font: str, body_font: str) -> str:
    return body_font if lang in TITLE_FONT_UNSUPPORTED_LANGS else title_font


STRINGS: Dict[str, Dict[str, str]] = {
    # ---- shared sheet furniture -------------------------------------------
    "Reference sheet only - the SVG/DXF exports are the 1:1 cut files.": {
        "id": "Hanya lembar referensi - file SVG/DXF adalah file potong skala 1:1.",
        "tr": "Yalnızca referans sayfası - SVG/DXF dosyaları 1:1 kesim dosyalarıdır.",
    },
    "Page 2 - not to the same scale as page 1.": {
        "id": "Halaman 2 - skalanya tidak sama dengan halaman 1.",
        "tr": "Sayfa 2 - ölçeği 1. sayfayla aynı değildir.",
    },
    "Reference sheet only - the SVG/DXF exports are the 1:1 cut files. Experimental: not yet sea-tested.": {
        "id": "Hanya lembar referensi - file SVG/DXF adalah file potong skala 1:1. Eksperimental: belum diuji di laut.",
        "tr": "Yalnızca referans sayfası - SVG/DXF dosyaları 1:1 kesim dosyalarıdır. Deneysel: henüz denizde denenmedi.",
    },
    "Ruler: +above / -below bottle-axis zero (mm). Engrave BOTH faces 0.3 mm; ENGRAVE paths are not cuts.": {
        "id": "Penggaris: + di atas / - di bawah nol sumbu botol (mm). Ukir KEDUA sisi 0,3 mm; jalur ENGRAVE bukan garis potong.",
        "tr": "Cetvel: şişe ekseni sıfırının + üstü / - altı (mm). HER İKİ yüzü 0,3 mm kazıyın; ENGRAVE yolları kesim değildir.",
    },
    "Input variables": {"id": "Variabel input", "tr": "Girdi değişkenleri"},
    "Derived dimensions": {"id": "Dimensi turunan", "tr": "Türetilmiş ölçüler"},
    "CERN-OHL-S-2.0. Design version {version}. https://hopeturtles.org/turtles/generate": {
        "id": "CERN-OHL-S-2.0. Versi desain {version}. https://hopeturtles.org/turtles/generate",
        "tr": "CERN-OHL-S-2.0. Tasarım sürümü {version}. https://hopeturtles.org/turtles/generate",
    },
    # ---- input lines -------------------------------------------------------
    "Wood thickness: {v}mm": {"id": "Ketebalan kayu: {v}mm", "tr": "Ahşap kalınlığı: {v}mm"},
    "Bottle diameter: {v}mm": {"id": "Diameter botol: {v}mm", "tr": "Şişe çapı: {v}mm"},
    "Bottle height: {v}mm": {"id": "Tinggi botol: {v}mm", "tr": "Şişe yüksekliği: {v}mm"},
    "Cap diameter: {v}mm": {"id": "Diameter tutup: {v}mm", "tr": "Kapak çapı: {v}mm"},
    "Cap height: {v}mm": {"id": "Tinggi tutup: {v}mm", "tr": "Kapak yüksekliği: {v}mm"},
    "Board width: {v}mm": {"id": "Lebar papan: {v}mm", "tr": "Tahta genişliği: {v}mm"},
    "Fit connection: {v}": {"id": "Kekencangan sambungan: {v}", "tr": "Bağlantı sıkılığı: {v}"},
    # ---- drawing callouts ---------------------------------------------------
    "{v}mm deep": {"id": "dalam {v}mm", "tr": "{v}mm derin"},
    "{v}mm wide": {"id": "lebar {v}mm", "tr": "{v}mm geniş"},
    "{v}mm from rear": {"id": "{v}mm dari belakang", "tr": "arkadan {v}mm"},
    "{v}mm flat": {"id": "datar {v}mm", "tr": "{v}mm düz"},
    "clamp {d}": {"id": "penjepit {d}", "tr": "kelepçe {d}"},
    "lock {d}": {"id": "pengunci {d}", "tr": "kilit {d}"},
    "Ø{v} shaft": {"id": "Ø{v} poros", "tr": "Ø{v} mil"},
    # ---- rear fin ------------------------------------------------------------
    "Flatpack Back Fin v{version}": {
        "id": "Sirip Belakang Flatpack v{version}",
        "tr": "Düz Paket Arka Yüzgeç v{version}",
    },
    "Bottle Holder Shaft (x2)": {"id": "Batang Penahan Botol (x2)", "tr": "Şişe Tutucu Çubuk (x2)"},
    "Rear Fin": {"id": "Sirip Belakang", "tr": "Arka Yüzgeç"},
    "Solar Panel Holder": {"id": "Penahan Panel Surya", "tr": "Güneş Paneli Tutucu"},
    "Solar Panel Holder - side view": {"id": "Penahan Panel Surya - tampak samping", "tr": "Güneş Paneli Tutucu - yan görünüş"},
    "front": {"id": "depan", "tr": "ön"},
    "rear": {"id": "belakang", "tr": "arka"},
    "panel {v}mm": {"id": "panel {v}mm", "tr": "panel {v}mm"},
    "Top surface cut at {a} deg so the panel sits flat on it,": {"id": "Permukaan atas dipotong {a} derajat agar panel menempel rata,", "tr": "Panel düz otursun diye üst yüzey {a} derece kesilir,"},
    "low on the rear face, away from the body. Pilots run square to it.": {"id": "rendah di sisi belakang, menjauhi badan. Lubang pandu tegak lurus terhadapnya.", "tr": "arka yüzde, gövdeden uzakta alçak. Pilot delikler ona diktir."},
    "Bevel the top edge {a} deg: {v}mm lower on the rear face.": {"id": "Miringkan tepi atas {a} derajat: {v}mm lebih rendah di sisi belakang.", "tr": "Üst kenara {a} derece pah kır: arka yüzde {v}mm daha alçak."},
    "low on the front (body) face. Pilots run square to it.": {"id": "rendah di sisi depan (badan). Lubang pandu tegak lurus terhadapnya.", "tr": "ön (gövde) yüzde alçak. Pilot delikler ona diktir."},
    "Bevel the top edge {a} deg: {v}mm lower on the front face.": {"id": "Miringkan tepi atas {a} derajat: {v}mm lebih rendah di sisi depan.", "tr": "Üst kenara {a} derece pah kır: ön yüzde {v}mm daha alçak."},
    "Inside corners: drill {d} tangent to both edges, then saw.": {"id": "Sudut dalam: bor {d} menyinggung kedua tepi, lalu gergaji.", "tr": "İç köşeler: iki kenara teğet {d} del, sonra kes."},
    "2x {d} pilot DOWN from the top, {v}mm deep,": {"id": "2x lubang pandu {d} KE BAWAH dari atas, dalam {v}mm,", "tr": "2x {d} kılavuz üstten AŞAĞI, {v}mm derin,"},
    "square to the bevel, {v}mm from each end.": {"id": "tegak lurus bidang miring, {v}mm dari tiap ujung.", "tr": "pah yüzeyine dik, her uçtan {v}mm."},
    "Panel: 2x M3 x {v} through its centre holes.": {"id": "Panel: 2x M3 x {v} lewat lubang tengahnya.", "tr": "Panel: orta deliklerinden 2x M3 x {v}."},
    "top slopes {a} deg": {"id": "atas miring {a} derajat", "tr": "üst {a} derece eğimli"},
    "Fin top: {a} -> {b}mm (panel tilt {t} deg)": {"id": "Atas sirip: {a} -> {b}mm (kemiringan panel {t} derajat)", "tr": "Yüzgeç üstü: {a} -> {b}mm (panel eğimi {t} derece)"},
    "Fin: {w} x {h}mm": {"id": "Sirip: {w} x {h}mm", "tr": "Yüzgeç: {w} x {h}mm"},
    "Shaft length: {v}mm": {"id": "Panjang batang: {v}mm", "tr": "Çubuk uzunluğu: {v}mm"},
    "Joint slot opening: {v}mm": {"id": "Bukaan slot sambungan: {v}mm", "tr": "Geçme yuvası eni: {v}mm"},
    "Solar slot width: {v}mm": {"id": "Lebar slot surya: {v}mm", "tr": "Güneş yuvası eni: {v}mm"},
    "Panel: {w} x {h} x {t}mm": {"id": "Panel: {w} x {h} x {t}mm", "tr": "Panel: {w} x {h} x {t}mm"},
    "Clamp hole from front: {v}mm": {"id": "Lubang penjepit dari depan: {v}mm", "tr": "Kelepçe deliği önden: {v}mm"},
    "Collar lock from front: {v}mm": {"id": "Pengunci leher dari depan: {v}mm", "tr": "Boyun kilidi önden: {v}mm"},
    # ---- ballast -------------------------------------------------------------
    "Flatpack Bottom Ballast Fin v{version}": {
        "id": "Sirip Pemberat Bawah Flatpack v{version}",
        "tr": "Düz Paket Alt Safra Yüzgeci v{version}",
    },
    "Core Slat (x2)": {"id": "Bilah Inti (x2)", "tr": "Ana Lata (x2)"},
    "Ballast Bottom Board": {"id": "Papan Dasar Pemberat", "tr": "Safra Alt Tahtası"},
    "Bottom Ballast Fin": {"id": "Sirip Pemberat Bawah", "tr": "Alt Safra Yüzgeci"},
    "Ballast Lock Foot (x2)": {"id": "Kaki Pengunci Pemberat (x2)", "tr": "Safra Kilit Ayağı (x2)"},
    "Port length: {v}mm": {"id": "Panjang port: {v}mm", "tr": "Port uzunluğu: {v}mm"},
    "Core slat: {w} x {h}mm": {"id": "Bilah inti: {w} x {h}mm", "tr": "Ana lata: {w} x {h}mm"},
    "Board: {w} x {h}mm": {"id": "Papan: {w} x {h}mm", "tr": "Tahta: {w} x {h}mm"},
    "Lock foot: {w} x {h}mm": {"id": "Kaki pengunci: {w} x {h}mm", "tr": "Kilit ayağı: {w} x {h}mm"},
    "Slat clamp hole from top: {v}mm": {"id": "Lubang penjepit bilah dari atas: {v}mm", "tr": "Lata kelepçe deliği üstten: {v}mm"},
    "Slat collar lock from top: {v}mm": {"id": "Pengunci leher bilah dari atas: {v}mm", "tr": "Lata boyun kilidi üstten: {v}mm"},
    # ---- head fin ------------------------------------------------------------
    "Flatpack Head Fin v{version}": {
        "id": "Sirip Depan Flatpack v{version}",
        "tr": "Düz Paket Ön Yüzgeç v{version}",
    },
    "Head Fin Slat (x2)": {"id": "Bilah Sirip Depan (x2)", "tr": "Ön Yüzgeç Latası (x2)"},
    "Head Fin": {"id": "Sirip Depan", "tr": "Ön Yüzgeç"},
    "Slat: {w} x {h}mm": {"id": "Bilah: {w} x {h}mm", "tr": "Lata: {w} x {h}mm"},
    "Half-lap engagement: {v}mm": {"id": "Kedalaman sambungan tumpang: {v}mm", "tr": "Yarım geçme derinliği: {v}mm"},
    "Clamp hole from slat front: {v}mm": {"id": "Lubang penjepit dari depan bilah: {v}mm", "tr": "Kelepçe deliği lata önünden: {v}mm"},
    "Collar lock from slat front: {v}mm": {"id": "Pengunci leher dari depan bilah: {v}mm", "tr": "Boyun kilidi lata önünden: {v}mm"},
    # ---- sail apparatus -------------------------------------------------------
    "Flatpack Sail Apparatus v{version}": {
        "id": "Perangkat Layar Flatpack v{version}",
        "tr": "Düz Paket Yelken Düzeneği v{version}",
    },
    "Top Sail Bar Half (x2)": {"id": "Separuh Palang Layar Atas (x2)", "tr": "Üst Yelken Çubuğu Yarısı (x2)"},
    "Sail Crossbar Connector (x1)": {"id": "Penyambung Palang Layar (x1)", "tr": "Yelken Çapraz Çubuk Bağlantısı (x1)"},
    "Bottom Sail Bar (x2)": {"id": "Palang Layar Bawah (x2)", "tr": "Alt Yelken Çubuğu (x2)"},
    "Sail Batten (x2, mirror pair)": {"id": "Reng Layar (x2, pasangan cermin)", "tr": "Yelken Latası (x2, ayna çifti)"},
    "Brace (x2)": {"id": "Penyangga (x2)", "tr": "Destek (x2)"},
    "Ø{v} thru": {"id": "Ø{v} tembus", "tr": "Ø{v} geçiş"},
    "Ø{v} pilot": {"id": "Ø{v} pandu", "tr": "Ø{v} pilot"},   # "pilot delik": kılavuz is too long for the end holes
    "{n}x {label}": {"id": "{n}x {label}", "tr": "{n}x {label}"},
    "Ø{v} shaft": {"id": "Ø{v} poros", "tr": "Ø{v} mil"},
    "Wood thickness {t}mm   Bottle Ø {d}mm": {
        "id": "Ketebalan kayu {t}mm   Botol Ø {d}mm",
        "tr": "Ahşap kalınlığı {t}mm   Şişe Ø {d}mm",
    },
    "All joints M3: Ø{c} clearance, Ø{p} pilot": {
        "id": "Semua sambungan M3: Ø{c} lubang lolos, Ø{p} lubang pandu",
        "tr": "Tüm bağlantılar M3: Ø{c} geçiş, Ø{p} kılavuz",
    },
    "Sail batten {h} x {w} x {t}mm; notches {r} (rail) and {c} (crossbar)": {
        "id": "Reng layar {h} x {w} x {t}mm; takik {r} (rel) dan {c} (palang)",
        "tr": "Yelken latası {h} x {w} x {t}mm; çentikler {r} (ray) ve {c} (çapraz çubuk)",
    },
    "Batten: Ø{p} pilot {a}mm into the lower notch floor; no screw at the top": {
        "id": "Reng: lubang pandu Ø{p} {a}mm ke dasar takik bawah; tanpa sekrup di atas",
        "tr": "Lata: alt çentik tabanına {a}mm Ø{p} kılavuz; üstte vida yok",
    },
    "Half: Ø{p} pilot {d}mm deep from the top, inboard of the slot (connector screw)": {
        "id": "Separuh palang: lubang pandu Ø{p} sedalam {d}mm dari atas, di sisi dalam slot (sekrup penyambung)",
        "tr": "Yarım çubuk: yuvanın iç tarafında, üstten {d}mm derin Ø{p} kılavuz (bağlantı vidası)",
    },
    "Screws: M3 x 20 everywhere, M3 x 25 into the Hugger": {
        "id": "Sekrup: M3 x 20 di semua tempat, M3 x 25 ke Hugger",
        "tr": "Vidalar: her yerde M3 x 20, Hugger'a M3 x 25",
    },
    "Crossbar halves {l} x {w}mm; connector {c}mm": {
        "id": "Separuh palang {l} x {w}mm; penyambung {c}mm",
        "tr": "Çapraz çubuk yarıları {l} x {w}mm; bağlantı {c}mm",
    },
    "Connector: Ø{h} x {hd}mm hub pocket from below; Ø{k} key hole in the edge, {kz}mm up": {
        "id": "Penyambung: kantong hub Ø{h} x {hd}mm dari bawah; lubang kunci Ø{k} di tepi, {kz}mm ke atas",
        "tr": "Bağlantı: alttan Ø{h} x {hd}mm göbek cebi; kenarda Ø{k} anahtar deliği, {kz}mm yukarıda",
    },
    "Bottom sail bar {l} x {w}mm; M3 through its plain edge at the slot": {
        "id": "Palang layar bawah {l} x {w}mm; M3 menembus tepi polosnya di slot",
        "tr": "Alt yelken çubuğu {l} x {w}mm; yuvada düz kenarından geçen M3",
    },
    "Rail and half outer ends: Ø{p} x {s}mm screw-eye pilot": {
        "id": "Ujung luar rel dan separuh palang: lubang pandu sekrup mata Ø{p} x {s}mm",
        "tr": "Ray ve yarım çubuk dış uçları: Ø{p} x {s}mm halkalı vida kılavuzu",
    },
    "Brace {l} x {w}mm, 45° ends; M3 x 20, Ø{cb} counterbore {cd}mm deep": {
        "id": "Penyangga {l} x {w}mm, ujung 45°; M3 x 20, counterbore Ø{cb} sedalam {cd}mm",
        "tr": "Destek {l} x {w}mm, 45° uçlar; M3 x 20, Ø{cb} havşa {cd}mm derin",
    },
    "Dashed = blind pilot for M3 screws": {
        "id": "Garis putus = lubang pandu buntu untuk sekrup M3",
        "tr": "Kesikli = M3 vidalar için kör kılavuz",
    },
    "Reference only - the SVG/DXF exports are the 1:1 cut files. One shared scale; pairs are drawn "
    "once. Positions are in mm from the nearest end of the part. Every part is cut from your {t}mm "
    "board. Turtle v1.2: no cage; the frame sits on the axle's flange coupling and the printed Hugger.": {
        "id": "Hanya referensi - file SVG/DXF adalah file potong skala 1:1. Satu skala bersama; pasangan "
              "digambar sekali. Posisi dalam mm dari ujung bagian yang terdekat. Semua bagian dipotong dari "
              "papan {t}mm Anda. Turtle v1.2: tanpa sangkar; rangka duduk di kopling flens poros dan Hugger cetak.",
        "tr": "Yalnızca referans - SVG/DXF dosyaları 1:1 kesim dosyalarıdır. Tek ortak ölçek; çiftler bir kez "
              "çizilir. Konumlar parçanın en yakın ucundan mm cinsindendir. Her parça {t}mm tahtanızdan kesilir. "
              "Turtle v1.2: kafes yok; çerçeve milin flanşlı kaplinine ve basılı Hugger'a oturur.",
    },
}


def tr(lang: str, template: str, **kwargs) -> str:
    """`template` in `lang` (English fallback), formatted with `kwargs`."""
    text = STRINGS.get(template, {}).get(lang) or template
    return text.format(**kwargs) if kwargs else text


def translator(inputs) -> Callable[..., str]:
    lang = pdf_lang(inputs)
    return lambda template, **kwargs: tr(lang, template, **kwargs)
