# autoraffkat

*[English README](README.md) · [Suunnittelumuistiinpanot](DESIGN.fi.md)*

> Tämä on suomenkielinen versio. Ensisijainen dokumentaatio on
> [`README.md`](README.md), ja se päivittyy ensin.

Automaattinen monikameraleikkaus. Final Cutista viety FCPXML sisään, uusi
FCPXML ulos, jossa kuva vaihtuu sen mukaan kuka puhuu. Tavallinen työnkulku
kirjoittaa muokattavan Final Cut -aikajanan; **Renderöi video** tekee lisäksi
MP4:n samasta leikkauksesta avaamatta Final Cutia.

Final Cut on valinnainen myös ennen leikkausta: **Tuo media** synkkaa erilliset
mikrofonitallenteet kameroihin äänen perusteella ja kirjoittaa
lähdeprojektin itse, ja ohjelman alku- ja loppupisteet merkitään suoraan
esikatselun aikajanalta. Kamerat ja mikit ovat usein eri hakemistoissa:
**Tuo media** -napin uusi painallus lisää poimitut tiedostot auki olevaan
valintaan eikä korvaa sitä, ja paneelin **Sulje** aloittaa alusta.
Paketin alku, loppu, tekstit ja musiikkipohjat valitaan järjestelmän
tiedostoikkunalla. **Generoitu teksti** -kortit renderöi Tekstitys
(`render-alpha`): autoraffkat etsii sen PATHista, kansioista
`/Applications/Tekstitys.app` ja `~/Applications` tai polusta
`AUTORAFFKAT_TEKSTITYS`, ja paneeli kertoo jos sitä ei löydy. Muuttuja nimeää ohjelman, jonka autoraffkat ajaa, joten aseta se vain Tekstitys-CLI:hin, johon luotat.
Synkkapaneeli piirtää aikajanan siitä, miten kukin äänitiedosto asettuu
valittuun kameraan nähden, joten arvioidut siirrot ja tarkistusta kaipaavat
tiedostot näkyvät ennen tuontia.

![Aiempi käyttöliittymänäkymä: vanha raitojen asettelutapa, esikatselupalkki ja leikkauslista.](screenshot.png)

