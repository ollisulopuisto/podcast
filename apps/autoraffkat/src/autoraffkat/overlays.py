"""Päällekuvat (kuvat, videot, alfa-otsikot): puhdas logiikka ilman tiedostoja.

Suunnitelma: docs/plans/2026-12-02-autoraffkat-overlay-inserts.md. Tämä moduuli
ei lue mediaa eikä kosketa renderöintiä; se vastaa vain kysymyksiin "missä ja
kuinka pitkään insertti on" ja "mitä raportti sanoo". Siksi se on testattavissa
ilman ffmpegiä tai Macia.

Päällekuva **ei ole** ``render.Shot``: ``flatten()`` korvaa kaiken ``lane != 0``
-kuvan alla olevan, ja se pyyhkisi insertin alta kuvan. Insertit kulkevat omana
listanaan, jota ``flatten()`` ei näe.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field

KIND_IMAGE = "image"
KIND_VIDEO = "video"
KIND_TITLE_OPENING = "title-opening"
KIND_TITLE_END = "title-end"
TITLE_KINDS = (KIND_TITLE_OPENING, KIND_TITLE_END)

ALPHA = "alpha"
OPAQUE = "opaque"
NEEDS_TRIAL = "needs-trial"  # voi kantaa alfaa, mutta ffmpeg ei välttämättä pura sitä

STATUS_KEPT = "kept"
STATUS_NO_LONGER_MATCHES = "no-longer-matches"
STATUS_OUTSIDE_RANGE = "outside-range"
STATUS_SKIPPED_CARD = "skipped-title-card"
STATUS_NOT_RENDERED = "not-rendered-export"

NOTE_NO_EDIT_NEARBY = "no edit nearby, placed at marker"
NOTE_SHORTENED_BY_CARD = "shortened to end before a title card"
NOTE_SHORTENED_BY_INSERT = "shortened, the next insert starts here"
NOTE_CLAMPED = "clamped to the programme range"

# Päätös 8: otsikkografiikat häivytetään oletuksena (kehyksiä sisään / ulos);
# insertit leikataan kovaa, ellei häivytystä ole asetettu.
TITLE_FADE_DEFAULT = (10, 8)
HARD_CUT = (0, 0)

LANE = 4  # päätös: lane 4, yhtenäinen, ei aukkoa

EPS = 1e-9


class Refused(Exception):
    """Tiedostoa tai vientiä ei voi käyttää insertille; viesti kerrotaan käyttäjälle."""


@dataclass
class Insert:
    """Yksi persistoitu insertti. Ohjelma-aika on vain vihje; ankkuri on totuus."""

    id: str
    kind: str
    path: str = ""
    anchor_file: str = ""
    anchor_time: float = 0.0
    hint_time: float = 0.0
    duration: float | None = None  # kuvalle käsin, videolle tiedoston kesto
    fade_in: int | None = None
    fade_out: int | None = None

    def to_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(data: dict) -> "Insert":
        return Insert(**{k: v for k, v in data.items() if k in Insert.__dataclass_fields__})


def inserts_from_json(data: list[dict] | None) -> list[Insert]:
    """Vanha projekti ilman inserttejä lataa tyhjän listan."""
    return [Insert.from_json(d) for d in (data or [])]


@dataclass
class Segment:
    """Yksi pala nykyisessä leikkauksessa: ohjelma-aika → lähdetiedosto."""

    start: float
    end: float
    file: str
    file_start: float


@dataclass
class Span:
    start: float
    end: float
    note: str = ""


@dataclass
class SnapSettings:
    beat: float = 3.0  # viive napsautetusta leikkauksesta
    end_margin: float = 0.5  # kuinka vähän ennen leikkausta kuva poistuu
    tolerance: float = 0.2  # "leikkauksella" = näin lähellä
    max_distance: float = 8.0  # kauimpana oleva leikkaus joka vielä napsautetaan


def program_time(segments: list[Segment], file: str, source_time: float) -> float | None:
    """Ankkurin ohjelma-aika nykyisessä leikkauksessa, tai None kun kohta on leikattu pois."""
    for seg in segments:
        if seg.file != file:
            continue
        length = seg.end - seg.start
        if seg.file_start - EPS <= source_time < seg.file_start + length - EPS:
            return seg.start + (source_time - seg.file_start)
    return None


def resolve_span(marker: float, duration: float, cuts: list[float], s: SnapSettings) -> Span:
    """Päätös 6: sisäänmeno seuraavalle leikkaukselle + tahti, ulostulo leikkaukselle."""
    cuts = sorted(cuts)
    near = [c for c in cuts if c >= marker - EPS and c - marker <= s.max_distance + EPS]
    if not near:
        return Span(marker, marker + duration, NOTE_NO_EDIT_NEARBY)
    cut = near[0]
    start = cut + s.beat
    later = [c for c in cuts if c > cut + EPS]
    if later and start >= later[0] - EPS:
        start = cut  # tahti ei saa viedä seuraavan leikkauksen yli
    natural = start + duration
    ahead = [c for c in cuts if c > start + EPS]
    end = natural
    if ahead:
        nxt = ahead[0]
        if abs(natural - nxt) <= s.tolerance + EPS:
            end = nxt
        elif nxt < natural:
            end = nxt - s.end_margin
            if end <= start + EPS:
                end = nxt
    return Span(start, end)


def _streams(probe: dict) -> dict:
    for st in probe.get("streams") or []:
        if st.get("codec_type", "video") == "video":
            return st
    raise Refused("tiedostossa ei ole kuvavirtaa")


_ALPHA_PIX_PREFIX = ("yuva", "rgba", "bgra", "argb", "abgr", "gbrap", "ya8", "ya16")


def alpha_verdict(probe: dict) -> str:
    """ffprobe-JSONista: ALPHA, OPAQUE tai NEEDS_TRIAL.

    pix_fmt ei riitä: VP9-alfa-WebM kertoo ``yuv420p`` ja alfa on
    ``alpha_mode``-tagissa. HEVC voi olla Applen alfa-HEVC, jota ffmpeg ei
    välttämättä pura; se tarvitsee koepurkun, eikä sitä koskaan oleteta peitteettömäksi.
    """
    st = _streams(probe)
    pix = str(st.get("pix_fmt") or "")
    if pix.startswith(_ALPHA_PIX_PREFIX):
        return ALPHA
    tags = {str(k).lower(): str(v) for k, v in (st.get("tags") or {}).items()}
    if tags.get("alpha_mode") == "1":
        return ALPHA
    if str(st.get("codec_name") or "") == "hevc":
        return NEEDS_TRIAL
    return OPAQUE


def require_decodable(probe: dict, decoded: bool) -> None:
    """Epäonnistunut koepurku kieltää tiedoston ja nimeää koodekin."""
    if alpha_verdict(probe) == NEEDS_TRIAL and not decoded:
        codec = _streams(probe).get("codec_name") or "?"
        raise Refused(f"koodekkia {codec} ei voi purkaa, alfaa ei voi todeta")


def require_horizontal(export: str) -> None:
    """V1 on vain vaakaa: pysty ja asettelut (paneelit) eivät renderöi inserttejä."""
    if export != "horizontal":
        raise Refused(f"insertit eivät ole käytössä viennissä: {export}")


def avoid_cards(span: Span, cards: list[tuple[float, float]]) -> Span | None:
    """Ei inserttiä korttien (intro/outro/krediitit) ajan päälle; lyhennetään tai jätetään pois."""
    out = span
    for c_start, c_end in sorted(cards):
        if c_start < out.end - EPS and c_end > out.start + EPS:
            if out.start >= c_start - EPS:
                return None
            out = Span(out.start, c_start, NOTE_SHORTENED_BY_CARD)
    return out


def keep_apart(spans: list[tuple[str, Span]]) -> list[tuple[str, Span]]:
    """Lane 4:llä ei saa olla päällekkäisiä: aiempi päättyy myöhemmän alkuun."""
    ordered = sorted(spans, key=lambda p: p[1].start)
    out: list[tuple[str, Span]] = []
    for i, (ident, sp) in enumerate(ordered):
        if i + 1 < len(ordered) and ordered[i + 1][1].start < sp.end - EPS:
            sp = Span(sp.start, ordered[i + 1][1].start, NOTE_SHORTENED_BY_INSERT)
        if sp.end - sp.start > EPS:
            out.append((ident, sp))
    return out


def clamp_to_range(span: Span, lo: float, hi: float) -> Span | None:
    start, end = max(span.start, lo), min(span.end, hi)
    if end - start <= EPS:
        return None
    note = span.note or (NOTE_CLAMPED if (start, end) != (span.start, span.end) else "")
    return Span(start, end, note)


def fade_frames(ins: Insert) -> tuple[int, int]:
    base = TITLE_FADE_DEFAULT if ins.kind in TITLE_KINDS else HARD_CUT
    return (
        base[0] if ins.fade_in is None else ins.fade_in,
        base[1] if ins.fade_out is None else ins.fade_out,
    )


@dataclass
class Resolved:
    id: str
    kind: str
    path: str
    span: Span
    fade: tuple[int, int]


@dataclass
class Placement:
    """Valmis, ruuduiksi laskettu insertti FCPXML-kirjoittajalle.

    ``start``/``end`` ovat ohjelman ruutuja. ``source_seconds`` on videon
    kesto tiedostossa (kuvalla 0). Fade-arvot ovat ruutuja; 0 on kova leikkaus.
    """

    id: str
    kind: str
    path: str
    start: int
    end: int
    width: int = 0
    height: int = 0
    source_seconds: float = 0.0
    fade_in: int = 0
    fade_out: int = 0
    name: str = ""

    @property
    def still(self) -> bool:
        return self.kind == KIND_IMAGE


@dataclass
class ReportEntry:
    id: str
    status: str
    start: float | None = None
    end: float | None = None
    note: str = ""
    fade: tuple[int, int] = HARD_CUT


@dataclass
class Plan:
    spans: list[Resolved] = field(default_factory=list)
    report: list[ReportEntry] = field(default_factory=list)


def plan_inserts(
    inserts: list[Insert],
    segments: list[Segment],
    cuts: list[float],
    settings: SnapSettings,
    range_start: float,
    range_end: float,
    cards: list[tuple[float, float]],
    export: str,
) -> Plan:
    """Kaikki insertit nykyiseen leikkaukseen: sijainnit ja raportti (päätös 9)."""
    plan = Plan()
    try:
        require_horizontal(export)
    except Refused as err:
        plan.report = [ReportEntry(i.id, STATUS_NOT_RENDERED, note=str(err)) for i in inserts]
        return plan

    pending: list[tuple[str, Span]] = []
    by_id = {i.id: i for i in inserts}
    for ins in inserts:
        fade = fade_frames(ins)
        length = float(ins.duration or 0.0)
        if ins.kind in TITLE_KINDS:
            if ins.kind == KIND_TITLE_OPENING:
                span: Span | None = Span(range_start, range_start + length)
            else:
                span = Span(range_end - length, range_end)
            span = clamp_to_range(span, range_start, range_end) if length > 0 else None
            if span is None:
                plan.report.append(ReportEntry(ins.id, STATUS_OUTSIDE_RANGE, fade=fade))
                continue
            pending.append((ins.id, span))
            continue
        at = program_time(segments, ins.anchor_file, ins.anchor_time)
        if at is None:
            plan.report.append(
                ReportEntry(ins.id, STATUS_NO_LONGER_MATCHES, fade=fade,
                            note="the anchored moment was cut out; place it again")
            )
            continue
        span = resolve_span(at, length, cuts, settings)
        clamped = clamp_to_range(span, range_start, range_end)
        if clamped is None:
            plan.report.append(ReportEntry(ins.id, STATUS_OUTSIDE_RANGE, fade=fade))
            continue
        free = avoid_cards(clamped, cards)
        if free is None:
            plan.report.append(ReportEntry(ins.id, STATUS_SKIPPED_CARD, fade=fade))
            continue
        pending.append((ins.id, free))

    for ident, span in keep_apart(pending):
        ins = by_id[ident]
        fade = fade_frames(ins)
        plan.spans.append(Resolved(ident, ins.kind, ins.path, span, fade))
        plan.report.append(
            ReportEntry(ident, STATUS_KEPT, span.start, span.end, span.note, fade)
        )
    kept = {r.id for r in plan.report}
    for ident, _ in pending:
        if ident not in kept:
            plan.report.append(
                ReportEntry(ident, STATUS_SKIPPED_CARD, note="overlapped another insert")
            )
    return plan
