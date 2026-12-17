# PodEdit v2.3

Turn two camera recordings of a conversation into an editable rough cut for DaVinci Resolve. PodEdit aligns the audio, identifies speaker turns, checks lip movement against each camera and generates an FCP XML 7 timeline. Review the proposed cuts in the Windows desktop app or run the same engine from PowerShell.

**Windows 11 · Python 3.13 · FFmpeg · CPU inference**

## Quick start

Bring two recordings with overlapping audio, one person per camera. Camera 1 supplies the master audio. The repository excludes recordings, model weights and generated edits.

### Install the engine

Install a recent FFmpeg build with libx264 and drawtext and ensure `ffmpeg` and
`ffprobe` are on `PATH`.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
python -m pip install -r requirements.txt
```

Accept the terms for
[pyannote Community-1](https://huggingface.co/pyannote/speaker-diarization-community-1), create a Hugging Face read token,
and place `HF_TOKEN=...` in `.env`. The first run stores weights under
`.model_cache/` inside this project. Later runs can use `--offline`.

### Open the desktop app

Install the .NET 9 SDK, then run these commands from the repository root.

```powershell
dotnet build desktop\PodEdit.Desktop\PodEdit.Desktop.csproj --configfile NuGet.Config
.\desktop\PodEdit.Desktop\bin\Debug\net9.0-windows\PodEdit.Desktop.exe
```

Drop a recording onto each monitor, select an output folder, and choose **Check setup** before **Start edit**. Inspect flagged assignments and play the cut reel before importing the XML. See [desktop controls](desktop/README.md).

### Run from PowerShell

Replace both input paths with your files. This example processes the first 25 minutes.

```powershell
python main.py `
  --cam1 "D:\Media\camera1.mp4" `
  --cam2 "D:\Media\camera2.mp4" `
  --output results\my_run `
  --max-duration 1500 `
  --editorial-profile balanced
```

After the first model download, add `--offline`. Use `--swap` only when visual
mapping is unavailable and the two camera assignments are reversed.
Windowed diarization is the default because the legacy global pass erased local
speaker exchanges. Use `--no-reactions` to disable listener cutaways or
`--max-primary-shot` to change their 60-second eligibility threshold.
`--second-speaker-max-cosine` exposes the adaptive confirmation threshold
(default 0.70); it is recorded in cache identities and the run manifest so a
threshold change cannot silently reuse an incompatible result.

Completed neural windows are stored under `diarization_windows/`. If processing
is interrupted, the next compatible run resumes from those checkpoints. A
checkpoint is rejected when the source fingerprint, model, speaker count,
sample rate, or window boundaries differ. `--force` deliberately bypasses both
the final diarization cache and the window checkpoints.
Exact-count confirmation evidence is stored separately under
`diarization_windows/exact_speaker_recovery/`; it is never substituted merely
because forcing two labels produced two clusters.

## Review the edit

| File | Purpose |
|---|---|
| `podedit_timeline.xml` | Import the editable sequence into Resolve |
| `podedit_preview.mp4` | Check timing and speaker assignments |
| `podedit_switch_review.mp4` | Review numbered cuts in context |
| `podedit_cut_report.csv` | Sort and inspect flagged decisions |
| `run_manifest.json` | Reopen an edit and inspect settings |

Keep the original recordings and master WAV available when importing. The XML references media on disk. Use [the import guide](DAVINCI_RESOLVE_IMPORT_GUIDE.md) for details.

## Scope and validation

The engine targets two speakers and two single-person angles. The preview and cut reel use a 30 fps output clock. Their frame selection assumes constant-rate sources starting at zero with accurate timing metadata. Variable-rate recordings, wide shots and uncertain speaker assignments need manual review.

Run the test suite from the project root. The rendering tests generate their own video patterns and check decoded pictures against expected capture indices. Private fixture checks skip when their inputs are absent.

```powershell
python -B -m unittest discover -s tests -v
```

The maintained entry points are `main.py` and `worker.py`. The editing engine lives in [pipeline](pipeline/), and [desktop](desktop/) contains the Windows client.