*Kuvassa on aiempi raitojen asetustapa. Nykyisessä näkymässä puhujat
yhdistetään videoraitoihin; esikatselupalkki näyttää koko jakson yhdellä
silmäyksellä ja alla oleva lista jokaisen viennin leikkauksen. Kuvassa leikataan historiaohjelma
[Peter & Peterin](https://www.youtube.com/@peterpeterhistoria) jaksoa 53.*

![Leikattu lopputulos Final Cut Prossa: monikameraleikkaus vaihtaa kuvakulmia puheen mukaan ja mikrofoniraidat ovat omilla laneillaan.](screenshot-fcpx.png)

*Lopputulos tuotuna Final Cut Prohon: tavallinen monikameran aikajana, jossa
kulmat, leikkaukset ja dialogiroolit ovat valmiina jatkoeditointia varten.*

* **Kuva vaihtuu äänestä**, ei rytmistä: kunkin puhujan mikki päättää milloin
  hänen kameransa on ruudulla.
* **Pitkä puheenvuoro ja päällekkäispuhe ovat sääntöjä**, jotka asetetaan
  kerran — laajaan, nykyiseen kuvaan tai kovempaan mikkiin.
* **Millisekunteja per säätö.** Liukusäätimen liike päättää koko jakson
  uudestaan ja piirtää esikatselun ilman että mitään kirjoitetaan levylle.
* **Final Cut Prosta ulos ja takaisin.** Monikameralähteestä tulee
  monikameraleikkaus; kulmat, roolit ja synkka säilyvät.


## Trailerin asettelut

Traileritila vie yhden trailerin muokattavaksi 1080×1920-aikajanaksi Final Cutiin.
**Laaja + oma kuva** tekee 1080×608-paneelin ylös tai alas ja jättää omalle
videolle 1080×1312-tilan. **50 / 50** säilyttää nykyiset 1080×960-puolikkaat.
Uusi vierailu alkaa laajasta; selain muistaa asetteluvalinnan.
Koko ruudun trailer pysyy kahden valinnaisen, äänettömän paneelikaistan alla.
**Vain koko ruutu** poistaa molemmat paneelit käytöstä. Lisää oma video,
tekstitys ja äänen säädöt Final Cutissa. Traileritila ei tuo tai synkkaa
kommentaaria eikä polta tekstitystä MP4-tiedostoon.

Asettelun vaihtaminen säilyttää palat ja käsin tehdyt kehykset. Ylös/alas
valitsee palan, vasen/oikea kehystää koko ruudun ja Option+vasen/oikea
paneelin. M yhdistää edelliseen. Esikatselu ja FCPXML käyttävät samaa
asettelua. Rajapintakutsu ilman `layout`-valintaa tuottaa edelleen puolikkaat;
`layout: "wide"` valitsee uuden laajan paneelin.


## Käyttö

```
uv run autoraffkat
```

Ilman argumenttia lähde etsitään työhakemistosta: ainoa vienti avataan
suoraan, useammasta kysytään numeroitu valinta (Enter = uusin), ja tyhjästä
hakemistosta avautuu Finderin valintaikkuna. Polun voi silti antaa, ja
`.fcpxmld`-paketin voi antaa sellaisenaan:

```
uv run autoraffkat "episode 12.fcpxmld"
uv run autoraffkat --pick            # suoraan valintaikkuna
```

Yhdestä pitkästä videosta voi renderöidä käsin valitut kohdat omiksi
pystyvideoikseen komentoriviltä:

```csv
name,start,end
intro,00:03:20.000,00:03:48.200
paras-tarina,00:17:05.500,00:17:42.000
```

```bash
uv run autoraffkat render-clips interview.mp4 \
  --cuts moments.csv --output-dir shorts/
```

Komento kirjoittaa väliaikaisen, yhden videon FCPXML-projektin jokaiselle
välille ja käyttää nykyistä 9:16-renderöijää. Kasvontunnistus kehystää kuvan
kasvoihin; jos se ei ole käytettävissä, käytetään keskitettyä rajausta.
`--center-crop` ohittaa kasvontunnistuksen ja `--overwrite` sallii olemassa
olevien tiedostojen korvaamisen. `start` ja `end` ovat lähdevideon aikoja
muodossa `HH:MM:SS.mmm`, `MM:SS.mmm` tai sekunteina. Valinnainen `name`
määrää tiedostonimen; ilman sitä nimet ovat `clip-001`, `clip-002` ja niin
edelleen. Jokaisen valmiin tiedoston polku tulostuu `OUTPUT`-rivillä, josta
sen voi siirtää suoraan PyCapSlapille.

Valmiit `-cut`-viennit eivät päädy tarjolle: silmukassa palataan aina
alkuperäiseen lähteeseen.

Selain avautuu osoitteeseen `http://127.0.0.1:8731/`.

Silmukka:

1. Synkkaa kuvat ja äänet Final Cutissa, vie XML.
2. Avaa XML sovelluksessa, nimeä raidat, säädä liukusäätimiä.
3. Vie XML (`⌘E`, Windowsissa `Ctrl+E`), tuo Final Cutiin, katso.
4. Jos ei kelpaa, takaisin kohtaan 2.

Kaikki pikanäppäimet ovat sovelluksessa: paina `?` tai otsikon
**Pikanäppäimet**-painiketta.

Kohdan 2 ja 3 välissä kuluu millisekunteja: liukusäätimen liike ajaa vain
päätöskerroksen, ja esikatselupalkki näyttää lopputuloksen ilman XML-kierrosta.

Vienti kirjoittaa uuden tiedoston `jakso-cut broadcast.fcpxml`; lähde-XML:ää
ei kosketa. Asetukset tallentuvat tiedostoon `jakso.autoraffkat.json` XML:n
viereen.

Nimi kertoo millä säätimillä leikkaus tehtiin: rytmiprofiili aina, ja lisäksi
ne säätimet jotka poikkeavat oletuksesta (`jakso-cut custom 3s louder stay
audio.fcpxml`). Final Cutin selaimessa nimi on ainoa mikä erottaa leikkaukset
toisistaan, eivätkä `-cut` ja `-cut v2` kerro kumpi niistä oli se nopea.
Tunnisteet saa pois valinnalla **Säätimet tiedostonimeen** Projekti-osiosta;
käyttöliittymässä näkyvä polku seuraa säätimiä, joten valinnan vaikutuksen
näkee ennen vientiä.

Aiemman viennin päälle ei kirjoiteta. Jos `jakso-cut broadcast.fcpxml` on jo
olemassa, seuraavasta tulee `jakso-cut broadcast v2.fcpxml`, sitten `v3` ja
niin edelleen. Numero juoksee saman asetusjoukon sisällä: eri säätimillä tehty
leikkaus on eri tiedosto eikä saman tiedoston seuraava versio.

Säätimet kulkevat myös viedyn XML:n sisällä. Sekvenssissä on yhden rivin
`<note>` — versio, rytmi, kuvien kestot, säännöt ja se käsiteltiinkö mikit —
ja `<metadata>`-lohko, jossa on oma `<md>` jokaiselle säätimelle sekä koko
asetusjoukko JSONina avaimella `fi.autoraffkat.settings`. Sen ansiosta
leikkauksen voi toistaa pelkän tiedoston perusteella koneella, joka ei ole
nähnyt asetustiedostoa.

Kun lähde on `.fcpxmld`-paketti, kumpikaan tiedosto ei mene paketin sisään
vaan sen viereen ja saa paketin nimen: `episode 12.fcpxmld` tuottaa
`episode 12-cut broadcast.fcpxml` ja `episode 12.autoraffkat.json`.
Paketti kuuluu Final Cutille.

Uusi jakso perii roolit edellisestä: raita-avaimet on johdettu
tiedostonimistä, joten `CAM 1` on sama kamera myös ensi viikolla.
Perintä haetaan XML:n hakemistosta, sen yläpuolelta ja yläpuolen
`.fcpxmld`-paketeista, ja lähde näkyy otsikon alla rivillä «Roolit peritty».
Jakson omat asetukset ohittavat perinnän aina.

### Lataus

[Releasesissa](../../releases) on levykuva Apple Siliconille. CI kääntää ja
julkaisee sen `autoraffkat-v*`-tagista. Sovellus ja levykuva on allekirjoitettu
Developer ID:llä. Levykuva notarisoidaan, ja Applen notarisaatiolippu liitetään
siihen.

Paketissa kaikki on arm64:ää, myös ffmpeg, joten Rosettaa ei tarvita.
Intel-Macille tarvitaan oma paketti: GitHubilla ei ole enää ilmaisia
Intel-ajureita, joten se käännetään Intel-koneella komennolla
`scripts/build_app.py --dmg`, joka hakee itse oikean arkkitehtuurin binäärit.

Versiosta 2026.12.18.4 alkaen sovellus päivittää itsensä
[Sparklella](https://sparkle-project.org): se tarkistaa kerran päivässä, ja
**autoraffkat → Tarkista päivitykset…** tarkistaa heti. Syöte on
`autoraffkat-updates`-esijulkaisun `appcast.xml`, jonka jokainen `autoraffkat-v*`-julkaisu
kirjoittaa uudelleen. Jokainen levykuva allekirjoitetaan EdDSA-avaimella,
`SPARKLE_ED_PRIVATE_KEY`-salaisuudella (oma avainpari, ei kuulasin); käännös laskee
siitä julkisen puolen `Info.plist`iin, joten repoon ei commitoida mitään eivätkä
avaimet voi erkaantua. Tagijulkaisu kaatuu ilman salaisuutta. Ennen versiota
2026.12.18.4 päivittäjää ei ole: asenna yksi julkaisu käsin. Käsin käännetyille
Intel-paketeille arm64-päivityksiä ei tarjota.

### Asennus lähteestä

```
brew install ffmpeg
uv sync            # tai: pip install -e .
```

### Työpöytäsovellus

Pitkä projektiäänen analyysi, äänenkäsittely, videomittaukset ja videon
renderöinti estävät tilapäisesti macOS:n App Napiä. Aktiviteetti päättyy työn
mukana, ja Mac saa silti siirtyä järjestelmän joutokäyntilepoon. Erillinen
äänenkäsittelyprosessi pitää oman aktiviteettinsa.

```
uv run python scripts/build_app.py          # dist/autoraffkat.app
uv run python scripts/build_app.py --dmg    # …ja dist/autoraffkat.dmg
```

`autoraffkat-v*`-tagin puskeminen ajaa samat kaksi komentoa CI:llä ja julkaisee
levykuvan Releasesiin; katso `.github/workflows/build-autoraffkat.yml`.

Käännös niputtaa mukaan staattiset ffmpeg- ja ffprobe-binäärit ja hakee ne
`bin/`-hakemistoon
[jellyfin-ffmpegistä](https://github.com/jellyfin/jellyfin-ffmpeg) (GPL-lisenssin
versio 3) naulattuna versiona tarkistussummineen (juuren
`scripts/fetch_ffmpeg.py`). Haku kohdistuu siihen arkkitehtuuriin jolla
ajetaan, ja väärän arkkitehtuurin tai vanhan version binääri korvataan: se toimisi
kääntäjän koneella ja hajoaisi käyttäjän koneella. `scripts/make_dmg.py` pakkaa jo
käännetyn paketin erikseen. Se kopioi `ditto`lla eikä tavallisella
tiedostokopiolla: allekirjoitus kattaa myös laajennetut attribuutit ja
symlinkit, ja tavallinen kopio rikkoo sen niin että vika näkyy vasta toisen
käyttäjän koneella.

## Sisäänluku

Tuetaan kolmea lähdettä:

* **synkronoitu klippi** (`sync-clip`), jonka sisällä kamerat ja mikit ovat
omilla laneillaan
* **projektin aikajana** (`project` > `sequence` > `spine`), jossa kamerat ja
mikit on aseteltu käsin
* **monikameraklippi** (`mc-clip`), jonka kamerat ja mikit ovat kulmina

Synkkaus luetaan XML:stä, ei lasketa. Ruutunopeus proobataan ensimmäisestä
levyltä löytyvästä videotiedostosta; sekvenssin tai assetin formaatti ratkaisee
vain, jos mediaa ei voi lukea, ja viimesenä on 25 fps:n oletus. Formaatti,
joka kiistaa median, häviää — 60 fps -materiaali 25 fps -projektista vietynä
pysyy 60 fps:nä.

Vain **monikameraklippi**-lähteestä autoraffkat osaa kirjoittaa
monikameraklipin takaisin — kuvakulman voi vaihtaa Final Cutissa
jälkikäteen viemättä uudelleen. **Synkronoitu klippi** tai käsin aseteltu
**projektin aikajana** leikkautuu yhtä lailla oikein, mutta vienti on
littana: yksi raita, yksi assetti per kuva, ei kulmaa jota vaihtaa. Jos
näin käy viedessä, paneeli sanoo sen ja nimeää korjauksen — ks. alla.

### Monikameraklipin rakentaminen kameroista ja mikeistä

Kolmella kameralla ja kahdella erillisellä mikillä, Final Cut Prossa:

1. Tuo kaikki viisi tiedostoa tapahtumaan.
2. Valitse kaikki viisi selaimessa.
3. Hiiren oikea painike → **Uusi monikameraklippi…** (tai *Tiedosto* →
   *Uusi* → *Monikameraklippi…*). **Ei** *Klippi* → *Synkronoi klipit…* —
   se komento tekee vain yhdistelmäklipin, jossa muut lähteet ovat
   liitettyinä laneina. Se näyttää selaimessa samanlaiselta, mutta siinä
   ei ole lainkaan `mc-clip`/kulmatietoa, joten autoraffkatilla (eikä Final
   Cutin omalla kulmanvaihdolla) ei ole mitään työstettävää.
4. Valitse valintaikkunassa **Synkronointi**-asetukseksi *Ääni* (tai
   *Aikakoodi*, jos kaikki laitteet oli jam-synkattu), jotta molemmat mikit
   linjautuvat kameroiden upotettuun ääneen, ja vahvista.
5. Final Cut analysoi ja rakentaa monikameraklipin selaimeen, yhden kulman
   per kamera ja per mikki. Avaa se (kaksoisklikkaus, tai kulmanäkymä)
   tarkistaaksesi synkan ja nimeä kulmat puhujien mukaan, jos haluat sen
   näkyvän myöhemmin.
6. Vedä monikameraklippi uudelle sekvenssille — se sekvenssi, FCPXML:ksi
   vietynä, on se jonka autoraffkat lukee. `sync-clip`/liitetty-lane
   -sekvenssistä ei tule monikameraa jälkikäteen; klipin on synnyttävä
   sellaisena alusta asti.

### Monikamera ja osat

Pitkä nauhoitus on tavallisesti spinellä useampana monikameraklippinä — osa A,
osa B — ja jokaisessa osassa sama kamera on oma tiedostonsa. Kolme kameraa
kahdessa osassa on kuusi tiedostoa mutta kolme **raitaa**: roolit, säätimet ja
leikkaus kulkevat raidoittain, ja raita kootaan kulman nimen perusteella.

Raidan avain johdetaan tiedostonimien yhteisestä osasta
(`CAM 1 01` + `CAM 1 02` → `CAM 1`), koska kulmien nimet
ja `angleID`:t vaihtuvat viennistä toiseen mutta tiedostot eivät. Näin
tallennetut roolit kelpaavat vielä uuden viennin jälkeenkin.

Osien ei tarvitse olla samanlaisia. Vieras joka lähtee ensimmäisen osan
jälkeen, keskimmäiseen osaan lisätty mikki: jokaisella osalla voi olla omat
kameransa ja mikkinsä, ja leikkaus kattaa koko aikajanan — osasta puuttuva
mikki tarkoittaa vain että puhuja on siellä hiljaa. Sama monikameraklippi voi
myös olla spinellä useammin kuin kerran, välistä poistettuine kohtineen.

**Tahdistetut kulmat.** Final Cutin tavallinen työnkulku tahdistaa ensin
kunkin kameran mikkinsä kanssa (*Synchronize Clips*) ja tekee monikameran
pareista, jolloin jokaisessa kulmassa on kamera *ja* mikki — joskus useampi,
kun kamera on tahdistettu moniraitatallentimeen. autoraffkat jakaa tällaisen
kulman kameraksi ja mikeiksi, jotta kukin saa oman roolinsa. Mikki seurataan
osasta toiseen tiedostonimestä ilman osan laskuria — `Tomi_001`/`Tomi_002`,
`Tomi 1`/`Tomi 2`, `Vieras-A`/`-B` ja `ZOOM0001_Tr2`/`ZOOM0002_Tr2` ovat
kukin yksi raita — joten ei haittaa, että kulma 2 kantaa yhdessä osassa
vieraan mikkiä ja seuraavassa jonkun muun. Jos kaksi saman osan tiedostoa
sopii samaan kaavaan, ei arvata; kortteja tulee yksi enemmän. Viennissä
kuvassa oleva kamera soittaa omat mikkinsä omasta kulmastaan, jokainen mikki
soi täsmälleen kerran, ja kameroiden oma ääni pysyy pois.

### Etäpalvelinkäyttö

autoraffkatia voi ajaa etäkoneella (esim. nopeammalla Macilla tai työasemalla), jolloin raskas äänenkäsittely ja verhokäyrien purku tapahtuvat etänä:

```
uv run autoraffkat --host 0.0.0.0 --port 8731 --no-gui --no-browser "jakso 12.fcpxmld"
```

Avaa selaimessa `http://<etä-ip>:8731/`. XML:n viittaamien mediatiedostojen tulee olla etäkoneen luettavissa (esim. 10GbE-verkkolevyllä tai synkronoidussa hakemistossa).

### Liitännäisten hakupolut

Ulkoiset VST3- ja AU-liitännäiset etsitään automaattisesti käyttöjärjestelmän vakiopaikoista:
* **macOS:** `/Library/Audio/Plug-Ins/VST3`, `~/Library/Audio/Plug-Ins/VST3`, `/Library/Audio/Plug-Ins/Components`, `~/Library/Audio/Plug-Ins/Components`
* **Linux:** `/usr/lib/vst3`, `/usr/local/lib/vst3`, `~/.vst3`, `~/.local/lib/vst3`
* **Windows:** `%CommonProgramFiles%\VST3`, `%LOCALAPPDATA%\Programs\Common\VST3`

Kun liitännäinen on valittu, sen omat säätimet ilmestyvät kentän alle — samat
parametrit jotka liitännäinen tarjoaa isäntäohjelmalle, liitännäisen omissa
yksiköissä (dB, %, päällä/pois). Asetuksiin tallentuvat vain ne säätimet joita
on liikutettu, muut jäävät liitännäisen omiin oletuksiin. **Liitännäisen
oletukset** nollaa ne kaikki. Säätimet kuuluvat siihen liitännäiseen josta ne
luettiin: toisen liitännäisen valinta nollaa ne, koska sama nimi toisessa
liitännäisessä osuisi väärään säätimeen.

### Earshot

[Earshot](https://github.com/ollisulopuisto/earshot) on avoin palautusohjelma, jota voi käyttää
esimerkiksi dxReviven sijasta. Paina **Asenna Earshot** kohdassa *Ääni → Lisäasetukset → Palautusliitännäinen*
(Apple silicon -Mac; tarvitsee [uv](https://docs.astral.sh/uv)-ohjelman), tai aja sama rivi Päätteessä.
Napissa lukee **Päivitä Earshot**, kun omasi on vanhempi kuin sovellus hyväksyy tai toimii mutta uudempaa
suositellaan; päivityksen jälkeen raidat käsitellään uudelleen. Asennuksen voi perua. Earshot ei
koskaan päivity itsestään:

```bash
uv tool install --python 3.13 "earshot[dpdfnet,wpe,unipase] @ git+https://github.com/ollisulopuisto/earshot@acaea7f9544342161a16e754747b7bb6e5688670"
```

Se kuuntelee jokaisen mikin ja valitsee itse mitä korjata, joten säädettävää ei ole. Varaa
aikaa raidan pituudesta sen nelinkertaiseen; ensimmäinen ajo hakee lisäksi yli gigatavun malleja. Se ei
toimi klo 00–07 Suomen aikaa: silloin aloitettu käsittely jatkuu ilman sitä ja kertoo sen, ja
puoliyöllä kesken oleva mikki jää ennalleen.

## Säätimet

**Rytmi ja profiili**: Valitse valmis leikkaustyyli tai säädä käsin:
* **Tv ja podcast** (oletus): 2,5 s minimikuva, 300 ms J-cut-ennakko, 600 ms L-cut-häntä, 14 s monologikatkaisu. Luonteva keskustelurytmi.
* **Rauhallinen**: 4,5 s minimikuva, 150 ms ennakko, 1000 ms häntä, 22 s monologikatkaisu. Viipyilevä dokumentaarinen rytmi.
* **Korkeatempoinen**: 1,4 s minimikuva, 400 ms ennakko, 250 ms häntä, 8 s monologikatkaisu. Nopea viihde- ja väittelyrytmi.
* **Mukautettu**: Käsin säädetyt parametrit.

**Raitakohtaiset** (mikeille): herkkyys eli montako desibeliä pohjakohinan yli
puheeksi lasketaan, ja vahvistuksen korjaus. Herkkyys on kynnys pohjan
suhteen, joten se ei siirry vahvistuksen mukana; vahvistus vaikuttaa vain
mikkien keskinäiseen vertailuun päällekkäispuheessa.

**Puhuja ilman mikkiä**: anna lähikuvalle puhujan nimi äläkä anna mikkiä,
niin autoraffkat lukee puheen huulista. Se purkaa lähikuvan 10 kuvaa
sekunnissa, mittaa suun liikkeen ja syöttää tuloksen samaan päätökseen kuin
mikin (herkkyys pätee yhä, oletuksena 9 dB pohjan päällä). Se on hidasta,
minuutteja kameraa ja tuntia kohden, joten se käynnistyy itsestään vain kun
puhujalla ei ole mikkiä, pyörii taustalla ja jää levylle; leikkaus odottaa
sen valmistumista. Mitattu kahdella jaksolla mikit totuutena: huulten liike
erotti puheen hiljaisuudesta lähikuvalla AUC 0,82–0,91, ja kun miksauksen ääni
kertoi *milloin* joku puhuu, kahden lähikuvan vertailu valitsi *kuka* 93 %:ssa
ruuduista. Laajakuvasta ei ole tähän apua (kasvot liian pieniä). Leikkausasetuksissa on sille oma rivi (**Puhe kuvasta**): kytkin, edistyminen ja uusintapainike.

Jos olet leikannut monikameraklipin itse Final Cutissa ennen vientiä (useita `<mc-clip>`-osia, joiden välillä lähde hyppää), jokainen sauma pysyy leikkauksena ja kamera vaihtuu sen yli. Ilman mikkirooleja lähteen oma ääniraita jää viennissä päälle.

**Globaalit ja leikkausrytmi**:
* **Lyhin kuvan kesto**: kuinka kauan kamera pysyy ruudussa vähintään.
* **Ennakko (J-cut)**: leikkaa tulevaan puhujaan ennen äänen kynnyksen ylitystä, jolloin sisäänhengitys ja ilmeet tulevat mukaan.
* **Häntä (L-cut)**: pitää edellisen puhujan ruudussa puheen päätyttyä, antaen keskustelun tauoille tilaa.
* **Vahvistusaika**: puheen on jatkuttava näin kauan ennen leikkauspäätöstä.
* **1/f-tempo-ohjaus**: päätöskerros seuraa puheen tiheyttä liukuvassa 45 s ikkunassa ja mukauttaa leikkausaikoja dynaamisesti (tiheä dialogi leikkaa nopeammin, rauhallinen hitaammin).

**Pitkä puheenvuoro**: yksi lähikuva ei kanna loputtomiin. Kun sama puhuja on
pitänyt lattiaa asetetun ajan (oletus 14 s), kuva katkeaa luonnolliseen hengähdykseen tai taukoon. Kolme tapaa jatkaa:

* **Palaa puhujaan** — laaja kestää «Laajan kesto» ja palataan samaan
kuvaan. Monologi hengittää, rytmi pysyy puhujassa.
* **Jää laajaan** — laaja jatkuu, kunnes joku toinen saa puheenvuoron.
Vähemmän leikkauksia, ja pitkä yksinpuhelu näyttää tilanteelta.
* **Reaktiokuva** — leikkaa toisen puhujan lähikuvaan «Laajan kesto» ajaksi, sitten takaisin. (Jos toista lähikuvaa ei ole, palaa laajaan).

Nolla poistaa säännön käytöstä. Laaja ei koskaan jää alle lyhimmän kuvan
keston, vaikka «Laajan kesto» olisi pienempi.

**Ei laajaa (etätallenteet)**: kun jokainen kamera näyttää yhden ihmisen,
laajan paikalla on kaikki rinnakkain: alussa, lopussa, pitkän puheenvuoron
katkossa ja päällekkäispuheessa. Kaksi päällekkäin tai nopeasti vuorotellen
puhuvaa näytetään parina. Vaakakuvassa sarakkeina, pystyviennissä riveinä,
neljä 2×2; yli neljällä leikkaus pysyy lähikuvissa. Kolmesta eniten kuvassa
oleva istuu keskellä, joten leikkaus hänen lähikuvaansa ja takaisin ei siirrä
katsetta.

**Taustakuva**: Paketti → Tausta kun ihmiset ovat rinnakkain ottaa oman kuvasi
(jakson nimi, logo) ja näyttää ihmiset sen päällä pienempinä paneeleina.
Vaaka- ja pystyviennillä on kummallakin omansa. Yläreunasta jää 17 % nimelle
(184 px / 1080, 326 px / 1920), ellei sitä oteta pois. PNG, JPEG tai TIFF,
ilman läpinäkyviä kohtia.

**Pelkät videotiedostot, ei erillistä ääntä**: jokaisen lähikuvan oma ääni on
sen puhujan mikki. Puhujan tunnistus, äänenkäsittely ja vienti toimivat
silloin kuten erillisillä mikeillä. Tämä tapahtuu itsestään kun laajaa ei ole
(etätallenne). Laajan kanssa kaikki ovat samassa huoneessa ja jokainen kamera
kuulee kaikki, joten laajan ääni on silloin yksi ohjelmaraita. Ääni →
Kameran ääni vaihtaa näiden välillä. Valitse videot Tuo media -toiminnolla,
nimeä kunkin puhuja ja jatka: tallennusalustan (Zencastr, Riverside) tiedostot
alkavat jo samasta kohdasta, joten synkkaa ei tarvitse arvioida. Erilliset äänitiedostot voittavat aina:
yhdistä ne ensin videoihin (Tuo media), niin ne ovat mikit.

**Päällekkäispuhe**, kolme sääntöä:

* *Laaja* — molemmat äänessä, mennään tiukimpaan kuvaan jossa kaikki
  äänessä olevat näkyvät: ryhmäkuvaan jos sellainen kattaa heidät, muuten
  laajaan
* *Pidä nykyinen* — ei leikata mihinkään
* *Vahvempi voittaa* — kovempi saa kuvan, kun ero ylittää `dominance`-rajan

Kaikkia kolmea koskee lyhin päällekkäispuheen kesto: ohikiitävä myötäily ei
laukaise sääntöä.

**Mikroliike** (oletuksena pois) on kahta tyyliä. **Shorts** on
lyhytvideoiden leikkausta: lähikuvissa punch-in tulee puhujan vaihtuessa —
aina kun kuva palaa puhujaan toisesta kuvasta (lähikuvaa ei pilkota kesken) — vuorotellen
perusrajaus — sivussa, tilaa katseen suuntaan — ja keskitetty 112 %:n
punch-in, jolloin leikkaus vaihtaa sekä koon että sommittelun; jatkuva
puhe saa puskun sisään. **Rauhallinen**, alla, on kameran vaihtelua.

Rauhallisessa tyylissä, pystyvientiä varten, suunnitelma kirjoittaa
jokaiselle kuvaklipille hienovaraisen, toistettavan skaalauksen — yhteensä
100–110 %, lyhyet kuvat paikallaan, pidemmät hitaalla puskulla — jotta
Smart Confin pystyrajaus tuntuu kameran vaihtelulta eikä kuvaruudulta.
Paikkaa ei kosketeta (Smart Confin rajaus pysyy aitorivinä), laajat jäävät
liikkeettömiksi, eivätkä vierekkäiset kuvat hyppää niin että siitä tulisi
leikkaus. Samat asetukset antavat saman suunnitelman: uusinta tuottaa saman
tiedoston. Viennin nimeen tulee `move`, jotta saman jaksoksi kaksi versiota
erotuvat selaimessa, ja jokaisella klipillä on avainsana — puhujan nimi tai
laajalla «Laaja» — jolla kuvajoukon valitsee Final Cutin hakemistosta.

**Renderöi video** (Vie XML -painikkeen vieressä): kirjoittaa viennin
tavalliseen tapaan ja renderöi sen viereen MP4:n — samat leikkaukset,
kehystys, mikroliike, reaktiokuvat ja miksattu ääni kuin Final Cut
näyttäisi samasta XML:stä, avaamatta Final Cutia. Tarkoitettu koko jakson
pystyvideoksi, josta shortsien kohdat poimiva sovellus etsii paikat; kun
leikkausta muokkaa käsin, vie Final Cutista. Renderöinti on moninkertaisesti
reaaliaikaa nopeampi.

**Pystyvienti** (oletuksena pois): projekti kirjoitetaan valmiiksi
1080×1920, jokainen kuva asetetaan Spatial Conformiin **Fill**, ja jokainen
lähikuva saa sen päälle *mitatun* muunnoksen — joten Final Cutiin tuonti on
viimeinen askel; Smart Conform -kierrettä ei tarvita. Puhujan kasvot osuvat
keskiviivalle, ja lähikuvat tasataan: kamera jossa kasvot ovat suurimmat
pysyy 100 %:ssa, muut zoomataan kunnes kasvot ovat samankokoiset (enintään
110 %), ja zoomatut kasvot siirretään samalle korkeudelle kuin zoomaamattomat
— joten kuva ja vastakuva peilaavat toisiaan kun leikkaus käy edestakaisin.
Kehystys tulee samasta mittauksesta kuin reaktiokuvat (paina kerran «Mittaa
kuva»; kytkin käynnistää mittauksen itse).

Asettelulla *Yksi kuva* pystyviennissä ei ole laajaa lainkaan: pystyyn
rajattu laaja on kolmannes huoneesta, joten päällekkäispuhe, pitkän
puheenvuoron katkaisu sekä alku- ja loppulaaja jättävät edellisen lähikuvan,
eivätkä reaktioneliöt ole koskaan laaja. Asetteluissa laaja näkyy
kokonaisena ja säännöt pätevät entiseen tapaan.

Laajat ja ryhmäkuvat seuraavat puhujaa: pystyviennissä ne pilkotaan
puhujan vaihtuessa, ja kukin pala rajataan hänen kasvoilleen. Kuka on kukin
kasvo mitataan suusta — se joka aukeaa kun mikki puhuu — erikseen
jokaisessa osassa, joten kamera joka näyttää yhdessä osassa kaksi ihmistä ja
seuraavassa yhden toimii. Kamerakortti näyttää tuloksen vasemmalta
oikealle; jos se on väärin, nimen klikkaus siirtää sitä vasemmalle ja sitä
järjestystä käytetään. Rajaus on vakaa: tuolissa liikehdintä ei koskaan
siirrä sitä, vaan kehys siirtyy vasta kun kasvot pysyvät muualla puoli
minuuttia tai kauemmin — kamera siirrettiin, tai joku nousi ja istui eri
asentoon. Mittaamattomat kuvat jäävät täytön keskelle
arvaamisen sijaan, ja vienti varoittaa mittaamattomista lähikuvista. Yhdistettävissä mikroliikkeen
kanssa, joka kertautuu kehystyksen päälle.

**Asettelu** (vain pystyviennissä): *Yksi kuva* on oletus, kuva vaihtuu
puhujan mukaan. *Laaja ylhäällä* ja *Laaja alhaalla* näyttävät kaksi kuvaa
yhtä aikaa: laaja koko leveydeltä omassa 16:9-paneelissaan (1080×608, joten
siitä ei leikata mitään) ja puhujan lähikuva loppuruudun täyttäen (1080×1312),
kehystettynä kasvoihin kuten muutkin pystyviennin lähikuvat. Laaja pysyy
ruudulla koko ajan ja alakuva vaihtuu entiseen tapaan; kun leikkaus valitsee
itse laajan, alapaneeli näyttää sen puhujaan kehystettynä. Reaktiokuvat
vaihtavat vain lähikuvapaneelin. Mikroliike on näissä asetteluissa pois,
koska zoomi muuttaisi paneelin kuvasuhdetta. Toimii monikameralähteellä;
viennin nimessä on `widetop` tai `widebottom`.

*Automaattinen* sekoittaa niitä jakson aikana. Vähintään 12 s kestävä kuva on
yhden ihmisen puheenvuoro ja pysyy yhtenä kuvana koko ruudulla; lyhyemmät
kuvat ovat nopeaa vuorottelua ja saavat laajan ylhäälle. Jakson pitää kestää
vähintään 20 s säilyttääkseen asettelunsa (lyhyempi liittyy pidempään
naapuriinsa), joten rakenne ei välky. Reaktiokuvat seuraavat isäntäkuvansa
asettelua: pidon päällä ne ovat pinon toinen puoli (1080×960-paneeli, kehystetty kasvoihin), vuorottelun keskellä
ne vaihtavat alapaneelin. Molemmat luvut ovat makuasioita, eivät mittauksia, ja
ne ovat `autolayout.py`:ssä. Nimessä on `autolayout`.

## Säätäminen

| Oire | Korjaus |
|---|---|
| Kuvat vaihtuvat liian usein | Nosta **lyhintä kuvan kestoa**. Jos ei riitä, nosta **vahvistusaikaa**: lyhyet äännähdykset eivät enää lasketa puheeksi. |
| Kuva vaihtuu myöhässä | Nosta **ennakkoa**. Puoli sekuntia on yleensä liikaa, 0,1–0,3 s riittää. |
| Väärä kamera hiljaisissa kohdissa | Mikki kuulee toisen puhujan vuotona. Nosta sen mikin **herkkyyttä**. |
| Toinen puhuja voittaa aina päällekkäispuheessa | Mikit ovat eri äänekkäitä. Nosta hiljaisemman **vahvistusta**. Se vaikuttaa vain mikkien keskinäiseen vertailuun, ei kynnykseen. |
| Laajaan mennään liian herkästi | Nosta **lyhintä päällekkäisyyttä**, jolloin myötäily ei laukaise sääntöä. |

## Rakenne

```
src/autoraffkat/
  timeline.py        FCPXML:n rationaaliaika (Fraction): fcpxml-paketin
  model.py           mediat, roolit, asetukset, leikkaukset
  finalcut/read.py   lukija (paketti fcpxml) sekä ffprobe, relink, tekstit
  finalcut/write.py  uusi projekti ulos, littana tai monikamerana
  audio/envelope.py  ffmpeg + RMS, levyvälimuisti          HIDAS
  audio/chain.py     kanavanauha: pedalboard + liitännäiset
  audio/mix.py       mitkä tiedostot, minne, synkan vahti     HIDAS
  analysis.py        verhokäyrät aikajanan ruudukolle
  decide.py          kynnykset, kestot, päällekkäispuhe      NOPEA
  movement.py        pystyviennin mikroliikesuunnitelma      NOPEA
  reframe.py         pystyviennin kehystys kasvomittauksesta NOPEA
  preview.py         palkin tiivistys selaimelle
  project.py         asetukset JSONina XML:n viereen
  i18n.py            palvelimen viestit kahdella kielellä
  probe.py           tiedostojen tekniset tiedot ffprobella
  thumbs.py          ruutu kameratiedoston puolivälistä
  pick.py            lähteen etsintä ja valinta käynnistyksessä
  server/app.py      HTTP-rajapinta
  server/static/     käyttöliittymä (i18n.js = selaimen tekstit)
```

Yksityiskohtainen perustelu: [`DESIGN.fi.md`](DESIGN.fi.md).

Lyhyesti: analyysi on kahdessa kerroksessa. Verhokäyrä (ffmpeg, sekunteja
minuuttia kohden) ajetaan kerran tiedostoa kohden ja välimuistitetaan
`~/Library/Caches/autoraffkat/`. Päätös (numpy, 11–38 ms kahden tunnin
aineistolla) ajetaan uudestaan joka säädöllä. Ilman tätä jakoa käyttöliittymä
olisi käyttökelvoton.

Käyttöliittymä on Python ja paikallinen web, ei SwiftUI: analyysikoodi on jo
Pythonia, eikä myöhempi videotoisto vaadi päätöskerrokseen muutoksia.

## HTTP-rajapinta

Käyttöliittymä käyttää näitä; samat kelpaavat skriptaukseen.

| | |
|---|---|
| `GET /api/state` | mediat, roolit, säätimet, verhokäyrien edistyminen |
| `POST /api/settings` | säätimet sisään, leikkauslista ja esikatselu ulos |
| `POST /api/export` | kirjoittaa leikatun XML:n, palauttaa polun |
| `POST /api/reload` | lukee lähde-XML:n uudestaan levyltä |
| `POST /api/open` | vaihtaa toiseen XML:ään polun perusteella |
| `POST /api/pick` | avaa Finderin valintaikkunan ja palauttaa polun |

```
curl -s -X POST localhost:8731/api/export \
     -H 'Content-Type: application/json' -d @asetukset.json
```

`POST /api/settings` palauttaa `ok: false` ja luettavan `problems`-listan, kun
roolit ovat kesken. Se on normaali välitila, ei virhe.

## Kun jokin ei toimi

| Viesti tai oire | Syy |
|---|---|
| `ffmpeg puuttuu polusta` | `brew install ffmpeg` |
| `Tiedostoa ei löydy levyltä` raitalistassa | XML viittaa polkuun jota ei ole: materiaali on siirtynyt viennin jälkeen tai vienti osoittaa proxyihin. Yhdistä media Final Cutissa ja vie uudestaan. |
| `XML:stä ei löytynyt projektia eikä synkronoitua klippiä` | Viety on esimerkiksi pelkkä event. Valitse synkattu klippi tai projekti ennen vientiä. |
| `Laajalla kuvalla ja mikeillä ei ole yhteistä aikaa` | Roolitus osoittaa medioihin jotka eivät ole päällekkäin aikajanalla. |
| Palkki näyttää oikealta, Final Cut ei | Tarkista sekvenssin ruutunopeus. Se proobataan mediasta, kun yhtään videotiedostoa voi lukea, eikä vanhentunut XML-formaatti voi pakottaa 25 fps:ään; jos media puuttui ladattaessa, uudelleenlinkitys korjaa sen. |
| Verhokäyrät lasketaan aina uudestaan | Välimuistin avaimessa on muokkausaika. Verkkolevy joka muuttaa aikaleimoja ei osu välimuistiin. |

## Ulostulo

Yksi leikkausraita spinellä. Kameroiden oma ääni pois (`srcEnable="video"`),
mikit yhtenäisinä liitettyinä klippeinä laneilla -1, -2, … omilla
`dialogue.<puhuja>`-rooleillaan. Leikkauskohdat kvantisoidaan kehyksiin niin,
ettei aikajanalle jää aukkoja eikä päällekkäisyyksiä. Kaikki aika kulkee
`Fraction`ina, koska liukulukujen pyöristysvirhe kertyy tuhansien kehysten yli.

## Ääni

Käsittelemätön mikki on tyypillisesti −40 LUFS, eikä sitä kannata viedä
sellaisenaan. Painike «Käsittele ääni» ajaa mikit kanavanauhan läpi:

1. **Ulkoinen liitännäinen** (VST3 tai AU) ensin — tässä tehdään kohinanpoisto
   ja restaurointi
2. **Ylipäästö** vie jyrinän
3. **Maiskausten poisto** siivoaa huulinaksut
4. **Normalisointi** tavoiteäänekkyyteen, mitattuna vasta siivotusta signaalista
5. **Kompressointi** kahdessa vaiheessa, nopea ja hidas
6. **Tason korjaus ja huippukatto**

Normalisointi on vasta neljäntenä tarkoituksella: kompressorin kynnykset ovat
absoluuttisia desibelejä, eikä −12 dB:n kynnys ylity kertaakaan jos raita on
−40 LUFS. Taso mitataan vielä kompressoinnin jälkeen uudestaan, koska LUFS
portittaa hiljaiset kohdat suhteessa kokonaisuuteen ja kompressointi siirtää
lukemaa.

**Ketjussa ei ole kohinanvaimennusta.** Ylipäästö vie jyrinän ja maiskausten
poisto huulinaksut, mutta laajakaistaista kohinaa ei vaimenneta. Se on
liitännäisen työtä — hyvä puheen restaurointi (esim. dxRevive) tekee sen
paremmin kuin mikään mitä tähän kannattaisi kirjoittaa.

Huomaa että normalisointi nostaa myös pohjakohinaa. Tyypillinen nosto on
+20…+26 dB, ja käyttöliittymä näyttää toteutuneen luvun.

Kaksi sääntöä pitävät kuvan ja äänen yhdessä:

* **Alkuperäiseen ei kosketa.** Käsitelty ääni menee viereen nimellä
`mikki [mix].wav`, ja vienti viittaa siihen.
* **Näytemäärä ei muutu eikä ääni siirry.** Pituus tarkistetaan kahdesti ja
siirtymä mitataan ristikorrelaatiolla — liitännäinen voi ilmoittaa viiveensä
väärin ja tuottaa oikean mittaisen mutta väärässä kohdassa olevan raidan.
Poikkeava hylätään.

Analyysi ajetaan aina raa'asta äänestä, koska kompressori nostaa pohjakohinaa
ja tasoittaa mikkien eron — juuri ne kaksi asiaa, joihin herkkyys ja
päällekkäispuheen sääntö nojaavat.

**Tilaääni**: yksi kameraraita voidaan purkaa omaksi ääniraidakseen ja liittää
leikkaukseen roolilla `effects.Tilaääni` asetetun verran puhetta hiljemmalle.
Se ei ole kulma vaan liitetty klippi, joten se jatkuu leikkausten yli.
Kompressointia siihen ei tehdä: kompressoitu tilaääni pumppaa.

### Toisen mikin vaimennus

Valinnainen. Kun toinen puhuu, toisen mikki vaimennetaan — oletuksena 9 dB,
ei kokonaan mykistetä.

Oletus on tahallisen matala. Vuoto on mitatusti noin 13 dB puheen alla, joten
sitä syvempi vaimennus muuttaa yhteissummaa alle 0,1 dB: −9 dB ja −15 dB
eroavat toisistaan keskimäärin 34 dB miksin alapuolella. Hyöty tulee siis
ajoituksesta eikä syvyydestä, ja matala vaimennus tekee vähemmän vahinkoa jos
tunnistus erehtyy. Syvempää kannattaa kokeilla vain jos mikit ovat lähekkäin
tai huone on eläväinen.

Ohjaus tulee **samasta puheentunnistuksesta kuin kuvan leikkaus**, eli siitä
mikä näkyy esikatselupalkissa ja on jo säädetty herkkyyssäätimillä. Se on koko
idea: portin vaikea osa on tunnistus, ja se on jo tehty ja katsottu.

Kynnys yksin ei riitä. Kaksi mikkiä samassa huoneessa kuulevat molemmat
puhujat, joten kumpikin ylittää kynnyksen lähes aina — mitatussa jaksossa
41 % ajasta yhtä aikaa. Siksi auki jää vain **kovin** mikki ja ne jotka ovat
«erotus kovimpaan» -säätimen sisällä siitä. Vuoto on mitatusti 12,8 dB
hiljempaa kuin lähin mikki, joten kuuden desibelin ikkunalla molemmat jäävät
auki enää 6 % ajasta — ja se on aitoa päällekkäispuhetta.

**Vaimennus tapahtuu vain toisen puheen alla.** Jos kukaan ei puhu, kaikki
mikit jäävät auki. Hiljaisuuteen laskeva portti kuuluu aina, koska mikään ei
peitä sitä; toisen puhujan aloituksen alla lasku katoaa kuulumattomiin. Siksi
lasku ajoitetaan toisen puheen alkuun **ilman ennakkoa**, ja paluu ehtii
loppuun ennen kuin peittävä ääni loppuu. Liu'ut ovat hitaita — 0,25 s alas ja
0,4 s ylös — koska ne ovat piilossa eikä niiden tarvitse olla nopeita.

Aikasäätimet tekevät portista käyttökelpoisen:

* **Lyhin avaus** pudottaa liian lyhyet jaksot: yskäisy ei avaa mikkiä.
* **Ennakko** avaa portin ennen puheen alkua. Tämä onnistuu vain koska
käsittely on jälkikäteistä — reaaliaikainen portti ei voi avautua ennen kuin
ääni on jo tullut, ja siksi siltä katoaa sanojen alkuja.
* **Pito** pitää portin auki puheen jälkeen, jolloin lauseen häntä ja hengitys
jäävät mukaan.
* **Lyhin vaimennus** estää alle puolen sekunnin kuopat: ne kuuluvat
naksahduksena eivätkä vaimennuksena.

Vaimennus tehdään viimeisenä, jotta mitattu taso koskee puhetta eikä puheen ja
hiljaisuuden keskiarvoa.

### Järjestys: käsittele, vie, leikkaa

Tässä järjestyksessä ja tästä syystä:

**Mikkiääni ei voi irrota synkasta Final Cutissa.** Se menee vientiin
monikameraklipin sisään (`mc-source srcEnable="audio"`), joten kuva ja ääni
liikkuvat yhdessä riippumatta siitä miten leikkaat.

**Tilaääni voi irrota.** Se on liitetty klippi lanella −1, koska `mc-source`
ei tunne tasoa. Jos poistat aikajanalta jakson ja suljet aukon, tarina
lyhenee mutta liitetty klippi ei — tilaääni siirtyy poistetun verran. Katkaise
tilaääni samasta kohdasta, tai jätä se pois jos aiot leikata paljon.

**Vienti kesken käsittelyn on ehjä mutta käsittelemätön.** Tiedostot
kirjoitetaan väliaikaisen kautta, joten puolikasta ei näy koskaan — mutta
vienti viittaa vain valmiisiin, eli keskeneräiset jäävät raa'aksi ääneksi.
Siitä tulee varoitus vientipainikkeen jälkeen.

**Uusi vienti ei tuo Final Cutissa tehtyjä muokkauksia mukanaan.** Se on uusi
projekti. Siksi käsittely kannattaa ajaa loppuun ennen kuin viet ja alat
leikata.

## Kieli

Käyttöliittymä on suomeksi ja englanniksi; valitsin on otsikkorivillä.
Oletuskieli tulee järjestelmästä (`AUTORAFFKAT_LANG`, `LANG`), ja valinta
tallentuu asetuksiin ja periytyy jaksosta toiseen kuten muutkin asetukset.

Myös palvelimen viestit käännetään: englanninkielisessä käyttöliittymässä ei
näy suomenkielisiä virheilmoituksia. Selaimen tekstit ovat
`server/static/i18n.js`:ssä ja palvelimen `i18n.py`:ssä.

Koodi, kommentit ja docstringit ovat suomeksi. Ne ovat tekijöille, eivät
käyttäjälle.

## Raitalista

Merkitse jokaiselle videoraidalle kaikki puhujat, jotka näkyvät siinä kuvassa.
Sama puhuja voi olla valittuna usealla raidalla, ja yhdellä raidalla voi näkyä
monta puhujaa. Leikkaus valitsee näiden tietojen avulla kuvan, jossa äänessä
olevat näkyvät. Voit myös merkitä raidan ensisijaiseksi ympäristökuvaksi
aloituksiin, paluisiin ja muihin tilaa esitteleviin hetkiin.

Mikrofonit ovat omassa osiossaan. Kirjoita puhujan nimi jokaiseen mikrofoniin;
nimi tulee videokorttien näkyvyysvalintoihin. Ilman mikrofonia olevan puhujan
voi lisätä videokortilla. Hänen puhettaan voidaan mitata yhden puhujan kuvasta.
Viimeisen saman puhujan mikrofonin nimeäminen uudelleen päivittää myös
videoraitojen puhujavalinnat.

Raitakortissa näkyy ruutu tiedoston puolivälistä. Monikamerassa kulmat voivat
olla pelkkiä numeroita (`1`, `2`, `3`), joten kuva helpottaa puhujien valintaa.
Ruutu puretaan pyydettäessä ja tallennetaan välimuistiin.

Äänikorteilla ovat yhä mikrofonin herkkyys ja vahvistus. Tilaääniraita valitaan
äänen säätimistä alempaa.

## Säätimet ja oletukset

Jokainen arvo on säädettävissä ja jokaisella on oletus, joka toimii ilman
säätämistä. Oletukset on valittu oikealla aineistolla mitaten, eivät
arvaamalla — perustelut ovat [`DESIGN.fi.md`](DESIGN.fi.md):ssä.

Kovakoodattuna on vain kanavanauhan sisäinen dynamiikka: kompressorien suhteet
ja ajat sekä huippukatto. Niiden kynnykset ovat säätimiä, ja kynnys on se joka
aineiston mukana muuttuu.

«Palauta oletukset» kummassakin ryhmässä palauttaa tehdasarvot. Sitä tarvitaan,
koska asetukset periytyvät seuraavaan jaksoon: ilman paluuta yksi huono arvo
kulkisi mukana loputtomiin. Roolit, puhujat ja projektin nimi jäävät — ne ovat
työtä, eivät säätöä.

## Rajaukset

Videon toisto ja aaltomuodon piirto eivät kuulu tähän versioon.

Monikameralähteestä ulos tulee monikameraleikkaus, tavallisesta lähteestä
littana leikkaus. Kummankin muodon valinta tapahtuu lähteen mukaan, eikä
kesken leikkauksen voi vaihtaa.

## Testit

```
uv run pytest
```

Vienti tarkistetaan Final Cutin omaa DTD:tä vasten, jos Final Cut on
asennettuna — oma lukija hyväksyy enemmän kuin tuonti.

Testiaineisto syntetisoidaan ffmpegillä: siniaaltopurskeita tunnetuissa
kohdissa, joten päätöksen oikeellisuus on tarkistettavissa ilman oikeaa
kuvausmateriaalia (`tests/make_fixture.py`).

## Lisenssi

MIT — katso [`LICENSE`](LICENSE).
