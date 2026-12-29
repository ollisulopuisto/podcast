"""Sanojen kohdistus suorittimella, PyTorchin MPS:llä ja MLX:llä: nopeus ja ajat.

``wordalign`` ajaa mallin Macilla suorittimella. Tämä ajaa saman äänen ja samat
sanat jokaisella taustalla ja vertaa sanojen aikoja suorittimen aikoihin:

    uv run --package podcast-magic --with torch==2.8.0 --with torchaudio==2.8.0 \\
        --with 'mlx>=0.30.6' python scripts/ab/align_bench.py jakso.wav jakso.json

``jakso.json`` on Whisperin raakatulos (``segments[].words[]``) tai
colab-transcriben ``*.words.json``. Ääni voi olla mikä tahansa ffmpegin lukema
tiedosto. ``--minutes 5`` (oletus) riittää: ryhmiä on silloin kymmeniä.

Vain neuroverkko vaihtuu. Ryhmittely, hylkäyssäännöt ja CTC-kohdistus ovat
``wordalign``in omia ja ajetaan suorittimella, joten MLX-tausta tarvitsee yhä
torchaudion. Kohdistin antaa ajat 20 ms:n kehyksinä: 20 ms:n ero on yksi kehys.

Jokainen ryhmä on eri pituinen, ja sekä MPS että MLX valmistelevat uuden muodon
ensimmäisellä kerralla. Siksi ajo tehdään kahdesti: ``1. ajo`` on se, minkä
käyttäjä odottaa, ja ``2. ajo`` näyttää pelkän laskennan.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

import wordalign

BACKENDS = ("cpu", "mps", "mlx")
#: Yksi kohdistimen kehys sekunteina; puolikas lisää pyöristykselle.
FRAME_S = 0.020


def raw_of(data: dict) -> dict:
    """Whisperin raakatulos sellaisenaan; ``{"w", "s", "e"}``-sanat sen muotoon."""
    if data.get("segments"):
        return data
    return {
        "words": [
            {"word": w["w"], "start": w["s"], "end": w["e"]} if "w" in w else w
            for w in data.get("words", [])
        ]
    }


def until(raw: dict, seconds: float) -> dict:
    """Vain sanat, jotka loppuvat ennen ``seconds``."""
    return {
        "segments": [
            {"words": [w for w in group if w["end"] <= seconds]}
            for group in wordalign.groups_of(raw)
        ]
    }


def compare(reference: list[dict], rows: list[dict]) -> dict:
    """Kuinka paljon sanojen alut ja loput eroavat; hylkäyksen muuttuminen erikseen."""
    if [r["word"] for r in reference] != [r["word"] for r in rows]:
        raise ValueError("eri sanat: vertailu ei tarkoita mitään")
    changed = 0
    starts: list[float] = []
    ends: list[float] = []
    for ours, theirs in zip(rows, reference, strict=True):
        if (ours["ctc_start"] is None) != (theirs["ctc_start"] is None):
            changed += 1
        elif ours["ctc_start"] is not None:
            starts.append(abs(ours["ctc_start"] - theirs["ctc_start"]))
            ends.append(abs(ours["ctc_end"] - theirs["ctc_end"]))
    both = starts + ends
    return {
        "compared": len(starts),
        "same": sum(a < 1e-6 and b < 1e-6 for a, b in zip(starts, ends, strict=True)),
        "over_a_frame": sum(
            max(a, b) > 1.5 * FRAME_S for a, b in zip(starts, ends, strict=True)
        ),
        "max_ms": max(both) * 1000 if both else 0.0,
        "acceptance_changed": changed,
    }


def make_mlx_aligner():
    """``wordalign.make_aligner`` niin, että MMS_FA:n neuroverkko on MLX:llä.

    Sama wav2vec2-large kuin torchaudiossa (``torchaudio.models.wav2vec2``) ja samat
    painot. Pudotukset ja ``layer_drop`` ovat vain opetusta varten, joten ne puuttuvat.
    """
    import mlx.core as mx
    import torch
    import torchaudio
    from mlx import nn

    bundle = torchaudio.pipelines.MMS_FA
    tokenizer, aligner = bundle.get_tokenizer(), bundle.get_aligner()
    model = bundle.get_model(with_star=False).eval()
    position = model.model.encoder.transformer.pos_conv_embed.conv
    weights = {
        key.removeprefix("model."): mx.array(value.numpy())
        for key, value in model.state_dict().items()
        if ".parametrizations." not in key
    }
    # Painonormi laskettuna auki: ``parametrizations`` antaa valmiin painon.
    pos = "encoder.transformer.pos_conv_embed.conv"
    weights[f"{pos}.weight"] = mx.array(position.weight.detach().numpy())
    del model, position
    for key, value in weights.items():
        if key.endswith("conv.weight"):  # (ulos, sisään, ydin) -> (ulos, ydin, sisään)
            weights[key] = value.transpose(0, 2, 1)
    mx.eval(weights)

    def linear(x, name):
        return x @ weights[f"{name}.weight"].T + weights[f"{name}.bias"]

    def norm(x, name):
        return mx.fast.layer_norm(x, weights[f"{name}.weight"], weights[f"{name}.bias"], 1e-5)

    def conv(x, name, **options):
        return mx.conv1d(x, weights[f"{name}.weight"], **options) + weights[f"{name}.bias"]

    def attention(x, name):
        batch, length, width = x.shape

        def heads(part):
            y = linear(x, f"{name}.{part}_proj")
            return y.reshape(batch, length, 16, width // 16).transpose(0, 2, 1, 3)

        y = mx.fast.scaled_dot_product_attention(
            heads("q"), heads("k"), heads("v"), scale=(width // 16) ** -0.5
        )
        return linear(y.transpose(0, 2, 1, 3).reshape(batch, length, width), f"{name}.out_proj")

    def emission_of(chunk):
        x = mx.array(np.asarray(chunk, dtype=np.float32))[None, :, None]
        x = (x - x.mean()) / mx.sqrt(x.var() + 1e-5)
        for i, stride in enumerate((5, 2, 2, 2, 2, 2, 2)):
            name = f"feature_extractor.conv_layers.{i}"
            x = nn.gelu(norm(conv(x, f"{name}.conv", stride=stride), f"{name}.layer_norm"))
        x = linear(
            norm(x, "encoder.feature_projection.layer_norm"),
            "encoder.feature_projection.projection",
        )
        # Ydin on parillinen (128): torchaudio pudottaa ylimääräisen viimeisen kehyksen.
        x = x + nn.gelu(conv(x, pos, padding=64, groups=16)[:, :-1])
        for i in range(24):
            name = f"encoder.transformer.layers.{i}"
            x = x + attention(norm(x, f"{name}.layer_norm"), f"{name}.attention")
            y = linear(norm(x, f"{name}.final_layer_norm"), f"{name}.feed_forward.intermediate_dense")
            x = x + linear(nn.gelu(y), f"{name}.feed_forward.output_dense")
        # Normi vasta kerrosten jälkeen: ``layer_norm_first`` koskee kerroksia, ja
        # torchaudio antaa sen koko pinolle käännettynä.
        x = linear(norm(x, "encoder.transformer.layer_norm"), "aux")
        return np.array(x - mx.logsumexp(x, axis=-1, keepdims=True))

    def align(chunk, words):
        emission = emission_of(chunk)
        spans = aligner(torch.from_numpy(emission[0]), tokenizer(words))
        ratio = len(chunk) / emission.shape[1] / bundle.sample_rate
        return [(s[0].start * ratio, s[-1].end * ratio) for s in spans]

    align.device = str(mx.default_device())
    return align


def make(backend: str):
    if backend == "mlx":
        return make_mlx_aligner()
    return wordalign.make_aligner(device=backend)


def measure(aligner, raw: dict, audio: np.ndarray, runs: int = 2) -> dict:
    """Kellota ``runs`` ajoa; rivit ja virheet viimeisestä."""
    seconds = []
    for _ in range(runs):
        errors: list[str] = []
        began = time.perf_counter()
        rows = wordalign.align_raw(raw, audio, aligner, errors=errors)
        seconds.append(time.perf_counter() - began)
    return {"seconds": seconds, "rows": rows, "errors": errors}


def report(results: dict[str, dict], minutes: float) -> str:
    """Taulukko; vertailukohta on ensimmäinen tausta."""
    names = list(results)
    base = results[names[0]]
    lines = [
        f"Ääntä {minutes:.1f} min, sanoja {len(base['rows'])}. Vertailukohta: {names[0]}.",
        "",
        "tausta  lataus  1. ajo  2. ajo  nopeus  samat   yli 20 ms  suurin ero  hyväksyntä muuttui",
    ]
    for name in names:
        got = results[name]
        diff = compare(base["rows"], got["rows"])
        lines.append(
            f"{name:<7}{got['load']:5.1f} s {got['seconds'][0]:6.1f} s{got['seconds'][-1]:6.1f} s"
            f"  {base['seconds'][0] / got['seconds'][0]:4.1f}x"
            f"  {diff['same']}/{diff['compared']}"
            f"  {diff['over_a_frame']:>6}"
            f"  {diff['max_ms']:>7.0f} ms"
            f"  {diff['acceptance_changed']:>6}"
        )
    return "\n".join(lines)


def main(argv=None, factory=make) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("audio")
    parser.add_argument("transcript", type=Path)
    parser.add_argument("--minutes", type=float, default=5.0, help="alusta, oletus 5")
    parser.add_argument("--backends", nargs="+", choices=BACKENDS, default=list(BACKENDS))
    parser.add_argument("--json", type=Path, help="kaikki rivit ja ajat tähän")
    args = parser.parse_args(argv)

    audio = wordalign.decode(args.audio)[: int(args.minutes * 60 * wordalign.RATE)]
    length = len(audio) / wordalign.RATE
    raw = until(raw_of(json.loads(args.transcript.read_text(encoding="utf-8"))), length)
    if not wordalign.groups_of(raw):
        parser.error("litteroinnissa ei ole sanojen aikoja tällä välillä")

    results: dict[str, dict] = {}
    for name in args.backends:
        print(f"[{name}] ladataan", file=sys.stderr, flush=True)
        began = time.perf_counter()
        try:
            aligner = factory(name)
        except (ImportError, wordalign.AlignerUnavailable) as exc:
            print(f"[{name}] ei käytettävissä: {exc}", file=sys.stderr)
            continue
        load = time.perf_counter() - began
        if where := getattr(aligner, "device", None):
            print(f"[{name}] laite: {where}", file=sys.stderr)
        results[name] = {"load": load, **measure(aligner, raw, audio)}
        # Kaatunut tausta ei saa näyttää nopealta: virheet kerrotaan.
        for message in results[name]["errors"]:
            print(f"[{name}]   ! {message}", file=sys.stderr)
        del aligner
    if not results:
        return 1
    print(report(results, length / 60))
    shifts = [
        abs(r["ctc_start"] - r["start"]) * 1000
        for r in next(iter(results.values()))["rows"]
        if r["ctc_start"] is not None
    ]
    if shifts:
        print(f"\nWhisperin alku siirtyi mediaanina {statistics.median(shifts):.0f} ms.")
    if args.json:
        args.json.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
