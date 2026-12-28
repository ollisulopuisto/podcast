# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to Calendar Versioning (CalVer).

## [Unreleased]

## [2026.12.28.2] - 2026-12-28

### Added
- **An Earshot install can be cancelled.** Cancelled while it downloads, an update leaves the old Earshot working.
- **Earshotin asennuksen voi perua.** Latauksen aikana peruttu päivitys jättää vanhan Earshotin toimimaan.
- A newer Earshot can be offered without refusing the one you have. Nothing is offered yet: 26.12.27.2 is still the newest this app knows.
- Uudempaa Earshotia voidaan tarjota hylkäämättä nykyistä. Vielä ei tarjota mitään: 26.12.27.2 on yhä uusin, jonka sovellus tuntee.

### Fixed
- **Tracks are processed again after Earshot is updated.** autoraffkat did not notice the update, and the old results stayed in use. Tracks made with Earshot before this version are processed once more.
- **Raidat käsitellään uudelleen, kun Earshot on päivitetty.** autoraffkat ei huomannut päivitystä, ja vanhat tulokset jäivät käyttöön. Ennen tätä versiota Earshotilla tehdyt raidat käsitellään kerran uudelleen.

### Changed
- An Earshot installed some other way than with uv or pip is left alone: the button does not offer to replace it.
- Muulla tavalla kuin uv:lla tai pipillä asennettu Earshot jätetään rauhaan: nappi ei tarjoudu korvaamaan sitä.

## [2026.12.28.1] - 2026-12-28

### Added
- **Install or update Earshot with a button** in *Restoration plug-in*, instead of a line in Terminal. The button shows when Earshot is missing or older than the app accepts. It needs uv, takes minutes and runs in the background; it does not start while audio is being processed.
- **Earshotin voi asentaa tai päivittää napilla** kohdassa *Palautusliitännäinen*, ilman Päätettä. Nappi näkyy, kun Earshot puuttuu tai on vanhempi kuin sovellus hyväksyy. Se tarvitsee uv-ohjelman, kestää minuutteja ja toimii taustalla; se ei käynnisty kesken äänen käsittelyn.
- **You see what an edit changed.** The shots that changed flash once on the timeline and in the cut list, and a short message says how many there were, with Undo.
- **Näet mitä muokkaus muutti.** Muuttuneet kuvat välähtävät kerran aikajanalla ja leikkauslistassa, ja lyhyt viesti kertoo montako niitä oli ja tarjoaa kumouksen.
- **Undo and Redo say what they did**, for example "Undone: camera for 12:04.00–12:09.00", and the cut list scrolls to the first changed shot.
- **Kumoa ja Tee uudelleen kertovat mitä tekivät**, esimerkiksi ”Kumottu: kamera kohdassa 12:04.00–12:09.00”, ja leikkauslista vierii ensimmäiseen muuttuneeseen kuvaan.
- **Adding and removing an insert can be undone** (⌘Z), until the app is closed. A removed insert says so on its own row first.
- **Insertin lisäyksen ja poiston voi kumota** (⌘Z), kunnes sovellus suljetaan. Poistettu insertti kertoo sen ensin omalla rivillään.

### Fixed
- The arrow of the edit branches menu is back; it had been missing since 2026.12.25.1.
- Muokkaushaarojen valikon nuoli näkyy taas; se puuttui versiosta 2026.12.25.1 alkaen.

### Changed
- Earshot 26.12.27.2 or later is needed: on calls it keeps short replies that earlier versions dropped, without putting noises back. The README has the new install line.
- Earshotista tarvitaan versio 26.12.27.2 tai uudempi: se säilyttää puheluissa lyhyet vastaukset, jotka aiemmat versiot pudottivat, eikä palauta kolahduksia. Uusi asennusrivi on READMEssä.
- Buttons look pressed while you press them, and the progress bar and the other small movements follow Selkeä's times. With reduced motion, or while the preview plays, a changed shot gets a still outline instead of a flash.
- Napit näyttävät painetuilta painettaessa, ja edistymispalkki ja muut pienet liikkeet noudattavat Selkeän aikoja. Kun liikettä on vähennetty tai esikatselu pyörii, muuttunut kuva saa välähdyksen sijaan paikallaan olevan kehyksen.
- The Earshot hint says to allow one to four times the track's length, not about its length: that is what it has taken.
- Earshotin ohje kehottaa varaamaan aikaa raidan pituudesta sen nelinkertaiseen: sen verran se on vienyt.

## [2026.12.26.1] - 2026-12-26

### Added
- **Earshot as a choice in *Restoration plug-in*.** An open alternative to dxRevive that listens to the track and decides what to repair. Nothing changes unless you choose it. It is installed separately (README, *Earshot*; version 26.12.26.1 or later), needs an Apple silicon Mac and takes about as long as the track lasts; the bar moves meanwhile. It does not run between 00:00 and 07:00 Helsinki time.
- **Earshot valittavissa kohdassa *Palautusliitännäinen*.** Avoin vaihtoehto dxRevivelle: kuuntelee raidan ja valitsee itse mitä korjata. Mikään ei muutu, ellet valitse sitä. Se asennetaan erikseen (README, *Earshot*; versio 26.12.26.1 tai uudempi), vaatii Apple silicon -Macin ja kestää suunnilleen raidan pituuden; palkki liikkuu sillä aikaa. Se ei toimi klo 00–07 Suomen aikaa.

## [2026.12.25.1] - 2026-12-25

### Security
- **Text from a project is always shown as text.** Speaker and picture names under the preview bar are drawn as plain text, the page runs only the app's own scripts and connects only to the app itself, other web pages cannot show the app inside themselves, and the preview player opens only video files.
- **Projektin teksti näytetään aina tekstinä.** Puhujien ja kuvien nimet palkin alla piirretään pelkkänä tekstinä, sivu ajaa vain sovelluksen omat skriptit ja ottaa yhteyden vain sovellukseen itseensä, muut verkkosivut eivät voi näyttää sovellusta sisällään, ja esikatselusoitin avaa vain videotiedostoja.
- Media in a project is always a file on disk: a web address given as a file is shown as a missing file. A path relative to the XML is now found beside it.
- Projektin media on aina tiedosto levyllä: tiedostona annettu verkko-osoite näkyy puuttuvana tiedostona. XML:ään nähden suhteellinen polku löytyy nyt sen vierestä.
- Windows: a folder with a curly apostrophe in its name (Olli’s) is passed to the file dialogs as plain text.
- Windows: kansio, jonka nimessä on kaareva heittomerkki (Olli’s), annetaan valintaikkunoille pelkkänä tekstinä.
- **The bundled ffmpeg is version 8.1.3** (jellyfin-ffmpeg) on the Mac and Windows alike, checked against a checksum. The one before was from 2023 on the Mac, and on Windows whatever the download site had that day. It reads every file a project brings, so its fixes matter. It is under the GPL; `FFMPEG.txt` beside it says where the source is.
- **Mukana tuleva ffmpeg on versio 8.1.3** (jellyfin-ffmpeg) sekä Macissa että Windowsissa, ja se tarkistetaan tarkistussummalla. Edellinen oli Macissa vuodelta 2023 ja Windowsissa se mitä lataussivulla sinä päivänä oli. Se lukee jokaisen projektin tuoman tiedoston, joten sen korjauksilla on väliä. Lisenssi on GPL; vieressä oleva `FFMPEG.txt` kertoo mistä lähdekoodi löytyy.

### Changed
- **A much smaller download:** about 110 MB instead of 395 MB on the Mac, and less on Windows too. The app had shipped PyTorch, pandas and other large libraries it never uses. The disk image also uses a tighter format (macOS 10.15 or later); copying the app out of it takes some seconds longer.
- **Paljon pienempi lataus:** Macissa noin 110 Mt, ennen 395 Mt, ja Windowsissakin vähemmän. Mukana oli PyTorch, pandas ja muita isoja kirjastoja, joita sovellus ei käytä. Levykuva on myös pakattu tiiviimmin (macOS 10.15 tai uudempi); sovelluksen kopiointi siitä kestää joitakin sekunteja pidempään.
- **The window opens sooner.** The app loaded its whole audio library before it showed anything; now that happens when audio is processed. Before the first page can be shown an M1 Max now does 0.75 s of work instead of 2.4 s (processor time, run from source; the installed app has not been measured).
- **Ikkuna avautuu nopeammin.** Sovellus latasi koko äänikirjastonsa ennen kuin mitään näkyi; nyt se ladataan vasta kun ääntä käsitellään. Ennen ensimmäistä sivua M1 Max tekee nyt töitä 0,75 s, ennen 2,4 s (suoritinaikaa, lähdekoodista ajettuna; asennettua sovellusta ei ole mitattu).
- **Mastering is faster in the packaged app.** The search for peaks between samples, which decides where the ceiling works, takes about an eighth of the processor time it did: a 5-minute mix of two microphones went from 60 s to 46 s on an M1 Max (median of three runs each, on a busy machine). The sound is the same, bit for bit on Apple silicon.
- **Masterointi on nopeampi pakatussa sovelluksessa.** Näytteiden väliin jäävien huippujen haku, josta katto tietää missä toimia, vie noin kahdeksasosan aiemmasta suoritinajasta: viiden minuutin miksaus kahdesta mikistä lyheni M1 Maxilla 60 sekunnista 46:een (kolmen ajon mediaani, kone muussakin käytössä). Ääni on sama, Apple siliconilla bitilleen.
- **Settings respond faster on long programmes.** After every change of a setting the whole cut is worked out again; on a 60-minute programme with two speakers and three cameras that took 158 ms and takes 75 ms. The cut is the same.
- **Säätimet vastaavat nopeammin pitkissä ohjelmissa.** Jokaisen asetuksen muutoksen jälkeen koko leikkaus lasketaan uudestaan; 60 minuutin ohjelmassa kahdella puhujalla ja kolmella kameralla se vei 158 ms ja vie nyt 75 ms. Leikkaus on sama.

### Removed
- Code, styles and texts left over from older versions (among them the drag-and-drop track board). Nothing looks or works differently.
- Vanhoista versioista jäänyttä koodia, tyylejä ja tekstejä (muun muassa raitojen vedä ja pudota ‑taulu). Mikään ei näytä eikä toimi eri tavalla.

## [2026.12.24.1] - 2026-12-24

### Security
- **A project can no longer bring its own plug-in.** autoraffkat only loads plug-ins from the computer's plug-in folders. A plug-in chosen from anywhere else is skipped, and the app says so. A web page open in the browser can no longer make autoraffkat load one either.
- **Projekti ei voi enää tuoda omaa liitännäistään.** autoraffkat lataa liitännäisiä vain koneen liitännäiskansioista. Muualla oleva ohitetaan, ja sovellus kertoo siitä. Myöskään selaimessa auki oleva verkkosivu ei voi enää saada autoraffkatia lataamaan sellaista.

## [2026.12.23.6] - 2026-12-23

### Changed
- **The import and trailer pages match the calmer main screen.** Buttons have a fill, and the boxes around each file are gone.
- **Tuonti- ja trailer-sivu ovat samaa rauhallista ilmettä kuin päänäkymä.** Napeissa on täyttö, ja tiedostojen ympäriltä lähtivät laatikot.
- Import: a file that syncs well is grey. Only one to check or one that was not found has a colour. The match figure shows only when a file needs checking, otherwise when you point at its name.
- Tuonti: hyvin synkkaava tiedosto on harmaa, ja väri on vain tarkistettavalla tai löytymättömällä. Osuvuusluku näkyy vain tarkistettavalla rivillä, muuten kun osoitat nimeä.
- Trailer: the two frames have their names on the picture, the settings line up, and Split and Merge show on the piece you point at or select.
- Trailer: kehyksillä on nimet kuvan päällä, asetukset ovat linjassa, ja Puolita ja Yhdistä näkyvät siinä palassa jota osoitat tai joka on valittu.
- Final Cut Pro and DaVinci Resolve are one joined choice, without the accent colour.
- Final Cut Pro ja DaVinci Resolve ovat yksi yhteinen valinta ilman korostusväriä.

## [2026.12.23.5] - 2026-12-23

### Fixed
- **The time ruler, the legend and the cut list always fit in the window.** With several speakers they were below the bottom edge at 1440 × 900 and smaller, and the page did not scroll. The picture now gives way instead, and an open cut list scrolls in its own panel.
- **Aika-asteikko, selite ja leikkauslista mahtuvat aina ikkunaan.** Usean puhujan jaksossa ne jäivät alareunan alle 1440 × 900 -kokoisessa ja pienemmässä ikkunassa, eikä sivu vierinyt. Nyt kuva joustaa, ja avattu leikkauslista vierii omassa paneelissaan.
- Render and Export are at the right edge of the toolbar again, and the toolbar wraps in the smallest window instead of cutting Export off.
- Renderöinti ja vienti ovat taas työkalurivin oikeassa reunassa, ja pienimmässä ikkunassa rivi jakautuu kahdeksi eikä katkaise vientinappia.

### Changed
- **A calmer main screen.** Speakers' names are tags in their own colour beside the timeline, no longer on top of it. Buttons have a fill instead of an outline, and the toolbar and settings are lighter than the content.
- **Rauhallisempi päänäkymä.** Puhujien nimet ovat omanvärisinä lappuina aikajanan vieressä eivätkä enää sen päällä. Napeissa on täyttö reunaviivan sijaan, ja työkalurivi ja asetukset erottuvat sisällöstä vaaleampina.
- The start and end fields show only when a range is set. The calculation time and the help sentence are gone, and the area around the picture is black in the light theme too.
- Alun ja lopun kentät näkyvät vasta kun rajaus on asetettu. Laskenta-aika ja ohjelause poistuivat, ja kuvan ympärys on musta myös vaaleassa teemassa.
- Each microphone has its speaker's colour, and cameras are rows instead of boxes inside boxes.
- Mikrofonilla on puhujansa väri, ja kamerat ovat rivejä eivätkä laatikoita laatikoissa.

## [2026.12.23.4] - 2026-12-23

### Changed
- **Render video is now ⇧⌘E** (Ctrl+Shift+E on Windows), next to ⌘E for Export. ⇧⌘R still works. ⇧⌘E no longer exports the timeline.
- **Videon renderöinti on nyt ⇧⌘E** (Windowsissa Ctrl+Shift+E), viennin ⌘E:n parina. ⇧⌘R toimii yhä. ⇧⌘E ei enää vie aikajanaa.

## [2026.12.23.3] - 2026-12-23

### Changed
- **↑ and ↓ go to the previous and next shot,** as in Final Cut and on the trailer page. `[` and `]` still work, but they are hard to type on a Nordic keyboard.
- **↑ ja ↓ siirtyvät edelliseen ja seuraavaan kuvaan,** kuten Final Cutissa ja trailer-sivulla. `[` ja `]` toimivat yhä, mutta ne ovat hankalia pohjoismaisella näppäimistöllä.
- The focus ring looks the same on every control.
- Kohdistusrengas on samanlainen jokaisessa säätimessä.

### Fixed
- **The arrow keys move a focused slider and change the tab again,** and Space presses a button you reached with the keyboard. The preview took these keys before.
- **Nuolinäppäimet siirtävät taas kohdistettua liukusäädintä ja vaihtavat välilehteä,** ja välilyönti painaa nappia, johon tultiin näppäimistöllä. Esikatselu vei nämä näppäimet ennen.

## [2026.12.23.2] - 2026-12-23

### Changed
- **The accent colour is readable whatever you chose in System Settings.** It still follows the Mac, but text, frames and focus rings are adjusted so that yellow and orange also stand out. The main button is your colour exactly, with black or white text.
- **Korostusväri erottuu, valitsitpa Järjestelmäasetuksissa minkä tahansa.** Se seuraa yhä Macia, mutta teksti, kehykset ja kohdistus säädetään niin, että myös keltainen ja oranssi näkyvät. Päänappi on tarkalleen valitsemasi väri, teksti musta tai valkoinen.
- **Menu bar:** View comes before Audio, English menus use Mac capitalisation, and Help has the system's search field.
- **Valikkorivi:** Näytä on ennen Ääni-valikkoa, englanninkieliset valikot ovat Macin kirjainkoolla ja Ohjeessa on järjestelmän hakukenttä.
- A sixth speaker has a colour of their own. The smallest window is 1024 × 640.
- Kuudennella puhujalla on oma väri. Pienin ikkuna on 1024 × 640.

### Fixed
- The update window can be in Finnish; before, it was always in English.
- Päivitysikkuna voi olla suomeksi; ennen se oli aina englanniksi.

## [2026.12.23.1] - 2026-12-23

### Fixed
- **Menu bar: "Edit" and "View" no longer appear a second time after Help.**
- **Valikkorivi: «Edit» ja «View» eivät enää näy toiseen kertaan Ohjeen jälkeen.**
- **A small webcam listed first no longer shrinks the whole episode.** If the first camera is smaller than 1080p, the 16:9 export takes the size of a bigger camera (the smallest that is at least 1080p). The Final Cut project and the rendered video now always use the same size.
- **Listan ensimmäinen pieni webkamera ei enää kutista koko jaksoa.** Jos ensimmäinen kamera on alle 1080p, 16:9-vienti ottaa koon isommasta kamerasta (pienin vähintään 1080p). Final Cut -projekti ja renderöity video ovat nyt aina samankokoiset.
- **Export warns when source files are missing**, for example when a drive is not connected.
- **Vienti varoittaa puuttuvista lähdetiedostoista**, esimerkiksi kun levy ei ole kytkettynä.
- **Trailers that mix full-frame and letterboxed shots: black bars are cropped shot by shot.** Before, one full-frame shot left the bars in all of them. Trailers are measured again the first time they are opened.
- **Trailerit joissa on sekä koko ruudun että palkillisia kuvia: mustat palkit rajataan kuva kerrallaan.** Ennen yksikin koko ruudun kuva jätti palkit kaikkiin. Trailerit mitataan uudestaan ensimmäisellä avauksella.
- The "no speaker has a close-up" message now says what to tick on the People tab, instead of naming a role that no longer exists.
- Ilmoitus puuttuvasta lähikuvasta kertoo nyt mitä Puhujat-välilehdellä rastitaan, eikä mainitse roolia jota ei enää ole.
- Windows: a camera thumbnail no longer fails when it is requested twice at the same moment.
- Windows: kameran pikkukuva ei enää epäonnistu, kun sitä pyydetään kahdesti samalla hetkellä.

## [2026.12.22.1] - 2026-12-22

### Added
- **Background picture for remote episodes.** Choose your own picture (episode name, logo) under Package → Background when people are side by side. Wherever the cut shows people side by side, including the opening and closing, they now sit on it as smaller panels with margins. The top is kept free for the title in the picture; that can be switched off. The 16:9 and the vertical export each have their own picture. In Final Cut the whole thing is one compound clip above an ordinary close-up, so it can be moved or deleted in one go. PNG, JPEG or TIFF. If the picture is not used, the export says why.
- **Taustakuva etäjaksoille.** Valitse oma kuva (jakson nimi, logo) kohdasta Paketti → Tausta kun ihmiset ovat rinnakkain. Aina kun leikkaus näyttää ihmiset rinnakkain, myös alussa ja lopussa, he ovat nyt sen päällä pienempinä paneeleina, joilla on reunat. Yläreuna jää vapaaksi kuvassa olevalle nimelle; sen voi ottaa pois. Vaaka- ja pystyviennillä on kummallakin oma kuvansa. Final Cutissa kokonaisuus on yksi yhdistelmäklippi tavallisen lähikuvan päällä, joten sen voi siirtää tai poistaa kerralla. PNG, JPEG tai TIFF. Jos kuvaa ei käytetä, vienti kertoo syyn.

### Changed
- **Three people side by side: the one on screen the most sits in the middle.** Cutting between their close-up and the three-shot no longer moves the viewer's eye. The seats stay the same through the episode, also when only two are shown.
- **Kolme rinnakkain: eniten kuvassa oleva istuu keskellä.** Leikkaus hänen lähikuvastaan kolmen kuvaan ei enää siirrä katsojan katsetta. Paikat pysyvät samoina koko jakson, myös kun näkyvissä on vain kaksi.

