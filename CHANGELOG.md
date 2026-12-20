# Changelog

## 1.4.1

- **The studio closes properly when you close the browser.** It now shuts down about 15 seconds after the last studio page closes, freeing its memory. Before, it waited about 1½ minutes, and its shutdown check could stop working altogether, leaving the studio running in the background and holding lots of memory. If a song is still being made, it finishes and saves the song first. Pages open on other devices keep it running.

## 1.4.0

- **New "Better" quality.** Sound quality now has three choices: **Fast**, **Better** and **Best**. Better uses ACE-Step's standard-size full model (50 steps instead of 8, a one-time 5 GB download). On a 16 GB card it took about the same time as Fast. In a side-by-side test it kept the reggae groove steady instead of rushing, heard more of the words in house (72% → 85%) and put the vocal about 3–5 dB further forward. It fits comfortably on 12 GB graphics cards.
- **Best is for 16 GB cards.** On smaller cards (like a 12 GB RTX 5070) the big model didn't fit. Songs took 10+ minutes and came out badly. The studio now warns you about this when you pick Best on a smaller card and recommends Better.
- **Fixed:** when the graphics card ran out of memory, the studio retried a shorter song but kept the full lyrics. The structure fell apart, and it showed "Planning the arrangement" again after recording. Now, if a Better or Best song doesn't fit, it switches to Fast at the same length and tells you.
- **In-key check.** The studio now checks whether the singer is in the same key as the music. When it picks the best take, an off-key take loses to an in-key one, and off-key takes show "⚠ off-key".
- **Nu-Disco reworked.** It now asks for a live-band feel with bright major-key chords, and no longer asks for "filtered loops" or "French house" processing. In tests the singer stayed in key on every take.

## 1.3.1

- **Fixed:** on a fresh install, setup could stop at "Checking the music models" with a red error before anything downloaded.
- **Progress bars while installing.** An overall "Step X of 9" bar sits at the top of the setup window. Each model download shows its own bar with how much is done, the speed and the time left. The big graphics-card download shows pip's progress bar too.
- **Downloads survive a dropped connection.** Model downloads resume from where they stopped and retry by themselves, waiting a little longer each time. If the connection stays down, re-running the installer (or fix-it.bat) carries on where it left off instead of starting again. Package downloads also retry more patiently.
- The Best-quality model download inside the studio resumes and retries the same way.

## 1.3.0

- **Best quality option.** A new "Sound quality" choice: **Fast** (as before) or **Best**, which uses ACE-Step's full model (50 steps instead of 8) for richer detail. It needs a one-time download (about 19 GB, or 5 GB on smaller cards) and takes roughly twice as long. In a side-by-side test with the same lyrics and seed, Best sang more of the words clearly (reggae 83% → 95%, house 68% → 71%) and put the vocal about 4 dB further forward.
- **Sound like this song.** Under More options you can pick a track with the feel you're after, and the studio borrows its sound (instruments, groove and mix) without copying the tune or the words.
- **Lyrics fit the tempo.** Slow, laid-back styles like Reggae and Lo-Fi now get shorter lines with room to breathe, so the singer stays on the beat. Rap gets denser lines. Reggae lines went from about 9 syllables to about 7.

## 1.2.0

- **Listen to every take and pick your favourite.** When the studio records more than one take, it now keeps them all. Play each one under the song, and "Use" makes any take your song (download, mastering and stems all follow it). It no longer stops after the first clear take, so you always get the number of takes you asked for.
- **👍 / 👎 that the studio learns from.** Rate any take or song. The studio measures every take (how clearly the words come through, how loud the vocal sits, how rushed the drums feel, how busy the hi-hats are, how much bass there is) and learns which of those you like. Its picks follow your taste more and more as ratings come in. It also learns, per style, which of its two ways of describing the music to the engine you rate higher.
- **Steadier grooves, especially Reggae.** Every style is now described to the music engine in a short paragraph, the way the engine's own training examples are written, instead of a list of tags. In side-by-side tests on Reggae, the drums stopped rushing at double speed and the vocals came through more clearly. Reggae now spells out a slow, patient one-drop with plenty of space.
- The studio page always loads its newest version after an update (no stale copy left in the browser).

## 1.1.0

- **Lyrics that stick to your idea.** A new lyricist writes the words: a local writing model (Qwen3-4B, about 8 GB, downloaded once). The music engine's built-in songwriter used to drift away from the idea; in tests the chorus was about the idea 0 out of 16 times, and now it's 14 out of 16. Lyrics use the details you give, everyday words and fewer clichés, and the title comes from the song.
- **You choose whether other devices can connect.** The installer now asks whether phones, tablets and laptops on your home network may use the studio. It's off unless you tick it, and you can change it any time from the phone button at the top of the studio. Existing installs keep their current setting.
- **Cleaner uninstall.** The studio is closed first so nothing is left locked. The uninstaller asks whether to keep your songs (keeping them is the default), and removes the leftover desktop shortcut and empty folders.
- **Vocals stay clear over heavy drops.** Mastering now pulls the vocal out, lifts it only where the music buries it (like a chorus over a big bassline), and keeps the low end in proportion moment by moment, so the limiter no longer pumps the vocal on every bass hit. Songs that are already bass-heavy no longer get an extra bass boost.
- **Better Bass House.** The style asks for one bouncy, rolling bassline with the vocal on top, instead of four kinds of bass at once.
- **Clearer vocals with Vocal takes.** The studio can record two or three takes of a song, listen to each one, and keep the take that sings your lyrics most clearly. In testing, songs with muddy vocals dropped from about 1 in 5 to about 1 in 25 with "Best of 2" (the new default). It stops early when the first take is already clear. Works for English vocals.
- **More singable lyrics.** Lyric drafts are now also checked for comfortable line lengths, which helps the singer stay clear.
- The finished song shows when it was picked from several takes.

## 1.0.1

- Updates are quicker: graphics card support is no longer re-checked from scratch on every update.

## 1.0.0

The first installable release.

- **Installer for Windows 11.** Choose AMD Radeon or NVIDIA GeForce RTX. Your card is detected and pre-selected for you.
- **AMD Mode and NVIDIA Mode.** The studio shows which one it's using next to its title.
- **One-time tune-up.** At install, the studio works out the best setup your graphics card can handle and remembers it.
- **30 club and commercial styles.** House, Afro House, Tech House, Melodic Techno, Trance, Drum & Bass, Amapiano, Pop, R&B and more.
- **DJ-friendly song structures.** Choose how often sections change: every 16, 32 or 64 beats.
- **Four lengths.** Short, Radio edit, Long and a 6-minute Extended mix.
- **Master it.** Shape the final sound with a live preview, then save it as your master.
- **Stems.** Download separate WAVs for vocals, drums, bass and music.
- **Phone and tablet access** on your home network.
- **Update notices.** The studio tells you when a new version is out and updates itself in one click.
