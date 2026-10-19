# NAIRA — Progress Log

_Terakhir diperbarui: 2026-10-06_

## Status Fase

| Fase | Fitur | Status |
|------|-------|--------|
| 1–5 | Backend FastAPI, STT/TTS, memori, profiling, VTS integrasi dasar | ✅ Done |
| 6 | Neuro-sama personality (idle thought, screen react) | ✅ Done |
| 7 / 7b / 7c | Perception layer, privacy filter, animasi spontan | ✅ Done |
| 8 | Tool system (YouTube/Spotify/browser) | ✅ Done |
| 9–11e | Vision (screen + webcam), 9Router, OpenRouter, inner state | ✅ Done |
| 13–13e | Live2D browser, lip sync, emotion→expression, mouse tracking (+VTS) | ✅ Done |
| 13f | **VTS Animation Engine v2** (lihat bawah) | ✅ Done (perlu uji live di VTS) |
| 15 | **PC TTS LAN Service**: FastAPI LAN di PC (RTX 5060), NairaPCTTSClient di laptop | ✅ Done |
| 15b | **Pipeline TTS + RVC v2**: RvcTtsProvider (Base TTS → RVC v2 CUDA RMVPE) | ✅ Done |
| 15c | **F5-TTS In-Process**: Inferensi Python API langsung, auto-inject ffmpeg | ✅ Done |
| 15d | **F5-TTS Worker Microservice (Opsi A)**: Isolasi venv (port 8766), bebas konflik omegaconf, inferensi ~1.5s, multi-tier fallback, batch 1-klik | ✅ Done |
| 12 | Migrasi RTX 5060 + Chatterbox lokal | 📋 Planned |

## Fase 13f — VTS Animation Engine v2 (2026-10-06)

**Masalah:** animasi VTS patah-patah & kurang ekspresif dibanding browser. Penyebab:
- Dua loop (`animate_speaking` 30fps + `_idle_loop`) saling override parameter.
- Ekspresi wajah di-set langsung (pop), sinus kaku, mulut sine fallback (curve audio kosong).
- Gerak selalu sama tiap respons.

**Solusi** ([vts_bridge.py](../frontend-live2d/vts_bridge.py)): satu engine `_idle_loop` 60fps yang memegang semua parameter.
- **Critically-damped spring** (`_sd`) untuk kepala/badan/mata/ahoge → licin, ada follow-through badan.
- **Wajah** di-interpolasi halus ke target emosi; kembali netral mulus di akhir.
- **Mulut**: buka cepat/tutup lambat; audio-curve jika ada, jika tidak generator suku-kata prosedural (dengan jeda napas).
- **Variasi tiap respons**: profil per emosi × gaya acak (`lively/calm/bouncy/sway/leaner`), mirror kiri-kanan, jitter amplitudo/frekuensi, **intro gesture** acak (nod/tilt/surprise/swing), **beat anggukan** acak + alis & ahoge ikut.
- **Idle**: sway berlapis, gaze saccade acak, kedip halus (kadang dobel), napas.
- **Mouse**: di-blend halus (bukan switch) dengan gerak idle/bicara.
- `animate_speaking()` kini hanya mengatur "adegan" (API tidak berubah, `chat.py` tidak perlu diubah).
- `set_emotion_params()` ikut memperbarui target wajah.

**Uji:** smoke test headless OK (60 fps, parameter valid). Perlu restart server & cek di VTube Studio.

## Catatan
- Pastikan di VTS **Smoothing** parameter Naira rendah (0–5); engine sudah menghaluskan sendiri, smoothing VTS tinggi menambah lag.
- Semua custom param Naira harus ter-bind ke param Live2D di VTS Model Settings.