### Fixed
- **Rendered video on Windows: side-by-side shots carry the same colour tags as the close-ups.** The tags changed in the middle of the file, which can make a player or editor restart decoding there.
- **Renderöity video Windowsissa: rinnakkain-kuvilla on samat väritiedot kuin lähikuvilla.** Merkintä vaihtui kesken tiedoston, mikä voi saada soittimen tai editorin aloittamaan purun siinä uudestaan.

## [2026.12.21.2] - 2026-12-21

### Added
- **Import media accepts one video per speaker, with no separate microphone files.** Two or more videos with sound are now a complete selection. They are placed at the same start, as the recording platform (Zencastr, Riverside) delivers them, so no sync estimate is needed; name each video's speaker (suggested from the file name) and continue. Before, the import refused without a separate microphone recording.
- **Tuo media hyväksyy yhden videon puhujaa kohti ilman erillisiä mikkitiedostoja.** Kaksi tai useampi äänellinen video on nyt täysi valinta. Ne asetetaan alkamaan samasta kohdasta, kuten tallennusalusta (Zencastr, Riverside) ne antaa, joten synkkaa ei tarvitse arvioida; nimeä kunkin videon puhuja (ehdotus tulee tiedoston nimestä) ja jatka. Ennen tuonti vaati erillisen mikrofonitallenteen.
- **Video files without separate audio: each close-up's own sound is its speaker's mic.** A remote recording (one video file per person, no wide) needs no separate audio files any more: the cut finds who is talking from each file's own sound instead of reading lips, the sound is processed per person, and the Final Cut export puts the picture on the timeline without sound and each file's sound under it on the speaker's own role. With a wide (one room, every camera hears everyone), the wide's sound stays the programme track as before. Sound → Camera audio switches: automatic, each person's own camera as their mic, a chosen camera, or no audio. Separate audio files always win.
- **Pelkät videotiedostot ilman erillistä ääntä: jokaisen lähikuvan oma ääni on puhujansa mikki.** Etätallenne (jokaisella oma videotiedosto, ei laajaa) ei enää tarvitse erillisiä äänitiedostoja: leikkaus päättelee puhujan tiedostojen omasta äänestä huulten sijaan, ääni käsitellään henkilöittäin, ja Final Cut -vienti laittaa kuvan aikajanalle ilman ääntä ja kunkin tiedoston äänen sen alle puhujan omalla roolilla. Laajan kanssa (yksi huone, jokainen kamera kuulee kaikki) laajan ääni on ohjelmaraita kuten ennenkin. Ääni → Kameran ääni vaihtaa: automaattinen, jokaisen oma kamera mikkinä, valittu kamera tai ei ääntä. Erilliset äänitiedostot voittavat aina.

### Fixed
- **Import media keeps each camera's own size and frame rate.** Every camera was declared with the first one's, which is wrong for webcams that differ.
- **Tuo media säilyttää kunkin kameran oman koon ja ruutunopeuden.** Kaikille merkittiin ensimmäisen kameran arvot, mikä on väärin toisistaan eroaville webkameroille.

## [2026.12.21.1] - 2026-12-21

### Added
- **Remote recordings get a gallery instead of a wide.** When no camera shows more than one person (one file per speaker, as from a remote recording), the cut now uses everyone side by side where it would use the wide: the opening and closing shots and the breaks in a long monologue. Two people who talk over each other, or go back and forth quickly, are shown side by side as a pair. In 16:9 the people sit in columns, in a vertical export in rows, and four people in a 2×2 grid. It works for multicam projects and for projects made with Import media, in the Final Cut export and in the rendered video. Up to four people; with more, the cut stays on close-ups.
- **Etätallenteet saavat laajan sijaan gallerian.** Kun mikään kamera ei näytä useampaa kuin yhtä ihmistä (jokaisella oma tiedostonsa, kuten etätallenteessa), leikkaus näyttää kaikki rinnakkain siellä missä se käyttäisi laajaa: alussa, lopussa ja pitkän puheenvuoron katkossa. Kaksi päällekkäin tai nopeasti vuorotellen puhuvaa näytetään parina rinnakkain. Vaakakuvassa ihmiset ovat sarakkeina, pystyviennissä riveinä ja neljä 2×2-ruudukkona. Toimii monikameraprojekteissa ja Tuo media -toiminnolla tehdyissä projekteissa, Final Cut -viennissä ja renderöidyssä videossa. Enintään neljä ihmistä; useammalla leikkaus pysyy lähikuvissa.

## [2026.12.20.4] - 2026-12-20

### Fixed
- **The numbered face boxes on the People tab sit on the faces again.** They were drawn mirrored top to bottom, at knee height (pp 61, STATUS CAM 3). Only the drawing was off; which face got which name was right. Note for 2026.12.20.3: the layout choice is under Cut → Vertical export → Layout, not Package.
- **Puhujat-välilehden numeroidut kasvolaatikot ovat taas kasvojen kohdalla.** Ne piirrettiin ylösalaisin peilattuina polvien korkeudelle (pp 61, STATUS CAM 3). Vain piirto oli väärin; nimet osuivat oikeisiin kasvoihin. Huomio versioon 2026.12.20.3: asettelu valitaan kohdasta Leikkaus → Pystyvienti → Asettelu, ei Paketista.

## [2026.12.20.3] - 2026-12-20

### Changed
- **New default vertical layout: close-up, with the wide as a pair.** Close-ups fill the screen as before. Where the cut picks the wide, the wide now shows whole on top and the speaker's close-up below (1080×608 over 1080×1312), instead of a vertical slice of the wide where people face away from the camera. A speaker without a close-up of their own gets the shared camera cropped to their face. During silence or crosstalk the close-up stays on the last person who spoke alone. Projects that already saved a layout keep it; pick "Close-up, wide as a pair" under Package to switch.
- **Uusi pystyviennin oletusasettelu: lähikuva, laaja parina.** Lähikuvat täyttävät ruudun kuten ennen. Kun leikkaus valitsee laajan, se näkyy nyt kokonaisena ylhäällä ja puhujan lähikuva alla (1080×608 ja 1080×1312), eikä pystysiivuna laajasta jossa ihmiset katsovat ohi kamerasta. Puhuja jolla ei ole omaa lähikuvaa saa jaetun kameran rajattuna kasvoilleen. Hiljaisuudessa ja päällekkäispuheessa alla pysyy viimeisin yksin puhunut. Projektit joihin asettelu on jo tallennettu pitävät sen; Paketti-välilehdeltä voi valita «Lähikuva, laaja parina».

## [2026.12.20.2] - 2026-12-20

### Changed
- **Name the faces in the picture for the vertical crop.** On the People tab, a wide or shared camera now shows a still from the camera with a numbered box on every face it found, and a name menu for each. A stray detection (a hand, a TV) can be set to "Not a person". The old row of name chips that moved left on click is gone; it was hard to find and could not reach every order.
- **Nimeä kuvan kasvot pystyrajausta varten.** Puhujat-välilehdellä laajan tai jaetun kameran kohdalla näkyy ruutu kamerasta, jokainen löydetty kasvo numeroituna laatikkona ja kullekin nimivalikko. Ylimääräisen löydön (käsi, televisio) voi merkitä «Ei ihminen». Vanha klikkaamalla vasemmalle siirtyvä nimirivi on poistettu: sitä ei löytänyt, eikä sillä saanut kaikkia järjestyksiä.

### Fixed
- **A hand-set seat order is no longer ignored silently.** It was used only when it named as many people as the measurement found faces, so on pp 61's STATUS CAM 3 no amount of clicking changed the crop. Each found face now gets its own entry. The seat row was also drawn twice on the card.
- **Käsin annettua istujajärjestystä ei enää ohiteta hiljaa.** Se otettiin käyttöön vain jos nimiä oli yhtä monta kuin mitattuja kasvoja, joten pp 61:n STATUS CAM 3:ssa klikkaus ei muuttanut rajausta. Nyt jokaisella löydetyllä kasvolla on oma kohtansa. Istujarivi myös piirrettiin kortille kahdesti.

## [2026.12.20.1] - 2026-12-20

### Changed
- **The cut list is collapsed by default.** Click its heading to open it; the shot count and length stay visible in the heading, and the open or closed state is remembered. While it is closed the preview picture gets the room (up to 56 % of the window height instead of 38 %).
- **Leikkauslista on oletuksena kiinni.** Otsikkoa napsauttamalla se aukeaa; kuvien määrä ja kesto näkyvät otsikossa, ja auki- tai kiinni-tila muistetaan. Kiinni ollessa esikatselukuva saa tilan (enintään 56 % ikkunan korkeudesta 38 %:n sijaan).

## [2026.12.19.3] - 2026-12-19

### Added
- **A video preview above the timeline.** It plays the wide shot at the playhead. Clicking the timeline moves the playhead (it used to set a mark directly, which on a long episode landed seconds off); I and O, or Mark in and Mark out, set the in and out points at the playhead. Space plays and pauses, J/K/L shuttles, ←/→ steps a frame and ⇧←/→ a second. It needs a wide shot marked on the People tab.
- **Videoesikatselu aikajanan yläpuolella.** Se soittaa laajaa kuvaa toistopään kohdalta. Aikajanan napsautus siirtää toistopäätä (ennen se asetti merkin suoraan, ja pitkässä jaksossa se osui sekuntien päähän); I ja O tai Merkitse alku ja Merkitse loppu asettavat alun ja lopun toistopäähän. Välilyönti toistaa ja pysäyttää, J/K/L kelaa, ←/→ siirtää ruudun ja ⇧←/→ sekunnin. Laaja kuva on merkittävä Puhujat-välilehdellä.

## [2026.12.19.2] - 2026-12-19

### Added
- **Without external mics, a camera's audio is the programme track.** Before, a cut with no microphone files had no sound at all: the cameras' audio was stripped. Now the wide shot's audio (or the camera chosen under Sound → Camera audio) goes under the cut on its own lane, role "Ohjelma"; Process audio runs it through the chain as one track, and the export uses the processed file when there is one. "No audio" turns it off. External mics always win.
- **Ilman ulkoisia mikkejä kameran ääni on ohjelmaraita.** Ennen leikkaus ilman mikkitiedostoja oli äänetön: kameroiden ääni riisuttiin. Nyt laajan kuvan ääni (tai Sound → Kameran ääni -kohdasta valitun kameran) tulee leikkauksen alle omalle lanelleen, roolina «Ohjelma»; äänen käsittely ajaa sen ketjun läpi yhtenä raitana, ja vienti käyttää käsiteltyä tiedostoa jos sellainen on. «Ei ääntä» kytkee sen pois. Ulkoiset mikit voittavat aina.

### Fixed
- **A processed file made from a timecoded camera starts at 0 in the export.** It used to inherit the camera's timecode start, which points past the file (the same "no respective media" as the cameras). Affects room tone and the new programme track.
- **Aikakoodillisesta kamerasta tehty käsitelty tiedosto alkaa viennissä nollasta.** Se peri ennen kameran aikakoodin alun, joka osoittaa tiedoston ohi (sama «no respective media» kuin kameroilla). Koskee tilaääntä ja uutta ohjelmaraitaa.

## [2026.12.19.1] - 2026-12-19

### Fixed
- **Process audio never processes autoraffkat's own files again.** An exported cut carries the processed microphones (`… [mix].wav`) next to the raw ones; opened as a project, all of them counted as microphones and the processed ones went through the chain a second time (six files instead of three on pp 61). They are now skipped, with a note to open the source project instead.
- **Äänen käsittely ei enää käsittele autoraffkatin omia tiedostoja uudestaan.** Viety leikkaus kantaa käsitellyt mikit (`… [mix].wav`) raakojen rinnalla; projektina avattuna kaikki laskettiin mikeiksi ja käsitellyt kulkivat ketjun läpi toiseen kertaan (pp 61:ssä kuusi tiedostoa kolmen sijaan). Ne ohitetaan nyt, ja huomautus kehottaa avaamaan lähdeprojektin.

## [2026.12.18.5] - 2026-12-18

### Fixed
- **The audio progress in the header follows the run to the end.** With a control on the Sound tab focused, the header kept showing "Processing… 2 %" and Stop after the run had finished.
- **Otsikkorivin äänen edistyminen seuraa ajoa loppuun.** Kun Sound-välilehden säädin oli kohdistettuna, otsikko näytti «Käsitellään… 2 %» ja Pysäytä-napin vielä ajon valmistuttua.

## [2026.12.18.4] - 2026-12-18

### Added
- **The app updates itself (Sparkle).** It checks for a new version once a day, and autoraffkat → Check for Updates… checks now. Updates are signed; an update that does not match the app's key is refused. Install this version by hand once; later versions arrive through the updater. Apple silicon only.
- **Sovellus päivittää itsensä (Sparkle).** Se tarkistaa uuden version kerran päivässä, ja autoraffkat → Tarkista päivitykset… tarkistaa heti. Päivitykset on allekirjoitettu; päivitys, joka ei täsmää sovelluksen avaimeen, hylätään. Asenna tämä versio kerran käsin, myöhemmät tulevat päivittäjän kautta. Vain Apple Silicon.

## [2026.12.18.3] - 2026-12-18

### Fixed
- **Cameras with an embedded timecode import into Final Cut.** Import media wrote every camera as starting at 0 s, but Final Cut addresses such footage by its timecode (16:44:36:21 on pp 61), so every camera clip in the export fell before the footage and Final Cut refused it: "Invalid edit with no respective media". The import now reads the timecode and writes it as the camera's start. Projects imported before this need their media imported again.
- **The imported project no longer names its format "Autoraffkat"**, which Final Cut rejects ("Encountered an unexpected value") along with the cameras that use it.
- **Kamerat, joissa on upotettu aikakoodi, menevät Final Cutiin.** Median tuonti kirjoitti jokaisen kameran alkavan nollasta, mutta Final Cut osoittaa tällaista kuvaa sen aikakoodilla (pp 61:ssä 16:44:36:21), joten viennin jokainen kameraklippi osui ennen kuvan alkua ja Final Cut hylkäsi sen: «Invalid edit with no respective media». Tuonti lukee nyt aikakoodin ja kirjoittaa sen kameran aluksi. Ennen tätä tuodut projektit on tuotava uudestaan.
- **Tuodun projektin muodon nimi ei ole enää «Autoraffkat»**, jonka Final Cut hylkää («Encountered an unexpected value») ja sen mukana muotoa käyttävät kamerat.

## [2026.12.18.2] - 2026-12-18

### Fixed
- **Import: a camera's speaker checkboxes no longer overlap.** The checkboxes were stretched to the full width of the row, so with three speakers the names ran over each other and the last one went under the offset bar.
- **Tuonti: kameran puhujavalinnat eivät enää mene päällekkäin.** Valintaruudut venyivät rivin levyisiksi, joten kolmella puhujalla nimet menivät toistensa päälle ja viimeinen jäi siirtopalkin alle.

## [2026.12.18.1] - 2026-12-18

### Fixed
- **Trailer: every piece's panel lands on its piece in Final Cut.** The top and bottom panels were anchored to the start of the trailer, so only piece 01 had its panel and the rest piled up at the beginning. They now sit on their own piece.
- **Trailer: letterboxed video is framed on the picture, not the black bars.** The black bars are detected once, in the same pass that finds the subject, and the 9:16 frame, the panels, the framing boxes and the preview all fill the picture area. Video without bars is unchanged.
- **Traileri: jokaisen palan paneeli osuu palalleen Final Cutissa.** Ylä- ja alapaneelit ankkuroitiin trailerin alkuun, joten vain palalla 01 oli paneelinsa ja muut kasautuivat alkuun. Nyt ne ovat omalla palallaan.
- **Traileri: mustilla palkeilla rajattu video kehystetään kuvasta, ei palkeista.** Palkit tunnistetaan kerran samalla ajolla, joka etsii kohteen, ja 9:16-ruutu, paneelit, kehyslaatikot ja esikatselu täyttyvät kuva-alalla. Palkiton video ei muutu.

### Added
- **The start screen leads to the trailer tool.** "Make a 9:16 trailer…" sits next to Import media and Open XML; before, the trailer page was only in the hidden header and the File menu.
- **Aloitusnäkymästä pääsee traileriin.** "Tee 9:16-traileri…" on Tuo median ja Avaa XML:n vieressä; ennen trailer-sivu oli vain piilotetussa otsakkeessa ja Tiedosto-valikossa.

## [2026.12.13.1] - 2026-12-13

### Changed
- Speech detection (speech grid) reads long recordings in small pieces instead of copying whole tracks, so it needs far less memory. The results are identical.
- Learning the silence threshold from a transcript is faster on long sessions. The results are identical.
- Puheen tunnistus (puheruudukko) lukee pitkät äänitteet pieninä paloina eikä kopioi kokonaisia raitoja, joten muistia kuluu selvästi vähemmän. Tulokset ovat samat.
- Hiljaisuuskynnyksen oppiminen litteroinnista on nopeampaa pitkissä istunnoissa. Tulokset ovat samat.

## [2026.12.12.1] - 2026-12-12

### Changed
- The window now has a light and a dark appearance and follows the system. The accent colour follows the system accent colour (teal if the system has none).
- Colours, corner radii, shadows and type sizes follow the Selkeä design system: fewer sizes, softer corners that agree with each other, sentence-case headings, and a dialog shadow with a fine edge.
- Ikkunalla on nyt vaalea ja tumma ulkoasu, ja se seuraa järjestelmää. Korostusväri seuraa järjestelmän korostusväriä (turkoosi, jos järjestelmällä ei ole sellaista).
- Värit, kulmien pyöristykset, varjot ja kirjasinkoot noudattavat Selkeä-suunnittelujärjestelmää: vähemmän kokoja, keskenään samanlaiset pehmeät kulmat, otsikot lauseen alkukirjaimella ja dialogin varjossa hieno reuna.

### Changed
- Plainer wording in a few places: the rhythm hints, the vertical-movement hint, the speech-from-picture note, the unassigned-tracks note, and "Copied" without the exclamation mark.
- Muutamaan tekstiin selkeämpi sanamuoto: rytmivihjeet, pystyliikkeen vihje, puhe kuvasta -huomautus, sijoittamattomien raitojen huomautus ja "Kopioitu" ilman huutomerkkiä.

## [2026.12.05.1] - 2026-12-05

### Added
- Change the camera of a shot: click it in the cut list or on the Picture row, then pick from all cameras at that moment (or press 1–9; [ and ] step between shots). Your choices are saved with the project, survive a new cut and other settings, work with undo, and go into the export and render.
- Kuvan kameran voi vaihtaa: napsauta sitä leikkauslistassa tai Kuva-rivillä ja valitse kaikista kameroista samalta hetkeltä (tai paina 1–9; [ ja ] siirtävät kuvasta toiseen). Valinnat tallentuvat projektiin, säilyvät uudessa leikkauksessa ja asetusten muuttuessa, toimivat kumoamisen kanssa ja menevät vientiin ja renderöintiin.

## [2026.12.04.8] - 2026-12-04

### Fixed
- When someone who is in no camera talks, the cut goes to the context shot instead of staying on the other person.
- Kun puhuu joku joka ei ole yhdessäkään kamerassa, leikkaus menee kontekstikuvaan eikä jää toiseen puhujaan.
- A warning above the preview names a microphone with no speaker and a speaker in no camera.
- Varoitus esikatselun yllä nimeää mikin jolla ei ole puhujaa ja puhujan joka ei näy yhdessäkään kamerassa.

### Changed
- The timeline and cut list appear once at least one microphone is named and one camera is ticked.
- Aikajana ja leikkauslista näkyvät vasta kun vähintään yksi mikki on nimetty ja yksi kamera rastitettu.

### Added
- People are assigned while importing: each microphone has a speaker name and a play button, each camera a picture and ticks for who is in it. The project then opens on Cut.
- Henkilöt annetaan jo tuonnissa: mikillä on puhujan nimi ja kuuntelunappi, kameralla kuva ja ruudut siitä ketkä näkyvät. Projekti avautuu sitten Leikkaukseen.

