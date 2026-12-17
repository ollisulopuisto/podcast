# colab-transcribe

Transcription and Auto-Silence on a Google Colab GPU. A local driver around
a pipeline that runs in the cloud — this machine uploads, the GPU works.
(Suomeksi: [README.fi.md](README.fi.md).)

## What it does

Point it at a folder holding Hindenburg `.nhsx` sessions and their audio.
It starts a Colab VM, uploads everything, transcribes there with Whisper large-v3-turbo
(Faster-Whisper on an NVIDIA GPU), writes the words into the session, mutes
every region where nobody speaks (Auto-Silence), and downloads the results:
`<jakso> litteroitu.nhsx` and `<jakso>_processed.nhsx`.
To transcribe without Auto-Silence, use `--transcribe-only` (or switch
Auto-Silence off in the TUI): you then get only `<jakso> litteroitu.nhsx`.
A readable script of the finished session is written next to it
(`<jakso>_processed.md`, or `<jakso> litteroitu.md` with `--transcribe-only`):
one paragraph per speaker turn, the track name as the speaker.

## Run it

The quickest way, on a Mac with [Homebrew](https://brew.sh): paste this into Terminal. It installs `uv` (and `ffmpeg` for the other tools) if missing, runs the Google sign-in the first time, and opens the app:

```
curl -fsSL https://raw.githubusercontent.com/ollisulopuisto/podcast/main/run.sh | sh
```

Or step by step:

On a Mac with [Homebrew](https://brew.sh), the only thing to install is uv:

```
brew install uv
```

Then, with nothing else installed (the `colab` tool comes along):

```
uvx --from "git+https://github.com/ollisulopuisto/podcast#subdirectory=colab-transcribe" colab-transcribe --login   # first time only
uvx --from "git+https://github.com/ollisulopuisto/podcast#subdirectory=colab-transcribe" colab-transcribe           # the TUI
```

`--login` signs you in to Google through the `colab` tool: it prints an address to open in a browser, and you paste the code it gives back into the terminal. That one sign-in covers both Colab and the Google Drive transfer, so `gcloud` isn't needed. You need a Google account with Colab; the free tier gives a T4 GPU.

In the commands below, `colab-transcribe` stands for that `uvx --from … colab-transcribe`, or for `uv run colab-transcribe` inside the repository after `uv sync --all-packages`:

```
colab-transcribe              # the TUI (interactive folder picker + onboarding)
colab-transcribe --check      # check helper apps and environment credentials
```

Fully scripted, no interface:

```
colab-transcribe --input ~/jakso/ --output ~/valmis/ --preset intra-mic
colab-transcribe --input ~/jakso/ --transcribe-only   # transcribe only, no Auto-Silence
colab-transcribe --input ~/jakso/yksi.nhsx            # one session out of a folder that holds several
colab-transcribe --input ~/jakso/ --inline-remarks    # script: short remarks like "(Guest: yes)" stay in the paragraph
colab-transcribe --input ~/jakso/ --no-bleed-filter   # also write the other mic's bleed into the session
colab-transcribe --input ~/jakso/ --dry-run     # print the plan, run nothing
colab-transcribe --input ~/jakso/ --gpu A100 --rms --thr -40
colab-transcribe --input ~/jakso/ --no-drive    # fallback to direct colab upload
colab-transcribe --session-status               # check active Colab session status
colab-transcribe --stop                         # stop active Colab session
colab-transcribe --input ~/jakso/ --reset-session # force stop and recreate Colab VM
colab-transcribe --input ~/jakso/ --keep-session  # keep Colab VM alive after completion
```

Files are uploaded straight to Colab (`--transfer direct`, default; big files go
in parts). `--transfer drive` goes through Google Drive instead, which is faster
but needs the Drive API to be usable on your account: without it Google answers
403, and the run falls back to the direct upload by itself. On the direct transfer
big WAVs are packed to FLAC first (lossless, unpacked in Colab); `--no-compress`
turns that off. Uploads are cached in the Colab session by content hash, so retrying a run that stopped halfway (same session) only sends what is missing; the cache goes when the session is stopped (`--keep-session` holds it).

With two mics each one hears both speakers. Only the words that are clearly louder on their own track than on the other are written into the session (the margin is measured on the material and logged as `Vuodon raja`); the script reads the filtered session.
Presets are the Colab script's: `remote` (tail 1.0 s, gap 1.0 s) and
`intra-mic` (RMS check on, tail 0.4 s, gap 0.4 s). `--thr`, `--tail`,
`--gap`, `--rms` and `--prompt` override after the preset.

`learned` learns the silence threshold from your own muting. Before the run,
open the session in Hindenburg and mute the stretches where nobody talks in
the first minute or two (a transcript is not needed for that), save, and run
with `--preset learned`. Each track's threshold is the level of its muted
stretches (90th percentile + 1 dB, so a cough does not set it), raised when
another track's speech leaks into the muted mic. Regions you muted by hand stay
muted. A track with under 3 s of muted audio, or whose muted level is as loud
as its speech, falls back to `--thr` and the log says why; a session with no
muted region at all stops without writing anything. The numbers are taste, not
measured. The calculation is the `silencelearn` library, which is uploaded to Colab next to the script.

### Plain audio: words as JSON (`--audio`, `--json`)

For callers that want the words and nothing else (the kuulas editor calls it so):

```bash
colab-transcribe --audio "Olli 1.wav" --audio Panu.mp3 --json words/ --progress
# Parakeet Ultra instead of Whisper large-v3-turbo
colab-transcribe --audio "Olli 1.wav" --json words/ --model parakeet-ultra
# Local Orukeet, without starting a Colab session
colab-transcribe --audio "Olli 1.wav" --json words/ --backend orukeet
# Also a plain text transcript next to the words file: words/Olli 1.txt
colab-transcribe --audio "Olli 1.wav" --json words/ --txt
```

`--txt` writes `<name>.txt` beside each `.words.json` after a successful run: `[MM:SS] text`
paragraphs separated by a blank line. A pause of 1.2 s or 80 words starts a new paragraph.
It works with every backend.

Every `--audio` file goes up in the same Colab session and `words/<name>.words.json` comes
back: `{"version":1,"timing":"whisper","language":"fi","rejected":0,"words":[{"w","s","e"}]}`,
seconds from the start of that file, in time order with `s < e` (an overlap shortens the
earlier word). No `.nhsx`, no Auto-Silence. The transfer is always direct: the audio goes to
a Google Colab VM and not through Drive. It goes at speech rate: 16 kHz, mono, 16-bit, as FLAC (about a fifth of a 48 kHz 24-bit WAV), because Whisper and the aligner turn the audio into 16 kHz mono on Colab anyway. Times are unchanged. `--no-compress` sends the file as it is, and so does a file libsndfile cannot read (m4a, mp4). Whisper large-v3-turbo is the default through Faster-Whisper; choose Parakeet Ultra
with `--model parakeet-ultra`. Both return word timestamps. `--prompt` is passed to Faster-Whisper; Parakeet Ultra ignores it.
`--backend orukeet` uses Orukeet's native local runtime without a Colab session and aligns its
segment text to word times with CTC (`timing: "orukeet-ctc"`). `--progress` prints `PROGRESS <0-100> <message>`
lines whose number never falls. A file that gets no words, or a missing result, makes the
exit code 1 with the reason on stderr; old `*.words.json` of the same names are deleted
before the run so they cannot pass for new ones. SIGTERM and Ctrl+C stop the Colab session
(unless `--keep-session`) and exit 130. Word times come from the selected model's native word timestamps
(`timing: "whisper"` or `timing: "parakeet-ultra"`).

Install Orukeet's local runtime and the CTC alignment dependencies with the commands in the
Finnish README, then run `orukeet install` to create the model receipt.

The cloud installs Photon and downloads the model on first use. A T4 smoke test fetched 1.26 GB of
model files; that run used synthetic Finnish speech and does not measure podcast accuracy.
Photon handles long-form segmentation and returns word times on the original recording clock.
No post-processing removes fillers or repeated words. Parakeet Ultra does not accept the
Whisper-style `--prompt` vocabulary.

`--align` (with `--audio`) corrects the word starts on the Colab VM with a forced aligner
(`packages/wordalign`, torchaudio `MMS_FA`) and marks the file `"timing": "ctc-v1"`; `rejected` is the
number of words that could not be placed (they keep Parakeet Ultra's time). It installs torch 2.8 into its
own folder on the VM and loads about 1.2 GB of weights, and it checks that **before** transcribing, so a
broken aligner stops the run without spending GPU time. If no word at all gets aligned the run fails
instead of writing a file marked as corrected. **Not run on a real Colab yet:** the install size and
time, and whether the aligner coexists with the transcriber's CUDA libraries, are unmeasured.
`--align-only` (with `--audio` and `--json`) skips transcription: it aligns the words already in
`<folder>/<name>.words.json` and replaces the file (`ctc-v1`, each word with `i`, its index in the
fast file). Transcribe without `--align` first for a fast result, then run this; with
`--keep-session` on the first run the audio is not uploaded twice. Colab only. Not run on a real Colab yet.
`docs/KUULAS-TIMECODES.md` records measurements from the former Whisper backend; they do not
transfer to Parakeet Ultra. Podcast accuracy has not been measured in this repository.

## Requirements

* [uv](https://docs.astral.sh/uv/) (`brew install uv`). The `colab` command-line tool is a dependency and comes with `uvx`; it is pinned to stable `google-colab-cli` 0.7.5, which requires `jupyter-kernel-client` 0.9.0.
* A Google account with Colab, signed in once with `colab-transcribe --login`. Alternatively, Google Cloud ADC credentials (`gcloud auth application-default login`) or `GOOGLE_APPLICATION_CREDENTIALS`.
* `colab-transcribe` onboards you automatically in the TUI or via `--check` if anything is missing.
* That is all locally. No ffmpeg is needed: the heavy work runs in the cloud, and the pipeline script ships inside this package.

## Note on the pipeline

The Colab script (`src/colabtranscribe/colab/pipeline.py`) is a standalone
snapshot of the transcription + Auto-Silence chain. It runs on Colab and
installs its own dependencies there, so it cannot import the workspace's
shared `speechmix` pipeline. See `CLAUDE.md` for what that means when the
shared chain changes.
