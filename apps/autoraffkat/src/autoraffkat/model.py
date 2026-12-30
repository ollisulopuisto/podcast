"""Tietomallit: mediat, roolit, asetukset, leikkaukset."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

# Mediat ja niiden esiintymät ovat lukijan tyyppejä, `fcpxml`-paketissa: kuulas
# ja autoraffkat puhuvat samasta aikajanasta. Koko sovellus ja sen testit
# tuovat ne yhä täältä.
from fcpxml import MediaItem, Placement  # noqa: F401  uudelleenvienti, ks. yllä

# Analyysin aika-askel sekunteina. Sama arvo verhokäyrässä ja päätöksessä.
from speechmix import chain, masks
from speechmix.masks import HOP  # noqa: F401  ruudukon askel, kirjastosta

from .layout import (  # noqa: F401  LAYOUTS: muiden moduulien käyttöön
    LAYOUT_PAIR,
    LAYOUT_SINGLE,
    LAYOUTS,
)

ROLE_SHOT = "shot"
ROLE_WIDE = "wide"
ROLE_CLOSE = "close"
ROLE_MIC = "mic"
# Kuva jossa on useampi puhuja muttei kaikki: kahden kuva, kolmen kuva.
# Laaja kattaa kaikki ja lähikuva yhden; tämä on niiden väli.
ROLE_GROUP = "group"
ROLE_UNUSED = "unused"
ROLES = (ROLE_SHOT, ROLE_UNUSED, ROLE_WIDE, ROLE_CLOSE, ROLE_GROUP, ROLE_MIC)

OVERLAP_WIDE = "wide"
OVERLAP_HOLD = "hold"
OVERLAP_LOUDER = "louder"
OVERLAP_RULES = (OVERLAP_WIDE, OVERLAP_HOLD, OVERLAP_LOUDER)

# Rytmiprofiilit ja makroasetukset.
RHYTHM_BROADCAST = "broadcast"
RHYTHM_MELLOW = "mellow"
RHYTHM_HECTIC = "hectic"
RHYTHM_CUSTOM = "custom"
RHYTHM_PRESETS = (RHYTHM_BROADCAST, RHYTHM_MELLOW, RHYTHM_HECTIC, RHYTHM_CUSTOM)

RHYTHM_PRESET_VALUES: dict[str, dict[str, float]] = {
    RHYTHM_BROADCAST: {
        "min_shot": 2.5,
        "lead": 0.30,
        "hang": 0.60,
        "wide_every": 14.0,
        "wide_hold": 3.5,
    },
    RHYTHM_MELLOW: {
        "min_shot": 4.5,
        "lead": 0.15,
        "hang": 1.00,
        "wide_every": 22.0,
        "wide_hold": 4.5,
    },
    RHYTHM_HECTIC: {
        "min_shot": 1.4,
        "lead": 0.40,
        "hang": 0.25,
        "wide_every": 8.0,
        "wide_hold": 2.0,
    },
}

# Mitä tehdään, kun yksi puhuja pitää puheenvuoroa liian kauan.
LONGTAKE_RETURN = "return"  # laaja välissä, takaisin samaan puhujaan
LONGTAKE_STAY = "stay"  # laajaan ja siihen jäädään puhujan vaihtoon asti
LONGTAKE_REACTION = "reaction"  # toisen puhujan reaktiokuva välissä, sitten takaisin
# Reaktio, laaja, takaisin puhujaan. Kolme kuvaa yhden sijaan: reaktio on
# motivoitu (mittaus kertoo että jotain tapahtuu), laaja palauttaa
# maantieteen, ja paluu puhujaan on lähikuvasta laajan kautta eikä
# lähikuvasta suoraan lähikuvaan — mikä on pehmeämpi leikkaus.
LONGTAKE_REACTION_WIDE = "reaction_wide"
LONGTAKE_RULES = (LONGTAKE_RETURN, LONGTAKE_STAY, LONGTAKE_REACTION,
                  LONGTAKE_REACTION_WIDE)

# Jakelualustojen äänekkyyslukemat. Nämä eivät ole makuasioita vaan
# alustojen normalisointitasoja: kovempi vienti vain vaimennetaan toistossa,
# hiljaisempi jää muiden alle. Vapaa säädin jää silti, koska kaikki julkaisu ei
# ole näitä kahta.
LOUDNESS_TARGETS: dict[str, float] = {
    "youtube": -14.0,
    "streaming": -16.0,  # Spotify, Apple Podcasts
    "broadcast": -23.0,  # EBU R128
}


#: Tätä matalampi ensimmäinen kamera ei määrää ohjelman kokoa.
PROGRAM_MIN_LINES = 1080


def program_size(media) -> tuple[int, int]:
    """Vaakaohjelman koko ``(leveys, korkeus)``: ensimmäisen kameran, ellei se ole pieni.

    Etätallenteessa 720p-webkamera voi olla listan ensimmäinen, ja koko jakso
    kutistui sen kokoon. Silloin valitaan pienin vähintään 1080-rivinen kamera
    (4K:ta ei tarvita webkameroille) tai niiden puuttuessa suurin. Pystykuva
    kelpaa vain kun muuta ei ole.
    """
    sizes = [(m.width, m.height) for m in media if m.has_video and m.width and m.height]
    if not sizes:
        return 1920, 1080
    sizes = [s for s in sizes if s[0] >= s[1]] or sizes
    if sizes[0][1] >= PROGRAM_MIN_LINES:
        return sizes[0]
    big = [s for s in sizes if s[1] >= PROGRAM_MIN_LINES]
    return min(big, key=lambda s: s[0] * s[1]) if big else max(sizes, key=lambda s: s[0] * s[1])


# Viedyn projektin oletusnimi. Se näkyy Final Cutin selaimessa, eli on yhtä
# lailla käyttäjälle näkyvää tekstiä kuin viennin tiedostonimi. Asetuksissa
# oleva nimi voittaa tämän ja periytyy jaksosta toiseen, joten vaihtuminen
# koskee vain uusia projekteja.
DEFAULT_PROJECT_NAME = "Rough cut"


@dataclass
class TrackConfig:
    """Käyttäjän antama rooli yhdelle medialle."""

    role: str = ROLE_UNUSED
    speaker: str = ""  # lähikuvan ja mikin yhdistävä nimi
    covers: list[str] = field(default_factory=list)  # kuvassa näkyvät puhujat
    context: bool = False  # ohjelman ympäristön näyttävä kuva
    # Laajan tai ryhmäkuvan istujat vasemmalta oikealle, jos käyttäjä on
    # korjannut mitatun järjestyksen. Tyhjä = mitattu (``seats.py``).
    seats: list[str] = field(default_factory=list)
    sensitivity_db: float = 12.0  # dB pohjakohinan yli
    gain_db: float = 0.0  # vahvistuksen korjaus

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "TrackConfig":
        known = {
            f: data[f]
            for f in ("role", "speaker", "context", "sensitivity_db", "gain_db")
            if f in data
        }
        for name in ("covers", "seats"):
            names = data.get(name)
            if isinstance(names, list):
                known[name] = [str(n) for n in names if str(n).strip()]
        return cls(**known)


@dataclass
class Globals:
    """Koko leikkausta koskevat säätimet."""

    rhythm: str = RHYTHM_BROADCAST
    min_shot: float = 2.5  # lyhin kuvan kesto, s
    lead: float = 0.30  # ennakko / J-cut: leikataan näin paljon ennen puheen alkua, s
    hang: float = (
        0.60  # häntä / L-cut: pidetään kuva näin kauan puheen loppumisen jälkeen, s
    )
    confirm: float = 0.40  # vahvistusaika: puheen on jatkuttava näin kauan, s
    overlap_rule: str = OVERLAP_WIDE
    dominance_db: float = 5.0  # vaadittu ero päällekkäispuheessa
    min_overlap: float = 0.50  # lyhin päällekkäispuhe joka laukaisee säännön, s
    # Pitkä puheenvuoro: yhtä lähikuvaa ei jakseta katsoa loputtomiin.
    wide_every: float = (
        14.0  # katkaise laajaan näin pitkän pätkän jälkeen, 0 = ei koskaan
    )
    wide_hold: float = 3.5  # laajan kesto ennen paluuta, s (vain «return»)
    long_take_rule: str = LONGTAKE_RETURN
    # --- Ääni omaan yhdistelmäklippiin --------------------------------
    # Kuva jää spinelle monikameraksi, ääni menee `<media>`n sisään ja
    # `<ref-clip>` liitetään lanelle -1. Rakenne on luettu Final Cutin
    # itsensä kirjoittamasta tiedostosta: irrota ääni, yhdistä se.
    #
    # Tämä on ainoa tapa saada ohjelmalle **yksi säädin**. Monikameraklipin
    # oma äänenvoimakkuus ei ole sellainen: mitattuna se kirjoittui yhden
    # kulman `audio-role-source`en eikä koskenut toiseen lainkaan, eli
    # «yleissäätimen» vetäminen olisi siirtänyt puhujien tasapainoa.
    compound_audio: bool = False
    master_db: float = 0.0  # yhdistelmäklipin oma taso, dB
    # --- Reaktiokuvat -------------------------------------------------
    # Spekulatiivinen kerros: kuuntelijan lähikuva kesken toisen puheen.
    # Ei osa peruleikkausta, vaan omalle lanelleen, jotta sen voi poistaa
    # yhdellä valinnalla ilman uutta vientiä. Ks. CLAUDE.md.
    reactions: bool = False
    reaction_detector: str = "vision"
    # Kynnys on z-luku jakson omasta jakaumasta, ei absoluuttinen: mikään
    # mitattavista ei tarkoita samaa kahdessa eri huoneessa.
    # Portti: pään asennon suurin sallittu poikkeama perusasennosta. Tämä on
    # se säädin joka ratkaisee — ks. reactions.TURN_MAX.
    reaction_turn_max: float = 0.080
    reaction_threshold: float = -1.0
    # Kuvan kesto. 1,6 s tuntui liian nopealta: reaktio ehtii alkaa ja
    # loppua ennen kuin katsoja on lukenut kasvot. Ennakko ei korvaa
    # kestoa — se siirtää alun, ei pidennä.
    reaction_length: float = 2.2      # kuvan kesto, s
    # Ennakko: kuinka paljon ennen mitattua ruutua leikataan. Avainruutuja
    # on yksi sekunnissa, joten ilman tätä reaktio on jo käynnissä kun kuva
    # vaihtuu. Ks. reactions.LEAD.
    reaction_lead: float = 0.4
    reaction_spacing: float = 25.0    # lyhin väli kahden välillä, s

    # Leikkaus liikkeeseen: leikkauskohta siirretään lähimpään mitattuun
    # liikehetkeen lyhyen ulottuvan sisällä (``decide.MOTION_REACH``),
    # jolloin leikkaus kätkeytyy liikkeeseen kuten leikkaaja tekisi
    # silmällään. Oletus pois: päällä jokainen leikkaus voi siirtyä
    # avainruudun verran, ja pois päältä leikkaus on täsmälleen entisensä.
    # Ulottuva ja kynnys ovat vakioita eivätkä säätimiä — ks.
    # ``video/motion.py``n docstring.
    cut_on_movement: bool = False

    # Tahdinapaisu: kellon sijoittamat leikkaukset (pitkän puheenvuoron
    # katkaisu ja vähimmäiskeston lattialle osunut vaihto) siirretään
    # lähimmälle musiikkipohjan tahdille puolen iskun ikkunan sisällä
    # (``cutrules.py``). Merkitystä kantavat leikkaukset — puheenvuoro,
    # liike, reaktio, lähteen leikkaus, käyttäjän valinta — eivät siirry.
    # Oletus pois: päällä leikkaus voi siirtyä neljännesiskun verran, ja
    # pois päältä jokainen leikkaus on täsmälleen entisensä. Ruudukko tulee
    # pohjan omasta tahdista (``package.BedSettings``), koska tahti on
    # musiikin ominaisuus eikä leikkauksen.
    beat_snap: bool = False

    # Panorointi. Paikka mitataan kuvasta (``staging.py``) ja kirjoitetaan
    # Final Cutin omaksi ``adjust-panner``iksi kulmakohtaisesti — tiedostoja
    # ei kosketa, joten leikkaaja saa muuttaa sen jälkikäteen. Leveys on
    # tarkoituksella pieni: puhe kuuluu keskeltä.
    # Ei leveyssäädintä: paikka mitataan ja määrä on mittauksesta johdettu
    # vakio (``staging.PAN_WIDTH``). Säätimenä se olisi kysymys johon
    # käyttäjällä ei ole vastausta — «kuinka paljon panorointia» on juuri
    # se numero jonka tämä työkalu on olemassa päättämään.
    panning: bool = False
    # Mikroliike: valekameraa pystyvideolle. Kuville kirjoitetaan hienovarainen
    # pseudosatunnainen skaalaus (``movement.py``), jotta keskusrajattu
    # leikkaus tuntuu kameran vaihtelulta eikä kuvaruudulta. Oletus pois:
    # se on tyylivalinta jota ei kaikille jaksoille tehdä, ja pois päältä
    # vienti on täsmälleen entisensä. Rajat eivät ole säätimiä — ks.
    # ``movement.py``n docstring.
    movement: bool = False
    # Mikroliikkeen tyyli: «calm» (kameran vaihtelu) tai «shorts» (punch-in
    # painotuksessa, pusku jatkuvassa puheessa). Ks. ``movement.py``.
    movement_style: str = "calm"
    # Pystyvienti: projekti kirjoitetaan valmiiksi 1080×1920 ja lähikuville
    # kirjoitetaan mitattu kehystys (``reframe.py``), jotta Final Cutiin
    # tuonti on lopputulos eikä välietappi. Oletus pois: se on tyylivalinta
    # jota ei kaikille jaksoille tehdä, ja pois päältä vienti on
    # täsmälleen entisensä. Rajat eivät ole säätimiä — ks. ``reframe.py``.
    vertical: bool = False
    # Leveä (Laaja) kuva pystyviennin reaktioihin. Oletus pois: kaksi
    # neliötä pinottuna korvaa sen, kun molemmat ovat ruudulla yhtä aikaa.
    wide_reactions: bool = False
    # Pystyviennin asettelu (``layout.py``): yksi kuva koko ruudulla, tai
    # laaja ja puhujan lähikuva yhtä aikaa, laaja ylhäällä tai alhaalla.
    # Vaikuttaa vain pystyviennissä.
    vertical_layout: str = LAYOUT_PAIR
    # Painot. Näitä on tarkoitus säätää, ja siksi mittaukset ovat
    # välimuistissa pisteiden sijaan: säätö ei maksa uutta purkua.
    # Portin läpäisseiden järjestys. Suoruus edellä; loput pieninä, koska
    # mitattuna ne eivät erottele hyvää huonosta.
    reaction_turn: float = 1.0
    reaction_gaze: float = 0.0
    reaction_smile: float = 0.3
    reaction_eyes: float = 0.0
    reaction_motion: float = 0.2
    reaction_size: float = 0.0

    project_name: str = DEFAULT_PROJECT_NAME
    # Kirjoitetaanko säätimet viennin tiedostonimeen. Samasta jaksosta
    # syntyy monta leikkausta, ja Final Cutin selaimessa nimi on ainoa mikä
    # ne erottaa toisistaan.
    name_tags: bool = True
    # Puhuja jolla on lähikuva mutta ei mikkiä: puhe luetaan huulten liikkeestä
    # (``video/speech.py``). Päällä oletuksena, koska ilman sitä tällainen puhuja
    # ei ole mukana päätöksessä lainkaan; pois jos mittauksen minuutit eivät käy.
    visual_speech: bool = True

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "Globals":
        fields = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in fields})


@dataclass
class AudioSettings:
    """Äänenkäsittely: kanavanauha mikeille.

    Käsittely ei koske analyysiä. Verhokäyrät luetaan aina raa'asta äänestä,
    koska kompressori nostaa pohjakohinaa sanojen välissä ja tasoittaa juuri
    sen eron, johon herkkyys ja päällekkäispuheen sääntö nojaavat.
    """

    enabled: bool = False
    high_pass_hz: float = chain.HIGH_PASS_HZ
    # Jokainen mikki nostetaan ensin samaan äänekkyyteen. Ilman tätä
    # kompressorin kynnykset ovat mielivaltaisia: käsittelemätön podcast-mikki
    # on helposti -40 LUFS, jolloin -18 dB:n kynnys ei ylity kertaakaan.
    # Tavoite koskee ohjelmaa eikä yhtä stemiä, ks. ``program_target``: kaksi
    # tavoitteeseen normalisoitua mikkiä summautuu sen yli, tällä aineistolla
    # mitattuna 1,7 dB. Lopullinen taso asetetaan silti Final Cutissa.
    # Tämä on **ohjelman** taso, ei stemin. YouTube normalisoi valmiin
    # videon -14:ään, ja `program_target` muuntaa sen stemin tavoitteeksi
    # mitatulla trimmillä: kahdella puhujalla -1,8 dB, jolloin stemit
    # asettuvat -15,8:aan ja summa -13:een. Ero on olennainen — -14 LUFS
    # suoraan mono-puhestemille jättää noin 14 dB crestiä ja kuulostaa
    # ahdetulta, kun sama ohjelmatasona jättää 17,5 dB.
    #
    # (Vertailun vuoksi: Applen podcast-standardi on -16, mutta se koskee
    # ääntä ilman kuvaa. Tämä menee YouTubeen.) Nimetyt vaihtoehdot
    # ovat ``LOUDNESS_TARGETS``; säädin jää silti vapaaksi, koska julkaisu ei
    # ole aina jompikumpi näistä.
    target_lufs: float = -14.0
    # Oletukset tulevat ketjulta, ks. `chain.PEAK_THRESHOLD_DB`: ne on
    # viritetty yhdessä kynnysviitteen ja aikojen kanssa, ja toinen
    # kuluttaja saa nyt saman numeron eikä omaansa.
    peak_threshold_db: float = chain.PEAK_THRESHOLD_DB
    leveler_threshold_db: float = chain.LEVELER_THRESHOLD_DB
    # Tasonkuljettaja: hidas tason tasaus **ennen** kompressoreita, se
    # vaihe joka käsityönä tehdyssä miksauksessa on ensin. Ks.
    # chain.rider_gain — ilman puhemaskia sitä ei ajeta lainkaan.
    rider: bool = True
    # Kuinka paljon kuljettaja saa korjata, dB. Ks. `chain.RIDER_MAX_DB`:
    # mitattuna puheenvuoro kestää mediaanissa 36 s ja päättyy 7,2 dB
    # hiljaisempana kuin alkaa, joten kuudella kuljettaja on katossaan
    # suurimman osan puheajasta. Oletus on silti varovainen: kuljettaja
    # nostaa vuoron loppua ja sen mukana huoneen.
    rider_max_db: float = chain.RIDER_MAX_DB
    declick: bool = False  # maiskaukset ja huulinaksut pois
    # Naksujen herkkyys. Tämä riippuu puhujasta enemmän kuin mikään muu
    # ketjun arvo: toiset maiskuttavat, toiset eivät lainkaan.
    declick_sensitivity: float = 0.5
    # Ulkoinen VST3/AU-liitännäinen, ajetaan ketjun ensimmäisenä. Tässä
    # tehdään kohinanpoisto ja restaurointi: ketjussa itsessään ei ole
    # kohinanvaimennusta, koska hyvä sellainen on liitännäinen.
    plugin_path: str = ""
    # Liitännäisen omat säätimet: nimi -> arvo liitännäisen omissa
    # yksiköissä (dB, %, päällä/pois), ei 0–1-raakana. pedalboard osaa
    # muunnoksen itse (``plugin.input_gain = 3.0``), ja luettava arvo on
    # myös se mikä päätyy asetustiedostoon ja viennin metatietoon.
    #
    # Vain käyttäjän koskemat säätimet ovat täällä; muut jäävät liitännäisen
    # omiin oletuksiin. Tuntematon nimi ohitetaan äänettömästi, koska
    # asetukset periytyvät jaksosta toiseen ja liitännäinen voi olla vaihtunut.
    plugin_params: dict = field(default_factory=dict)
    # Toisen mikin vaimennus kun puhuja on hiljaa. Ohjaus tulee samasta
    # puheentunnistuksesta kuin kuvan leikkaus, mutta omilla ajoillaan: kuva
    # odottaa vahvistusaikaa ennen leikkausta, portin on avauduttava heti.
    # Ristivuodon vähennys: sama ääni toisessa mikissä muutama millisekunti
    # myöhemmin on kampasuodin, kun raidat soivat yhdessä. Vaimennus ei tätä
    # korjaa — mitattuna ääretönkin vaimennus siirsi aaltoilua 0,2 dB, koska
    # maskin aukot ovat juuri puheenvuorojen vaihdoissa. Ks. audio/debleed.py.
    # Liitännäisen oma tila base64:nä, talletettuna sen omasta ikkunasta.
    # Kaikki mikä vaikuttaa lopputulokseen ei ole parametri: dxRevivella
    # mallin valinta ei ole yksikään sen neljästä parametrista. Ks.
    # audio/editor.py.
    plugin_state: str = ""
    debleed: bool = True
    duck: bool = False
    # Kytke dialogue-mikit alas vain pidemmässä yhteisessä hiljaisuudessa.
    # Käyrä kirjoitetaan FCPXML:ään, ei raa'aksi äänitiedostoksi. Room tone ja
    # musiikki ovat eri rooleja eikä niitä käsitellä tällä asetuksella.
    silence_pass: bool = False
    silence_min_gap: float = 2.0
    silence_db: float = -60.0
    silence_fade: float = 0.4
    # Vaimennuksen oletukset tulevat kirjastolta, ks. ``masks.DUCK_DB``: ne on
    # mitattu, ja toinen kuluttaja saa nyt saman numeron eikä omaansa.
    # Säädettävissä siltä varalta että mikit ovat lähempänä toisiaan tai huone
    # on eläväisempi.
    duck_db: float = masks.DUCK_DB
    duck_lookahead: float = masks.DUCK_LOOKAHEAD
    duck_hold: float = masks.DUCK_HOLD
    duck_min_open: float = masks.DUCK_MIN_OPEN
    duck_dominance_db: float = masks.DUCK_DOMINANCE_DB
    duck_fade: float = masks.DUCK_FADE
    duck_release: float = masks.DUCK_RELEASE
    duck_min_closed: float = masks.DUCK_MIN_CLOSED
    duck_min_gap: float = masks.DUCK_MIN_GAP
    gain_db: float = 0.0  # yhteinen trimmi kaikille mikeille
    # Tavoitetaso koskee ohjelmaa, ei yhtä stemiä. Kaksi -14 LUFS:n mikkiä
    # summautuu tämän yli — mitattuna -12,3 — koska puhujat menevät osittain
    # päällekkäin ja mikit kuulevat toisiaan. Päällä summa osuu tavoitteeseen
    # ja stemit jäävät sen verran hiljemmalle; pois päältä jokainen tiedosto
    # osuu tavoitteeseen yksinään. Ks. ``mix.program_trim``.
    program_target: bool = True
    # Masterointitaso: mihin **ohjelman** pitää osua, ei stemin. Nolla = sama kuin
    # ``target_lufs``, kun ``program_target`` on päällä; muu luku ohittaa sen.
    # Nosto tehdään summaan katon yhteydessä, jolloin rajoitus osuu vain
    # sinne missä huiput osuvat yhteen. Stemin oma tavoite on tason
    # lähtökohta ja pysyy ennallaan; niiden sekoittaminen on koko
    # tiivistysongelman juuri. Ks. ``mix.delivery_lufs``.
    #
    # Masterointi oli oletuksena pois. Ketjun vartija (``chain.PSR_GUARD_LU``)
    # laski pp 55:n summan -19,4:ään crest 18,3, eli käyttöliittymän
    # tavoite jäi saavuttamatta hiljaa. Masterointi nosti sen -15,75:een crest
    # 14,05 ja kuunneltuna (2026-09-22) nostettu voitti nostamattoman.
    # -14 vaatii huippuvaiheen (``chain.PEAK_STAGE_MS``): hinta 2,9 LU,
    # budjetin 3 sisällä.
    program_lufs: float = 0.0
    # Masteroinnin huippukatto, dBTP. Ketjun oma `CEILING_DB` on stemin katto ja
    # jättää varaa summalle; tämä on se luku johon **ohjelma** rajataan.
    program_peak_db: float = -1.0
    # Lyhytaikaisen äänekkyyden katto, LUFS. Nolla = pois. Tämä on **raja**
    # eikä tavoite: katon alle jäävään ohjelmaan ei kosketa. Hoidetaan
    # hitaalla vedolla eikä rajoittimella, koska kolmen sekunnin ikkuna on
    # kolme kertaluokkaa rajoittimen muistia pidempi.
    program_short_term_db: float = 0.0
    # Kuinka lähelle masterointitasoa on päästävä, LU.
    program_tolerance: float = 0.5
    # Kuinka paljon äänekkyyttä ohjelman rajoitin saa syödä, LU. Nolla = ei
    # rajaa. Ala on mitattu muualla eikä täällä: masteroinnissa yhdestä
    # kolmeen desibeliä rajoitusta on tervettä, kahdeksasta kymmeneen tuhoaa
    # transientit. Ylitys otetaan **nostosta**, koska taso on korjattavissa
    # yhdellä liu'ulla ja litistetty ohjelma ei ole.
    program_limit_budget_db: float = 3.0
    # Kuinka paljon hiljaisia jaksoja saa nostaa, dB. **Oletus pois**, ja
    # syy on mitattu eikä arvattu.
    #
    # Ajatus oli ostaa äänekkyyttä pohjasta eikä katosta: nosto ei kosketa
    # huippuja, joten se ei maksa rajoitusta. Oikealla jaksolla se ei
    # kuitenkaan osta äänekkyyttä juuri lainkaan — 4,0 dB nostoa hiljaisiin
    # jaksoihin säästi tasaisesta nostosta 0,13 dB, ja vaihteluväli pysyi
    # 5,3:ssa. Syy on standardissa: suhteellinen portti hylkää juuri ne
    # lohkot joita nosto koskee, joten integroitu lukema ei liiku.
    #
    # Jää säätimeksi, koska nosto **tekee** sen mitä lupaa — hiljaiset
    # jaksot nousevat — ja se voi olla haluttua ymmärrettävyyden takia.
    # Äänekkyyden ostamiseen se ei kelpaa.
    program_lift_db: float = 0.0
    # Liitännäinen käyttää yhtä ydintä, joten tiedosto pilkotaan tämän verran
    # paloiksi jotka ajetaan rinnakkain omilla instansseillaan. ``0`` on
    # automaattinen eli osuus koneen ytimistä (``chain.WORKER_SHARE``), ``1``
    # tarkoittaa yhtenä palana — silloin tulos on tarkalleen se minkä
    # liitännäinen antaa yhdellä ajolla. Marginaalit ja mitattu ero ovat
    # ``chain.apply_plugin``issa.
    plugin_workers: int = 0
    room_track: str = ""  # tilaäänen raita-avain, "" = ei tilaääntä
    room_db: float = -18.0  # tilaääni näin paljon puhetta hiljempaa
    # Ilman ulkoisia mikkejä: minkä kameran ääni on ohjelmaraita.
    # "auto" = laaja kuva (tai ensimmäinen äänellinen kamera), "off" = ei
    # mitään, muuten raidan avain. Ulkoiset mikit voittavat aina.
    # "mics" = jokaisen lähikuvan ääni on sen puhujan mikki (vaihe 2); "auto"
    # tekee saman ilman laajaa, ks. ``analysis._camera_mics``.
    camera_audio: str = "auto"

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "AudioSettings":
        fields = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in data.items() if k in fields})


@dataclass
class Segment:
    """Yksi kuva valmiissa leikkauksessa, aikajanan sekunneissa."""

    angle: str  # median key, tai "" jos kuvaa ei löydy
    label: str  # puhujan nimi tai "laaja" — esikatselua varten
    start: float
    end: float
    # Pystyviennissä laaja ja ryhmäkuva rajataan puhujaan: kenen kasvoille
    # tämä kuva kehystetään. Tyhjä = ei kenenkään (täytön keskelle).
    focus: str = ""
    # Shorts-tyylin punch-in: saman kameran pala painotuksessa, zoomattuna.
    punch: bool = False
    # Käyttäjän valitsema kulma (``decide.apply_angles``).
    manual: bool = False
    # Pystyviennin pari: leikkaus valitsi tähän laajan, ja se näytetään
    # ylhäällä kokonaisena; tämä kuva (puhujan lähikuva) on alla
    # (``autolayout.pair_wides``).
    paired: bool = False
    # Galleria tai pari (``gallery.py``): ketkä näytetään rinnakkain, paneelien
    # järjestyksessä. Tyhjä = yksi kuva. ``angle`` on ensimmäisen paneelin
    # lähikuva, jotta päätöksen jälkeinen koodi lukee aina oikeaa kameraa.
    gallery: tuple[str, ...] = ()
    # Mikä sääntö sijoitti tämän kuvan alun (``cutrules.py``). Tyhjä =
    # tuntematon, ja tuntematonta ei siirretä. Syy kulkee kuvan mukana
    # vientiin ja käyttöliittymään asti, jotta «miksi leikkaus on tässä» on
    # aina vastattavissa myös silloin kun kaksi sääntöä oli eri mieltä.
    rule: str = ""

    @property
    def duration(self) -> float:
        return self.end - self.start