### Changed
- People tab: a microphone's file name is always shown, and an empty name field no longer shows another speaker as grey text. Adding a person without a microphone is a + beside the tick boxes.
- Puhujat-välilehti: mikin tiedostonimi näkyy aina, eikä tyhjä nimikenttä näytä toista puhujaa harmaana tekstinä. Mikittömän henkilön lisäys on + ruutujen vieressä.
- Media import lists each file on one row; the offset box opens from its sync bar, and "Listen" is now "Check sync".
- Tuonnissa jokainen tiedosto on yhdellä rivillä; siirtokenttä aukeaa synkkapalkista, ja ”Kuuntele” on nyt ”Tarkista synkka”.
- Cut is the first tab.
- Leikkaus on ensimmäinen välilehti.

## [2026.12.04.7] - 2026-12-04

### Fixed
- Dropping files on the app window reacts at once: the window sent its whole page to Python on every drag movement, and the drop waited behind those.
- Tiedostojen pudotus sovellusikkunaan reagoi heti: ikkuna lähetti koko sivun Pythonille jokaisesta raahauksen liikkeestä, ja pudotus jonotti niiden takana.

## [2026.12.04.6] - 2026-12-04

### Added
- With no project open the window shows only a drop zone with Import media and Open XML.
- Ilman avattua projektia ikkunassa näkyy vain pudotusalue sekä Tuo media ja Avaa XML.
- A progress bar while dropped files are being read and while sync is estimated. Files dropped during the reading are added after it.
- Edistymispalkki, kun pudotettuja tiedostoja luetaan ja synkkaa arvioidaan. Lukemisen aikana pudotetut lisätään perään.

### Fixed
- The preview's speaker rows no longer count the other person's voice leaking into a microphone as speech; they now use the same rule as the cut.
- Esikatselun puhujarivit eivät enää laske toisen puhujan mikkiin vuotavaa ääntä puheeksi; sääntö on sama kuin leikkauksessa.

### Changed
- Cut and Sound show one choice (rhythm; processing and loudness); the rest is in a closed "More settings" card that says how many are changed.
- Leikkaus ja Ääni näyttävät yhden valinnan (rytmi; käsittely ja äänekkyys); loput ovat suljetussa ”Lisäasetukset”-kortissa, joka kertoo montako on muutettu.
- "Keep the file level" is now "Match music volume to speech", on by default; the behaviour is the same.
- ”Pidä tiedoston oma taso” on nyt ”Sovita musiikin voimakkuus puheeseen”, oletuksena päällä; toiminta on ennallaan.
- Preview rows are named, and a speech bar's height shows how much of that slice the person talked.
- Esikatselun rivit on nimetty, ja puhepalkin korkeus näyttää kuinka suuren osan siivusta henkilö puhui.
- People tab: the speaker name is the microphone card's title, details are an icon in the card's corner, and the "Tracks" heading and help text are gone. The file name shows for an unnamed microphone and under the icon.
- Puhujat-välilehti: puhujan nimi on mikkikortin otsikko, tiedot ovat kuvake kortin kulmassa, ja ”Raidat”-otsikko ja ohjeteksti ovat poissa. Tiedoston nimi näkyy nimettömällä mikillä ja kuvakkeen takana.
- Media import: Estimate sync is the highlighted button until there is an estimate or a typed offset; its buttons stay visible when the list scrolls.
- Mediatuonti: Arvioi synkka on korostettu kunnes on arvio tai käsin annettu siirto; napit pysyvät näkyvissä listaa vieritettäessä.

### Fixed
- Media import rows no longer repeat the microphone's file name or give Listen a line of its own.
- Mediatuonnin rivit eivät enää toista mikin tiedostonimeä eivätkä anna Kuuntele-napille omaa riviä.

## [2026.12.04.5] - 2026-12-04

### Fixed
- Changing the language with no project open no longer fails.
- Kielen vaihto ilman avointa projektia ei enää epäonnistu.

### Security
- The local server now refuses requests addressed to a foreign host name and writes coming from another web origin, so a page open in your browser cannot drive it. Reaching it by IP address, `localhost`, a `.local` name or the `--host` name works as before.
- Paikallinen palvelin torjuu vieraalle verkkonimelle osoitetut pyynnöt ja toisesta originista tulevat kirjoitukset, joten selaimessa auki oleva sivu ei voi ohjata sitä. IP-osoite, `localhost`, `.local`-nimi ja `--host`-nimi toimivat kuten ennen.

## [2026.12.04.4] - 2026-12-04

### Changed
- The People tab starts with the microphones, where the speakers are named; cameras follow.
- Puhujat-välilehti alkaa mikrofoneista, joissa puhujat nimetään; kamerat tulevat sen jälkeen.
- Track cards show only who is who; file details and microphone sensitivity and gain are behind a closed "Details" line on each card.
- Raitakortit näyttävät vain kuka on kuka; tiedoston tiedot sekä mikin herkkyys ja vahvistus ovat kortin suljetun ”Tiedot”-rivin takana.

### Fixed
- A microphone file named like "Take 1-Nyman" now suggests the speaker "Nyman", not "Take" (both microphones got the same name). Saved projects keep their names.
- Mikkitiedosto kuten ”Take 1-Nyman” ehdottaa nyt puhujaksi ”Nyman” eikä ”Take” (molemmat mikit saivat saman nimen). Tallennettujen projektien nimet säilyvät.
- The dark window no longer has a white scrollbar.
- Tummassa ikkunassa ei ole enää valkoista vierityspalkkia.
- An export or render with a programme range no longer starts with a burst of one-frame shots. Every cut before the range start used to get one frame of its own at the start of the range: from 40 minutes in, that was about 12 seconds of the picture switching every frame.
- Ohjelma-alueella tehty vienti tai renderöinti ei enää ala yhden kehyksen kuvien sarjalla. Jokainen alueen alkua edeltänyt leikkaus sai aiemmin oman kehyksensä alueen alkuun: 40 minuutin kohdalta alkaen se oli noin 12 sekuntia joka kehyksellä vaihtuvaa kuvaa.

## [2026.12.04.3] - 2026-12-04

Includes what shipped as 2026.12.04.1 and .2. / Sisältää versioina 2026.12.04.1 ja .2 julkaistun.

### Changed
- The toolbar is one row: Import, Open, Reload and Find files are in a File menu; language and keyboard shortcuts moved to the Project tab.
- Työkalurivi on yhdellä rivillä: Tuo, Avaa, Lue uudestaan ja Etsi tiedostot ovat Tiedosto-valikossa, kieli ja pikanäppäimet Projekti-välilehdellä.

### Changed
- New window layout (first step of the redesign): preview and cut list on the left, settings in tabs on the right (People, Cut, Sound, Package, Inserts, Project). From 1100×640 up the page itself no longer scrolls. A newly opened project starts on People until every track has a role, then on Cut.
- Uusi ikkunan asettelu (uudistuksen ensimmäinen vaihe): esikatselu ja leikkauslista vasemmalla, asetukset välilehtinä oikealla (Puhujat, Leikkaus, Ääni, Paketti, Insertit, Projekti). Koosta 1100×640 ylöspäin itse sivu ei enää vieri. Uusi projekti aukeaa Puhujat-välilehdelle kunnes jokaisella raidalla on tehtävä, sitten Leikkaukseen.

### Fixed
- The packaged app no longer quits at launch with "Main window failed to start": file drop handlers are registered after the window has started.
- Paketoitu sovellus ei enää kaadu käynnistyessä («Main window failed to start»): pudotuksen käsittelijät rekisteröidään vasta kun ikkuna on käynnistynyt.
- Starting without a project no longer breaks the window: `/api/state` returned an error when no source was open, and no shortcut or menu item responded.
- Käynnistys ilman projektia ei enää riko ikkunaa: `/api/state` palautti virheen kun lähdettä ei ollut avattu, eikä yksikään pikanäppäin tai valikon kohta toiminut.
- Files dropped on an open media import are added to the selection instead of replacing it: dropping the microphones after the cameras made the cameras disappear.
- Avoimeen mediatuontiin pudotetut tiedostot lisätään valintaan eivätkä korvaa sitä: kun mikit pudotettiin kameroiden perään, kamerat katosivat.
- Sync panel: r and the timeline scale use the decimal comma in Finnish, like the offsets.
- Synkkapaneeli: r ja aikajanan asteikko näytetään suomeksi desimaalipilkulla kuten siirrot.
- ffmpeg render: a very short, still piece (2–5 frames, hardware encoder) could end the video there, leaving it truncated. Short pieces are now padded so the join can read them.
- ffmpeg-renderöinti: hyvin lyhyt paikallaan oleva pala (2–5 ruutua, laitteistokoodain) saattoi katkaista videon siihen kohtaan. Lyhyet palat täytetään nyt niin, että liitos lukee ne.
- Media sync: "Automatic" and "All material" no longer pick a chance match that overlaps by only a few seconds (offsets tens of minutes off) over a weak but correct one. Reproduced with simulated envelopes; not yet confirmed on the recordings that failed.
- Mediasynkka: ”Automaattinen” ja ”Koko aineisto” eivät enää valitse muutaman sekunnin päällekkäisyyden sattumaa (siirto kymmeniä minuutteja väärin) heikon mutta oikean osuman sijaan. Toistettu simuloiduilla verhoilla; ei vielä varmistettu pettäneellä aineistolla.

