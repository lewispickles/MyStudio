# 🎵 My Music Studio

**Make complete, finished songs with AI on your own Windows PC.** Type an idea, pick a style and a voice, and a minute later you have a sung, produced and mastered track, as MP3 and WAV.

No cloud, no subscription, no upload limits. Everything runs on your own graphics card (AMD Radeon or NVIDIA GeForce RTX), and your songs never leave your PC.

[**⬇ Download the latest version**](https://github.com/lewispickles/MyStudio/releases/latest) · [What's new](CHANGELOG.md)

![The studio: describe your song, pick a style, then listen to and rate each take](docs/images/studio.jpg)

---

## What it does

| | |
|---|---|
| ✍️ **Writes the lyrics** | A local lyricist turns your idea into verses, a pre-chorus, a chorus and a bridge that stay on topic. You can edit every word before it's sung, or write your own. |
| 🎤 **Sings and produces it** | Female, male or duet vocals (or instrumental), with a full arrangement in your chosen style. It's powered by the open-source [ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5) music model. |
| 🔁 **Records several takes** | Up to three performances of each song. The studio listens to each one, picks the best, and lets you hear and swap between them all. |
| 💎 **Fast, Better or Best quality** | Fast makes a 3-minute song in about a minute. Better uses ACE-Step's full model (50 steps instead of 8) for richer detail, often in about the same time (a one-time 5 GB download, fine on 12 GB cards). Best uses the biggest full model (a one-time 19 GB download; it needs a 16 GB graphics card). |
| 🎧 **Sound like this song** | Give it a track with the feel you want, and it borrows the sound: instruments, groove and mix. |
| 👍 **Learns your taste** | Rate takes 👍 / 👎. The studio learns what you like (steady or busy drums, clear vocals, more or less bass) and picks takes your way. |
| 🎛️ **Masters it** | Every song comes out polished and loud enough for Spotify, radio or the club. Fine-tune it yourself with a live, in-browser mastering desk. |
| 🎚️ **Splits stems** | Separate WAVs for Vocals, Drums, Bass and Music, for DJ sets, acapellas and remixes. |
| 📱 **Works on your phone** | Optionally use the studio from any phone, tablet or laptop on your home Wi-Fi. |

## 30 styles

Each style has its own sound, song structure, tempo and mastering.

- **House:** Vocal House, Deep House, Piano House, Chicago House, Tech House, Afro House, Melodic House & Techno, Progressive House, Bass House, Nu-Disco
- **Techno & Trance:** Techno, Trance, Festival / Big Room, UK Garage, Drum & Bass
- **Pop & Urban:** Pop, Commercial Dance, R&B, Hip-Hop
- **Afro & Island:** Afrobeats, Amapiano, Reggae, Dancehall
- **Band & Chill:** Rock, Indie, Acoustic, Soul / Funk, Lo-Fi, Ambient / Chill, Cinematic

Club styles are arranged for DJs: drum intros and outros, builds, drops and breakdowns, with sections that change every 16, 32 or 64 beats. Lengths run from a 1-minute **Short** to a 6-minute **Extended mix**.

## Install

1. Download **MyStudio-Setup-x.y.z.exe** from the [latest release](https://github.com/lewispickles/MyStudio/releases/latest) and run it.
2. The installer detects your graphics card and picks **AMD Mode** or **NVIDIA Mode** for you. You can change it.
3. Choose whether phones and other devices on your home network may use the studio. It's off by default, and you can change it later.
4. The installer downloads the music engine and models (about 30 GB), then tunes itself once for your card. Allow 20–60 minutes, depending on your internet.
5. Open **My Music Studio** from the desktop or the Start menu. It opens in your web browser. The dot in the top-right turns green when it's ready, after about a minute.

> **"Windows protected your PC"?** The installer isn't signed with a paid certificate. Click **More info → Run anyway**.

### What you need

| | |
|---|---|
| **Windows** | Windows 11 (or Windows 10 22H2), 64-bit |
| **Graphics card** | **AMD** Radeon RX 7000 / RX 9000 (tested on RX 9070 XT) with Adrenalin driver 26.1.1 or newer<br>**NVIDIA** GeForce RTX 30 / 40 / 50 with 8 GB or more (12 GB or more recommended). RTX 50 cards need driver 572 or newer |
| **Memory** | 32 GB RAM recommended |
| **Disk** | About 40 GB free |

On an RX 9070 XT, a 3-minute song takes about a minute per take.

## Making a song

1. **Say what it's about.** For example: *"a summer night drive with someone I miss"*. Stuck? Press **🎲 Surprise me**.
2. **Pick a style, a voice and a mood**, then a length and how much bass.
3. Press **Make my song**. The lyrics appear first so you can change any words, then press **Go**.
4. **Listen to the takes.** Under the song, play each take, press **Use** to make one your song, and rate them 👍 / 👎.

### Tips for the best results

- **Be specific.** *"Dancing barefoot in my kitchen at 2am after a breakup"* gives better lyrics than *"a sad song"*.
- **Record 2 or 3 takes.** Take-to-take differences are big. In testing, the clarity of the vocals ranged from about 30% to 90% between takes of the same song.
- **Rate your takes.** After about six ratings (some up, some down), the studio starts picking takes the way you would.
- **Short, simple lines sing best.** If you write your own lyrics, aim for 6–10 syllables a line and use `[Verse]`, `[Chorus]` and `[Bridge]` to mark the parts.
- **Try "Another version"** to get a fresh performance with the same lyrics and style.

## Master it yourself

![The mastering desk, with quick looks and sliders and a live preview](docs/images/master-it.jpg)

Every song is mastered automatically, and the mastering keeps vocals clear over heavy drops. To shape it yourself, press **Master it**.

- Try a quick look: **Club loud**, **Spotify-ready**, **Warm & deep**, **Bright & crisp** or **Big & wide**.
- Fine-tune with the sliders. You hear every change instantly.
- Compare against the raw recording, then **Save as my master**.

The original recording is always kept, so you can re-master any time.

## Your songs and your privacy

- Songs are saved in the **My Songs** folder, each with an MP3, a WAV and a lyrics file. Removed songs go to `My Songs\.deleted` in case you change your mind.
- Nothing is uploaded anywhere. The only internet traffic is the one-time model download and a check for new versions.
- Phone access is off unless you turn it on. When it's on, only devices on your own home network can connect.

## Updating, repairing and uninstalling

- **Updates:** when a new version is out, a bar appears at the top of the studio. Press **Update now** and it updates itself and reopens, keeping your songs, models and settings.
- **Something broken?** Run **Repair My Music Studio** from the Start menu (or `fix-it.bat`). It checks everything and fixes what's broken, without touching your songs. If the studio never turns green, the last lines of `runtime\studio.log` say why.
- **Uninstall:** go to Windows Settings → Apps → Installed apps → My Music Studio → Uninstall. You'll be asked whether to keep your songs (keeping them is the default).

More help is in [START HERE.txt](START%20HERE.txt), which also comes with the install.

---

## For developers

<details>
<summary>How it's built, and how to release a new version</summary>

### Layout

- **`studio/`** is the app: a local FastAPI server with a plain HTML/CSS/JS front end (`studio/web/`).
  - `server.py` handles the API, song jobs, takes and the library.
  - `engine_bridge.py` wraps ACE-Step (models, memory, generation settings).
  - `songwriter.py` is the lyricist (Qwen3-4B-Instruct, run locally).
  - `listen.py` is the vocal-clarity check: it separates the vocal with Demucs and transcribes it with faster-whisper.
  - `learning.py` holds per-take measurements, learns a taste model from 👍 / 👎, and chooses between style-description variants per genre (Thompson sampling).
  - `master.py` is the mastering chain (vocal rescue, EQ, dynamic bass balance, glue, limiter). `stems.py` handles separation.
  - `presets.json` defines the styles, voices, moods and lengths. Each style is described to the engine in a short paragraph, the way ACE-Step's own training captions are written.
- **`studio/tools/setup.ps1`** is the install and repair script, and it's safe to re-run. It installs PyTorch for the chosen card (ROCm 7.2.1 for AMD, CUDA 12.8 for NVIDIA), a pinned ACE-Step commit and the models.
- **`studio/tools/autotune.py`** runs the one-time tune-up. It tries the best-quality setup first and steps down until a full 6-minute song fits in graphics memory. The result is saved to `runtime/tuned_settings.json`. To redo it, run `fix-it.bat -Retune`.
- **`studio/tools/style_test.py`** A/B-tests style descriptions through the running studio. It measures vocal level, words heard clearly and whether the drums rush.
- **`installer/MyStudio.iss`** is the Inno Setup installer, built by GitHub Actions for each release.

### Releasing

1. Update `VERSION` and add a section to `CHANGELOG.md`.
2. Push a tag that matches: `git tag v1.2.3 && git push origin v1.2.3`.
3. The **Release** workflow builds the installer and publishes the release, with the changelog section as its notes.
4. Installed studios show the update bar within a few hours, or straight away on restart.

</details>

## Credits

- [ACE-Step 1.5](https://github.com/ACE-Step/ACE-Step-1.5) (MIT): the music model.
- [Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) (Apache-2.0): the lyricist.
- [Demucs](https://github.com/facebookresearch/demucs) (MIT): vocal and stem separation.
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (MIT): the listening check for vocal takes.

You're responsible for how you use the songs you make. Check the model licences above if you plan to release music commercially.
