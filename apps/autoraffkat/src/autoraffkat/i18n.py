"""Käyttöliittymän kielet.

Kaksi kieltä, suomi ja englanti. Koodi, kommentit ja docstringit pysyvät
suomeksi — ne ovat tekijöille, eivät käyttäjälle. Käännetään vain se mitä
käyttäjä näkee.

Kieli on ``ContextVar``issa eikä globaalina muuttujana, koska äänenkäsittely
ajetaan taustasäikeessä samaan aikaan kun käyttöliittymä pyytää tilaa.

Palvelinpuolen viestit muotoillaan tässä valmiiksi merkkijonoiksi eikä
lähetetä avaimina selaimelle. Viestit tulevat poikkeuksista kuudesta
moduulista, ja avaimen kuljettaminen jokaisen läpi tekisi virhepolusta
monimutkaisemman kuin onnistumispolusta.
"""

from __future__ import annotations

import locale
import os
from contextvars import ContextVar

import speechmix

LANGUAGES = ("fi", "en")
DEFAULT = "fi"

_current: ContextVar[str] = ContextVar("language", default=DEFAULT)

# Avain -> kieli -> teksti. Nimeäminen: moduuli.asia.
CATALOG: dict[str, dict[str, str]] = {
    "export.package_bed_unmatched": {
        "fi": "Musiikkipohjan tasoa ei soviteta puheeseen, koska "
        "äänenkäsittely on pois päältä — pohja soi alkuperäisellä "
        "voimakkuudella.",
        "en": "The music bed level is not matched to speech because audio "
        "processing is off - the bed plays at its original level.",
    },
    "media.inspect_first": {
        "fi": "Tarkista mediatiedostot ensin.",
        "en": "Inspect the media files first.",
    },
    "media.not_readable": {
        "fi": "Mediatiedostoa ei voi lukea: {error}",
        "en": "Media file not readable: {error}",
    },
    "media.needs_estimate": {
        "fi": "Aja synkkausarvio ensin.",
        "en": "Run the sync estimate first.",
    },
    "media.sync_busy": {
        "fi": "Toinen synkka-arvio on vielä käynnissä. Odota sen valmistumista.",
        "en": "A different sync estimate is still running. Wait for it to finish.",
    },
    "media.invalid_sync_window": {
        "fi": "Virheellinen synkkausikkuna.",
        "en": "Invalid sync window.",
    },
    "media.invalid_preview_kind": {
        "fi": "Tuntematon esikatselun laji.",
        "en": "Invalid preview kind.",
    },
    "media.choose_track": {
        "fi": "Valitse esikatseltava raita.",
        "en": "Choose which track to preview.",
    },
    "media.choose_reference": {
        "fi": "Valitse kamera, jossa on viiteääni.",
        "en": "Choose a camera with reference audio.",
    },
    "media.invalid_preview_key": {
        "fi": "Virheellinen esikatseluavain.",
        "en": "Invalid preview key.",
    },
    "media.preview_failed": {
        "fi": "Esikatselun renderöinti epäonnistui: {error}",
        "en": "Preview render failed: {error}",
    },
    "media.invalid_preview_name": {
        "fi": "Virheellinen esikatselun nimi.",
        "en": "Invalid preview name.",
    },
    "media.preview_not_found": {
        "fi": "Esikatselua ei löydy.",
        "en": "Preview not found.",
    },
    "read.no_project": {
        "fi": "XML:stä ei löytynyt projektia eikä synkronoitua klippiä. "
        "Vie Final Cutista joko synkkaklippi tai projekti.",
        "en": "No project or synchronised clip found in the XML. "
        "Export either a sync clip or a project from Final Cut.",
    },
    "read.file_missing": {
        "fi": "Tiedostoa ei löydy: {path}",
        "en": "The file was not found: {path}",
    },
    "read.path_forbidden": {
        "fi": "Polkua ei saa käyttää: {path}",
        "en": "The path is not allowed: {path}",
    },
    "read.bad_xml": {
        "fi": "XML ei jäsenny: {error}",
        "en": "The XML does not parse: {error}",
    },
    "read.bad_root": {
        "fi": "Juurielementti on <{tag}>, odotettiin <fcpxml>.",
        "en": "Root element is <{tag}>, expected <fcpxml>.",
    },
    "read.no_media": {
        "fi": "Aikajanalta ei löytynyt yhtään mediaa.",
        "en": "No media found on the timeline.",
    },
    "read.unreadable": {
        "fi": "Tiedostoa ei voi avata: {error}",
        "en": "The file cannot be opened: {error}",
    },
    "read.bundle_without_info": {
        "fi": "Paketissa {path} ei ole Info.fcpxml-tiedostoa.",
        "en": "The bundle {path} has no Info.fcpxml.",
    },
    "read.bad_time": {
        "fi": "XML:ssä on aika, jota ei voi lukea: {error}",
        "en": "The XML has a time that cannot be read: {error}",
    },
    "notice.mic_unnamed": {
        "fi": "Mikillä «{name}» ei ole puhujaa, joten se ei ole mukana leikkauksessa.",
        "en": "Microphone “{name}” has no speaker and is left out of the cut.",
    },
    "notice.speaker_unseen": {
        "fi": "{name} ei näy yhdessäkään kamerassa. Rastita hänet Puhujat-välilehdellä.",
        "en": "{name} is not in any camera. Tick them on the People tab.",
    },
    "roles.mic_without_speaker": {
        "fi": "Mikille «{name}» ei ole puhujaa.",
        "en": "Microphone “{name}” has no speaker.",
    },
    "roles.close_without_speaker": {
        "fi": "Lähikuvalle «{name}» ei ole puhujaa.",
        "en": "Close-up “{name}” has no speaker.",
    },
    "roles.no_mic": {
        "fi": "Valitse ainakin yksi mikki ja anna sille puhuja.",
        "en": "Choose at least one microphone and name its speaker.",
    },
    "render.busy": {
        "fi": "Edellinen renderöinti on vielä kesken.",
        "en": "The previous render is still running.",
    },
    "roles.group_without_speakers": {
        "fi": "Ryhmäkuvasta «{name}» ei ole valittu ketään. Valitse kortista "
        "ketkä kuvassa näkyvät.",
        "en": "Group shot “{name}” shows nobody. Choose on its card who is "
        "in the shot.",
    },
    "roles.group_unknown_speaker": {
        "fi": "Ryhmäkuvassa «{name}» on puhuja «{speaker}», jolla ei ole mikkiä.",
        "en": "Group shot “{name}” names “{speaker}”, who has no microphone.",
    },
    "speech.measuring": {
        "fi": "Puhe luetaan kuvasta ({names}): huulten liikettä mitataan, "
        "{percent} %. Kestää minuutteja, ja tulos jää muistiin.",
        "en": "Speech is read from the picture ({names}): measuring lip "
        "movement, {percent} %. It takes minutes, and the result is kept.",
    },
    "speech.failed": {
        "fi": "Puhetta ei saatu luettua kuvasta ({names}): {error}",
        "en": "Could not read speech from the picture ({names}): {error}",
    },
    "roles.speaker_without_mic": {
        "fi": "Puhujalta «{name}» puuttuu mikki.",
        "en": "Speaker “{name}” has no microphone.",
    },
    "roles.no_closeups": {
        "fi": "Yhdelläkään puhujalla ei ole lähikuvaa, joten koko leikkaus "
        "olisi laajaa. Rastita Puhujat-välilehdellä vähintään yhdelle "
        "kameralle vain se puhuja, joka siinä näkyy.",
        "en": "No speaker has a close-up, so the whole edit would be the "
        "wide shot. On the People tab, tick just the one speaker "
        "a camera shows, for at least one camera.",
    },
    "analysis.no_overlap": {
        "fi": "Laajalla kuvalla ja mikeillä ei ole yhteistä aikaa. "
        "Tarkista roolit ja lähde-XML:n synkkaus.",
        "en": "The wide shot and the microphones share no common time. "
        "Check the roles and the sync in the source XML.",
    },
    "trailer.plan_failed": {
        "fi": "Videon käsittely epäonnistui.",
        "en": "Processing the video failed.",
    },
    "trailer.err.no_picture": {
        "fi": "{name}: ei kuvaa tai kestoa.",
        "en": "{name}: no picture or duration.",
    },
    "trailer.err.scenes": {
        "fi": "{name}: kohtausmittaus epäonnistui.",
        "en": "{name}: scene measurement failed.",
    },
    "trailer.err.scene_pairs": {
        "fi": "{name}: {times} aikaleimaa, {scores} pistettä.",
        "en": "{name}: {times} timestamps but {scores} scores.",
    },
    "trailer.err.decode": {
        "fi": "{name}: ruutujen purku epäonnistui.",
        "en": "{name}: frame extraction failed.",
    },
    "trailer.err.stamps": {
        "fi": "{name}: {frames} ruutua, {stamps} aikaleimaa.",
        "en": "{name}: {frames} frames but {stamps} timestamps.",
    },
    "trailer.err.dialect": {
        "fi": "Tuntematon vientimuoto: {value}.",
        "en": "Unknown export format: {value}.",
    },
    "trailer.err.lane": {
        "fi": "Tuntematon kaista: {value}.",
        "en": "Unknown lane: {value}.",
    },
    "trailer.err.pieces": {
        "fi": "Palalista on tyhjä tai kohteen paikkoja on eri määrä kuin paloja.",
        "en": "The piece list is empty or has a different count than the subject positions.",
    },
    "trailer.err.no_size": {
        "fi": "{name}: kuvan kokoa ei tiedetä.",
        "en": "{name}: the picture size is unknown.",
    },
    "trailer.err.no_cell": {
        "fi": "Yksikään pala ei ole vähintään ruudun mittainen.",
        "en": "No piece is at least one frame long.",
    },
    "write.empty_cut": {
        "fi": "Leikkauslista on tyhjä.",
        "en": "The cut list is empty.",
    },
    "write.zero_duration": {
        "fi": "Ohjelman kesto on nolla.",
        "en": "The programme duration is zero.",
    },
    "write.cuts_collapsed": {
        "fi": "Leikkauskohdat kutistuivat tyhjiksi.",
        "en": "The cut points collapsed to nothing.",
    },
    "write.media_missing": {
        "fi": "Mediaa ei löydy: {key}",
        "en": "Media not found: {key}",
    },
    "write.no_placement": {
        "fi": "Medialla {key} ei ole paikkaa aikajanalla.",
        "en": "Media {key} has no position on the timeline.",
    },
    "write.no_resources": {
        "fi": "Lähde-XML:stä ei löydy <resources>-lohkoa.",
        "en": "No <resources> block found in the source XML.",
    },
    "write.not_multicam": {
        "fi": "Aikajanalla ei ole monikameraklippejä.",
        "en": "The timeline has no multicam clips.",
    },
    "audio.own_outputs_skipped": {
        "fi": "Ohitettiin autoraffkatin jo käsittelemät tiedostot: {names}. "
              "Avaa lähdeprojekti, ei vietyä leikkausta.",
        "en": "Skipped files autoraffkat already processed: {names}. "
              "Open the source project, not an exported cut.",
    },
    "player.no_wide": {
        "fi": "Merkitse laaja kuva Ihmiset-välilehdellä, niin se näkyy esikatselussa.",
        "en": "Mark a wide shot on the People tab to see it in the preview.",
    },
    "player.no_media": {
        "fi": "Kuvatiedostoa ei löydy.",
        "en": "The video file is not there.",
    },
    "export.not_loaded": {
        "fi": "XML:ää ei ole luettu.",
        "en": "No XML has been read.",
    },
    "export.would_overwrite": {
        "fi": "Vienti osuisi lähde-XML:n päälle.",
        "en": "The export would overwrite the source XML.",
    },
    "export.inside_bundle": {
        "fi": "Vienti osuisi Final Cutin .fcpxmld-paketin sisään.",
        "en": "The export would land inside Final Cut's .fcpxmld bundle.",
    },
    "export.file_missing": {
        "fi": "Tiedostoa ei ole.",
        "en": "The file does not exist.",
    },
    "export.not_written": {
        "fi": "Vain tämän sovelluksen kirjoittama tiedosto voidaan avata täältä.",
        "en": "Only a file this app wrote can be opened from here.",
    },
    "export.duck_none": {
        "fi": "Vaimennus on päällä, mutta yksikään mikki ei osunut maskiin: "
        "vientiin ei kirjoitettu yhtään vaimennuskäyrää.",
        "en": "Ducking is on, but no microphone matched a mask: no ducking "
        "envelope was written into the export.",
    },
    "export.stage_unused": {
        "fi": "Taustakuvaa ei käytetty: leikkauksessa ei ole kohtaa jossa ihmiset näkyvät rinnakkain. Niin on silloin kun jaksossa on laaja kuva.",
        "en": "The background image was not used: the cut has no shot with people side by side. That is the case when the episode has a wide shot.",
    },
    "export.stage_shape": {
        "fi": "Taustakuvaa ei käytetty: tälle kuvasuhteelle ei ole valittu omaa kuvaa. Vaaka- ja pystyviennillä on kummallakin omansa.",
        "en": "The background image was not used: no picture is chosen for this shape. The horizontal and the vertical export each have their own.",
    },
    "export.source_missing": {
        "fi": "Lähdetiedostoja puuttuu ({n}): {names}. Kytke levy tai palauta tiedostot ennen kuin avaat viennin.",
        "en": "Source files are missing ({n}): {names}. Connect the drive or put the files back before opening the export.",
    },
    "export.stage_missing": {
        "fi": "Taustakuvaa ei löydy: {name}. Galleria vietiin ilman taustaa.",
        "en": "The background image is missing: {name}. The gallery was exported without it.",
    },
    "export.stage_format": {
        "fi": "Taustakuva {name} ei kelpaa: valitse PNG-, JPEG- tai TIFF-kuva. Galleria vietiin ilman taustaa.",
        "en": "The background image {name} cannot be used: choose a PNG, JPEG or TIFF picture. The gallery was exported without it.",
    },
    "export.stage_transparent": {
        "fi": "Taustakuvassa {name} on läpinäkyviä kohtia: tallenna se umpinaisena. Galleria vietiin ilman taustaa.",
        "en": "The background image {name} has transparent areas: save it as a solid picture. The gallery was exported without it.",
    },
    "export.package_missing": {
        "fi": "Paketin tiedostoa ei löydy: {name}. Korttia tai pohjaa ei kirjoitettu vientiin.",
        "en": "The package file is missing: {name}. The card or bed was not written into the export.",
    },
    "export.package_generated_unavailable": {
        "fi": "Generoidut tekstit vaativat Tekstityksen alfa-viennin, jota ei ole asennettu: kortit jätettiin pois.",
        "en": "Generated titles need Tekstitys' alpha export, which is not installed: the cards were left out.",
    },
    "export.package_generated_failed": {
        "fi": "Generoidun kortin ajo epäonnistui: {error}. Kortti jätettiin pois.",
        "en": "Rendering the generated card failed: {error}. The card was left out.",
    },
    "export.package_loudness": {
        "fi": "Pohjan äänekkyyttä ei saatu mitattua: {name}. Tasonsovitusta ei tehty.",
        "en": "The bed's loudness could not be measured: {name}. No level fit was applied.",
    },
    "export.silence_none": {
        "fi": "Hiljaisuuspassi on päällä, mutta sisäisiä riittävän pitkiä taukoja ei löytynyt.",
        "en": "The silence pass is on, but no long enough internal gaps were found.",
    },
    "export.only_macos": {
        "fi": "Final Cut Pro on vain macOS:llä.",
        "en": "Final Cut Pro exists only on macOS.",
    },
    "export.no_fcp": {
        "fi": "Final Cut Prota ei löytynyt.",
        "en": "Final Cut Pro was not found.",
    },
    "export.settings_failed": {
        "fi": "Asetuksia ei voitu tallentaa: {error}",
        "en": "Could not save the settings: {error}",
    },
    "audio.worker_died": {
        "fi": "Äänenkäsittely päättyi odottamatta (koodi {code}). "
        "Katso terminaalin loki.",
        "en": "Audio processing ended unexpectedly (code {code}). "
        "See the terminal log.",
    },
    "audio.duck_none": {
        "fi": "Vaimennus jäi pois: yhdellekään mikille ei syntynyt maskia "
        "({speakers}).",
        "en": "Ducking was skipped: no microphone got a mask ({speakers}).",
    },
    "audio.editor_timeout": {
        "fi": "Liitännäisen ikkuna oli auki liian kauan. Sulje se ja "
        "yritä uudestaan.",
        "en": "The plug-in's window was open too long. Close it and try again.",
    },
    "audio.earshot_missing": {
        "fi": "Earshotia ei ole asennettu. Asenna se Päätteessä: {command}",
        "en": "Earshot is not installed. Install it in Terminal: {command}",
    },
    "audio.earshot_old": {
        "fi": "Earshot {version} on liian vanha: ennen versiota {wanted} se "
        "saattoi siirtää puhetta, keksiä ääniä hiljaisuuteen tai pudottaa lyhyitä vastauksia. "
        "Päivitä se Päätteessä: {command}",
        "en": "Earshot {version} is too old: before {wanted} it could move the "
        "voice, make up sounds in silence or drop short replies. Update it in Terminal: {command}",
    },
    "audio.earshot_failed": {
        "fi": "Earshot ei saanut ääntä korjattua: {error}",
        "en": "Earshot could not restore the audio: {error}",
    },
    "audio.earshot_no_uv": {
        "fi": "Earshotin asennus tarvitsee uv-ohjelman. Asenna se osoitteesta "
              "https://docs.astral.sh/uv ja kokeile uudestaan.",
        "en": "Installing Earshot needs uv. Install it from "
              "https://docs.astral.sh/uv, then try again.",
    },
    "audio.earshot_install_failed": {
        "fi": "Earshotia ei saatu asennettua: {error}",
        "en": "Earshot was not installed: {error}",
    },
    "audio.earshot_installing": {
        "fi": "Earshotia asennetaan. Kokeile uudestaan, kun se on valmis.",
        "en": "Earshot is being installed. Try again when it is done.",
    },
    "audio.earshot_in_use": {
        "fi": "Ääntä käsitellään. Asenna Earshot, kun käsittely on valmis.",
        "en": "Audio is being processed. Install Earshot when it is done.",
    },
    "audio.earshot_channels": {
        "fi": "Earshot korjaa yhden mikrofonin kerrallaan, ja tämän tiedoston "
        "kanavat eroavat toisistaan.",
        "en": "Earshot restores one microphone at a time, and this file's "
        "channels differ.",
    },
    "audio.earshot_paused": {
        "fi": "Earshot ei toimi klo 00.00–07.00 Suomen aikaa. Kokeile aamulla.",
        "en": "Earshot does not run between 00.00 and 07.00 Helsinki time. "
        "Try again in the morning.",
    },
    "audio.earshot_stopped": {
        "fi": "Earshot pysäytettiin klo 00.00 Suomen aikaa, koska se ei toimi "
        "öisin. Tämä raita jäi kesken; käsittele se uudestaan klo 07.00 jälkeen.",
        "en": "Earshot was stopped at 00.00 Helsinki time, because it does not run "
        "at night. This track was not finished; process it again after 07.00.",
    },
    "audio.earshot_window": {
        "fi": "Earshotilla ei ole omaa ikkunaa: se valitsee itse.",
        "en": "Earshot has no window of its own: it chooses by itself.",
    },
    "audio.editor_failed": {
        "fi": "Liitännäisen ikkunaa ei saatu auki.",
        "en": "The plug-in's window could not be opened.",
    },
    "audio.editor_behind": {
        "fi": "Liitännäisen ikkuna ei noussut eteen.",
        "en": "The plug-in's window did not come to the front.",
    },
    "video.not_ready": {
        "fi": "Verhokäyrät eivät ole vielä valmiit. Reaktiokuvat tarvitsevat "
        "tiedon siitä kuka puhuu milloinkin.",
        "en": "The envelopes are not ready yet. Reaction shots need to know "
        "who is speaking when.",
    },
    "video.none_measured": {
        "fi": "Reaktiokuvat ovat päällä mutta yhtään lähikuvaa ei ole mitattu. "
        "Vienti tehtiin ilman niitä — aja mittaus ja vie uudestaan.",
        "en": "Reaction shots are on but no close-up has been measured. The "
        "export was made without them — run the measurement and export again.",
    },
    "export.motion_unmeasured": {
        "fi": "Leikkaus liikkeeseen on päällä mutta liikettä ei ole mitattu. "
        "Vienti tehtiin alkuperäisillä leikkauksilla — aja mittaus ja vie "
        "uudestaan.",
        "en": "Cut on movement is on but no movement has been measured. The "
        "export was made with the original cuts — run the measurement and "
        "export again.",
    },
    "export.beat_no_grid": {
        "fi": "Tahdinapaisu on päällä mutta musiikkipohjan tahtia ei tiedetä. "
        "Vienti tehtiin ilman napaisua — aseta pohjan tempo ja ensimmäinen "
        "isku.",
        "en": "Beat snap is on but the music bed's tempo is unknown. The "
        "export was made without snapping — set the bed's tempo and first "
        "beat.",
    },
    "video.no_candidates": {
        "fi": "Reaktiokuvat ovat päällä ja lähikuvat mitattu, mutta yksikään "
        "hetki ei läpäissyt porttia. Vienti tehtiin ilman niitä.",
        "en": "Reaction shots are on and the close-ups are measured, but no "
        "moment passed the gate. The export was made without them.",
    },
    "audio.debleed_no_grid": {
        "fi": "Ristivuodon vähennys jäi pois: puhujaruudukkoa ei ollut. "
        "Se tarvitsee vähintään kaksi mikkiä ja valmiin analyysin.",
        "en": "Bleed removal was skipped: there was no speaker grid. "
        "It needs at least two microphones and a finished analysis.",
    },
    "audio.rider_no_grid": {
        "fi": "Tasonkuljettaja jäi pois: puhujaruudukkoa ei ollut.",
        "en": "The level rider was skipped: there was no speaker grid.",
    },
    "audio.debleed_too_little": {
        "fi": "{name}in vuotoa ei vähennetty: liian vähän jaksoja joissa "
        "vain hän puhuu.",
        "en": "{name}'s bleed was not removed: too little material where "
        "they speak alone.",
    },
    "audio.debleed_no_path": {
        "fi": "{name}in vuotoa ei vähennetty: vuotopolkua ei saatu ratkaistua.",
        "en": "{name}'s bleed was not removed: the leakage path could not "
        "be solved.",
    },
    "audio.debleed_ate_speech": {
        "fi": "{name}in vuotoa ei vähennetty: vähennys olisi osunut tämän "
        "mikin omaan puheeseen.",
        "en": "{name}'s bleed was not removed: the subtraction would have "
        "eaten this microphone's own speech.",
    },
    "audio.debleed_no_gain": {
        "fi": "{name}in vuotoa ei vähennetty: vähennettävää ei ollut.",
        "en": "{name}'s bleed was not removed: there was nothing to remove.",
    },
    "export.audio_running": {
        "fi": "Äänen käsittely on kesken, joten {missing}/{total} "
        "mikkitiedostoa viedään käsittelemättömänä. Vie uudestaan kun "
        "käsittely on valmis — ennen kuin leikkaat Final Cutissa.",
        "en": "Audio processing is still running, so {missing}/{total} "
        "microphone files are exported unprocessed. Export again once "
        "it finishes — before you start editing in Final Cut.",
    },
    "export.audio_missing": {
        "fi": "{missing}/{total} mikkitiedostoa viedään käsittelemättömänä: "
        "käsittelyä ei ole ajettu tai se epäonnistui.",
        "en": "{missing}/{total} microphone files are exported unprocessed: "
        "processing has not been run, or it failed.",
    },
    # Viennin muistiinpano. Tämä menee <sequence>-elementin <note>-kenttään ja
    # näkyy Final Cutissa projektin muistiinpanona, joten se on käyttäjälle
    # näkyvää tekstiä siinä missä käyttöliittymän omat viestit. Säätimien
    # nimet ovat samat kuin selaimen puolella, jotta muistiinpanon voi lukea
    # rinnakkain sen ruudun kanssa jolla arvot asetettiin.
    "export.note": {
        "fi": "autoraffkat {version} · rytmi: {rhythm} · lyhin kuva {min_shot} s · "
        "ennakko {lead} s · häntä {hang} s · päällekkäispuhe: {overlap} · "
        "pitkä puheenvuoro: {longtake} · mikit: {audio} · mikroliike: {movement} · "
        "pysty: {vertical} · lähde: {source}",
        "en": "autoraffkat {version} · rhythm: {rhythm} · shortest shot {min_shot} s · "
        "lead {lead} s · hang {hang} s · overlapping speech: {overlap} · "
        "long turn: {longtake} · microphones: {audio} · "
        "micro-movement: {movement} · vertical: {vertical} · source: {source}",
    },
    "export.audio_on": {
        "fi": "käsitelty",
        "en": "processed",
    },
    "export.audio_off": {
        "fi": "käsittelemätön",
        "en": "unprocessed",
    },
    "export.movement_on": {
        "fi": "valekamera",
        "en": "on",
    },
    "export.movement_off": {
        "fi": "ei",
        "en": "off",
    },
    "export.vertical_on": {
        "fi": "kehyksinen",
        "en": "reframed",
    },
    "export.vertical_off": {
        "fi": "ei",
        "en": "off",
    },
    "export.vertical_unmeasured": {
        "fi": "Pystyvienti päällä mutta kuvia ei ole mitattu: vienti syntyy "
        "ilman kehyksiä. Paina «Mittaa kuva».",
        "en": "Vertical export is on but no video has been measured: the "
        "export has no reframing. Press “Measure video”.",
    },
    "export.vertical_unframed": {
        "fi": "Kuvat on mitattu, mutta yksikään lähikuva ei saanut kehystä.",
        "en": "Video has been measured, but no close-up qualified for reframing.",
    },
    # Säätimien arvot muistiinpanossa. Sanamuodot ovat samat kuin
    # `static/i18n.js`:ssä; kaksi luetteloa siksi, että selain ei lue
    # palvelimen katalogia eikä palvelin selaimen.
    "rhythm.broadcast": {"fi": "Tv ja podcast", "en": "Broadcast & Podcast"},
    "rhythm.mellow": {"fi": "Rauhallinen", "en": "Mellow"},
    "rhythm.hectic": {"fi": "Korkeatempoinen", "en": "Hectic"},
    "rhythm.custom": {"fi": "Mukautettu", "en": "Custom"},
    "overlap.wide": {"fi": "Laaja", "en": "Wide"},
    "overlap.hold": {"fi": "Pidä nykyinen", "en": "Hold current"},
    "overlap.louder": {"fi": "Vahvempi voittaa", "en": "Louder wins"},
    "longtake.return": {"fi": "Palaa puhujaan", "en": "Return to speaker"},
    "longtake.stay": {"fi": "Jää laajaan", "en": "Stay wide"},
    "longtake.reaction": {"fi": "Reaktiokuva", "en": "Reaction shot"},
    "binaries.missing": {
        "fi": "{name} puuttuu. Asenna: brew install ffmpeg (macOS) tai lataa "
        "ffmpeg (Windows).",
        "en": "{name} is missing. Install it: brew install ffmpeg (macOS), or "
        "download ffmpeg (Windows).",
    },
    "envelope.source_missing": {
        "fi": "Tiedostoa ei löydy: {path}",
        "en": "File not found: {path}",
    },
    "envelope.decode_failed": {
        "fi": "Äänen purku epäonnistui: {name}\n{error}",
        "en": "Decoding the audio failed: {name}\n{error}",
    },
    "audio.envelope_failed": {
        "fi": "Verhokäyrien laskenta epäonnistui: {error}",
        "en": "Computing the envelopes failed: {error}",
    },
    "audio.plugin_missing": {
        "fi": "Liitännäistä ei löydy: {path}",
        "en": "Plug-in not found: {path}",
    },
    "audio.plugin_failed": {
        "fi": "Liitännäistä ei voitu ladata: {name} — {error}",
        "en": "Could not load the plug-in: {name} — {error}",
    },
    "export.pan_none": {
        "fi": "Panorointi on päällä mutta istumajärjestystä ei ole mitattu — "
              "vienti jää ilman panorointia.",
        "en": "Panning is on but the seating has not been measured — "
              "the export goes out without it.",
    },
    "export.passthrough": {
        "fi": "Mikkirooleja ei ole, joten lähteen ääni ({names}) soi sellaisenaan.",
        "en": "No microphone roles, so the source's audio ({names}) plays as it is.",
    },
    "export.flat_no_multicam": {
        "fi": "Lähteessä ei ole monikameraklippiä, joten vienti on littana "
              "eikä kuvakulmaa voi vaihtaa Final Cutissa jälkikäteen. Final "
              "Cutissa: valitse kamerat ja mikit, «Uusi monikameraklippi» — "
              "ei «Synkronoi klipit», joka tekee vain liitetyt raidat.",
        "en": "The source has no multicam clip, so the export is flat and "
              "the camera angle can't be switched afterwards in Final Cut. "
              "In Final Cut: select the cameras and mics, «New Multicam "
              "Clip» — not «Synchronize Clips», which only makes attached "
              "lanes.",
    },
    "export.bad_dialect": {
        "fi": "Tuntematon vientikohde. Sallitut: fcp, resolve.",
        "en": "Unknown export destination. Allowed: fcp, resolve.",
    },
    "export.resolve_multicam": {
        "fi": "Resolve-vienti ei vielä tue monikameralähdettä. Vie Final Cutille "
              "tai käytä «Synkronoi klipit» -lähdettä.",
        "en": "Resolve export does not support a multicam source yet. Export "
              "for Final Cut, or use a «Synchronize Clips» source.",
    },
    "updates.check": {
        "fi": "Tarkista päivitykset…",
        "en": "Check for Updates…",
    },
    "trailer.no_file": {
        "fi": "Valitse videotiedosto.",
        "en": "Choose a video file.",
    },
    "trailer.bad_number": {
        "fi": "Arvo «{name}» ei kelpaa.",
        "en": "The value “{name}” is not valid.",
    },
    "trailer.bad_choice": {
        "fi": "Tuntematon kaista tai vientikohde.",
        "en": "Unknown lane or export destination.",
    },
    "trailer.bad_pieces": {
        "fi": "Palat eivät kelpaa: tyhjä lista, liian monta tai loppu ennen alkua.",
        "en": "The pieces are not valid: empty, too many, or an end before its start.",
    },
    "trailer.too_many_exports": {
        "fi": "Samalle trailerille on jo sata vientiä. Poista vanhoja.",
        "en": "There are already a hundred exports for this trailer. Delete old ones.",
    },
    "audio.program_short": {
        "fi": "Masterointi jäi tavoitteesta: tavoite {target} LUFS, tulos {got}.",
        "en": "Mastering fell short: target {target} LUFS, got {got}.",
    },
    "audio.program_none": {
        "fi": "Masterointi ohitettiin: yhtään käsiteltyä stemiä ei voitu mitata.",
        "en": "Mastering was skipped: no processed stem could be measured.",
    },
    "audio.plugin_skipped": {
        "fi": "Liitännäinen ohitettu, muu käsittely tehtiin: {error}",
        "en": "Plug-in skipped, the rest of the chain still ran: {error}",
    },
    "audio.plugin_length": {
        "fi": "Liitännäinen muutti pituutta ({before} → {after}).",
        "en": "The plug-in changed the length ({before} → {after}).",
    },
    "audio.chain_length": {
        "fi": "Käsittely muutti pituutta ({before} → {after}).",
        "en": "Processing changed the length ({before} → {after}).",
    },
    "audio.extract_failed": {
        "fi": "Äänen purku epäonnistui: {name}",
        "en": "Extracting the audio failed: {name}",
    },
    "audio.would_overwrite": {
        "fi": "Käsittely olisi kirjoittanut alkuperäisen päälle: {name}",
        "en": "Processing would have written over the original: {name}",
    },
    "audio.empty_file": {
        "fi": "Tyhjä äänitiedosto: {name}",
        "en": "Empty audio file: {name}",
    },
    "audio.source_missing": {
        "fi": "Lähdetiedostoa ei löydy: {path}",
        "en": "Source file not found: {path}",
    },
    "audio.plugin_shifted": {
        "fi": "Liitännäinen siirsi ääntä {samples} näytettä ({ms:.0f} ms): "
        "{name}. Kuva ja ääni erkanisivat, joten tulosta ei käytetä.",
        "en": "The plug-in shifted the audio by {samples} samples "
        "({ms:.0f} ms): {name}. Picture and sound would drift apart, "
        "so the result is not used.",
    },
    "audio.written_length": {
        "fi": "Kirjoitettu tiedosto on eri pituinen ({before} → {after}): {name}.",
        "en": "The written file has a different length ({before} → {after}): {name}.",
    },
    "insert.pick_first": {
        "fi": "Valitse tiedosto valintaikkunalla ennen lisäystä.",
        "en": "Choose the file with the picker before adding it.",
    },
    "insert.bad_kind": {
        "fi": "Insertin tyyppi on kuva tai video.",
        "en": "An insert is an image or a video.",
    },
    "insert.bad_file": {
        "fi": "Tiedostoa ei voi lukea kuvaksi tai videoksi: {path}",
        "en": "The file cannot be read as an image or video: {path}",
    },
    "insert.bad_time": {
        "fi": "Insertin aika puuttuu tai ei ole numero.",
        "en": "The insert time is missing or not a number.",
    },
    "insert.no_duration": {
        "fi": "Kuvalle pitää antaa kesto sekunteina.",
        "en": "An image needs a duration in seconds.",
    },
    "insert.horizontal_only": {
        "fi": "Insertit toimivat vain vaakaviennissä.",
        "en": "Inserts work only in horizontal export.",
    },
    "insert.not_ready": {
        "fi": "Leikkaus ei ole valmis: korjaa ensin listatut puutteet.",
        "en": "The cut is not ready: fix the listed problems first.",
    },
    "insert.outside": {
        "fi": "Hetki on ohjelman ulkopuolella tai leikattu pois.",
        "en": "That moment is outside the programme or cut out.",
    },
    "insert.unknown": {
        "fi": "Inserttiä ei löydy.",
        "en": "Insert not found.",
    },
    "insert.not_kept": {
        "fi": "Insertti {id} ei päätynyt vientiin: {status}.",
        "en": "Insert {id} was not included in the export: {status}.",
    },
    "insert.flat_not_written": {
        "fi": "Littaan viennin XML:ään insertit eivät kirjoitu; ne tulevat vain monikameraviennissä ja MP4:ssä.",
        "en": "Inserts are not written to a flat XML export; they go only into multicam export and the MP4.",
    },
}