### Added
- The media import sync result stays visible: each track card shows its offset, reference camera and r (or "set by hand"). It is saved in the new project's `.autoraffkat.json`; the FCPXML keeps only clip positions.
- Mediatuonnin synkkatulos jää näkyviin: raitakortti näyttää siirron, vertailukameran ja r:n (tai «annettu käsin»). Tulos tallentuu uuden projektin `.autoraffkat.json`iin; FCPXML säilyttää vain leikkeiden paikat.
- Command palette (Cmd/Ctrl+K, #281): search the existing actions by name, Enter runs the first row, Option/Alt+2…9 the next eight. Names, shortcuts and actions come from the `SHORTCUTS` registry; nothing new is bound outside it.
- Komentopaletti (Cmd/Ctrl+K, #281): hae olemassa olevia toimintoja nimellä, Enter ajaa ensimmäisen rivin ja Option/Alt+2…9 seuraavat kahdeksan. Nimet, pikanäppäimet ja toiminnot tulevat `SHORTCUTS`-rekisteristä.
- Overlay inserts V1 UI (#286, plan #285 step 4b): an Inserts panel lists images and videos placed over the edit, with file, moment, duration, status and remove. The server anchors each insert to the cut (`POST /api/inserts`, `DELETE /api/inserts/{id}`), the export writes them to lane 4 of a multicam FCPXML and the MP4 render draws them. Horizontal export only; a flat XML export warns that inserts are not written.
- Overlay-lisäysten V1-käyttöliittymä (#286, suunnitelma #285 vaihe 4b): Insertit-paneeli listaa leikkauksen päälle asetetut kuvat ja videot (tiedosto, hetki, kesto, tila, poisto). Palvelin ankkuroi insertin leikkaukseen, vienti kirjoittaa ne monikamera-FCPXML:n lane 4:lle ja MP4-renderöinti piirtää ne. Vain vaakavienti; littaan XML-vientiin insertit eivät kirjoitu ja siitä varoitetaan.

## [2026.12.03.2] - 2026-12-03

### Added
- Drop video, audio or an FCPXML on the window: media goes to the media import (any container ffprobe reads, all files at once), a project opens as before, and a file that cannot be resolved is named in a banner (#303).
- Pudota video, ääni tai FCPXML ikkunaan: media menee mediatuontiin (mikä tahansa ffprobe-luettava säiliö, kaikki tiedostot kerralla), projekti avautuu kuten ennen, ja tiedosto jonka polkua ei saada selville mainitaan ilmoituksessa (#303).

### Fixed
- Sync preview (Listen) resolves the bundled ffmpeg instead of a bare `ffmpeg` that the packaged app cannot find (#292).
- Synkkaesikatselu (Kuuntele) käyttää mukana paketoitua ffmpeg:iä sen sijaan että se kutsuisi pelkkää `ffmpeg`-komentoa, jota paketoitu sovellus ei löydä (#292).
- Audio plugins are loaded in a child process: a plugin that crashes while loading no longer takes the app down, instruments are refused with a message, and a project whose saved plugin fails to load clears it instead of crashing on every open (#294).
- Äänilaajennukset ladataan lapsiprosessissa: lataus­vaiheessa kaatuva laajennus ei enää kaada sovellusta, instrumentit hylätään ilmoituksella, ja projekti jonka tallennettu laajennus ei lataudu tyhjentää sen eikä kaadu joka avauksella (#294).
- The plugin menu no longer vanishes while the audio panel refreshes in the background (#296).
- Laajennusvalikko ei enää katoa kun äänipaneeli päivittyy taustalla (#296).
- The reaction measurement bar follows the video job instead of staying at 0 % (#297).
- Reaktiomittauksen palkki seuraa videotyötä eikä jää nollaan (#297).
- A sync row that could not be measured shows the real reason, not just "could not estimate" (#301).
- Synkkarivi jota ei voitu mitata näyttää todellisen syyn eikä pelkkää «ei voitu arvioida» (#301).

## [2026.12.03.1] - 2026-12-03

### Added
- Overlay inserts V1 (#286, plan #285): insert images/video over the edit - pure logic (#287), ffmpeg render (#288), lane 4 clips in the FCPXML (#289), project-file persistence (#290).
- Overlay-lisäysten V1 (#286, suunnitelma #285): kuvien/videon lisääminen leikkauksen päälle - puhdas logiikka (#287), ffmpeg-renderöinti (#288), lane 4 -klipit FCPXML:ssä (#289), tallennus projektitiedostoon (#290).

### Fixed
- A portrait or square wide-panel source is clipped to the panel in the FCPXML instead of overflowing it (#253).
- Pysty- tai neliömäinen lähde leikkautuu laajaan paneeliin FCPXML:ssä sen sijaan että se valuisi yli (#253).

## [2026.11.28.1] - 2026-11-28

### Fixed
- Release version includes the shared DMG detach-device fix (#277). No additional runtime changes in this version bump.
- Julkaisuversio sisältää yhteisen DMG-levykuvan irrotuskorjauksen (#277). Versionosto ei muuta sovelluksen toimintaa.

## [2026.11.27.1] - 2026-11-27

### Changed
- Release version for the already merged large-timeline FCPXML reader speedup (#268). No additional behavior changes in this version bump.
- Julkaisuversio jo yhdistetylle suurten FCPXML-aikajanojen lukunopeuden parannukselle (#268). Versionosto ei muuta toimintaa.

## [2026.11.25.1] - 2026-11-25

### Fixed
- Mac commands require Command, leaving physical Control-E/O to text editing.
  Command-Z and Shift-Command-Z use text history while typing and project
  history elsewhere. Existing Command actions stay assigned.
- Macin komennot vaativat Commandin, joten Control-E/O jäävät tekstikentälle.
  Command-Z ja Shift-Command-Z käyttävät kirjoitettaessa tekstihistoriaa,
  muualla projektihistoriaa. Nykyiset Command-komennot säilyvät.

## [2026.11.20.2] - 2026-11-20

### Added
- Trailer layout: a 1080×608 wide strip above or below a 1080×1312 area for
  your own video, alongside unchanged 50/50. Layout selection, preview and
  FCPXML agree; the browser remembers the choice. Commentary, subtitles and
  audio adjustments remain Final Cut work.
- Trailerin asettelu: 1080×608-laajapaneeli ylös tai alas ja 1080×1312-tila
  omalle videolle, nykyisen 50/50-jaon rinnalle. Selain muistaa valinnan;
  esikatselu ja FCPXML vastaavat sitä. Oma video, tekstitys ja äänen säädöt
  tehdään edelleen Final Cutissa.

### Added
- Package panel: intro, outro and credits files and the music beds are
  chosen with the system file dialog instead of typed paths. The field shows
  the chosen path and cannot be typed into; Choose and Clear sit beside it.
- Package panel: *Generated text* now tells you when Tekstitys is missing
  (a note under the card and a tag on the option) instead of dropping the
  card silently at export.
- Sync panel timeline: the media sync panel draws every audio file as a bar
  against the chosen camera, so the estimated offsets (right = later, left =
  earlier) can be read at a glance, with a status label per file (good,
  check, not estimated, not found, manual) and a scale. Bars follow manual
  offset edits.
- Export for DaVinci Resolve: the export request accepts `dialect: "resolve"`
  and writes a flattened FCPXML 1.9 (assets use `src`, no `media-rep`), which
  Resolve 17 can import. The toolbar has a Final Cut Pro / DaVinci Resolve
  choice, remembered per project. Not verified against a real Resolve.
- Cut on movement: an optional setting that snaps each cut to the nearest
  measured moment of movement in the outgoing angle, so the picture change
  lands inside motion instead of a freeze. Off by default; measured from
  keyframes, cached on disk like the face measurement.
- Media sync search window: automatic mode (starts at ±5 min, expands to
  the full recording when the match is weak) plus manual presets of
  ±5 min, ±30 min, ±2 h and full range.
- Listen-before-import: render a short preview clip from the sync review -
  a 10 s moment where everyone is talking, or a 5 s clip per microphone -
  adjust the offset, listen again, and import when it sounds right.

### Fixed
- Generated text found no Tekstitys on a normal install: the installed app
  only ships `Tekstitys.app/Contents/MacOS/TekstitysCLI`, which is not on
  `PATH`. autoraffkat now looks at `AUTORAFFKAT_TEKSTITYS`, `PATH`, then
  `/Applications` and `~/Applications` (needs a Tekstitys with `render-alpha`).

### Performance
- Sync offset estimation is much faster: scoring is vectorized, so a
  full-range search over two-hour recordings takes about a tenth of a
  second instead of several seconds.

## [2026.11.12.1] - 2026-11-12

### Added
- Job results get a copy-path button for the exported file, with a live-region status for screen readers and a clear message if copying fails.
- Tabs support roving tabindex and arrow-key navigation.

### Packaging
- New DMG welcome window (direction A).

### Performance
- Vectorized run filtering in the shared speechmix masks and reuse of precomputed gates in `duck_envelopes`.

## [2026.11.10.1] - 2026-11-10

### Added
- Audio offset estimation core, raw-media import and sync, and programme in/out marks for autoraffkat.

### Performance
- Vectorized per-block ramps and noise-floor estimation in the shared speechmix chain; bisected envelope lookup.

## [2026.11.5.2] - 2026-11-05

### Packaging
- Fix PyInstaller's Developer ID signing configuration when building from the spec file, then publish the notarized and stapled DMG.

## [2026.11.4.2] - 2026-11-04

### Added
- Add a versioned HTTP API and headless `autoraffkat inspect` and `edit` commands for scripted project inspection, configuration, cut decisions, and FCPXML export, with JSON and progress output. See [AUTORAFFKAT-API.md](../../docs/AUTORAFFKAT-API.md).

### Packaging
- Build a fresh DMG from the latest main line, including the automation API and CLI. The tag-triggered workflow runs the full release tests before publishing.

## [2026.11.4.1] - 2026-11-04

### Packaging
- Build the DMG from the current main line, including the guarded vectorized two-ramp fade fitting in the shared audio packages (PR #172). The tag-triggered workflow runs the full release tests before publishing.

## [2026.11.1.1] - 2026-11-01

### Fixed
- Prevent macOS App Nap from pausing long-running audio processing, video rendering, and measurement jobs. Normal idle sleep remains available when no job is active.

### Packaging
- Build the DMG from the current main line, including the App Nap fix merged in PR #159. The tag-triggered workflow runs the full release tests before publishing.

## [2026.10.28.2] - 2026-10-28

### Added
- Uncapped branching undo for editing settings during the current app session. Earlier branches remain reachable until the session closes; this is not disk history or crash recovery.

### Fixed
- Make the envelope parallelism regression test deterministic.

### Packaging
- Prepare a fresh desktop build containing the merged session-undo changes. Native build and download verification happen after the release tag, not at this version bump.

## [2026.10.28.1] - 2026-10-28

### Changed
- Rebuild the desktop app with the current shared audio libraries, including bounded-window programme mastering and native MLX coverage. Long multi-microphone app exports and optional debleed memory use still need separate measurement.

### Fixed
- Preview/export shot-choice regression coverage is included in this build.

## [2026.10.26.1] - 2026-10-26

### Fixed
- **"Open in Final Cut" and "Show in Finder" only act on files the app wrote.** The server remembers the export (and the MP4 beside it) it wrote and refuses any other path with a message (403). They used to open any existing path a local request named. Opening a source XML is not restricted to a folder, since it can be anywhere.
- **Opening a missing file shows a message, not a key.** The error for a missing XML read `read.file_missing` because the text was never added to the catalogue; it now exists in Finnish and English, and a test fails if code asks for a key the catalogue lacks.

## [2026.10.25.1] - 2026-10-25

### Added
- **Keyboard shortcuts are listed in the app.** A **Shortcuts** button in the header, or `?`, opens a cheat sheet grouped by task (project, preview, help) in the interface language. It is a modal window: focus moves into it, Tab stays inside, `Esc`, `?`, the close button or a click outside close it, and focus returns to where it was. The sheet also lists the preview's mouse gestures (wheel zooms, drag pans, double-click shows the whole programme), which were explained only after you had already zoomed in. `?` does nothing while you type in a field.
- **The key is shown on the control it triggers**: a `<kbd>` hint on Open XML, Export XML and Shortcuts, the same in the button's tooltip, and `aria-keyshortcuts` for screen readers.
- All of it comes from one list in `app.js` (`SHORTCUTS`): the key handler, the hints, the tooltips and the sheet are generated from it, and `tests/test_shortcuts.py` presses every key with every modifier and fails if anything reacts to a key that is not on the list.

### Fixed
- **The shortcut hint says Ctrl outside macOS.** `⌘E` and `⌘O` were written into the buttons for everyone; on Windows the key is `Ctrl+E`. macOS still shows `⌘`. Both keys work on both, as before.
- **A space can be typed into a microphone's name.** The earlier card-level Space handler swallowed it when the name field was inside the card; shortcut handling now stays out of text fields.
- **The header wraps in a narrow window** instead of pushing Render video and Export XML off the right edge (seen at 420 px).
- **After an export the Export XML button keeps its key hint as a hint**; it was put back as plain text (found by reading `setBusy`, not seen on screen).

### Changed
- **Video tracks are shots with coverage, not close/group/wide roles.** Each video track card lists the speakers visible in it (one checkbox per known speaker) and can be marked as the preferred establishing shot (the *context* checkbox). A speaker can be in any number of shots and a shot can show several speakers; microphones still decide who is speaking. The cut picks a shot that covers the active speakers, prefers the one with fewer extra people, keeps the current shot while it still fits, and otherwise takes timeline order. Overlapping speech needs a shot that covers everyone speaking. Context shots are used for the opening and closing shots and as a fallback. Saved settings (format 2) are migrated when loaded: a close-up covers its speaker, a group shot keeps its speakers, a wide covers everyone and is marked as context. Face measurement, reaction shots and vertical framing use only single-speaker, non-context shots (a one-face median would crop the other person out of a multi-person shot); multi-person and context shots use the crowd measurement. This entry was missing from the release it shipped in.
- **The FCPXML reader and the rational time moved to the shared `fcpxml` package** (`packages/fcpxml`), so that kuulas reads a Final Cut export with the same code. What is read is unchanged; the reader's own tests moved with it. autoraffkat keeps what the package cannot know: the translated error text, the frame rate from ffprobe, relinking of missing files and the default name. The app's own subpackage `fcpxml/` is now `finalcut/` (a script run of `__main__.py`, which is how PyInstaller starts the app, would otherwise have put it ahead of the real package on the import path).

### Fixed
- **A file that cannot be opened, a `.fcpxmld` bundle with no `Info.fcpxml` and a time the XML cannot be read as** are now translated read errors instead of a raw `OSError` or `ValueError`. Not run against a real Final Cut export or a packaged build: the PyInstaller spec is unchanged, and `fcpxml` is found through the import graph.

## [2026.10.16.4] - 2026-10-16

### Fixed
- **No more jump cut inside one close-up.** In the shorts style a close-up was split when the speaker resumed after someone else spoke, even though the picture never left that camera, so the viewer saw the same face in two sizes in a row (pp 57, 51:30). Size now changes only when the picture returns to a speaker from another shot.

## [2026.10.16.3] - 2026-10-16

### Fixed
- **The two pictures of a vertical stack are framed on the face.** Each half was a fixed 1080×1080 crop from the middle of the source, shifted 540 px, so a person sitting off-centre lost the edge of their face and the top of the head (pp 57, 2026-10-16). Each half is now a 1080×960 panel framed by the same reframer as the layouts' panels (`layout.stack_panel`): the reaction and the base picture under it are both asked for their face with that frame, the crop and position are written from the window, and the MP4 draws the same numbers (`flatten` keeps the other half as the partner when the panels differ). The whole source height is now visible (it was 960 of 1080 px). Without a source size the old centred square is kept.
- **The rendered MP4 has sound when no microphone has a role.** The FCPXML export switched the unassigned audio track on, but the render built its audio only from microphones and room tone, so the MP4 was silent.

## [2026.10.16.2] - 2026-10-16

### Added
- **A project with no microphone roles keeps the source's audio on.** An audio-only track left unused is enabled in every `<mc-clip>` (`srcEnable="audio"`, as in the source) when no microphone has a role; before, every clip was `srcEnable="video"` and the export had no audio switched on in Final Cut. The export says so in its warnings.
- **The edits you made in the source XML are respected.** When the project holds several `<mc-clip>` parts and the source jumps between two of them (you cut something out), that seam is a forced cut, and the picture on its two sides is never the same camera: after a close-up the first shot past the jump is the wide for `min_shot`, after a wide it is the close-up of whoever speaks. A piece the seam would leave under `min_shot` (pp 57: 0.08 s of a close-up before the jump) is joined to its neighbour instead. Parts that simply continue each other (source time matches within one and a half frames) are not edits. The interface's cut summary says how many source edits were respected. Measured on the real pp 57 project: the seam at 4646.6 s, wide on one side and Nyman on the other, and the written clips end at source 5094.0 and begin at 5189.56, the two sides of the cut.
- **A speaker with a close-up but no microphone is read from the picture.** Lip movement is measured from the close-up (10 frames a second through Apple's Vision, the mouth's change from frame to frame, scaled to the camera's own level) and goes through the same `grid.lane` decision as a microphone, with a threshold measured for it (9 dB over the floor; the close-up's sensitivity setting still moves it). It starts by itself when a speaker has no microphone, runs in the background, is cached on disk, and the edit says it is waiting until it is done. In the interface: a row "Speech from the picture" in the cut settings (only when such a speaker exists) with a switch (`visual_speech`, on by default), the measurement's progress, an error with a retry button, and the header's progress bar while it runs; `POST /api/speech` starts or retries it. Measured with microphones as the truth: on pp 56 (four 2-minute windows) the close-ups told speaking from silence at AUC 0.82 and 0.91 (the wide shot 0.73), pp 55 gave 0.84 and 0.87; with a mixdown saying *when* someone talks, comparing the two close-ups picked *who* on 93 % of frames (127 of 134 stretches over a second). The sync between the video and the audio must be right: a wrong offset gave chance (0.45–0.65). On a whole episode (pp 57, 89 minutes, no per-speaker microphones, two close-ups, 32 minutes of measuring in parallel): the four moments known by ear came out right, the lips said someone speaks on 95 % of the frames where the mixdown did (and on 31 % of the others, where lips move without voice: listening, smiling), and the edit has 887 cuts. Not yet used as a second signal next to a microphone, and the single-mixdown case (voice activity from the mix) is not built. Long placements are decoded in five-minute pieces, so the disk never holds more than a few hundred megabytes of frames, and Vision runs on as many threads as half the machine's cores, at least two (on this 8-core machine four: 63 → 201 frames a second on one close-up; 60 s of picture took 18.5 s, now 13.0 s; the curve flattens at four). Decoding is the limit (5.9× real time, one hardware decoder), so measuring the cameras side by side is no faster than one after another. The tray of unplaced tracks is called **Unassigned** (it was "Unused", which was wrong once an audio track plays on as it is), and says so when it holds an audio track and no microphone has a role.

## [2026.10.13.1] - 2026-10-13

### Fixed
- **The Windows build passes again.** The release builds of 2026.10.11.2 and 2026.10.12.1 failed their Windows tests, so nothing was published. Two macOS-only tests now skip elsewhere, and three vertical tests no longer race the measurement they replace. No change to the app itself.

## [2026.10.12.1] - 2026-10-12

### Fixed
- **A vertical export with a single full-screen picture has no wide at all.** The wide was a 16:9 shot cropped to 9:16, a third of the room and half a person. Overlapping speech, long-take breaks and the opening and closing wide now keep the previous close-up instead. In the layouts, where the wide is shown whole, nothing changes.
- **Stacked reactions are never the wide cropped into a square.** When the same face would have come up twice in a row, the second one was swapped for the wide (26 of 87 stacked reactions in pp 56). With "wide in reactions" off, vertical exports now keep the face.

## [2026.10.11.2] - 2026-10-11

### Fixed
- **A reaction shot could sit across a cut to the same person's own close-up**, and when it ended the picture jumped to a differently framed shot of the same face (pp 56 at 25:33). The export cuts with the measured reaction moments, but the reaction shots were checked against a cut computed without them, so the "never over the speaker's own close-up" and "clear of the cut" rules were tested against cuts that were not the ones written. They are now checked against the exported cut.
- **The panel close-up keeps headroom above the hair.** In a layout the same face fills a much larger part of the frame, and the eyeline taken from the camera's own picture pushed the top of the head past the edge. The numbers are estimated from one screenshot, not measured on several faces.

### Changed
- **The seating sample for panning is cached on disk.** It was taken again every time an episode was opened with panning on and no full video measurement (22.9 s for four files serial). It is its own cache entry and never counts as the full measurement.

## [2026.10.10.1] - 2026-10-10

### Added
- **Vertical layouts: wide on top (or at the bottom) with the speaker's close-up filling the rest.** A new *Layout* row under *Vertical export*: *One picture* (as before), *Wide on top*, *Wide at the bottom*. The wide sits in a 16:9 panel of its own across the full width (1080×608, nothing cropped), the close-up fills the remaining 1080×1312 and is framed on the face. The Final Cut export writes the close-up on the spine and the wide as one connected clip on lane 1 per part; reaction shots go on lane 2 and replace only the close-up panel. The MP4 render draws the same panels (ffmpeg and AVFoundation). The export name carries `widetop` / `widebottom`. Micro-movement is off in these layouts. New `layout.py` holds the panel geometry and its translation to Final Cut's units, so export and render cannot disagree.
- **Automatic layout.** A fourth choice in the *Layout* row: held shots (12 s or more) stay one picture filling the screen, quick exchanges get the wide on top, and a stretch must last 20 s to keep its layout. Reaction shots follow their host: over a held shot they stack as two squares, in an exchange they replace the lower panel. The export splits the spine where the layout changes even when the camera stays the same, and the wide clip on lane 1 covers only the exchanges. The two numbers are taste, not measured (`autolayout.py`); check them on a real episode. The name carries `autolayout`.
- **The reaction stack is drawn in the rendered MP4.** The two squares written by the FCPXML export were missing from the render (`Shot.crop` was set and never read).

### Fixed
- The vertical export with no reaction list crashed in the stack planner (`reactions=None`).
- `adjust-crop` is written before `adjust-conform` and `adjust-transform`, the DTD's order, in the reaction stack. **Written from memory of the DTD, not checked against Final Cut's own file**; the layouts follow the same order.

### Not yet checked
- The AVFoundation drawing of panels and the stack has not been run (developed on Linux).
- The crop unit (percent of width left and right, of height top and bottom) and that Final Cut scales a cropped clip around the uncropped clip's centre are assumptions until a layout export has been imported into Final Cut.

## [2026.10.8.2] - 2026-10-08

### Changed
- The processing log says how many microphones are processed at a time and why, and two at a time needs less free memory than before (speechmix 2026.10.8.4).

## [2026.10.8.1] - 2026-10-08

### Changed
- **Audio processing works on two microphones at once when the Mac has the memory for it** (shared pipeline, speechmix 2026.10.8.1): about 1.6× faster on a two-mic episode, same files out. The progress bar counts both. Camera audio is extracted before the run starts. dxRevive still processes one file at a time.
- Shared pipeline memory work: the chain's peak per microphone roughly halved, de-bleed's dropped from 6× to under 4× the track size, and the chain is 3.4× faster than on 2026-10-07 morning (see speechmix's CHANGELOG).

## [2026.10.12.1] - 2026-10-12

### Added
- **`--verbose` / `-v`** prints the steps inside each long audio stage with their durations (e.g. under "dynamics": de-esser, multiband, limiter, PSR guard; under "plugin": each parallel piece). Off by default.

### Fixed
- **Episodes whose mics differ in length were not mastered** (no lift to the target loudness, no shared peak ceiling), and the log said "masterointi: 0.0 LUFS". Mics recorded on different devices are now summed where they overlap on the timeline. A single-mic episode is mastered too, and if mastering cannot run, the panel says so.

### Changed
- **Faster video measurement on a Mac:** keyframes for face measurement are decoded by the hardware video decoder (VideoToolbox). Measured on test footage: 1080p H.264 3× faster, 4K HEVC 7× faster, with 5–20× less CPU. The frames are bit-identical, so cached measurements stay valid.
- **Audio envelopes are computed in parallel** ("Computing envelopes"): each file is its own decode, and a multicam episode's 6–10 files were done one at a time on one core.

### Changed
- **The exported project's name in Final Cut starts with the episode it came from:** `pp 56 baseline · Rough cut · broadcast · 7.10. 12:23` instead of `Rough cut · broadcast · 7.10. 12:23`, so cuts of different episodes can be told apart in the browser.

### Changed
- **The audio processing pipeline now lives in the shared `speechmix` library** (`speechmix.stems`): per-file processing, the programme ceiling, mastering and the programme trim. Nothing changes for the user; automixer now uses the same code.

### Added
- **Vertical wides and group shots follow the speaker** (`seats.py`, `reframe.py`, `video/measure.py`): wide and group-shot cameras are measured for every face (their own cache), each face is matched to a microphone by mouth movement — per file, so a camera with two people in one part and one in the next works — and in the vertical export those shots are split where the speaker changes and each piece framed on that speaker. The camera card shows who sits where, left to right; clicking a name moves it left and that order overrides the measurement.

### Fixed
- **Short vertical close-ups were left centred, cutting faces in half** (`reframe.py`): a shot needed three measured frames of its own, so under ~3 s it got no framing — 252 of 594 clips on the real episode, 30–100 % of the face outside the crop. The position comes from the camera's steady track; the shot's own frames no longer gate it. Reaction shots had the same problem. A shot whose own median face box would still cross the edge (a whole-shot lean) moves just enough to keep it.
- **Micro-movement keyframes were written from 0, not from the clip's start** (`fcpxml/write.py`): on a multicam clip both keyframes landed before the clip began and the push did nothing. They now use the host's local time base like the volume and pan keyframes (not yet confirmed by an import).
- **Reaction shots in a vertical export** were letterboxed 16:9 bands over the picture; they now get Fill and the listener's framing. A crowd shot with nobody talking frames the most prominent person instead of the gap between two, and a neighbour at the crop edge is pushed fully out or in.

### Changed
- **Renders on the GPU on macOS** (`render_av.py`): AVFoundation decodes, transforms and encodes the picture like Final Cut — a fifth of the CPU of the ffmpeg path — in two halves in parallel for the machine's two hardware encoders (~16× real time on an M1 Max). ffmpeg remains the fallback and the Windows path; the terminal log names the backend.
- **Shorts punch-ins on speaker changes** (`movement.py`): no longer on loud onsets after a pause — a whole-episode transcript showed no cheap acoustic cue separates sentence starts from mid-sentence pauses. A close-up punches in where the speaker resumes after someone else spoke, and each return to a speaker alternates base and punch.
- **Renders crop first, then scale** (`render.py`): a shot's region is cut from the source and only that is scaled, instead of scaling the whole picture to ~3,750×2,100 and cropping. A whole-episode render had run at about realtime; a 60 s shot now takes ~5 s and ~9 s of CPU, zoom or not.

### Added
- **Hardware encoding and Stop buttons** (`render.py`, `server/app.py`): renders use Apple's VideoToolbox encoder when a one-frame trial succeeds (software fallback disabled, so it really is the hardware), otherwise x264; the render status names the encoder. Rendering and audio processing each get a Stop button: a stopped render kills its ffmpegs and leaves no file, stopped processing keeps the files already finished.
- **Render video** (`render.py`, `server/app.py`): exports and renders an MP4 beside the XML without Final Cut — cuts, Fill framing, micro-movement, reaction shots, processed audio with ducking, pan and room tone. The writer hands over the shot list it writes into the XML, so the render decides nothing of its own.
- **Shorts movement style** (`movement.py`, `reframe.py`): an option next to the calm style. Long close-ups are cut into same-camera pieces at loud sentence starts, alternating a base framing — off-axis, with room toward where the speaker looks — and a centred 112 % punch-in; a push only while the same speaker goes on. Export names carry `shorts`.

### Changed
- **Static zooms are planned into the framing** (`fcpxml/write.py`, `reframe.py`): Final Cut scales about the frame centre, so a punch or calm framing multiplied onto a 100 % position slid off-centre faces sideways. Calm-style positions move by a few px.
- **Stronger micro-movement, gentler face matching** (`movement.py`, `reframe.py`): pushes are 4–8 % (were 2–5 %, too slow to notice) within 100–110 %; the face-matching zoom is capped at 110 % (was 125 %, which with the movement on top made 130 % shots). A short shot after a big zoom may sit slightly above its 104 % ceiling rather than jump more than 3 %.
- **Steady vertical framing** (`reframe.py`): a camera keeps one position until the face stays elsewhere for 30 s (more than 0.04 of the width); fidgeting never reframes, and cutting back to the same camera lands on exactly the same frame.
- **Crowd shots are sampled every ~5 s for faces** (`video/measure.py`): face detection on wide and group-shot cameras runs on every 5th keyframe, a fifth of the time; close-ups keep every keyframe for reaction shots.
- **The Vertical panel has its own measure button** and describes the current behaviour.
- **Vertical export uses Spatial Conform «Fill»** (`fcpxml/write.py`, `reframe.py`): every picture gets `adjust-conform type="fill"`, as in Final Cut's own vertical template, and the framing transform is relative to the filled size. Close-ups are evened out per camera — the biggest face stays at 100 %, the others zoom to match (at most 125 %) and a zoomed face is moved to the unzoomed one's height — so shot and reverse shot match. Wides and group shots stay centred in the fill instead of letterboxed.

### Fixed
- **The vertical framing centred on the middle of the frame, not the face** (`reframe.py`): it read `cx`, which is the landmarks' average inside the face's own box (~0.5 wherever the face is). It now reads the face box.
- **pywebview deprecation warning on every file dialog** (`gui.py`, also podcast-magic): `OPEN_DIALOG` → `FileDialog.OPEN`, floor raised to pywebview 6.0 in both apps.

## [autoraffkat-v2026.9.25.2] - 2026-09-25

The `2026.9.25.1` tag built on macOS but not on Windows, so it was never published; this is the same release with the Windows build fixed. It is also the first published release since `2026.9.11.4`.

### Fixed
- **Windows build** (`tests/test_pick.py`): the zenity picker test faked Linux on a Windows runner and expected a POSIX path, which Windows path handling turns into `D:\home\…`. It failed every Windows build from 11 September on.
- **Video measurement no longer looks stuck through faceless stretches** (`video/measure.py`): progress was reported only on frames where a face was found, so a stretch where the speaker turned away froze the bar. Each file now also logs to the terminal — start, keyframes extracted, faces found, time taken — where before the measurement said nothing at all.
- **The cut follows the new speaker sooner** (`decide.py`), from listening to pp 55:
  - Bleed is not speech: a microphone more than 12 dB below the loudest active one does not count as talking (`BLEED_DB`). Bleed measured 17–23 dB down, real overlap ±5 dB. It had kept the outgoing speaker "talking" (0:06 and 9:49 cut 0.7–0.8 s late) and made overlaps that were not there.
  - Confirmation measures a turn, not one burst: pauses under 0.3 s within a speaker's speech are part of the turn, and a turn under 0.8 s is a backchannel (`TURN_GAP`, `TURN_MIN`). A 0.4 s "joo" at 13:08 no longer takes the picture.
  - The opening wide is at least the programme's minimum shot; it had been 0.52 s.
  - A long-take break that would run into the next turn change is not made.
  - pp 55: median delay after a turn change 1.06 → 0.68 s, 708 → 524 shots.
- **A mic missing from one multicam part no longer cuts the programme short** (`analysis.py`): the programme was bounded to where *every* mic exists, so a timeline of parts with 2, 3 and 2 mics exported only the middle part, with no warning. Mics now bound it together — a mic absent from a part means that speaker is silent there.

- **Synced multicams** (`fcpxml/read.py`, `fcpxml/write.py`): a multicam built from camera + mic sync clips (Final Cut's usual workflow) is read as a camera track and a mic track per angle instead of one glued track. Mics are grouped across parts by file name (`Tomi_001`/`Tomi_002` → `Tomi`), so an angle that carries a different mic in each part and a mic that sits in two angles both work. The export plays the on-screen camera's mic from its own angle (`srcEnable="all"`), every mic exactly once, and stamps roles on the mic's clip only, so the camera's own audio stays muted.
- **A group shot takes its mics directly** (`server/static/app.js`): drop a camera on *+ group shot* and the microphones of the people in it on its row — two mics on one camera is a two-shot. Each mic card carries its speaker's name. Before, a speaker without a close-up could not be put in a group shot at all unless they already had a row somewhere.
- **New tracks are guessed even when the episode has settings** (`server/app.py`): roles were guessed only on an episode's first open, so tracks whose keys changed (synced angles now split into camera + mic) all landed in *Unused*.
- **Several mics synced into one angle** (`fcpxml/write.py`): all of them play, from one `mc-source`; before, the on-screen angle kept one and the off-screen angle was written twice. A mic also present in another angle is explicitly off there.
- **More part counters** (`fcpxml/read.py`): mics group across parts as `Tomi 1`/`Tomi 2`, `Vieras-A`/`-B` and `ZOOM0001_Tr2`/`ZOOM0002_Tr2`, not only `Tomi_001`/`Tomi_002`. Ambiguous patterns are left apart rather than guessed.

### Added
- **Group shots** (`model.py`, `analysis.py`, `decide.py`, `preview.py`, `server/static/app.js`):
  - A camera can cover any set of speakers, not just one (close-up) or all (wide). Group shots sit on their own row in the patch bay; who is in the shot is chosen per card.
  - A speaker without a close-up is shown in the tightest group shot they are in instead of the wide. Overlapping speech under the wide rule goes to the tightest shot that shows everyone talking.
  - Group shots are letterboxed in vertical export and never cropped to a face, even when an old close-up measurement exists for that camera.

## [autoraffkat-v2026.9.11.5] - 2026-09-11

### Added
- **Proactive Audio De-bleed and Program Trim Preview** (`audio/mix.py`, `server/app.py`, `server/static/app.js`):
  - Fast background estimation of cross-mic bleed without running the heavy VST3 restoration plug-in. Evaluates the leakage FIR filter path across solo speech segments and reports expected dB reduction and speech preservation (`kept`) directly in the audio panel.
  - Displays instant warning if solo speech is insufficient (`< 20 s`) or if subtraction would eat own speech, before the user initiates mixing.
  - Background calculation of overall program loudness trim (`program_trim`) across overlapping speech passages.
  - Background pre-extraction of room track audio (`ensure_readable`) when assigned to a video container (MP4/MOV).
  - Subprocess calls to `ffmpeg` and `ffprobe` in `mix.py` include `-nostdin` and `stdin=subprocess.DEVNULL` to prevent terminal background signal suspension (`SIGTTIN`).
- **Automatic Background Reaction Measurement** (`server/app.py`):
  - When reaction shots are enabled (`reactions: true`), video face measurement automatically starts in the background once seating detection completes.

## [autoraffkat-v2026.9.11.4] - 2026-09-11

### Added
- **Audio Processing Progress Bar in Web UI** (`server/static/app.js`, `style.css`):
  - Displays real-time percentage progress bar and stage tooltip (`debleed`, `plugin`, `cleanup`, `duck`, `write`, `ceiling`) with time remaining (ETA) during audio processing.
  - Initial envelope and turn computation also displays real-time progress bar.

### Changed
- **Single-Pass Video Keyframe Extraction** (`video/measure.py`):
  - Combined keyframe timestamp probing and image extraction into a single `ffmpeg ... -vf showinfo` pass, cutting disk I/O and processing time by ~50% for large video files.
  - Hardened all subprocess calls with `stdin=subprocess.DEVNULL` and `-nostdin`.
  - Upgraded `AppState.lock` to reentrant `threading.RLock` and made video measurement initiation atomic.

## [autoraffkat-v2026.9.11.3] - 2026-09-11

### Fixed
- **Video-Only Spine Cuts Written as `<video>`** (`fcpxml/write.py`): in spine cuts where the camera has no attached audio role, write cuts directly as `<video>` tags instead of `<asset-clip>` to prevent Final Cut Pro from activating embedded camera audio.

## [autoraffkat-v2026.9.11.2] - 2026-09-11

### Fixed
- **Camera Video Assets on the Spine No Longer Carry Embedded Audio** (`fcpxml/write.py`, `fcpxml/read.py`): Final Cut Pro's `<asset-clip>` does not honor `srcEnable="video"` to suppress audio if the underlying `<asset>` specifies `hasAudio="1"`. FCP imports the embedded audio components and plays them under the picture. In flat exports, video assets on the spine that are not microphone tracks are now written as video-only assets (`_video_only`, omitting `hasAudio="1"`). In `read.py`, media items that appear on the timeline only as `<video>` elements (such as detached camera video clips) are now accurately inferred as `has_audio=False`.

## [autoraffkat-v2026.9.11.1] - 2026-09-11

### Fixed
- **Detached and Muted Camera Audio in `<sync-clip>` is Ignored** (`fcpxml/read.py`): when camera audio is detached in Final Cut Pro and deactivated, FCP retains the original embedded audio component inside the clip or gap but marks it inactive with `<sync-source><audio-role-source role="…" active="0"/></sync-source>`. The reader previously ignored `sync-source` elements, collecting the deactivated camera audio as an active timeline track and displacing dedicated mic tracks. Deactivated roles are now collected during tree traversal, role matching applies downward in the role hierarchy (e.g. muting `dialogue` mutes `dialogue.dialogue-1`, but muting a specific sub-role does not mute sibling or parent roles), and muted leaves are skipped.

## [autoraffkat-v2026.8.31.1] - 2026-08-31

### Fixed
- **The file picker dialog comes to the front** (`pick.py`): the native `choose file`/`choose folder` dialog opened behind every window — a plain Python process gets no foreground activation — and the app looked hung for up to 300 s. The same failure class and the same measured fix as the plug-in editor: activation policy regular, activate, and a second activation one second later once the dialog exists. Nothing else about picking changed; `--pick`, cancel handling and return values are untouched.

## [autoraffkat-v2026.8.30.3] - 2026-08-30

### Added
- **Vertical Export with Measured Reframing** (`reframe.py`): a toggle, off by default, that writes the project as 1080×1920 with a per-shot reframe on every measured close-up — importing into Final Cut becomes the final step, and the Smart Conform round-trip disappears.
  - **The framing is a measurement, not a guess.** Face centre-x is already measured per keyframe per file by the reaction layer's Vision pass; the reframe takes the median over the shot's own rows (≥ 3 samples, else nothing). The picture fills the height and the face lands on the centreline; the horizontal offset is clamped so the crop window never leaves the content.
  - **`pos_y` is always zero — geometry, not restraint.** After filling the height the displayed content *is* the project height, so any vertical offset would reveal an edge. Reframing is horizontal only; drift correction does not exist until someone measures how often the head leaves the window.
  - **Units from Apple's FCPXML «Animation» doc**: position in percent of project height on both axes, scale as a fraction of the fitted baseline (3.1605 for 16:9 into 9:16). Verified against Final Cut's own v1.10 DTD; the derivation is flagged for verification at the first real import.
  - **Composes with micro-movement.** Final Cut has one `adjust-transform` per clip, so reframe is the static scale+position baseline and movement multiplies into the scale keyframes; a test holds the product.
  - **Wides and unmeasured clips letterbox — never a guess** — and the export warns in two distinct cases: nothing measured (press «Measure video»), or measured but nothing qualified. The toggle starts the scan itself when no tables exist (the panning rule).
  - **The sequence-format search now enforces requested dimensions**, not just frame rate — matching by rate alone silently handed a 16:9 format to a vertical project. Export name carries `vertical`; note and `<metadata>` record the setting.

## [autoraffkat-v2026.8.30.2] - 2026-08-30

### Added
- **Micro-movement for Vertical Exports** (`movement.py`): a toggle, off by default, that plans a subtle deterministic scale treatment over the spine — perceived as camera variation, never seen as zoom.
  - **Scale only.** 100–106 % total, short cuts (< 3 s) static, longer clips get a slow 2–5 % push/pull (2–3 % for medium shots). Position is never written: Smart Conform's reframing stays authoritative, and in a 9:16 crop a horizontal nudge pushes the speaker off centre.
  - **Not metronomic.** Adjacent clips stay within a 3-point scale jump, identical framing never repeats more than twice, and push/pull alternation is drawn, not cycled. Same seed, same plan — a re-export reproduces the file; a new seed is a new cut.
  - **On the angle, not the clip.** The transform lives on the video `mc-source`, because the DTD gives `mc-clip` no `adjust-transform` — on the clip it would kill the whole import, the `tcFormat` failure again. Keyframe form is Apple's own example: x-y fraction pairs, clip-local times, DTD-default `curve="smooth"` for the easing.
  - **Identity writes nothing.** Wides and 1.00-scale clips get no element, and the switch off produces byte-for-byte the file the tool produced before. Validated against Final Cut's own v1.10 DTD with movement on, flat and multicam.
  - Wides carry their label («Laaja») as a keyword, which is how a batch of wide shots is selected in the Final Cut index — and the movement planner leaves them still. The export name carries `move` (e.g. «jakso-cut broadcast move») so the two flavours of the same cut stay apart in the browser; the note and `<metadata>` record the setting.

## [autoraffkat-v2026.8.28.2] - 2026-08-28

### Added
- **The Programme Always Opens and Closes on the Wide Shot**: `decide._bookend_wide`, run last. The first shot establishes the room and who is in it; a programme opening on a close-up drops the viewer into a face without the space, and one ending on a close-up leaves them hanging.
  - **Not a setting.** Removing it in Final Cut is one cut, which is precisely the reason it is not an option: flipping a default costs one drag, once, while an option costs every user a decision. Same reasoning as panning having no amount slider.
  - The length is the programme's own `min_shot`, not a constant of its own — a separate number would drift against the rhythm presets, where 1.4 s and 4.5 s mean different shots. A shot too short to split into two legal ones becomes wide whole, and a programme with no room for three shots is honestly all wide.
  - It does **not** override `wide_every = 0`. That switch means "never break a long take to the wide", which is a different rule; the tests now read the middle of the cut (`middle()`) so every other rule is measured without the bookends in the way.
  - The reaction layer cannot undo it, and that turns out to be load-bearing rather than lucky: reaction shots go on a positive lane, over the picture, so they could have covered the opening frames — except `fits` already demands `min_shot` of margin at both edges of the host shot, and a bookend is exactly `min_shot` long. There is now a test saying so, because shrinking that margin would switch off a different feature in silence.

## [autoraffkat-v2026.8.28.1] - 2026-08-28 (ei julkaistu)

Note the tag: **`autoraffkat-v2026.8.28.1`**, not `v2026.8.28.1`. Three apps
share one tag space in the `podcast` monorepo, so the release workflow keys off
`autoraffkat-v*`; a bare `v*` tag matches nothing, builds nothing, and looks
perfectly fine while doing it. Earlier headings in this file say `v26.08.27.113`
and match no tag that was ever pushed — from here they carry the real tag name.

### Fixed
- **The Version Was in Three Places and All Three Disagreed**: `pyproject.toml` said 2026.8.27.113, `__init__.py` said 2026.8.26.95, and `autoraffkat.spec`'s `CFBundleVersion` said 2026.8.22.49.
  - `__init__.py`'s value is written into **every export** as `fi.autoraffkat.version`, so every FCPXML produced since 2026.8.26.95 claimed to be made by a version that did not make it. "Which version wrote this" is the first question when an export behaves oddly, and the answer had been wrong all along.
  - `CFBundleVersion` is what macOS reads to decide whether to offer an update; it was 64 releases behind.
  - Now set by `scripts/bump_version.py` and guarded by `tests/test_workspace_agrees.py`, both of which arrived from the other direction while this branch was in flight. This branch's own per-app `test_version.py` was deleted rather than kept beside them: two guards on one fact is how they end up disagreeing about it.
- **The Grid Step Existed Twice Inside `speechmix`**: `grid.HOP_SEC = 0.020` and `masks.HOP = 0.02` were two independent declarations of the same number. Equal today, and nothing would say so if they were not equal tomorrow — the envelope would be computed on one step and the decision read on another, moving the cuts further the longer the timeline runs. That is the drift this package exists to end, reproduced inside the package. `grid` owns it; `masks.HOP` is now the same object, and the test says `is`, not `==`.

### Changed
- **`rms.py` and `binaries.py` Moved Into `speechmix`**: the last two autoraffkat-specific pieces of the chain — the ffmpeg + RMS envelope decode, and locating ffmpeg. Named `rms`, not `envelope`, because `envelopes.py` already exists and means something else entirely; two module names one letter apart with nothing in common is a trap.
  - The ffmpeg search got **no host hook**. autoraffkat's and podcast-magic's copies looked in the same three places in the same order — both are PyInstaller apps — so it was one piece of code in two copies, not two cases, and automixer has no ffmpeg at all.
  - The envelope cache's **directory** is now a parameter defaulting to `None`, meaning compute and store nothing. A library that picks a path in the user's home writes uninvited. The path itself is unchanged, so warm caches survive.
- **`closed_ranges` and `speech_blocks` Take a `Track`**: they had moved into `speechmix.envelopes` but still read `item.placements` and `item.asset_start` directly, so the code had crossed the seam without the seam being cut — and `timeline.Track` was a protocol nothing imported. The conversion is now `mix.track_of`, the one place in the app that knows both models, and `Fraction` becomes float there and only there.
  - Measured before touching it: **the sign of that mapping could be inverted and all 295 autoraffkat tests passed**; dropping `asset_start` or using only the first placement passed all 295 *and* all 94 package tests. The fixtures have identity geometry — one placement, zero `asset_start` — and zero is the same either way round.
  - `test_shared_pipeline` measured this with `is`, which was right while the app merely re-exported the function. It now checks that the app's version returns exactly what the library's does, and that `asset_start` appears in `mix.py`'s AST only inside `track_of` — read from the source on purpose, because a copy of that formula does not fail when you run it. It works, and produces a file of the right length in the wrong place.

### Added
- **`duck_gain` in the Library**: autoraffkat's `_envelope_block`, the second emission of `duck_envelopes`. The same curve goes either to Final Cut keyframes or into samples, and the two must agree or the export and the programme ceiling are not hearing the same thing.
- **The Ducking Curve Is Timeline Time, and Tested As Such**: `program_start` could be dropped entirely and every test passed. It shifts every duck by the grid's start, which is zero in the fixtures and is not zero in a real episode.
- **A Message the Catalogue Lacks Falls Back to the Library's English**: `i18n.t` returns an unknown key unchanged, which is right for this app's own messages. It is wrong for `speechmix`'s, which moves weekly and gains keys before the catalogue gains rows; the user would have read `envelope.source_missing` off the screen.

## [v26.08.27.113] - 2026-08-27

### Fixed
- **A Microphone From Another Part Was Offered as a Leakage Source**: in a multicam the parts are consecutive, so "wancke b" is never on screen at the same moment as "nyman a". It was still handed to the de-bleeder, `_aligned` returned nothing but zeros, and the log said `vuotopolkua ei saatu ratkaistua` about a pairing that was never possible.
  - The export was never wrong — the real partner is processed separately — but the same file appeared to both succeed and fail in the log, and that noise hid the genuine failure on the long parts for most of a day. An error message you cannot believe is worse than no message.
  - No fingerprint bump: the spurious partner was a no-op, so no processed file changes.

## [v26.08.27.112] - 2026-08-27

### Added
- **Strict Linting, and It Immediately Found Dead Code**: ruff with a broad `select` (pyflakes, bugbear, comprehensions, simplify, return, unused arguments, perf, numpy), run in CI **before** the tests. The rationale is this project's failure mode: an undefined name or an unused argument does not crash anything — it leaves some stage quietly doing nothing, which is exactly the bug class that keeps costing time here.
  - It found two dead locals (`asset_ids` in the writer, left over from the `asset-clip` reaction structure; `roles` in `run_mix`, which the worker child resolves itself), and four dead parameters left by today's changes — `masks` in `_run_one`/`_run_todo` after ducking moved to envelopes, three arguments to `_reaction_clips` after the nested `mc-clip` rewrite, and `settings` in `program_ceiling` and `_debleed`.
  - `zip()` now carries `strict=True` wherever the lengths must match. A silent length mismatch pairing the wrong items is the same family as the frames-and-timestamps rule in the video layer.
  - Rules that genuinely do not fit carry a written reason in `ignore`: Finnish typography is deliberate (`RUF001-003`), `int(round(x))` is not redundant on numpy scalars (`RUF046`), and a filtered nested loop reads better than a nested comprehension in a codebase where the explanation sits between the lines (`PERF401`).

## [v26.08.27.111] - 2026-08-27

### Fixed
- **De-bleeding Silently Gave Up on Long Parts of an Episode**: `debleed.path` needs 2048 lags and was slicing them out of a full `2n-1` correlation. A 64-minute microphone is 184 M samples, so that correlation is 368 M floats whose FFT rounds up to the next fast length — gigabytes. Twenty-minute files survived, 64-minute ones did not, and the "no path" guard turned the failure into a reason string rather than an error. It read as "this material is harder", not as a bug.
  - `_lags` accumulates the same sums blockwise — **identical to 1e-16 relative**, 36 s for the whole file. Both directions now solve: **−4.12 dB and −3.77 dB**, own speech kept at 0.9998.
  - Third instance of this mistake here, after `np.correlate(..., "full")` in the shift measurement and `keyframe_times` reading every packet to pick 24 frames. When a computation ends in a slice, check what it computed to get there.
  - The block's tail is zero-padded, not shortened: a shortened window makes `correlate(..., "valid")` return one value, so only lag zero is filled and the filter is a single number rather than a path. That hits the final block of every run and looks like it worked. Both behaviours now have tests.
  - `FINGERPRINT_VERSION` 7 → 8.

## [v26.08.27.110] - 2026-08-27

### Fixed
- **Panning Inherited From Settings Never Measured Anything**: the switch starts the sampling only when it changes from off to on, so a project that loaded with panning already enabled would export zero panning and say nothing about it. Loading now starts the sampling itself, once the grid exists.

## [v26.08.27.109] - 2026-08-27

### Added
- **A Level Rider Before the Compressors**, the stage every hand-made mix starts with and this chain lacked. It removes the speaker's own slow variation so the compressors only catch what is left. Measured on ten minutes of real speech: own-speech level spread **6.72 → 6.44 dB** and **6.46 → 5.67 dB**, separation and noise floor unchanged.
  - **It cannot decide "speech" from the signal.** On a two-microphone recording half of what is loud on a track is the other person: the level heuristic called 74 % of Nyman's blocks speech when 53 % were his own, agreeing only 38 % of the time. It lifted the leakage — noise floor up 3.5 dB, level spread *worse* at 2.88 → 3.37 dB. The mask now comes from the grid, and without a mask `ride` returns the audio untouched rather than guessing.
  - **The gain returns to unity outside its own speaker's speech rather than holding.** Holding is right for a one-microphone rider; here the pause is the other person talking, and a held boost lands on their leakage — separation fell 19.1 → 14.8 dB. Returning to zero keeps it at 18.7.
  - Honest note on the premise: the compressor does not cost separation either (19.1 → 19.0), so the rider is not the answer to leakage. De-bleeding still is.
  - `FINGERPRINT_VERSION` 6 → 7.

## [v26.08.27.108] - 2026-08-27

### Changed
- **The Processing Button Moved to the Header, Beside Export**: it is an action, not an audio setting — the panel decides what processing does, the header decides whether to do it, the same split as between the cut panel and Export.
  - The real reason is the state it carries: the button says how many files were made with different settings, and that is what you need at the moment you press Export. At the bottom of the audio panel, in the right-hand rail below the fold, it was invisible exactly when it mattered — and an export that used raw audio looks successful until somebody listens.
  - The stale count now sits on the button itself, since the panel's explanatory note is no longer next to it.

## [v26.08.27.107] - 2026-08-27

### Added
- **Panning No Longer Waits for the Reaction Measurement**: the two features ask different questions at different prices. Reactions look for *moments*, so every keyframe is a candidate and the decode is minutes; seating decides one sign per speaker. Measured, **five random frames got the sign right 400 times out of 400**. `measure.sample_file` takes 24 frames spread across the file — far more than needed, on purpose, since some frames have no face in them.
- **Both Switches Start Their Own Scan**: turning panning on samples the picture; turning reaction shots on starts the full measurement. A feature that silently requires another feature's button to have been pressed is a feature that looks broken. The buttons stay, because a minutes-long run is something you may want to repeat deliberately.

### Fixed
- **`keyframe_times` Was the Entire Cost of the Light Scan**: it reads every packet in the file with ffprobe, which on a 20-minute clip takes longer than the frame extraction it was meant to serve — the first version of the light scan timed out at five minutes doing nothing else. The sample needs no timestamps: `-ss` finds the nearest keyframe itself, and a seating position is not tied to a moment. `measure.duration` reads one header field instead: **over 300 s → 22.9 s serial**, and four files in parallel after that.
  - `SIDE_MIN_FRAMES` drops from 100 to 5, which is what makes the light sample usable at all. A hundred would have forced the full decode back.

## [v26.08.27.106] - 2026-08-27

### Changed
- **Panning Is On or Off; the Amount Is No Longer Adjustable**: "how much panning" is a question the user has no answer to — it is exactly the number this tool exists to decide, and a slider hands the responsibility back. The width lives in `staging.PAN_WIDTH`, where it can be measured and argued about. The per-track slider, the width slider, the `pan` track setting, the `pan_width` global and the "Set from picture" button are all gone; a test fails if a pan amount reappears in `Globals` or `TrackConfig`.
  - The panel now shows **where the speakers were placed** — left, centre, right — and shows it whether the switch is on or off. Panning that is the wrong way round sounds perfectly fine until you compare it with the picture, so the placement has to be checkable without exporting first.

## [v26.08.27.105] - 2026-08-27

### Changed
- **The Pan Slider Moved onto the Microphone Card**, beside sensitivity and gain, where a track's own knobs already live. It shows only while panning is on — otherwise it would be a control that does nothing.
  - The pan is now a **track setting**, not a calculation. Deriving it from the measurement at every export would mean the slider showed a number the export did not use, which is this project's recurring failure in a new hat. "Set from picture" fills every microphone's pan from the measured seating once; after that it is an ordinary value that survives saving.
  - A button rather than automatic: a value that changed itself whenever the video was re-measured would silently discard whatever had been dragged by hand.

## [v26.08.27.104] - 2026-08-27

### Changed
- **Ducking Is Now an Envelope in the Export, Not a Burn Into the File**: it is a level decision, and level decisions belong where the editor can still reach them. Baked in it was the one setting in the whole chain that could not be changed without a minutes-long run — "3 dB too deep" meant reprocessing every microphone. It is now written as Final Cut's own per-angle `<adjust-volume>` keyframes: on this episode 1164 and 3120 points at −9 dB, and one drag to change.
  - `mix.duck_envelopes` reproduces the shape `chain.apply_duck` burnt, point for point — fades **inside** the range, asymmetric, interpolated in decibels — because the result must not depend on which way it was made.
  - **The duck settings left `FINGERPRINT_FIELDS`.** Changing the depth no longer makes a single file stale: export again, don't process. A test asserts they stay out.
  - **`program_ceiling` now applies the envelope while it sums**, because the stems on disk are no longer what Final Cut plays — 8 and 30 minutes of attenuation are missing from them, and a ceiling computed without it limits a programme that does not exist.
  - A shot the envelope does not touch gets no `<adjust-volume>` at all; a shot it crosses gets a keyframe on its edge carrying the value there, or Final Cut would restart the attenuation from zero at every cut.
  - Ducking on with no envelope written is now an export warning, not a silence.
  - `FINGERPRINT_VERSION` 5 → 6.

## [v26.08.27.103] - 2026-08-27

### Added
- **Subtle Panning, Placed From the Picture**: each speaker's microphone is panned to where they actually sit, using the seating order `staging.py` measures from the Vision data. It is written as Final Cut's own per-angle `<adjust-panner>` inside `<audio-role-source>` — **the audio files are not touched**, so the whole thing stays editable in Final Cut afterwards. Off by default; the width is adjustable and starts at 6 %.
  - Per **angle**, not per clip. A panner on the `mc-clip` moves every angle together — that is turning the desk, not panning, and both speakers land in the same place. Settled by having Final Cut write one rather than by reading the DTD, which permits both and predicts neither.
  - Three literals came out of that reference file and none were guessable: the mode is the string `"1 (Stereo Left/Right)"`, volume values carry their unit (`"-27dB"`), and `<keyframe time=…>` is in the host's local time base, not timeline time.
  - A zero pan writes nothing at all, so an unmeasured episode produces byte-for-byte the same file as before the feature existed. A test asserts it.

## [v26.08.27.102] - 2026-08-27

### Added
- **Where People Sit, Measured From the Picture**: `staging.py` reads the seating order out of the Vision measurements the reaction layer already caches — no new decoding, and fast enough for the settings loop. The measure is `turn`, and **its sign is the opposite of the obvious guess**: people sitting opposite each other look at each other, so the one on the left looks right and reads positive. Measured on a real episode: left-hand speaker +0.46, right-hand −0.28, the same in both parts, confirmed by extracting frames and looking at them.
  - Framing (`cx`) is useless for this — both speakers sat in the right half of their own close-up (+0.51, +0.60), which describes the camera operator, not the room.
  - Pan positions spread evenly by *order*, not in proportion to the angle: the angle gives the ordering reliably and the distance not at all. Three speakers are left, centre, right.
  - The spread is deliberately tiny — ±3 for two speakers, ±6 at the widest. Above five speakers nothing is panned at all.

### Fixed
- **A Microphone Is Always Mono Out**: a stereo source used to stay stereo through the chain, which breaks three things without saying so — de-bleeding reads only the first channel, the programme ceiling sums stems of differing channel counts by broadcasting them, and panning is a mono-source idea. `mono` is in the fingerprint, so anything previously processed as stereo counts as stale.

## [v26.08.27.101] - 2026-08-27

### Fixed
- **The Ceiling Was Guaranteed Per Stem, But Final Cut Plays the Sum**: two microphones whose peaks are both pressed to −1.5 dBTP exceed full scale whenever those peaks coincide. Measured on a real episode: **+4.51 dBFS, 49 971 samples over full scale in 4072 bursts — 200 a minute**, median 0.23 ms. That is the distortion, and it is what Final Cut draws in red.
  - `mix.program_ceiling` computes the limiter's gain curve from the **summed** stems and multiplies the identical curve into each one. The sum then obeys the ceiling and the balance between speakers cannot move, because every stem gets the same number. Verified on the real files: **+4.51 → −1.51 dBFS, zero samples over full scale**, at a cost of 0.5 LU and 7 s for a 20-minute pair.
  - Not harder per-stem limiting: that would make every stem pay six decibels of crest for what some *other* file happens to do.
  - The pass is idempotent — the curve is `min(1, ceiling/peak)`, so a sum already at the ceiling gets 1 everywhere — which is what makes it safe to run on every round, including one where most files were skipped as up to date.
  - Summing files sample by sample is only correct when the stems line up on the timeline, so `_geometry` checks it. Stems that do not match are left untouched rather than quietly summed at the wrong offset.
  - `chain.limiter_gain` is split out of `chain.limiter` so the curve can be computed without applying it.

## [v26.08.27.100] - 2026-08-27

### Fixed
- **One of the Three Compressors Never Fired**: the third stage's threshold was `leveler_threshold + 4.0` — four decibels *above* the second — and it runs after the second, which has already pulled everything below its own threshold. Measured on three minutes of real speech, the stage's gain moved **0.00 dB** at every target from −14 to −18 LUFS. The chain promised three bounded stages and ran two. It now sits 4 dB **below** the second, where it does about what the second does (σ 0.58 dB each), which is the "small amounts several times" the design intended.
  - A dead stage crashes nothing and logs nothing. `test_every_compressor_stage_actually_engages` now runs each stage in sequence and fails on any that leaves the signal untouched; a second test asserts the ordering directly so the sign cannot flip back unnoticed.
  - `FINGERPRINT_VERSION` 4 → 5: files processed before this are not up to date at any setting.

## [v26.08.26.99] - 2026-08-26

### Added
- **A Repeated Reaction Goes to the Wide**: the measurement says *when* to cut; what appears is the programme's decision. Left alone the layer repeated itself — measured, **49 of 83** consecutive reaction shots showed the same face as the one before, and close-up straight to close-up is the cut the three-beat long-take form already softens by going through the wide. The second of a repeated pair now uses the wide: **1 of 83** afterwards, split 31 / 27 / 26 across Wancke, the wide and Nyman.
  - It is a repetition breaker, not an alternation. The wide spends the measurement that caused the cut, since a face is small in it.
  - `Reaction.speaker` stays the measured person — it is the reason for the cut, and the placement rules need it — while `Reaction.shot` names the track actually shown. The preview bar, the cut list and the Final Cut keyword all follow the shot, not the reason.
  - Nothing is substituted when the host shot is already the wide: that would be a cut to the picture already on screen.

## [v26.08.26.98] - 2026-08-26

### Fixed
- **A Reaction Shot Landed Before Its Host Shot Had Begun**: a cut from the wide to Wancke, then 1.04 s later a reaction, then back. The one-second margin kept the reaction off the boundary but did nothing for the shot it sat in — the close-up had not established. The margin is now the programme's own **`min_shot`**, the same condition `decide._force_wide` uses before splitting into its three-beat form; one second stays as the floor, because a flash is a flash at any setting.
  - Measured on the episode: 22 of 98 reaction shots sat under two seconds from a cut. The rule costs 14 of them and moves the nearest to 2.50 s.

## [v26.08.26.97] - 2026-08-26

### Added
- **The Exported File Gets Its Own Field**: the path used to sit in the middle of a sentence in the header, where no double-click can select it — and the next reader of that path is always another program. It now appears on its own row under the header, in a read-only field that selects itself on focus, with **Open in Final Cut** and **Show in Finder** beside it.
  - `/api/final-cut` runs `open -a "Final Cut Pro"`, which gives Final Cut its import dialog. A failure — no Final Cut installed — is reported rather than swallowed.

## [v26.08.26.96] - 2026-08-26

### Changed
- **Reaction Shots Were Cut Too Fast to Read**: 1.6 s was long enough for the shot to begin and end before a viewer had read the face. The length is now **2.2 s** and adjustable up to 6 s.
- **The Cut Leads the Measured Frame**: keyframes are one per second, so a measurement says the listener looked good *somewhere* in that second — cutting at its start arrives after the reaction has begun. A `reaction_lead` (default 0.4 s) moves the cut earlier, the same reasoning as a J-cut's lead.
- **The Cut Lands on a Pause When One Is Near**: within half a second of the intended point, the cut moves to the nearest moment where **nobody** is speaking for at least 0.3 s.
  - Not a word boundary: there is no such thing in this data. The envelope switches at syllable rate — measured over 77 minutes, 26 452 on/off transitions, speech runs median 0.22 s and pauses 0.14 s, so every reaction was already within 0.06 s of a "boundary" and the metric said nothing. A third of a second of silence is a sentence boundary, and that is what is snapped to.
  - The lead never moves a cut before the programme's start.

## [v26.08.26.95] - 2026-08-26

### Fixed
- **The Reaction Switch Never Reached the Server**: `apply()` reads globals from a name list, and none of the reaction settings were on it. So the box showed ticked, the sliders moved, the count updated — and nothing was stored. Every state refresh reset it, and the export correctly wrote zero reaction shots. Three exports were made this way. Everything worked except the thing that was asked for, which is this project's most typical failure.
  - `reaction_threshold` is handled separately: it is a z-score and may be negative, which the shared clamp would have zeroed.
  - **A test now walks every `Globals` field** and fails on any that cannot round-trip through `/api/settings`. Fixing the one field would have left the next one to fail the same way; the list is the bug, not the entry.

## [v26.08.26.94] - 2026-08-26

### Fixed
- **Reaction Shots Were Written in a Shape Final Cut Never Produces**: they were `asset-clip`s referencing the angle's asset directly — valid DTD, clean import, and **nothing on the timeline**. A hand-made comparison file showed the real structure: a nested `mc-clip` carrying the host's own `ref`, with its angle chosen by `<mc-source angleID=…>`. As a multicam clip it also stays in sync, which a separate file reference would not.
  - Times are in the host's local base, so a synchronous placement has `offset` and `start` equal. Final Cut's own file differs only because that clip had been dragged there by hand.
  - Final Cut writes `srcEnable="all"`; ours is `video`, or the close-up's camera microphone would sum over the processed mics.

### Added
- **The Speaker as a Keyword on Every Clip**: the browser shows a multicam clip's *media* name, so every shot read "A-osa" regardless of what we named it, and the index's Tags tab was empty. Keywords are where Final Cut actually shows this. Reaction shots get `Reaktio · <speaker>`.
  - The DTD fixes the order — `mc-source*`, then nested clips, then keywords — and a keyword before the lanes fails validation. A test asserts the order rather than just the presence.

## [v26.08.26.93] - 2026-08-26

### Fixed
- **The Preview Promised Reaction Shots the Export Would Not Write**: the preview lane and the cut list deliberately ignore the on/off switch, so you can see what turning it on would do. But with the switch off they showed 96 shots and the export correctly wrote none, with nothing saying why. The lane, the legend and the list now state plainly that these are **not exported** while the switch is off — dimmed, italic, and labelled.

## [v26.08.26.92] - 2026-08-26

### Added
- **The Long-Take Break Now Lands on a Measured Reaction**: the timeout knows only that time has passed; the measurement knows that something is happening. The stronger signal now decides. When a long turn must be broken and a measured reaction moment falls within 4 s of the timeout, the cut moves there and goes to *that* speaker's close-up; otherwise the timeout stands. The measured moment also beats the breath point — a breath says you *may* cut here, a measured moment says there is something to look at.
  - The measurement reaches `decide.py` as a plain `(speakers, n)` boolean array. No file reading in the decision layer, and measured: `decide()` runs at **24.3 ms without marks and 24.2 ms with them**.
  - `reactions.marks()` costs 24 ms itself, so it is cached against the settings that feed it. Recomputing it every settings round would have spent a quarter of the interface's response budget on something that rarely changes.
- **`LONGTAKE_REACTION_WIDE`, a three-beat break**: reaction, then wide, then back to the speaker. Returning through the wide is a softer cut than close-up straight to close-up, and the wide restores the geography. It only splits when both halves clear `min_shot` — below that it is two flashes, not two shots.

## [v26.08.26.91] - 2026-08-26

### Fixed
- **Reaction Shots Ignored the Cut They Were Placed Into**: placement was pure greed — best score first, a fixed 25 s apart, with no knowledge of the edit. Measured on a real episode: **18 of 121 landed within 0.2 s of a cut** (the picture changes, a reaction flashes, it changes back — a jolt, not a shot), **7 sat on their own speaker's close-up** (a jump cut to the same face), and **18 were inside a host shot under 3 s**. All three are now refused, and all three measure zero afterwards.
  - The conditions run **before** thinning. Applied after, an interval would be spent on a candidate that is then rejected, and no acceptable one could take its place.
- **The Interval Follows the Conversation's Tempo**: the same 1/f measure that scales `min_shot` in `decide.py` now scales the spacing, so reaction shots come closer together where turn-taking is quick and further apart in a monologue. A fixed interval had made this layer the most metronomic thing in the programme — interval spread was σ 10 s; it is now σ 17 s.
  - Worth knowing: there are **two** reaction mechanisms. The older `LONGTAKE_REACTION` cuts to the co-host on the spine during a monologue and already used the rhythm engine; this one places them on their own lane.

## [v26.08.26.90] - 2026-08-26

### Fixed
- **The Note Promised a Number That Cannot Move**: "121 moments pass the gate — that number changes as soon as you move the gate" was false, and the report was right. Measured on a real episode, moving the gate from 0.03 to 0.40 takes the candidates from **461 to 1875** — but what reaches the export only goes from **94 to 131**, because `reaction_spacing` takes one moment per interval and there are always more qualifying moments than intervals.
  - Both numbers are now shown, because they answer different questions: the gate decides **which** moments qualify, the spacing decides **how many** get used. `reactions.candidates()` was split out from `find()` for exactly this.
  - **The spacing and the shot length are now controls.** The setting that actually decides the count was not exposed at all, so the count could not be changed by any slider on screen.

## [v26.08.26.89] - 2026-08-26

### Fixed
- **"Mittaa uudestaan" Reverted the Gate Slider**: no, not intentional. `/api/video` answered with the whole application state and the browser assigned it straight into `state`, so every control snapped back to whatever had last reached the server — a gate you had just dragged jumped to its saved value. The endpoint now returns **only the measurement state**, which makes the mistake impossible rather than merely fixed. A test asserts the response carries nothing else.
- **The gate slider now shows its effect beside itself.** Dragging it did change something — the reaction row in the preview bar — but that is at the other end of the screen, and a control cannot be judged against a result you have to go looking for. The moment count in the row's header and in the note under the slider now update as you drag. They are swapped **in place**: redrawing the panel would pull the slider out from under the cursor, the same rule that governs the audio button.

## [v26.08.26.88] - 2026-08-26

### Fixed
- **Zooming Felt Broken in Three Separate Ways**, all now addressed:
  - **The bar did not move while scrolling.** Only the ruler updated; the picture stood still until the server replied and then jumped. The last drawn bar is now kept and stretched into the new window immediately — blurry when zoomed in, sharp when zoomed out, but always in the right place, which is the only thing that matters before the exact version arrives.
  - **The zoom rate was unusable.** The wheel step went into an unclamped exponent, and a trackpad sends large deltas many times a second, so one gesture jumped from the whole programme to seconds. A step now changes the scale by at most about 6 %, making it a continuous gesture rather than a leap.
  - **The hint sat on top of the ruler**, covering exactly the times the ruler exists to show. It moved to the preview's heading row, beside the decision timing.

## [v26.08.26.87] - 2026-08-26

### Added
- **The Preview Bar Zooms**: wheel to zoom around the cursor, drag to pan, double-click for the whole programme. Inspection only — editing stays in Final Cut.
  - The reason is resolution, not comfort. The whole programme in 1400 columns makes a column **3.3 s**: measured, 791 cuts at 5.9 s each is **1.8 columns per cut**, and a 1.6 s reaction shot is **half a column**. As an overview the bar reads the rhythm correctly; as a timeline it cannot show where anything is, because a second is not a distance in it.
  - The window is applied **server-side**, where the squeezing already happens: the same column count over a shorter span *is* a sharper picture, and the whole grid never has to reach the browser. The bar redraws immediately on the data it has and asks for the sharper version once the movement stops, so a wheel notch is not a request.
  - The ruler now draws from the **view**, not the programme duration. Tied to the total it would have shown wrong times while zoomed, which is worse than no ruler.

### Fixed
- The smoke test's stub had no `setPointerCapture` and its synthetic event carried no `clientX` or `deltaY`, so the drag handler failed and the zoom arithmetic would have produced `NaN` that nothing checked. A real canvas has all three.

## [v26.08.26.86] - 2026-08-26

### Added
- **Reaction Shots Appear in the Cut List**: interleaved by timecode with the cuts, but **unnumbered and indented**. They are not cuts — they are overlays on their own lane, and the numbering is the running order of cuts. Numbering them would claim they are part of the cut underneath, which is exactly what the separate lane exists to deny. The summary line counts them separately.

## [v26.08.26.85] - 2026-08-26

### Added
- **Reaction Shots Appear in the Preview Bar**: a low fourth row under the cut row, coloured by speaker, so their placement against the speech is visible before exporting. Where they fall relative to who is talking *is* the question, and a list of timecodes cannot answer it.
  - The row is squeezed into the **same columns** as the speech rows. The bar is read across, so the rows' relation to each other is the whole point; a different division would put a reaction shot at the wrong place against the speech with nothing to say so. A test asserts the column counts match, and fails if they drift.
  - A column is marked as soon as any reaction touches it, exactly as the speaker rows work. Reaction shots are around a second and the bar is 1400 columns wide, so an averaging squeeze would lose them precisely where they matter.
  - The row and its legend entry appear only when there are shots; an empty strip would promise a feature that has not been measured.
  - The lane is drawn even when the setting is off, because that is the only way to judge what turning it on would do before exporting.

## [v26.08.26.84] - 2026-08-26

### Fixed
- **"4 lähikuvaa mitattu" Was the Least Informative Number Available**: it counted *files* — two cameras in two parts — and read as though four pictures had been found. The row now says how many keyframes came out of how many files, in what share a face was found, and **how many moments pass the gate**, which is the only number that answers "will this do anything".
  - The candidate count is recomputed on every state request, so it moves as the gate slider moves. It is numpy over the cached tables with no file reading, so it belongs in the settings loop.
  - Like the measurement, it ignores the `reactions` setting on purpose: it reports what is in the material, and the setting only decides whether that gets used. Reading it would have shown zero while hundreds of candidates existed — the same lie as the button.

## [v26.08.26.83] - 2026-08-26

### Fixed
- **"Mittaa lähikuvat" Was a Silent No-op While Reaction Shots Were Off**: the progress bar ran through in a second, zero files were measured, and nothing was said. `analyse.tables()` returned empty as soon as it saw the setting off — but pressing the button is an explicit request, and measuring is gathering data; the setting only decides whether the data gets used. The measurement no longer looks at it.
- **Nothing to measure now says so.** If no close-up qualifies — none roled, or nobody ever falls silent — that is a valid situation but it is not "done", and the button must not look like it succeeded.

## [v26.08.26.82] - 2026-08-26

### Changed
- **Close-ups Are Measured Four at a Time**: decoding one stream does not spread across cores, so the parallelism has to be across files. On the real path the job went **990 s → 476 s**.
  - Four is measured, not chosen: 22× realtime for one file, 38× for two, 73× for four — and then it stops, 72× at six and 71× at eight. The ceiling is neither the disk nor the CPU. During a decode `dd` pulled **759 MB/s** off the same drive while the decode held its 254 MB/s, and **66 % of the CPU was idle even at eight**. It is the number of hardware h264 decoders, and threads cannot add to those.
  - The temp JPEG round-trip, which looked like an obvious suspect, costs about **1 %** of the time (23.1 s → 23.3 s over a 300 s segment). Scaling to 960 px costs 19 %. Everything else is the decode itself.
  - A test asserts the files actually overlap. Serial would not fail, only take three times as long, which is the kind of slowdown nobody notices without measuring.

## [v26.08.26.81] - 2026-08-26

### Added
- **Reaction Shots Reach the Export and the Interface**: the pipeline built earlier is now wired end to end. A row in the cut panel turns them on, measures the close-ups, and shows how far along it is; the export puts what passes the gate on its own lane.
  - **Measuring is a button, not something the load does.** Decoding is minutes and most episodes do not want reaction shots at all. The result is cached on disk, so a second run costs seconds — which is what makes it affordable to press.
  - It runs in a **thread**, not a child process. The child was pedalboard's requirement, which needs the main thread to load a VST3; Vision has no such constraint and ffmpeg is already its own process.
  - **Both empty cases are reported.** Reaction shots on with nothing measured, and measured with nothing passing the gate, are different situations and each says so in the export warnings. Setting on and nothing in the result is this project's recurring failure, and silence is how it gets missed.
  - The gate is the only control exposed, and it carries its measurement: the classes do not overlap, so 0.080 sits in the gap between the worst acceptable frame and the best unacceptable one.

### Fixed
- The interface smoke test's coverage guard caught `watchVideo` never being called — the harness did not serve `/api/video`, so the handler failed before reaching it. The route is now stubbed, which is the honest fix: the harness should answer the endpoints the interface actually calls.

## [v26.08.26.80] - 2026-08-26

### Changed
- **The Gate Moved to 0.080, and It Is Now Measured Rather Than Chosen**: 23 hand-marked frames out of 381 candidates, and the two classes do not overlap at all — the worst frame marked good is 0.0721, the best marked bad is 0.0943. The threshold belongs in that gap. At 0.080 it keeps **all twelve marked good, admits none of the eleven marked bad**, and passes 60 % of candidates, about nine seconds a minute. The previous 0.057 was set from six marks and falsely rejected three good frames.
  - It sits on the tight half of the gap on purpose: a reaction shot that never happens costs nothing, one that is disqualifying costs the take. A test asserts the default stays inside the gap and on that side, so moving it says which error was chosen.
  - Caveat kept in the source: all eleven frames marked bad come from one speaker, so that half of the evidence is thin.

## [v26.08.26.79] - 2026-08-26

### Fixed
- **Vision's `yaw` Is a Bin, Not an Angle**: measured across 9995 frames of real footage it takes exactly five values — multiples of 45° — and `roll` takes three. The components computed from the landmarks here (`smile`, `eyes`, `size`) take about nine thousand each over the same frames. So the one component that separated good reaction frames from bad was effectively binary, and the continuous ones did not separate at all. It looked like an angle and nothing said otherwise.
  - `turn` and `tilt` now come from the nose relative to the midpoint of the eyes, divided by the eye span so face size and distance stay out of the measure. `yaw` stays: as a bin, "turned away" is exactly what it detects well. Detector version 2, so the cache invalidates itself.

### Changed
- **The Reaction Score Is a Gate, Not a Ranking**: the bar for a reaction shot is not "outstanding" but "not disqualifying" — in a finished edit most are unremarkable and only have to avoid embarrassment. Measured on 381 candidates against hand marks, a head-pose deviation of **0.057 keeps all six frames marked good, admits none of the fifteen marked bad, and halves the pool**. The same job on the quantised `yaw` let 95 % through and admitted three bad ones.
  - `eyes` and `size` now default to zero weight. Neither separated good from bad, and `eyes` was actively harmful: a hard laugh closes the eyes, so rewarding open eyes buried the frames worth cutting to — three of the six marked good sat at ranks 66, 67 and 69 of 72 because they were neutral, attentive faces rather than grinning ones.

## [v26.08.26.78] - 2026-08-26

### Added
- **Video Analysis Layer (`video/`) and Reaction Spans (`reactions.py`)**: the scaffolding for reaction shots, built so the detection can be replaced without touching anything else. Nothing is wired into the export path or the interface yet — this is the stable half, deliberately built first.
  - **The seam is the detector.** `video/detect.py` is a registry; a detector looks at one frame and returns numbers, knowing nothing about the timeline, the speakers or the scoring. Its `name` and `version` are part of the cache key, so swapping it invalidates the cache by itself. Without that a new detector reads the old one's traces, and the result is valid, accepted and wrong.
  - **Measurements are cached, not scores.** Tuning the weights costs nothing, which matters because the weights are the part expected to change. `reactions.py` reads the finished table in numpy with no file access — same rule as `decide.py`, since it runs in the settings loop.
  - **Only keyframes are decoded**, measured at 70× realtime against 16× for a full decode — one frame a second at a camera's usual keyframe interval. And only close-ups of speakers who are silent at some point: decoding is the entire cost, so the narrowing happens before it.
  - **Reactions are written to a positive lane as video-only connected clips**, never as angle switches inside the `mc-clip`. Validated against Final Cut's own DTD.
  - The gaze baseline is measured, not assumed: a camera is not square-on, so "facing the speaker" is that camera's median yaw, not zero. Below the threshold nothing is proposed — a reaction shot of someone looking at their phone is worse than none.

### Fixed
- Two traps found while building, both silent: `-vsync 0` no longer exists in current ffmpeg (`-fps_mode passthrough`), and without it keyframes are stretched back to full rate — the same picture dozens of times, timestamps out of step with frames. And `ffprobe`'s `csv=p=0` still emits a trailing comma, so every timestamp failed to parse.

## [v26.08.25.77] - 2026-08-25

### Fixed
- **The Row Hover Lied About What It Would Do**: a row carries two different actions — switch it on, or look inside — and the hover highlighted the whole row, including the checkbox. It promised one target where there were two. The checkbox sitting at the far left made it worse: a checkbox before a label reads as *that label's* checkbox, so clicking the name looked like it would toggle.
  - Opening is now a **button** containing the name, the value and the chevron, and only that button highlights. The switch comes after it, next to the chevron: two controls side by side at the right edge, with the label clearly outside both.
  - The button handles the keyboard itself. The hand-rolled `keydown` was doubling the space bar and breaking Enter.
  - A test asserts the switch is not inside the button — nesting it would mean one click doing both things, and a control inside a `<button>` is invalid anyway. Verified by breaking it.

## [v26.08.25.76] - 2026-08-25

### Changed
- **A Preset's Sliders Appear Only Once "Custom" Is Chosen**: the rhythm preset's four numbers were always visible, and moving one switched the preset to Custom in passing. That made the choice change as a *side effect* rather than as a choice. A preset **is** the decision; those four numbers are its definition, not something adjusted on top of it. Pick Custom and they appear, carrying the values the preset had.
- **Long Turn and Overlapping Speech Are Rows Too**: each is one rule and a couple of timings, and the chosen rule now reads off the collapsed row instead of having to be found among the radio buttons. The settings rail went from one long scroll to eight collapsed rows.
- **Three Columns on a Wide Screen**: two columns left a metre of empty space beside the patch bay and crammed everything else into one rail, so the audio section fell below the fold and could not be found — which is exactly what happened. The rail now splits into two columns above 1500 px, giving bay / cut / audio. Below that it is unchanged, and it stacks as before on narrow screens. The third column comes from splitting the rail rather than adding a column to `main`, so the medium case is untouched.

### Fixed
- The smoke test now asserts that a preset hides its sliders and Custom shows them. Verified by breaking it: the guard reports `esiasetuksessa näkyi 4 säädintä, pitäisi olla 0`.

## [v26.08.25.75] - 2026-08-25

### Fixed
- **The New Rows Read Like the Old Checkboxes**: they inherited the checkbox labels, which were whole sentences — "Vaimenna toinen mikki puheen ulkopuolella" as a row name beside its own description and its own value. A checkbox needs a sentence because nothing else is next to it; a row does not. The rows are now named: Palautusliitännäinen, Vuodon poisto, Vaimennus, Naksunpoisto.
- `unit.db` already begins with a space, so the row value read `-9  dB`.

## [v26.08.25.74] - 2026-08-25

### Changed
- **The Audio Panel Collapses to Seven Rows**: it showed 26 sliders, and eight of them belonged to one feature. Almost every one has a measured default, and the measurement is written down in the code — but the user saw only the slider. The rule for the first screen is now: **if a default's measurement can be written down, the slider does not belong there.** That separates a number we measured from the few where taste genuinely varies — ducking depth, the plug-in's Mix, the platform's loudness.
  - Nothing was removed. All 26 controls are still present at the same values; they were **ranked**, not deleted, and each now carries the measurement that set it. `duck_min_closed` says it is 0.6 s because shorter made 20 ms holes that click; `declick_sensitivity` says the threshold was calibrated on findings per second, 316–666 at 3.5× against about one at 25×.
  - **A closed row shows when something inside it has been changed**, and names which control. Disclosure that hides a setting you already moved is worse than no disclosure — the knob disappears and cannot be found. Same principle as `project.name_tag`, which writes deviating controls into the export filename: the deviation is always visible one level up.
  - Bleed removal is a row with no controls at all, and that is not a gap. It estimates the leakage path and measures its own result; a knob would only be a way to break it.
  - Each row can restore its own measured defaults. `audio_defaults` comes from `AudioSettings()` over `/api/state`, not a copy in JavaScript — a copy would drift silently and the marker would then be wrong or absent.
  - Opening a row does not redraw the panel, for the same reason `swapMixButton` exists: it would swap a slider out from under the cursor mid-drag.

### Fixed
- The interface smoke test's synthetic event had no `stopPropagation`, so a handler that used it threw only in the test. A real browser event has it; the stub now does too. The smoke test also asserts the rows and the deviation marker structurally — a marker that quietly stopped appearing would otherwise still pass, since nothing throws.

## [v26.08.25.73] - 2026-08-25

### Fixed
- **The Plug-in's Window Opened Behind Everything**: the button reported the window was open and nothing appeared. The window was there all along — measured at 536×392 in the top-left corner, on screen, thirteenth from the front — but a plain Python process is not a GUI application to macOS, so it has no Dock icon and never comes forward. To the user that is indistinguishable from a button that does nothing, which is this project's recurring failure: it happened, it did not show, nothing said so. The child now sets `NSApplicationActivationPolicyRegular` and activates itself, once before opening and once a second later, when the plug-in has actually drawn something. pyobjc arrives with pywebview and is not required here: without it the window still opens, it just has to be found.
- The window's title is pedalboard's, not the plug-in's, so the panel now says which title to look for.

## [v26.08.25.72] - 2026-08-25

### Added
- **The Plug-in's Own Window (`audio/editor.py`)**: a button in the audio panel opens the plug-in's real interface, and whatever state you leave it in is saved with the episode.
  - This is not a convenience. **Not everything that changes the result is a parameter.** dxRevive publishes four automatable parameters — bypass, input gain, output gain, Mix — and the *model selector is not one of them*. Studio 2 and its siblings live in the plug-in's own state, reachable only through its own interface. Without this we always ran whatever model the plug-in happens to default to, and could not even report which one.
  - It runs in a **child process**. `show_editor` carries the same rule as loading — main thread only — and it *blocks* until the window is closed. The server's main thread is the event loop and cannot be held for as long as someone looks at a plug-in. Same reason, same shape as `audio/worker.py`.
  - The state is applied **before** parameters, so a saved Mix cannot override the slider in the panel. A state from a different plug-in is opaque and useless, so it is ignored rather than made into an error, and changing `plugin_path` drops it along with the parameters.
  - `plugin_state` is in `FINGERPRINT_FIELDS` and `FINGERPRINT_VERSION` is 4: a different model is a different result, and the button must not call those files fresh.

## [v26.08.25.71] - 2026-08-25

### Added
- **Bleed Removal (`audio/debleed.py`)**: two microphones in one room hear both speakers, and in the export both tracks play — so the other person's voice arrives twice, a few milliseconds apart. That is a comb filter, and it sounds like a metallic reverb. Measured on a real episode: Nyman's voice sits 7.7 dB below the direct sound in Wancke's track at a 5 ms delay.
  - **Ducking cannot fix this, and a deeper duck does not help.** Measured: the masks fire correctly and close Wancke's microphone on 64 % of the frames where only Nyman speaks — yet *infinite* attenuation moved the sum's ripple from 6.22 dB to 6.01 dB. The gaps are at the turn-taking boundaries, which is where the bleed is loudest. A gate can also do nothing about overlapping speech, where both microphones must stay open.
  - The bleed is **linear** — one source, one room, a fixed delay and early reflections — so it is an FIR filter from one microphone to the other, and it can be estimated and subtracted. The filter is solved by least squares over the passages where **only the source speaks**, and subtracted everywhere, overlapping speech included.
  - Measured coherence, 200–6000 Hz, where only the source speaks: raw 0.1734 → 0.0095; after the full chain 0.1069 → 0.0098. The target's own speech survived at r = 0.9993.
  - It runs on the **raw** audio before the plug-in. The plug-in is generative and does not preserve the linear relation between tracks; after it, no filter can remove the bleed.
  - **The result is checked, not assumed.** A wrong estimate eats the target's own speech, and that is only audible after the export. `remove` measures its own output and refuses a filter that reduces the target's own speech below `MIN_SPEECH_KEPT`, that had less than `MIN_SOLO_SECONDS` to learn from, or that achieves nothing. Every refusal names its reason in the log and in the result.
- **`FINGERPRINT_VERSION` 3**, and a `debleed` toggle in the audio panel.

## [v26.08.25.70] - 2026-08-25

### Fixed
- **The De-clicker Was a Distortion Generator**: it corrected **1.8–2.2 % of every sample — 550–640 corrections per second** — and altered the signal by −10 to −15 dB relative to itself. A lip smack happens a few times a minute. The cause was half a fix: when the reference was corrected from a local maximum to a local mean, the multiplier stayed the maximum's (3.5), and against a mean it fires on ordinary speech. Measured on real podcast material, the threshold that finds clicks at the rate clicks actually occur is around 25× the local mean. Default sensitivity now makes 0.2–0.6 corrections per second and touches 0.03 % of samples.
  - A **ceiling** backs the threshold up: more findings than `DECLICK_MAX_PER_SECOND` and the threshold doubles until they fit; if they never fit, nothing is corrected. A detector that finds a click every other millisecond has found the signal, not clicks.
  - Overshoots within 2 ms are **one** event. Without that, a single 2 ms click counts as thirty separate findings — its half-cycles — so the ceiling tripped on one click and the interpolation repaired only the peaks of the wave and left the rest.
  - The plosive guard compares against a **local** mean. A whole-file mean made the guard a function of file length: in an hour-long recording full of pauses the mean sinks and the guard stops guarding exactly where the detector fires most.
  - Two tests now cover both directions. The old suite only asked whether a planted click was removed, never *how many* were found, so a detector that corrected everything passed it.
- **`FINGERPRINT_VERSION` 2**: files made with the old detector are not up to date under any setting, and without this the button would have said the opposite.

## [v26.08.25.69] - 2026-08-25

### Fixed
- **The Export's Name Did Not Reach Final Cut**: the file name carries the settings tag and a version number — `…-cut broadcast audio v8.fcpxml` — but Final Cut does not show file names. It shows `<project name>`, which was the project name setting and therefore identical for every export. Successive imports were indistinguishable in the browser, with nothing to say which was newer or which file it came from, which is the same problem the file numbering exists to solve. The shown name now carries the distinguishing part: `Rough cut · broadcast audio v8`.

## [v26.08.25.68] - 2026-08-25

### Fixed
- **The Envelope Cache Had Never Worked**: `np.save` appends `.npy` to a path that does not already end in it, so writing the temporary file `<key>.npy.tmp` actually produced `<key>.npy.tmp.npy`. The rename that followed then looked for a file that did not exist, raised `FileNotFoundError` — which is an `OSError` — and the `except OSError` swallowed it. Nothing failed, nothing was logged, and every load re-decoded every audio file with ffmpeg. There were 1212 orphaned files in the cache directory going back to 21 August, and they have been removed. Writing through an open handle instead: analysing this project's ten files falls from **56.5 s to 0.0 s** on the second pass.
- **The Test That Should Have Caught It Measured the Wrong Thing**: it asserted the second analysis pass took under 0.4 seconds — a proxy for "the cache was used" that the tiny test fixture satisfied whether or not the cache worked, and that fails on a busy machine whether or not it is broken. It now forbids decoding outright, so a miss is an error rather than a slowdown.

## [v26.08.25.67] - 2026-08-25

### Changed
- **The Channel Strip Bites in Small Amounts, Several Times**: one compressor pulling twelve decibels sounds like a compressor; three pulling four sound like nothing. Every stage now has a hard ceiling on its gain reduction (`MAX_GR_DB`), and there are three of them — a multiband stage first, so a plosive at 100 Hz cannot drag the sibilance down with it, then two gentle broadband stages. Owsinski puts a single box at "less (usually way less) than 3dB" and calls six decibels "extreme processing" worth splitting; five is the hard ceiling here, and typical reduction sits well below it. All bands share one ratio and one limit, which is his explicit precaution — differing amounts per band alter the tone with the programme and read as unnatural.
- **The Ceiling Is True Peak, With Headroom**: limiting sample peaks to −1.0 dBFS measured −0.42 dBTP, because the peaks that clip a converter fall *between* samples. Detection is now 4× oversampled and the ceiling is −1.5 dBTP, which survives AAC encoding — the handbook wants true peaks under −1, and −2 for Spotify.
- **An Over-Compression Alarm**: `peak_to_short_term` reports peak-to-short-term loudness. Owsinski's one numeric rule for this: below about 6 LU means more compression than was needed. The current chain measures 12 LU on a stem and 15 on the programme.

### Fixed
- **Compressor Thresholds Follow the Target**: they were absolute, so raising the delivery target from −20 to −14 LUFS drove the signal 6 dB deeper into them and removed 4.5 dB more crest. The target now changes the level, not the amount of compression.

## [v26.08.25.66] - 2026-08-25

### Fixed
- **The Program Trim Was Being Undone**: it was added to the gain, and the chain normalises to the target *after* that, so the normalisation removed it exactly. The stems measured −14.1 LUFS where they should have measured −15.8, and nothing said otherwise — the number looked right, just for the wrong reason. The trim now goes into the target, where normalisation preserves it because it is the thing normalisation aims at. A test asserts the trim actually moves the level.
- **Doubled `[ääni]` in the log**: the child's own lines were passed through the parent's logger, which added its prefix a second time.

## [v26.08.25.65] - 2026-08-25

### Fixed
- **The Plug-In Pool Loaded on the Wrong Thread**: moving processing into a child process was necessary but not sufficient. The pool then loaded each instance *lazily, inside the worker thread that would use it*, which is exactly what pedalboard forbids — and the error says `reset=False`, which points at processing and hides that the rule is about **loading**. Processing from a worker thread is fine; loading is not. Every instance is now created when the pool is built, on the thread that builds it, and each piece is handed one. Verified end to end on the real project: plug-in 59 s for a 20-minute file across six pieces, with ducking active.

## [v26.08.25.64] - 2026-08-25

### Fixed
- **"Process Audio" Raised `name 'json' is not defined`**: the child-process change added a `json.dump` to the server without the import, and no test reached that path — the whole of `run_mix` was untested, so 235 green tests said nothing about the button. Two tests now drive it end to end with a stand-in child: one that reports progress, a non-JSON log line and a result, and one that dies with a non-zero code. Both were confirmed to fail without the fix.

## [v26.08.25.63] - 2026-08-25

### Fixed
- **Audio Processing Runs in Its Own Process**: loading a VST3 through pedalboard requires the **main thread** — anywhere else it refuses with "must be reloaded on the main thread". The server's main thread runs the event loop and cannot be occupied for minutes, so hosting the plug-in inside the server was never sound; it had simply been getting away with it. Processing now happens in a child process whose main thread is free to do the work, talking back over line-delimited JSON. Two things come free: a plug-in that crashes or hangs no longer takes the server with it, and the child computes the envelopes itself, so ducking can no longer be skipped for not having them.

## [v26.08.25.62] - 2026-08-25

### Fixed
- **Ducking Was Silently Skipped, and the Bleed Comb-Filtered**: playing two processed microphones together produced a flanging sound. It was not a sync problem — the files measure 0 samples of offset against their sources, everywhere, and the parallel pieces differ by at most 2 samples. It was the crosstalk. Each microphone is normalised to the same target independently, so the quieter one gets more gain, and that gain lifts the *other* speaker's bleed inside it: separation between direct sound and bleed fell from 19.2 dB to 15.2 dB, which is where a few milliseconds of acoustic path delay stops being inaudible and starts being a comb filter.

  Ducking exists to prevent exactly this, and it had not run. The envelopes are computed in a background thread on load; pressing the button before that finished left `analysis` unset, the grid unbuilt and the masks empty — with no log line, no warning and no error. Measured in the output: the ducked track was **1.7 dB louder** during the other speaker's turn rather than 9 dB quieter. Processing now waits for the envelopes instead of skipping, says so while it waits, and reports it in the panel if they never arrive. It also logs how many microphones got a mask and how much material will be ducked, and treats "the setting is on and nothing matched" as an error rather than a silence.

## [v26.08.24.61] - 2026-08-24

### Added
- **Loudness Targets Have Names**: −14 LUFS is where YouTube normalises, −16 where Spotify and Apple Podcasts do, −23 is EBU R128. These are specifications, not preferences: export louder and the platform turns it down, quieter and it sits under everything else. The panel now names them and the default is YouTube's −14; the slider stays free, because not all delivery is one of the three.
- **The Level Now Lands Where It Was Asked To**: the limiter eats loudness in proportion to what it clips, and correcting for that pushes the peaks back into the limiter, so a single correction pass always fell short — measured 1–2 dB under target. It now iterates up to three times and stops within 0.3 dB. On real material: asked −14, got −14.52 and −14.64 for the two speakers; asked −16, got −16.27 and −16.53. The two microphones land **0.12 dB apart**, which is the balance that matters.

## [v26.08.24.60] - 2026-08-24

### Fixed
- **Final Cut Played the Raw Audio Because `uid` Beats `src`**: the exported video measured −43 LUFS, which is raw-microphone level. Cross-correlated against the sources it was raw: +0.958 to the untouched file, +0.883 to the processed one. Final Cut identifies media by `uid`, not by path. Redirecting an asset's `src` left its `uid` untouched, so the processed file claimed to be the same media as the original — and the raw twin, being a copy, carried that same `uid` *and* a `<bookmark>`. Final Cut collapsed the pair and kept the raw. Every "processed" angle had been playing untouched audio, and nothing said so. A redirected asset now drops its `uid` as well as its `<bookmark>`; the twin keeps both, because it really is the original media.

### Changed
- **The Channel Strip Was Throwing Away 9–12 dB**: `peak_guard` attenuated the whole file by whatever its single loudest sample demanded. After normalisation the peaks sat at +8 to +11 dBFS, so the static cut was enormous: −14.00 LUFS became −25.74 (Nyman) and −22.94 (Wancke). That one line put every file 9–12 dB under target, made the speakers' balance depend on whose loudest transient was loudest, and reduced the program trim to noise. The ceiling is now a look-ahead limiter that touches only the peaks, and the level is re-measured after it so speakers land together. Measured on the same excerpts: **−14.95 and −16.02 LUFS with peaks at exactly −1.00 dBFS**.
- **Less Distortion at the Same Loudness**: the peak compressor attacked in 2 ms, which is inside the pitch period of a 110 Hz voice — that is waveform modulation, not level control. Measured on a 110 Hz sine at −6 dBFS: 2 ms gives −30.9 dB THD, 40 ms gives −36.1 dB. The attack is now 15 ms, longer than any speech pitch period. The two compressors run in **parallel** with the dry signal rather than in series, so quiet passages come up while transients survive untouched, and a de-esser sits ahead of them because the restoration plug-in adds +4 to +5.7 dB across 3–20 kHz and a single sibilant was pulling whole sentences down.

## [v26.08.24.59] - 2026-08-24

### Fixed
- **Per-Speaker Roles Now Survive the Import**: `audioRole` on a multicam angle's clip is the obvious way to give it a role, and Final Cut ignores it — the angle stays on the default subrole `Dialogue-1`, which is where it puts every dialogue clip. The working mechanism is `<audio-channel-source>`, which names the component channel by channel. Established by importing both versions and looking: `audioRole` alone shows "Dialogue-1", `audio-channel-source` shows "Nyman". Both are written now, since that is how it was tested and the attribute costs nothing. The Audio Configuration inspector reads "Nyman, Wancke" instead of "Dialogue-1", which means per-speaker faders and role-based stem exports.

## [v26.08.24.58] - 2026-08-24

### Fixed
- **The Raw Twin Still Played: `srcEnable` Beats `active`**: the previous release made the angle carry the subrole its `mc-source` names, which was a real mismatch — and not the one keeping the twin audible. Final Cut never writes `srcEnable="audio"` together with `active="0"`. In its own multicams an angle with audio on is `srcEnable="audio"` with `active="1"`, and an angle with audio off is `srcEnable="none"` (or `"video"`) with `active="0"`. Our combination is a contradiction, and Final Cut resolves it in favour of `srcEnable`: the angle plays, whatever the role says. The twin's source is now `srcEnable="none"`, which still lists it in Audio Configuration — unticked, ready to switch on when it is wanted.

## [v26.08.24.57] - 2026-08-24

### Fixed
- **The Raw Twin Was Not Muted, and Played Underneath the Processed Track**: the multicam angles are copied from the source, so their audio keeps Final Cut's default subrole `dialogue.dialogue-1`. The `<mc-source>` written beside them named a per-speaker subrole instead — `dialogue.Nyman`, `dialogue.Nyman raw` — which the angle did not carry. Nothing failed: the XML validated against the DTD, the import succeeded, and `active="0"` simply had no role to apply to. So the untouched twin played summed with the processed track, two nearly identical signals combing against each other, and it was audible only by listening. The angle now carries the subrole its `mc-source` names, built by the same construction in both places so they cannot drift apart again. A test asserts the invariant and fails without the fix.

**If you have already imported an earlier export**, you do not need to re-export and redo your edits: in the Audio Configuration inspector, untick the two angles whose names end in `raw`.

## [v26.08.24.56] - 2026-08-24

### Added
- **The Button Says What Has Been Done**: after a run the panel reset to "Process audio", which looks exactly like a panel where nothing has happened. There are three states and they were all rendered the same: nothing processed, everything processed, and processed-but-the-settings-have-changed-since. The button now reads "Audio processed (n files)" when every file matches the current settings, and pressing it asks for confirmation before starting a run that costs minutes. When only some files are stale — because a control moved after the last run — it invites processing again and the note says how many and why. Freshness is recomputed on every settings round, so the button goes stale at the same moment the result does; only the button is swapped, never the whole panel, because redrawing it would pull a slider out from under a drag.
- **Deliberate Re-rendering**: `/api/mix` takes `force`, which processes files that are already up to date. Reachable only through the confirmation, because it is minutes of work that the fingerprint would otherwise correctly skip.

## [v26.08.24.55] - 2026-08-24

### Performance
- **The Plug-In Now Uses More Than One Core**: dxRevive was measured at 0.98 cores and 7.25× realtime — the plug-in is 97 % of a run, and it was using one of eight cores. The file is now cut into as many pieces as there are workers and the pieces run in parallel on their own plug-in instances. Measured on a real 20-minute microphone file: **168.4 s → 68.3 s, 2.46×**. Scaling is not linear (1 → 7.5×, 2 → 9.5×, 4 → 14.8×, 6 → 20.1× realtime) because the plug-in's inference is memory-bandwidth bound; six workers is where adding more stops paying, and two cores are left for the interface. This is not the forbidden chunked feeding: each piece is its own full `reset=True` run with a five-second margin that is processed and discarded, and the result is written into an array of the original length, so the sample count cannot move. It is not free either — the pieces cannot see each other's context, so the plug-in's slow adaptation differs slightly between them: 25.7 dB below the signal in speech, −84 dBFS absolute in the quiet parts. Because that is not zero, the piece count is adjustable in the panel — a share of the machine's cores by default, capped at the core count, and 1 for a single run over the whole file.

### Added
- **The Loudness Target Is the Program's, Not One Stem's**: two microphones each normalised to −14 LUFS do not sum to −14. Measured on real material, they summed to −12.2 — the speakers overlap and the microphones hear each other, so the gap is neither the 3 dB of two identical signals nor the 0 dB of perfect alternation. `mix.program_trim` measures the sum of the raw microphones over a bounded window before processing and takes the difference off every file; on the episode it was built for, −1.79 dB, measured in five seconds. The window is anchored to the longest microphone file rather than the middle of the timeline, because in a multicam the parts are consecutive and the midpoint lands inside one of them.

### Fixed
- **"Process Audio" Did Nothing and Said Nothing**: a processed file was considered up to date whenever it was newer than its source. Nothing else was compared, so changing the plug-in, its controls, the target loudness, the ducking depth or the trim did not invalidate anything: the run skipped every file, returned before the first log line, and left the panel showing exactly the text it showed before the button was pressed. The processed audio on disk stayed as it was rendered days earlier, and the export used it. Freshness is now a fingerprint — the source's path, size and modification time, the plug-in's own modification time, the job's target level, and every setting the result depends on — kept in `~/Library/Caches/autoraffkat/mix/`. A file whose fingerprint is unknown counts as stale, so the first run after this update re-renders everything once. `adopt` uses the same test, so the export never uses a file that processing has just decided to redo.
- **A Run With Nothing to Do Was Indistinguishable From a Broken Button**: processing now logs each skipped file and a summary line to the terminal, and the interface reports the outcome of a run — "processed *n* files" or "every file was already up to date". A no-op run finishes before the first progress poll, so without this nothing on screen changed at all.

## [v26.08.24.54] - 2026-08-24

### Performance
- **The Shift Check Cost More Than the Plug-In**: after processing, the result is cross-correlated against the original to catch a plug-in that reports its latency wrongly. It used `np.correlate(..., "full")`, which computes the correlation directly and is O(n²). On a millisecond grid a 20-minute file is 1.2 million bins, and the check took **132 seconds** — longer than dxRevive spent on the same file — while an hour-long file would have spent a quarter of an hour on the check alone. An FFT gives the identical answer in 0.05 seconds. Processing that file now takes 168 s instead of 300 s.

### Added
- **A Progress Bar for Audio Processing**: the panel now shows a weighted bar, the stage being worked on (plug-in, measuring, dynamics, shift check, writing) and a time estimate, rather than `2/4` alone. Files are weighted by size, so a 20-minute file and a 64-minute one no longer count the same, and the estimate exists from the first stage instead of appearing only after the first file finishes. The bar moves within a single long file: the plug-in cannot be asked how far along it is — it processes a file in one piece because chunking would shorten the result — so stage boundaries are the resolution available.
- **Progress Survives a Reload**: processing runs in a background thread on the server, but only the browser tab that started it was watching. Reloading the page mid-run left a frozen panel. The interface now resumes watching whenever it loads and finds a run in progress.
- **Processing Logs to the Terminal**: one line per file and per stage with its duration, plus the normalisation lift and any error. Processing takes minutes in a background thread where nothing was visible, and when it is slow or fails the question is always the same — which file, and which stage.

## [v26.08.24.53] - 2026-08-24

### Added
- **The Raw Microphone Also Travels With a Flat Cut**: the muted twin now exists in the non-multicam export too. There are no angles there, so it is a connected clip on its own lane with `enabled="0"` and the subrole `dialogue.<Speaker> raw`. Twins sit on the lowest lanes — after the microphones and the room tone — so switching processing on does not move the microphone on lane −1. Only a processed track gets one; without processing there is nothing to fall back from.

## [v26.08.24.52] - 2026-08-24

### Fixed
- **The Export Used Raw Audio Unless the Button Was Pressed in That Session**: processed audio is written once and stays on disk beside the source, but the fact that it existed lived only in the session's memory. Reopening an episode — or opening a new one whose settings were inherited — and exporting straight away referenced the untouched originals, while the file name still said `audio`. Processed files that are up to date beside their source are now adopted on load and again at export, so the export follows what is on disk rather than which buttons were pressed.

### Added
- **The Raw Microphone Travels With the Cut**: every processed microphone angle now has a twin in the multicam carrying the untouched original, muted (`active="0"`) and on its own subrole (`dialogue.<Speaker> raw`). Redirecting an asset to the processed file leaves no reference to the original, and a plug-in's mark is heard only by listening — by which time the cut has usually been edited in Final Cut and a fresh export would not bring that work along. The twin is a copy of the angle, so it inherits its timing and bookmark and is in sync to the sample.

### Changed
- Processing now refuses outright to write to its source path. The target has always been a `[mix]` sibling, but the check now sits at the write itself, because that step is not reversible.

## [v26.08.24.51] - 2026-08-24

### Added
- **Plug-in Controls**: The external VST3/AU plug-in can now be given its parameters instead of running on whatever preset happened to be its factory default. Choosing a plug-in lists its own controls under the field — slider, checkbox or menu according to the parameter's type — in the plug-in's own units (dB, %, on/off), not the 0–1 raw value underneath. Only touched controls are saved; the rest stay at the plug-in's defaults, and **Plug-in defaults** clears them. The settings belong to the plug-in they were read from, so choosing another plug-in clears them: the same name in another plug-in would land on the wrong control. An unknown or out-of-range name is skipped rather than raised, because settings are inherited from the previous episode, whose plug-in may have been a different one.

## [v26.08.24.50] - 2026-08-24

### Added
- **Settings in the Export Name**: The export is now named after the controls it was made with — the rhythm preset always, plus any control that deviates from its default (`episode-cut custom 3s louder stay audio.fcpxml`). In Final Cut's browser the file name is the only thing separating one rough cut from the next. New **Settings in the file name** checkbox in the Project section turns it off; the path shown in the interface follows the controls live.
- **Settings Embedded in the Exported FCPXML**: `<sequence>` now carries a translated one-line `<note>` (version, rhythm, shot lengths, rules, whether the microphones were processed) and a `<metadata>` block with one `<md>` per control plus the complete settings JSON under `fi.autoraffkat.settings`. A cut is reproducible from the file alone, on a machine that never saw the settings file.

### Fixed
- **Rhythm Preset and Hang Never Reached the Server**: `/api/settings` dropped `rhythm` and `hang` from the incoming payload, so the saved settings kept the defaults no matter what was chosen in the interface.
- **Hang (L-cut) Did Nothing**: `decide.py` never read `g.hang`. The slider, the rhythm presets and the documentation all promised an L-cut that was not implemented. The hang is now a floor on the cut point — the outgoing speaker's face stays on screen for that long after their speech ceases, so a fast handover becomes an L-cut while a real pause still gets the J-cut lead. It does not apply during overlapping speech, where the outgoing speaker has not stopped.
- **Brief Overlap Could Cut to a Silent Speaker**: in backchannelling the picture went to the loudest *microphone* rather than the loudest speaker who was actually talking. With three or more people, a hot mic or a large gain on a silent participant took the shot.
- **Reaction Shot Could Cut to an Angle That Does Not Exist**: the co-host chosen for a reaction shot was not checked against the close-up's availability, so in a multicam the cut could land on an angle missing from that part. The candidate must now be available for the whole insert; otherwise the break goes wide as before.
- **Programme Edges Were Always Cut at the Slowest Tempo**: the 1/f tempo window was zero-padded, so the first and last 22 seconds measured as the slowest possible material and stretched the shortest shot by a fifth regardless of content. The window now slides inward at the edges instead of being padded with zeros, so the start and end are measured against the same span as the middle, and the mean-rate epsilon no longer skews sparse material by several percent.

### Performance
- The 1/f tempo window is a summed-area lookup instead of a direct convolution: a two-hour programme decides in 24 ms instead of 90 ms, of which the tempo is now 9 ms instead of 75 ms. The decision layer runs on every slider movement, so this is the interface's response time.

### Changed
- Export version numbering now runs within one set of settings: a cut made with different controls is a new file, not the next version of the same one.

## [v26.08.22.49] - 2026-08-22

### Documentation
- Updated `README.md` and `README.fi.md` with headless remote execution guide, cross-platform plugin directories, rhythm presets, L/J cuts, and reaction shots.
- Updated `DESIGN.md` and `DESIGN.fi.md` architecture notes for 1/f tempo waves and breath-snapped long-take punctuation.

## [v26.08.22.48] - 2026-08-22

### Added
- **Cross-Platform VST3 Paths**: Added native Linux (`/usr/lib/vst3`, `~/.vst3`, etc.) and Windows (`CommonProgramFiles/VST3`) plugin directory discovery to `audio/chain.py` for headless remote servers.
- **1/f Dynamic Tempo Modulation**: Local conversation density / turn-taking rate dynamically modulates pacing and dwell times over rolling 45s windows in `decide.py`.
- **Optional Reaction Shots**: Added `reaction` rule to long-take breaking options (`LONGTAKE_REACTION`), allowing cuts to a silent co-host's close-up during monologues while keeping Wide as the safe default.
- **Rhythm & Pacing Engine**: Added macro editing presets (`broadcast`, `mellow`, `hectic`, `custom`) for rhythm control.
- **L-Cut & J-Cut Support**: Added asymmetric lead (J-cut anticipation) and hang (L-cut reaction) controls to `decide.py` and UI.
- **Pause-Snapped Monologue Punctuation**: Long continuous monologues now snap transitions at natural speech pauses or acoustic breath/energy dips.
- **Rhythm UI Controls**: Added profile selection radio group and hang slider in both Finnish and English.
