# My Music Studio

Make complete songs with AI on your own Windows PC. Lyrics, vocals and a full mix: no cloud, no subscription.

You type an idea, pick a style (Vocal House, Afro House, Techno, Pop, R&B, Reggae… 30 in all) and a voice, and the studio writes the lyrics, performs and produces the song, and masters it. Everything runs on your graphics card.

It's built on the open-source [ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5) music model.

## Install

1. Download **MyStudio-Setup-x.y.z.exe** from the [latest release](https://github.com/lewispickles/MyStudio/releases/latest).
2. Run it. It detects your graphics card and pre-selects **AMD Mode** or **NVIDIA Mode**. You can change it.
3. The installer downloads the music engine and models (about 30 GB), then tunes itself once for your card. Allow 20–60 minutes.
4. Open **My Music Studio** from the desktop or the Start menu.

> Windows may show "Windows protected your PC" because the installer isn't code-signed. Click **More info → Run anyway**.

### What you need

| | |
|---|---|
| Windows | Windows 11 (or Windows 10 22H2), 64-bit |
| Graphics card | **AMD** Radeon RX 7000 / RX 9000 (tested: RX 9070 XT) with Adrenalin driver 26.1.1 or newer<br>**NVIDIA** GeForce RTX 30 / 40 / 50 with 8 GB or more (12 GB or more recommended). RTX 50 cards need driver 572 or newer |
| Memory | 32 GB RAM recommended |
| Disk | About 40 GB free |

## Features

- **30 club and commercial styles**, each with its own sound, song structure and mastering.
- **DJ-friendly arrangements:** drum intros and outros, builds, drops and breakdowns. Sections change every 16, 32 or 64 beats.
- **Lengths** from a 1-minute short to a 6-minute **Extended mix**.
- **Master it:** live in-browser mastering with quick looks such as Club loud and Spotify-ready, and sliders. Save the result as your master.
- **Stems:** separate WAVs for Vocals, Drums, Bass and Music.
- **Use it from your phone** on the same Wi-Fi.
- **Automatic updates:** a bar appears when a new version is out, and **Update now** installs it, keeping your songs and settings.

## How it works

- `studio/`: the app. It's a local web server (FastAPI) and a plain HTML/CSS/JS front end.
- `studio/tools/setup.ps1`: the install and repair script. It is safe to re-run.
  - It installs PyTorch for the chosen card: ROCm 7.2.1 for AMD, CUDA 12.8 for NVIDIA.
  - It also installs a pinned ACE-Step version and the models.
- `studio/tools/autotune.py`: the one-time tune-up.
  - It tries the best-quality setup first and checks that a full 6-minute song fits in graphics memory. If it doesn't, it steps down.
  - The result is saved to `runtime/tuned_settings.json` and reused for good. It only re-runs if the graphics card changes, or with `fix-it.bat -Retune`.
- `installer/MyStudio.iss`: the Inno Setup installer. GitHub Actions builds it and attaches it to each release.

## Releasing a new version

1. Update `VERSION` and add a section to `CHANGELOG.md`.
2. Push a tag: `git tag v1.2.3 && git push origin v1.2.3`.
3. The **Release** workflow builds the installer and publishes the release.
4. Installed studios show the update bar within a few hours, or straight away on restart.

## Credits

- [ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5) (MIT): the music model.
- [Demucs](https://github.com/facebookresearch/demucs) (MIT): stem separation.
- [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) (Apache-2.0): the lyricist.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT): the vocal-takes listening check.
