# silencelearn

The silence threshold learned from the stretches a user muted by hand in a
Hindenburg session. No dependencies: one file, standard library only.

It is one file because it is also **shipped**: `colab-transcribe` uploads
`silencelearn.py` next to its Colab script, where the workspace does not
exist. `podcast-magic` imports it like any other package, so the two cannot
drift.

The library knows nothing about `.nhsx` files or audio. It takes tracks of
regions and a `Source` that answers two questions: which words a file has, and
what the level is over an interval. The callers do the reading and the decoding.

## Who is speaking

With enough examples in the hand-edited part, `Calibration.voice` is a small
model per microphone that says whether a word is its owner's. The caller uses
it instead of the threshold and the gap limit; without it, nothing changes.
How it works, what was measured and its weak spot (leak that grows after the
edited part) are in the module's documentation.

The method follows [CleanSlate](https://github.com/Today20092/podcast-bleed-reducer)
(MIT, Copyright (c) 2026 CleanSlate contributors): one regularised logistic
model per track, trained on what a person marked, with the level over the
expected leak as evidence. No code was taken. Ours works on transcribed words
instead of 32 ms frames and has no speech detector or correlation between
microphones.

## 2026-12-13 - Rajaa sanahaku alueeseen opittua kynnystä laskettaessa

Samasta tiedostosta leikattu istunto käytti koko sanalistaa joka alueen haussa. Säilytä yhden haun suora läpikäynti, tarkista järjestys toisella haulla ja käytä järjestetylle listalle kahta binäärihakua. Järjestämättömän tai NaN-alkuisen aineiston alkuperäinen läpikäyntijärjestys säilyy. Synteettisellä 12 000 sanan ja 300 alueen aineistolla mittaus sisälsi järjestystarkistuksen: noin 73 ms ennen, 1,2 ms jälkeen. Täsmälleen samat sana-ajat ja leikkaukset; ei koko ääniketjun mittaus.
