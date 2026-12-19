# Why ACE-Step 1.5?

**Short answer:** it's the best-sounding open-source song generator that works properly on an AMD graphics card under Windows, and it's very fast on your PC.

## What we compared (December 2026)

| Option | Songs with vocals | Works on an AMD card on Windows | Notes |
|---|---|---|---|
| **ACE-Step 1.5** | ✅ Yes, plus instrumentals | ✅ **Officially supported by AMD** | Most popular and best reviewed. Writes its own lyrics. Very fast. |
| MiniMax Music 3 | ✅ Yes | ❓ Not proven | Newer, but no reliable reports of it running on AMD under Windows |
| YuE / YuE2 | ✅ Yes | ❌ Built for NVIDIA cards | Much slower; needs more graphics memory |
| HeartMuLa | ✅ Yes | ❓ Not proven | Developer-focused, little community testing |
| Stable Audio | ⚠️ Mostly instrumental | ⚠️ Partly | Not built for full songs with lyrics |

Most AI music tools are built only for NVIDIA cards. ACE-Step 1.5 runs on both: AMD itself supports it on Radeon cards under Windows (ROCm), and it runs natively on NVIDIA GeForce RTX cards (CUDA). So one studio works on both kinds of PC.

## How it's set up on your PC

- **Graphics card:** AMD Radeon via AMD's own AI drivers (ROCm 7.2.1), or NVIDIA GeForce RTX via CUDA 12.8 (including RTX 50 series).
- **Precision:** uses a lighter number format (bfloat16), which your card handles natively. It's about twice as fast as the engine's cautious default and uses half the memory.
- **Model choice: the "XL turbo" music model**, the highest-quality one ACE-Step offers, plus the 1.7B songwriter model. On its own XL doesn't quite fit in 16 GB next to the songwriter, so the studio parks whichever part is idle in your system memory (you have 32 GB). That costs a few seconds but keeps the best quality.
- **Measured on your PC (XL, the default):**
  - Writing lyrics: about 10 seconds
  - 1-minute song: about 25–35 seconds
  - 3-minute song: about 35–90 seconds (longer when there are lots of lyrics)
- **Backup:** if XL ever fails to load, the studio quietly switches to the standard "turbo" model. That one fits entirely on the card (about 10 GB) and makes a 3-minute song in about 27 seconds.
- To always use the faster standard model, edit `studio/tuned_settings.json`: set `"dit_model": "acestep-v15-turbo"` and `"offload_to_cpu": false`.
- Everything (Python, models, caches and your songs) lives in `D:\AI Projects\Music Creation`.

## Fixes applied for AMD on Windows
- The engine's standard installer would replace AMD's PyTorch with the NVIDIA one. We install AMD's version directly and never use that installer.
- AMD's Windows PyTorch has no multi-GPU support, and one helper library breaks on that at startup. The studio adds a small stand-in for that missing piece (`studio/engine_bridge.py`).
- One helper library was pinned to the version the engine expects.
