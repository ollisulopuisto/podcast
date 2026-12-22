"""Pystyviennin asettelut: mitä ruudun osaa mikin kuva peittää.

Nopea kerros, ei tiedostoja. Asettelu jakaa 1080×1920-ruudun paneeleihin, ja
jokainen paneeli on suorakulmio projektin pikseleinä. Sama paneeli kertoo sekä
Final Cut -viennille (``fcp_panel``: rajaus, skaala, sijainti) että
renderöinnille (``window_of``: mikä osa lähteestä näkyy paneelissa), jotta ne
eivät voi sopia keskenään eri asioista.

``single`` on entinen: yksi kuva koko ruudulla. ``wide_top`` ja
``wide_bottom`` ovat kaksi kuvaa yhtä aikaa: laaja koko leveydeltä omassa
16:9-paneelissaan ja puhujan lähikuva loppuruudun täyttäen. Esimerkkinä
Esquiren haastattelut, joissa laaja näyttää kenen kanssa ollaan ja lähikuva
kuka puhuu.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

PROJECT_W = 1080
PROJECT_H = 1920

LAYOUT_SINGLE = "single"
LAYOUT_WIDE_TOP = "wide_top"
LAYOUT_WIDE_BOTTOM = "wide_bottom"
# Asettelu vaihtuu jakson mukana: ks. ``autolayout.py``. Ei paneeleita itsessään,
# koska jokaisella kuvalla on oma asettelunsa.
LAYOUT_AUTO = "auto"
# Oletus (2026-12-20): lähikuvat koko ruudulla, ja siellä missä leikkaus
# valitsi laajan, laaja ylhäällä kokonaisena ja puhujan lähikuva alla
# (``autolayout.pair_wides``). Käyttäjän mukaan pystysiivu laajasta on
# kömpelö, kun ihmiset eivät katso kameraan. Paneelit ovat ``wide_top``in.
LAYOUT_PAIR = "wide_pair"
LAYOUTS = (LAYOUT_PAIR, LAYOUT_SINGLE, LAYOUT_WIDE_TOP, LAYOUT_WIDE_BOTTOM, LAYOUT_AUTO)

# Sana jolla asettelu kirjoitetaan viennin nimeen (``project.name_tag``);
# ``single`` ja ``wide_pair`` eivät kirjoita mitään: pari on oletus, ja
# ``single`` oli oletus ennen sitä, joten vanhojen vientien nimet pysyvät.
LAYOUT_TAGS = {LAYOUT_WIDE_TOP: "widetop", LAYOUT_WIDE_BOTTOM: "widebottom",
               LAYOUT_AUTO: "autolayout"}

# Laaja kuva on 16:9 ja täyttää leveyden. 1080 × 9/16 = 607,5; parillinen
# korkeus 608 on lähin kokonaisluku, ja sen 0,5 px:n erolla lähde rajataan
# 0,8 px sivuiltaan (ks. ``window_of``).
WIDE_ASPECT = 16 / 9


@dataclass(frozen=True)
class Panel:
    """Suorakulmio projektin pikseleinä, y ylhäältä alas."""

    x: int
    y: int
    w: int
    h: int

    @property
    def centre(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2


@dataclass(frozen=True)
class Panels:
    """Asettelun kaksi paneelia: laaja ja puhujan lähikuva."""

    wide: Panel
    close: Panel


def _even(value: float) -> int:
    return max(2, int(round(value / 2)) * 2)


def panels(layout: str, project_w: int = PROJECT_W,
           project_h: int = PROJECT_H) -> Panels | None:
    """Asettelun paneelit, tai ``None`` kun asettelu on ``single`` (tai tuntematon).

    Laajan korkeus tulee leveydestä ja kuvasuhteesta, ei asetuksesta: se on
    kuvan luontainen koko, jolloin laajasta ei leikata mitään. Lähikuva saa
    jäljelle jäävän korkeuden.
    """
    if layout not in (LAYOUT_WIDE_TOP, LAYOUT_WIDE_BOTTOM):
        return None
    wide_h = _even(project_w / WIDE_ASPECT)
    close_h = project_h - wide_h
    if layout == LAYOUT_WIDE_TOP:
        return Panels(Panel(0, 0, project_w, wide_h),
                      Panel(0, wide_h, project_w, close_h))
    return Panels(Panel(0, close_h, project_w, wide_h),
                  Panel(0, 0, project_w, close_h))


# Pino: kaksi 1080×960 paneelia päällekkäin. Aiempi kiinteä neliö (1080×1080,
# keskeltä) jätti ±120 px lähteestä ruudun ulkopuolelle eikä seurannut
# kasvoja: pp 57:n pystyviennissä pään yläosa ja kasvojen reuna leikkautuivat
# (2026-10-16). Paneeli kulkee saman kehystäjän läpi kuin asettelun paneelit.


def stack_panel(sign: int, project_w: int = PROJECT_W,
                project_h: int = PROJECT_H) -> Panel:
    """Pinon puolikas: ``sign`` +1 on ylempi, −1 alempi."""
    half = project_h // 2
    return Panel(0, 0 if sign > 0 else half, project_w, half)


def window_of(src_w: int, src_h: int, frame_w: int, frame_h: int,
              scale: float = 1.0, pos_x: float = 0.0,
              pos_y: float = 0.0) -> tuple[float, float, float, float]:
    """Lähteen näkyvä ikkuna ``(x, y, leveys, korkeus)`` lähteen pikseleinä.

    ``scale`` ja ``pos_*`` ovat kehystäjän luvut täytön päälle (ks.
    ``reframe.Reframe``): 1,0 on lähde joka täyttää kehyksen, sijainti on
    prosentteina kehyksen korkeudesta, y ylöspäin. Ikkuna pysyy lähteen
    sisällä. Sama laskenta kuin ``render._source_window``, kehyksen
    koolla eikä projektin.
    """
    fill = max(frame_w / src_w, frame_h / src_h)
    k = fill * scale
    shown_w, shown_h = src_w * k, src_h * k
    unit = frame_h / 100.0
    x = min(max(shown_w / 2 - frame_w / 2 - pos_x * unit, 0.0), max(0.0, shown_w - frame_w))
    y = min(max(shown_h / 2 - frame_h / 2 + pos_y * unit, 0.0), max(0.0, shown_h - frame_h))
    return x / k, y / k, frame_w / k, frame_h / k


def overflows_vertically(src_w: int, src_h: int, panel: Panel) -> bool:
    """Onko peittävä skaala niin korkea että kuva ylittää paneelin ylä- tai
    alareunan. Pysty- ja neliölähde paneelissa jonka kuvasuhde on leveämpi
    (Devin Review #252, issue #253). Paneelit ovat projektin levyisiä, joten
    sivuille yli menevän osan leikkaa projekti itse; ylös ja alas ei."""
    if not src_w or not src_h:
        return False
    s = max(panel.w / src_w, panel.h / src_h)
    return src_h * s > panel.h + 0.5


def panel_anchor(panel: Panel, project_w: int = PROJECT_W,
                 project_h: int = PROJECT_H) -> tuple[float, float]:
    """Paneelin keskipiste ``adjust-transform``-sijaintina (% projektin
    korkeudesta, y ylöspäin) — yhdistelmäklipin ulkoinen paikka."""
    unit = project_h / 100.0
    cx, cy = panel.centre
    return (cx - project_w / 2) / unit, (project_h / 2 - cy) / unit


@dataclass(frozen=True)
class FcpPanel:
    """Paneelin Final Cut -muoto: tasainen skaala ja sijainti, ei rajausta."""

    scale: float
    pos_x: float
    pos_y: float


def fcp_panel(panel: Panel, window: tuple[float, float, float, float],
              src_w: int, src_h: int, project_w: int = PROJECT_W,
              project_h: int = PROJECT_H, zoom: float = 1.0,
              area: tuple[float, float, float, float] | None = None) -> FcpPanel:
    """Ikkuna → ``adjust-transform`` (konformi ``none``), EI ``adjust-crop``ia.

    Final Cut skaalaa rajatun alueen akselikohtaisesti TÄYTTÄMÄÄN
    muunnetun kehyksen (varmistettu 2026-11-19 diagnostiikkaprojektilla),
    joten ``adjust-crop`` ei käy ikkunointiin: ikkuna tulisi käytetyksi
    kahdesti. Ilman rajausta alue on koko lähde, skaala pysyy tasaiseksi
    ja sijainti keskittää ikkunan paneeliin. Kehys on lähde × skaala,
    asetettuna projektin keskelle + sijainti; projektin reunoilla
    yli menevä osa leikkautuu pois. Tämän varmisti myös käyttäjän
    manuaalinen korjaus (2026-11-19: 37 klippiä, rajaus poistettu,
    tasainen skaala, sijainti 0/±25).

    Skaala on paneelin peittävä tasainen skaala ``max(w/src_w, h/src_h)``
    kerrottuna ``zoom``illa. ``zoom`` > 1 kiristää näkyvää ikkunaa.

    **Sijainnin yksikkö** on prosenttia projektin korkeudesta, y ylöspäin.

    ``area`` (kuva-ala palkkien sisällä): skaala peittää paneelin kuva-alalla,
    ei palkillisella ruudulla. Paneelin yli menevä osa leikkautuu kuten ennen.
    """
    wx, wy, ww, wh = window
    cover_w, cover_h = (area[2], area[3]) if area else (src_w, src_h)
    s = max(panel.w / cover_w, panel.h / cover_h) * zoom
    cx, cy = panel.centre
    unit = project_h / 100.0
    return FcpPanel(
        scale=s,
        pos_x=(cx - project_w / 2 - (wx + ww / 2 - src_w / 2) * s) / unit,
        pos_y=(project_h / 2 - cy + (wy + wh / 2 - src_h / 2) * s) / unit,
    )


# Galleria ja pari (``gallery.py``): ihmiset rinnakkain kun laajaa ei ole.
# Vaakaruudussa sarakkeet koko korkeudelta ja pystyssä rivit koko
# leveydeltä, jotta jokainen paneeli on mahdollisimman lähellä lähikuvan
# omaa muotoa; neljä on 2 × 2 kummassakin, koska neljä 480 px:n saraketta
# olisi pelkkiä suikaleita.


def gallery_panels(count: int, project_w: int = PROJECT_W,
                   project_h: int = PROJECT_H) -> list[Panel]:
    """``count`` paneelia vasemmalta oikealle ja ylhäältä alas."""
    if count == 4:
        w, h = project_w // 2, project_h // 2
        return [Panel(x * w, y * h, w, h) for y in (0, 1) for x in (0, 1)]
    if project_w >= project_h:
        edges = [0, *(_even(project_w * i / count) for i in range(1, count)), project_w]
        return [Panel(a, 0, b - a, project_h) for a, b in pairwise(edges)]
    edges = [0, *(_even(project_h * i / count) for i in range(1, count)), project_h]
    return [Panel(0, a, project_w, b - a) for a, b in pairwise(edges)]


# Taustakuvan päällä paneelit ovat pienempiä ja irti toisistaan. Osuudet
# ovat ruudun lyhyemmästä sivusta (5 % reuna, 2,5 % väli), otsikon tila
# korkeudesta: 17 % on vaakakuvassa 184 px ja pystyssä 326 px, mikä riittää
# yhdelle tai kahdelle riville ja logolle. Makua, ei mittausta.
STAGE_MARGIN = 0.05
STAGE_GAP = 0.025
STAGE_TITLE = 0.17


@dataclass(frozen=True)
class Stage:
    """Gallerian tausta: kuva täyttää ruudun, paneelit sen päällä.

    ``title_room`` jättää yläreunaan tilan kuvassa olevalle jakson nimelle;
    ilman sitä reunat ovat yhtä leveät joka puolella.
    """

    path: str
    width: int
    height: int
    title_room: bool = True


def stage_panels(count: int, project_w: int = PROJECT_W, project_h: int = PROJECT_H,
                 title_room: bool = True) -> list[Panel]:
    """``gallery_panels`` taustan päälle: sama järjestys, reunat ja välit."""
    short = min(project_w, project_h)
    margin, gap = _even(short * STAGE_MARGIN), _even(short * STAGE_GAP)
    top = _even(project_h * STAGE_TITLE) if title_room else margin
    if count == 4:
        cols, rows = 2, 2
    else:
        cols, rows = (count, 1) if project_w >= project_h else (1, count)

    def size(space: int, parts: int) -> int:
        return (space - gap * (parts - 1)) // parts // 2 * 2

    w = size(project_w - 2 * margin, cols)
    h = size(project_h - top - margin, rows)
    # Pyöristyksen jäännös puoliksi molemmille reunoille: keskimmäinen
    # paneeli on ruudun keskellä, kuten keskimmäisen ihmisen lähikuva.
    left = (project_w - cols * w - (cols - 1) * gap) // 4 * 2
    return [Panel(left + x * (w + gap), top + y * (h + gap), w, h)
            for y in range(rows) for x in range(cols)]