def detect() -> str:
    """Oletuskieli järjestelmästä. Suomi vain jos järjestelmä on suomeksi."""
    for name in ("AUTORAFFKAT_LANG", "LANGUAGE", "LC_ALL", "LANG"):
        raw = os.environ.get(name, "")
        if raw:
            return "fi" if raw.lower().startswith("fi") else "en"
    try:
        code = locale.getlocale()[0] or ""
    except (ValueError, TypeError):
        code = ""
    return "fi" if code.lower().startswith("fi") else "en"


def normalise(value: str | None) -> str:
    """Kelvollinen kielikoodi, tai oletus."""
    text = (value or "").strip().lower()[:2]
    return text if text in LANGUAGES else DEFAULT


def set_language(value: str | None) -> str:
    _current.set(normalise(value))
    return _current.get()


def language() -> str:
    return _current.get()


def t(key: str, **params) -> str:
    """Käännetty teksti. Tuntematon avain palautuu sellaisenaan.

    Puuttuva avain ei saa kaataa mitään: virheviesti on jo virhepolulla, eikä
    käännösvirhe saa peittää alkuperäistä ongelmaa.
    """
    entry = CATALOG.get(key)
    if entry is None:
        return key
    text = entry.get(language()) or entry.get(DEFAULT) or key
    try:
        return text.format(**params) if params else text
    except (KeyError, IndexError, ValueError):
        return text


def _translate_for_speechmix(key: str, **params) -> str:
    """Kääntää kirjaston viestin, tai kieltäytyy jos avainta ei ole täällä.

    Nostaminen on tapa sanoa «ei minun»: ``messages.t`` nappaa sen ja
    käyttää omaa englanninkielistä oletustaan. Ilman tätä ``t`` palauttaisi
    tuntemattoman avaimen sellaisenaan, ja käyttäjä näkisi ruudulla
    tekstin «envelope.source_missing» — kirjasto liikkuu viikoittain, joten
    avain ehtii olla siellä ennen kuin se on täällä.
    """
    if key not in CATALOG:
        raise KeyError(key)
    return t(key, **params)


# Jaettu ketju kysyy viestinsä täältä.
#
# `speechmix` ei tunne tätä moduulia eikä saa tuntea: kolmesta
# sovelluksesta vain tällä on kaksi kieltä. Kirjastolla on oma
# englanninkielinen oletuksensa, ja tämä korvaa sen omilla teksteillään —
# jotka ovat samassa luettelossa kuin kaikki muutkin, joten uusi viesti
# lisätään yhteen paikkaan eikä kahteen.
speechmix.set_translator(_translate_for_speechmix)
