# Podcast Magic

Neljä Hindenburg-työvaihetta omalla Macilla Google Colabin sijaan: istunnon
äänipoolin litterointi, hiljaisten kohtien vaimennus, litteroinnin näyttäminen
luettavana käsikirjoituksena ja litteroinnin siirto leikkaamattomasta
istunnosta käsin editoituun. Yksi ikkuna, yksi istuntotiedosto.

*[README in English](README.md)*

* **Litterointi ajetaan näytönohjaimella.** Whisper Applen MLX:llä, eli
  Metalilla. Ei latausta pilveen, ei kesken katkeavaa ajoympäristöä, ei
  Driven liittämistä.
* **Istunto on formaatti.** Molemmat työkalut lukevat ja kirjoittavat samaa
  `.nhsx`-tiedostoa. Sanat menevät äänipooliin aikoineen, ja vaimennus lukee
  ne sieltä ja pilkkoo raidat.
* **Mitään ei kirjoiteta yli.** Jokainen ajo tekee uuden tiedoston lähteen
  viereen, ja jos sellainen on jo, seuraavasta tulee `… v2`.

## Pikakäynnistys

macOS ja [uv](https://docs.astral.sh/uv/). Tyhjästä kloonista ikkunaan:

*(Julkaistut paketit käännetään macOS:lle, Windowsille ja Linuxille.
Metal-kiihdytys on Apple Siliconin asia — muualla moottori on
`faster-whisper` suorittimella, ja Linuxilla käyttöliittymä avautuu
selaimeen natiivin ikkunan sijaan.)*

```
git clone https://github.com/ollisulopuisto/podcast
cd podcast
brew install ffmpeg
uv sync --all-packages --extra mlx
uv run podcast-magic ~/Podcast/jakso8/
```

Selain avautuu osoitteeseen `http://127.0.0.1:8741/`. `--gui` avaa selaimen
sijaan natiivin ikkunan.

Istunnon voi antaa kolmella tavalla:

```
uv run podcast-magic                    # uusin .nhsx tästä kansiosta
uv run podcast-magic "jakso 8.nhsx"     # tämä
uv run podcast-magic ~/Podcast/jakso8/  # uusin .nhsx tuosta kansiosta
```

### Kaksi asiaa `uv sync`istä

**Aja se työtilan juuressa ja anna `--all-packages`.** Tämä sovellus on yksi
työtilan jäsen autoraffkatin, automixerin ja jaetun `packages/speechmix`in
rinnalla, ja siitä seuraa kaksi asiaa jotka on parempi tietää etukäteen kuin
ihmetellä jälkikäteen:

* `uv sync --extra mlx` juuressa ei asenna **yhtään moottoria** — lisä kuuluu
  jäsenelle eikä työtilalle, joten sillä ei ole mitään mihin osua eikä siitä
  sanota mitään.
* `uv sync` **`apps/podcast-magic`in sisällä** synkronoi vain sen jäsenen ja
  **poistaa muiden jäsenten** riippuvuudet yhteisestä ympäristöstä.

`uv run podcast-magic` toimii mistä tahansa puun kohdasta; vain `uv sync`
välittää siitä missä seisot.

**Moottori valitaan lisällä.** `--extra mlx` Apple Siliconilla, `--extra
faster` Intel-Macilla. Molemmat yhtä aikaa käy myös — `--extra mlx --extra
faster` on se mitä CI asentaa — ja silloin ikkunan moottorivalitsimessa on
mistä valita.

## Käyttö

Työjärjestys:

1. Äänitä ja aseta istunto Hindenburgissa. Tallenna.
2. **Litterointi** — kirjoittaa `jakso 8 litteroitu.nhsx`.
3. Avaa se Hindenburgissa jos haluat lukea, tai jatka suoraan.
4. **Vaimennus** — kirjoittaa `jakso 8 litteroitu vaimennettu.nhsx`.
5. Avaa se Hindenburgissa. Jokainen tauko on vaimennettu alue, jonka saa
   takaisin kuuluviin.

**Tai yksi nappi.** *Koko ketju* -välilehti ajaa litteroinnin, vaimennuksen ja
[automixerin](../automixer/README.md) peräkkäin, ja jokainen lukee edellisen
kirjoittaman istunnon. Lopuksi tulee `jakso 8 litteroitu vaimennettu automixer.wav`.
Jokainen vaihe on valintaruutu ja valinta muistetaan: valmiiksi litteroidun
raakaleikkauksen voi aloittaa vaimennuksesta, ja istunnon jonka haluaa vain
miksata voi ajaa ilman kahta ensimmäistä. Vaiheet käyttävät Litterointi- ja
Vaimennus-välilehdillä viimeksi tallennettuja asetuksia; ketjulla ei ole omia
säätimiä lukuun ottamatta voimakkuuden tavoitetta.

Automixer ajetaan komentona eikä tuoda: se vetää mukanaan mlx:n ja
pedalboardin, joita pakattu sovellus ei tarvitse. Se löytyy `PATH`ista tai
kehitysasennuksessa samasta ympäristöstä (`uv sync --all-packages`). Jos sitä
ei ole, miksausvaihe on harmaana, ja ketju jossa se on mukana hylätään heti
eikä vasta tunnin litteroinnin jälkeen.

Sama ketju ilman ikkunaa yhtenä komentona:

```
uv run podcast-magic ~/Podcast/jakso8/jakso\ 8.nhsx --chain
uv run podcast-magic jakso\ 8.nhsx --chain --steps silence,mix --lufs -18
```

`--steps` ottaa minkä tahansa vaiheista `transcribe,silence,mix` (oletus: kaikki
kolme). Asetukset ovat välilehdille viimeksi tallennetut, kuten napillakin.

Kaksi työkalua nauhoituksen ympärillä, ei itse äänen:

* **Käsikirjoitus** — litteroinnista luettava markdown puhujineen ja
  aikaleimoineen, `jakso 8 litteroitu.md` istunnon viereen.
* **Litteroinnin siirto** — kun leikkaus on tehty käsin editoituun istuntoon
  ja litterointi on leikkaamattomassa, siirto kopioi sanat leikatun puolelle.
  Nauhoitteiden kestot mitataan, ja eri mittainen pari jätetään pois ja
  sanotaan — vanha versio (`hindenburg-helpers`/`xml-merge.py`) kirjoitti
  kelvollisen tiedoston jonka sanat olivat väärissä kohdissa.

## Mikä Whisper

| Moottori | Missä ajaa | Milloin |
|---|---|---|
| `mlx-whisper` | Applen GPU, Metalilla | **oletus Apple Siliconilla** |
| `faster-whisper` | Suoritin, int8 | Intel-Macit, tai toinen mielipide |
| `orukeet` | Orukeetin natiivi Metal/CUDA/CPU-ajuri | Paikallinen vaihtoehto; vaatii asennus kuitin ja CTC-kohdistuksen |
| `parakeet-ultra` | Moondream Photon, tuettu GPU | Ultra-malli, kun käytössä on NVIDIA-GPU |

Whisperin molemmat vaihtoehdot tuottavat sanakohtaiset ajat sellaisenaan.
Orukeet antaa lauseajat, joten se edellyttää torchaudion CTC-kohdistusta ennen
kuin Podcast Magic kirjoittaa sanat istuntoon. Parakeet Ultra pyytää Photonilta
sanakohtaiset ajat. Ultra ei ole tarkoitettu CPU-ajoon; paikallisella Macilla
käytä MLX Whisperiä tai Orukeetia.

`faster-whisper` on sama moottori kuin
Colab-muistikirjassa, ja CTranslate2:ssa ei ole Metal-taustaa lainkaan — se
ajaa Macilla suorittimella, joten `--compute_type auto` ei löydä
näytönohjainta käytettäväksi. MLX ajaa saman mallin GPU:lla ilman erillistä
muunnosvaihetta.

Molemmat tuottavat sanatarkat aikaleimat, ja vain sillä on tässä merkitystä:
`.nhsx`-litterointi on lista `<w>`-elementtejä, joilla on alku ja pituus, ja
vaimennuksen koko päätös rakentuu niistä. Muistikirjan `--max_line_width` ja
`--max_line_count` muotoilivat vain tekstitystiedostoja, eivätkä ne ole enää
mukana.

Mallien painoja ei paketoida. Ensimmäinen ajo lataa mallin Hugging Facesta —
`large-v3-turbo` on gigatavun luokkaa — ja se jää sen jälkeen välimuistiin.

### Täytesanat ovat tarkoituksella mukana

Whisper siistii puheen ellei toisin sanota. Muistikirja otti sen pois päältä
`--suppress_tokens "" --suppress_blank False`illa, ja niin tekee tämäkin,
koska «tota noin» on puhetta: ilman sitä vaimennus sulkee puolikkaan sekunnin
kohdalta, jossa joku selvästi puhui.

### Sanojen alut: Whisper on aikaisessa, ja korjaus on olemassa

Whisperin sanan alku on huomiomatriisin arvio, ja käsin aaltomuodosta merkittyjä
alkuja vasten (15 sanaa, yksi puhuja) se on lähes aina liian aikaisin:
mediaani 87 ms, 118 ms myöhässä … 557 ms aikaisin, ja joka sadannella sanalla
alku on 1,0–2,5 s liian aikaisin. Tauon jälkeen mediaani on 263 ms. Mikään
vakio ei korjaa sitä.

**Korjaa sanojen alut** (oletuksena pois) ajaa litteroinnin jälkeen
pakotetun kohdistimen: torchaudion `MMS_FA` sovittaa *tekstin* ääneen 20 ms:n
kehyksillä ja osaa suomea. Samoilla 15 sanalla sen mediaanivirhe on 28 ms ja
Whisperin 117 ms, ja neljässä kuunnellussa sanassa, jotka Whisper oli 1,0–2,5 s
liian aikaisin, oikeassa oli kohdistin. Se lukee Whisperin talletetun JSONin,
joten päällekytkentä ei litteroi uudestaan, ja tuloksella on oma
välimuistitiedostonsa (`<nimi>.<tunniste>.align-ctc1.json`) litteroinnin
vieressä.

Mitä se ei ole: sanojen *loppuja* ei ole mitattu, joten sana pitää pidemmän
kahdesta lopusta. Ajautumista pitkässä äänityksessä, muita puhujia eikä Colabin
GPU-reittiä ole mitattu.

Pakatussa sovelluksessa on tarvittava valmiina. Lähdekoodista ajettaessa se on
lisä; kummassakin ensimmäinen ajo lataa noin 1,2 Gt painoja:

```
uv run --package podcast-magic --extra align podcast-magic
```

Yllä olevat luvut mitattiin torchaudio 2.8:lla. Lukossa on 2.11, eikä
mittausta ole toistettu sillä. Asetus on harmaa litterointivälilehdellä tämän komennon kanssa, kun torch
puuttuu, ja ajo, jossa se on päällä, pysähtyy ennen litterointia eikä jätä asiaa
hiljaa tekemättä. `scripts/ab/ctc_align.py` mittaa kohdistimen omia käsin
merkittyjä alkujasi vasten samalla koodilla.

## Vaimennus

Puhejaksot tulevat litteroinnista, eivät tasokynnyksestä. Sanan aikaleima on
**tiedoston** aikaa; alue kertoo mistä kohtaa tiedostoa se alkaa (`Offset`)
ja mihin kohtaan aikajanaa se on sijoitettu (`Start`), joten sana osuu
kohtaan `Start + (s - Offset)`. Muunnos tehdään alueittain, koska sama
tiedosto voi esiintyä aikajanalla useaan kertaan.

Neljä säädintä:

* **Häntä** — kuinka paljon puhetta jätetään sanan molemmin puolin. Sanan
  aikaleima on sanan reuna, ja tarkalleen reunasta katkaistu puhe kuulostaa
  katkaisulta.
* **Lyhin tauko** — tätä lyhyempää taukoa ei suljeta. Sanaväli on
  kymmenesosia; jos jokainen niistä vaiennettaisiin, raita naksuisi koko
  jakson ajan.
* **Tason tarkistus** — kun mikit vuotavat, Whisper kuulee naapurin puheen
  myös tältä raidalta ja kirjaa sen sinun sanoiksesi. Taso erottaa oman
  puheen vuodosta. Teksti ei erota — litteroinneissa ei ole edes samaa
  merkkijonoa, jota vertailla.
* **Erotus kovimpaan** — kummalle raidalle sana kuuluu. Ks. alla.

Tason tarkistus purkaa jokaisen raidan levyltä, joten se ajetaan työssä eikä
säätimien alla olevassa ennakossa. Ennakko sanoo sen itse.

### Yksi huone, ja jokainen mikki kuulee jokaisen

Kynnys yksinään ei tähän pysty. Hiljaisessa studiossa hyvillä mikeillä vuoto
ei ole hiljaista — se on *hiljaisempaa*, ja vain suhteessa siihen mikkiin
jonka edessä puhuja istuu. Oikealla jaksolla mitattuna:

* molemmat mikit ylittävät kynnyksen **41 % ajasta**,
* mutta vuoto on mediaanissa **12,8 dB** hiljempaa kuin sama puhe omalla
  mikillä.

Erottava tekijä ei siis ole taso vaan **raitojen välinen ero samalla
hetkellä**. Absoluuttinen taso liikkuu jokaisen mikin esivahvistuksen
mukana; raitojen välinen ero ei liiku. Sana jää sille raidalle jolla se on
kovimmillaan, ja niille jotka ovat **erotus kovimpaan** ‑kaistan sisällä
siitä.

Kaista eikä «kovin vie kaiken», ja se on tarkoituksellista. 6 dB jättää
mitatusta 12,8 dB:n erosta noin 6,8 dB pelivaraa, joten aito päällekkäinen
puhe — keskeytykset, naurut, se mikä tekee keskustelusta keskustelun — jää
läpi, mutta vuoto ei. Kova sääntö «vain yksi kerrallaan» leikkaisi juuri
ne. Nolla ottaa vertailun pois; se on pois päältä eikä nollan desibelin
kaista.

Sanaa jonka tasoa ei jollain raidalla saatu mitattua ei pudoteta sen raidan
takia: tiedon puute ei ole päätös vaientaa. Sama sääntö kuin puuttuvalla
tiedostolla. Yhdellä raidalla ei ole mihin verrata, joten vertailua ei ajeta
ja se sanotaan lokissa.

### Kynnyksen oppiminen omista vaimennuksista

Esivalinta **Opi omista vaimennuksistani** (tai valintaruutu *Opi kynnys käsin
vaimennetuista kohdista*) korvaa «pohja + herkkyys» -säännön sillä, mitä olet
ohjelmalle näyttänyt. Avaa litteroitu istunto Hindenburgissa, vaimenna alun
minuutin tai parin kohdat joissa kukaan ei puhu, tallenna ja aja. Ohjelma
mittaa jokaisen raidan vaimennettujen kohtien tason sanan mittaisilla
ikkunoilla ja käyttää siitä korkeaa persentiiliä (90., ja päälle 1 dB)
kynnyksenä: raidan omaa vaimennettua ainesta hiljaisempi sana ei ole puhetta.

Vaimennetut kohdat eivät ole yksi luku. Niissä on huoneen hälyä, toisen
puhujan vuotoa — ja yskäisyjä, naurua, tuolin kolahduksia. Maksimi olisi
yskäisy ja vaientaisi kaiken muun paitsi huutamisen; persentiili ohittaa
harvinaiset piikit niin kauan kuin ne ovat alle kymmenesosa vaimennetusta
ajasta. Kynnys, joka osuu raidan vaimentamattoman puheen tasolle (sen
hiljaisin neljännes, 3 dB:n sisällä), hylätään ja syy kirjoitetaan lokiin,
koska se tarkoittaa että puhetta on vaimennettu vahingossa ja tulos leikkaisi
kaiken. Raita jolla on alle 3 s vaimennettua ääntä tai ei lainkaan ajetaan
tavallisella säännöllä ja se sanotaan. Istunto jossa ei ole yhtään vaimennettua
kohtaa pysähtyy selitykseen sen sijaan että ajaisi kuin olisi oppinut jotain.

Käsin vaimentamasi kohdat pysyvät vaiti: Whisperin niissä kuulemat sanat eivät
avaa niitä uudestaan. Luvut (90, 1 dB, 0,3 s:n ikkunat, 3 s, 3 dB) ovat
makuasioita eivätkä mittauksia, ja ne ovat tiedostossa `silence/calibrate.py`;
katso ensimmäisen oikean istunnon loki.

### Sidechain: mitä muut raidat kertovat

Muokkaukset kertovat enemmän kuin pelkät vaimennetut kohdat. Muokatuksi
lasketaan vain aika viimeisen vaimennetun alueen loppuun. Sen sisällä muista
raidoista luetaan kaksi asiaa:

* **Vaimennettu kun joku muu puhuu.** Kun raita B on vaimennettu ja raidalla A
  on samalla hetkellä vaimentamaton sana, B:n taso on vuotoa. Se nostaa B:n
  kynnystä (sama 90. persentiili, vähintään 4 ikkunaa), ja A:n ja B:n tasojen
  ero on B:n *dominanssiraja*: B aukeaa vain jos se on enintään sen verran
  desibelejä kovimman raidan alapuolella.
* **Ei vaimennettu kun joku muu puhuu.** B:n vaimentamattomat sanat ovat
  puhetta, vaikka A puhuisi samaan aikaan, joten B:n kynnystä ei aseteta
  hiljaisinta niistä (miinus 0,5 dB) korkeammaksi. Päällekkäinen puhe pysyy
  mukana.

Raja on B:n puheerojen 95. persentiilin ja vuotoerojen 10. persentiilin
puolivälissä. Jos ne menevät päällekkäin, puhe voittaa (puheero + 1 dB) ja
lokiin tulee `erotu`. Raita jolla ei ole vuotonäyttöä ei saa rajaa. Loki
kertoo jokaisen raidan kynnyksen, rajan ja sen mitä rajattiin.

Sama päätös samasta mittauksesta kuin autoraffkatin ``duck_dominance_db``,
jossa se ohjaa vaimennusta eikä vaientamista.

## Kun käsikirjoitusnäkymän kohdistin jää jumiin

Hindenburgilla on kaksi näkymää samaan litterointiin. Aikajana piirtää sanat
alueen sisään, jolloin muunnosta ei tarvita — sana on siinä missä alue on.
Käsikirjoitusnäkymä on erillinen dokumentti, ja seuratakseen toistokohdistinta
sen pitää rakentaa aikaindeksi. **Epäonnistunut indeksi osoittaa alkuun**,
mikä on täsmälleen tämä oire.

Formaattia ei ole dokumentoitu, joten työkalu mittaa eikä arvaa:

```
uv run podcast-magic --inspect "jakso 8 litteroitu.nhsx"
```

tai **Tarkista litterointi** litterointipaneelissa. Se raportoi poolin
tiedostoittain neljä asiaa, jotka voisivat rikkoa aikaindeksin:

* **backwards** — sana joka alkaa ennen edellistä. Whisper tuottaa näitä, kun
  lämpötilan pudotus siirtää aikaleimoja segmentin rajalla. Puolitushaku
  järjestämättömän listan yli ei palauta virhettä vaan väärän kohdan, usein
  ensimmäisen.
* **overlap** — sana joka alkaa ennen kuin edellinen loppuu.
* **empty** — nolla tai negatiivinen pituus.
* **outside_regions** — sana, jota yksikään alue ei sijoita aikajanalle.
  Alueen alun trimmaus Hindenburgissa jättää leikatun puheen litterointiin:
  aikajananäkymä ei piirrä sitä ja näyttää oikealta, käsikirjoitusnäkymä
  näyttää sen eikä voi olla samaa mieltä soittimen kanssa.

Kaksi muuta raportoidaan huomioina eikä vikoina, koska ne ovat epäiltyjä
eivätkä mittaustuloksia: kaikki yhdessä `<p>`:ssä, ja jokainen sana
`sp="UU"`.

Kirjoittaja estää nyt kolme ensimmäistä rakenteellisesti — sanat lajitellaan,
päällekkäisyys korjataan lyhentämällä edeltävää sanaa (ei koskaan siirtämällä
seuraavaa, koska alkuaika on se mihin kohdistin osuu), ja pituudella on
lattia. **Jaa kappaleisiin** on oletuksena päällä ja sen voi ottaa pois,
jolloin saman istunnon voi ajaa molemmin tavoin ja verrata; asetus on mukana
tunnisteessa, joten toinen ajo todella ajaa uudestaan.

Mikä ratkaisisi asian: `.nhsx`, jossa Hindenburgin oma litterointi ohjaa
käsikirjoitusnäkymää oikein. Sen rakenne on totuus siitä, mitä `<p>`:ssä ja
`sp`:ssä pitäisi olla.

## Istunnon lukeminen ilman Hindenburgia

`.nhsx` on XML ja sen äänipooli on WAV-tiedostoja levyllä. Niin kauan kuin
jokin osaa lukea nämä kaksi, istunto on kuunneltavissa — oli sitä ohjelmaa
jolla se tehtiin tai ei, ja oli siihen lisenssiä tai ei. `nhsx-render` on se
jokin.

```
uv run nhsx-render "jakso 8.nhsx"              # → jakso 8.wav
uv run nhsx-render "jakso 8.nhsx" --plan       # mitä kuuluisi
uv run nhsx-render "jakso 8.nhsx" --json       # sama koneelle
uv run nhsx-render "jakso 8.nhsx" --inspect    # mitä formaatissa on
```

Se lukee alueiden geometrian, vaimennuksen, tason, häivytykset ja
panoroinnin — eikä mitään muuta. Ei taajuuskorjausta, ei kompressointia, ei
Hindenburgin ääniprofiileja. Se on tarkoituksellinen lattia eikä tekemättä
jäänyt työ: siksi `--plan` ei avaa yhtään äänitiedostoa, ja tunnin istunnon
suunnitelma syntyy millisekunneissa. Esikatselu joka pitää ensin renderöidä
on esikatselu jota kukaan ei avaa välilyönnillä.

Renderöinti ei pidä ohjelmaa muistissa. Se etenee 30 sekuntia kerrallaan
suoraan tiedostoon ja purkaa lähteestä vain sen kohdan jota tarvitsee —
tunnin istunto maksaa suunnilleen minuutin verran muistia. Mitään ei
ylikirjoiteta: olemassa olevasta `jakso 8.wav`ista tulee `jakso 8 v2.wav`.

### Yksi varaus

Alueiden geometria ja vaimennus ovat varmoja — tämä työkalu on lukenut ja
kirjoittanut niitä alusta asti. **Taso, panorointi ja häivytykset eivät
ole.** Niiden attribuuttinimet ovat uskottavia arvauksia, koska yhdessäkään
tämän repositorion istunnossa ei ole liikutettu faderia eikä formaattia ole
dokumentoitu.

Siksi työkalu kertoo, kun se kohtaa jotain jota ei osaa lukea, sen sijaan
että miksaisi hiljaa väärällä tasolla:

```
Huom: istunnossa on attribuutteja joita tämä ei lue: Volume.
```

`--inspect` on se, joka ratkaisee asian. Osoita se oikeaan istuntoon, jossa
tasot, panoroinnit ja häivytykset **on** asetettu, niin se kertoo jokaisen
attribuutin esimerkkiarvoineen — «Gain» ei kerro onko se desibeliä vai
kerroin, mutta arvo kertoo. Yksi sellainen tiedosto vaihtaa arvauksen
mittaukseksi.

## Sovelluksen kääntäminen

```
uv run python scripts/build_app.py --dmg
```

PyInstaller pakkaa koodin, staattisen `ffmpeg`in ja moottorit: Macilla kaikki,
muualla faster-whisperin ja sanojen kohdistimen. Se ajetaan omassa
ympäristössään, jossa on vain tämän sovelluksen riippuvuudet: mitä sovellus
esittelee, sen se sisältää. Tulos on `dist/Podcast Magic.app`. Näin tarkistat
moottorit mallia lataamatta:

```
"dist/Podcast Magic.app/Contents/MacOS/podcast-magic" --selftest-engines
```

## Uusi moduuli

Moduuli on neljä asiaa: avain, nimi, `APIRouter` ja yksi `mod_*.js`, joka
rekisteröi paneelin. `modules.py` luettelee ne; kuori ja palvelin eivät
muutu. Istuntovalitsin ja työjono ovat kuoressa, joten uusi moduuli perii
molemmat.

Aiottu kolmas on [automixerin](https://github.com/ollisulopuisto/automixer)
puheenkäsittelyketju. `nhsx/pipeline.py` tarjoaa istunnon jo siinä muodossa
jota ketju odottaa — raita, jolla on puhuja ja lista jaksoja
ohjelma-aikajanalla — joten jäljellä on ketju itse, ei putkitus.

## Rakenne

```
src/podcastmagic/
  __main__.py  gui.py  server/      kuori: ikkuna, palvelin, staattinen UI
  jobs.py                           yksi taustatyö kerrallaan, edistymisineen
  nhsx/                             istuntoformaatti — kaikkien moduulien yhteinen
  transcribe/  backends/            Whisper: yksi rajapinta, monta moottoria
  silence/                          puhejaksot, alueiden pilkkominen
  modules.py                        rekisteri
```

Koodi, kommentit ja docstringit ovat suomeksi; käyttöliittymä ja
dokumentaatio suomeksi ja englanniksi.

## Lisenssi

MIT.
