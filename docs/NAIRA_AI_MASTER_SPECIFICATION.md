# NAIRA AI — MASTER SPECIFICATION

> **Cara pakai dokumen ini:** Paste seluruh isi file ini sebagai context/system prompt pertama ke Antigravity. Ini adalah "kitab utama" proyek — dokumen lain (Developer Guide, Personality Bible, API & Architecture, Memory/Emotion/Voice/Animation Guide) adalah turunan/detail dari sini. Ganti `NAIRA` dengan nama karakter kamu sendiri lewat find-replace bila perlu.

## 1. Apa itu NAIRA

NAIRA adalah AI companion / virtual assistant berbasis karakter ("waifu AI"), terinspirasi dari konsep AI VTuber seperti Neuro-sama. NAIRA bisa:

- Ngobrol natural dalam Bahasa Indonesia (casual, gaul, bukan formal robotik)
- Bercanda, ngeledek, nyindir user dengan nada akrab (bukan menyakiti — lihat Personality Bible untuk batasan)
- Punya suara sendiri (TTS dengan logat Indonesia yang pas dengan karakter)
- Punya wujud visual (Live2D 2D atau model 3D) yang bereaksi secara real-time — ekspresi wajah, lipsync, gestur
- Mengingat percakapan sebelumnya (memory jangka pendek & panjang)
- (Opsional, fase lanjut) Membaca chat livestream, screen-share reaction, dsb.

## 2. Prinsip desain

1. **Modular dulu, cantik belakangan.** Setiap komponen (LLM, STT, TTS, Avatar, Memory, Emotion) adalah service terpisah yang komunikasi lewat API/WebSocket. Jangan digabung jadi satu script raksasa.
2. **Development ≠ Deployment.** Development pakai API cloud dulu untuk iterasi cepat. Deployment akhir baru pindah ke model lokal sesuai spek target.
3. **Personality dulu, teknologi kemudian.** Karakter yang konsisten dan lucu lebih penting daripada model tercanggih.
4. **Bangun bertahap (lihat Roadmap).** Jangan coba bangun semua modul sekaligus — itu jalan pasti gagal untuk solo dev.

## 3. Tech stack ringkas

| Layer | Teknologi |
|---|---|
| Backend / Orchestrator | Python 3.11+, FastAPI, WebSocket |
| LLM (dev) | API cloud (Claude / GPT / Gemini) via HTTP |
| LLM (deployment) | Model lokal quantized (mis. Llama 3.1 8B Q4_K_M / Qwen2.5 7B Instruct) via Ollama atau llama.cpp |
| STT | faster-whisper (lokal, ringan) |
| TTS | XTTS-v2 / GPT-SoVITS / Bert-VITS2 (fine-tuned voice Indonesia) |
| Voice conversion (opsional) | RVC |
| Avatar 2D | Live2D Cubism + VTube Studio (kontrol via API) |
| Avatar 3D (alternatif) | Unity + VRM/VRoid + uLipSync |
| Database | SQLite (structured) + Chroma / Qdrant (vector memory) |
| Komunikasi Backend<->Frontend | WebSocket (JSON message) |

Detail arsitektur lengkap ada di `NAIRA_AI_API_ARCHITECTURE.md`.

## 4. Target spek hardware

### Development (laptop kamu)
- CPU: Ryzen 5 6600H
- GPU: AMD Radeon 660M (iGPU, tidak ada CUDA)
- RAM: 16GB

**Implikasi:** iGPU AMD tidak cocok untuk inference LLM lokal atau TTS neural yang berat. Selama development, gunakan API cloud untuk LLM, dan gunakan STT/TTS versi ringan/CPU-mode atau uji dengan sample singkat saja. Fokus development di laptop ini: logic backend, prompt engineering personality, struktur kode, integrasi avatar (Live2D/Unity tidak butuh GPU kuat untuk render dasar).

### Deployment (target akhir)
- CPU: Ryzen 5 3400G
- GPU: RTX 5060 8GB
- RAM: 12GB

**Implikasi:** GPU NVIDIA 8GB VRAM cukup untuk menjalankan LLM 7B–8B quantized (Q4) + TTS + avatar rendering, TAPI RAM 12GB jadi bottleneck utama — jangan jalankan banyak service berat bersamaan. Perlu quantization agresif dan load model satu per satu jika perlu (misal TTS load on-demand, bukan selalu resident di VRAM).

## 5. Roadmap (fase pembangunan)

**Fase 0 — Fondasi**
- Setup repo, struktur folder (lihat Developer Guide)
- Backend FastAPI kosong + endpoint health-check
- Definisikan personality dasar (draft Personality Bible)

**Fase 1 — Otak teks doang (tanpa suara/avatar)**
- Chat loop teks: user input → LLM (API cloud) → output teks
- Uji personality lewat CLI/terminal dulu, iterasi system prompt

**Fase 2 — Suara**
- Tambah STT (input suara → teks)
- Tambah TTS (teks → suara dengan voice model)

**Fase 3 — Avatar**
- Setup Live2D + VTube Studio (atau Unity + model 3D)
- Kirim parameter lipsync & ekspresi dari backend ke avatar

**Fase 4 — Memory & Emotion**
- Short-term memory (context window management)
- Long-term memory (vector DB)
- Emotion state machine yang mempengaruhi ekspresi & nada bicara

**Fase 5 — Migrasi ke deployment lokal**
- Ganti LLM API cloud → model lokal quantized di PC target
- Optimasi resource (RAM/VRAM budget)

**Fase 6 — Polish & fitur tambahan**
- Chat livestream reader, reaction ke screen, dsb (opsional)

## 6. Definisi "selesai" untuk MVP

NAIRA dianggap MVP-ready jika:
- Bisa diajak ngobrol teks/suara secara real-time tanpa lag signifikan
- Personality konsisten (lucu, nyeplos, tapi tetap enak diajak ngobrol — bukan toxic)
- Avatar bereaksi (lipsync + minimal 3-4 ekspresi: netral, senang, ngeledek, kesal-manja)
- Bisa mengingat konteks dalam satu sesi + minimal 1 fakta antar sesi (nama user, dsb)

## 7. Risiko & catatan penting

- **Batasan konten:** Fitur "mengejek/nyindir" harus tetap dalam koridor bercanda akrab, bukan pelecehan atau ujaran yang benar-benar menyakiti. Ini didetailkan di Personality Bible.
- **Resource lokal terbatas:** Jangan over-scope — solo dev dengan spek hardware segini harus realistis, prioritaskan modul inti dulu.
- **Voice cloning:** Pastikan hanya menggunakan suara yang kamu punya hak/izin untuk digunakan (voice sendiri, VA yang memberi izin, atau model open-source).


---

## 8. Autonomous & Context-Aware Companion

NAIRA bukan hanya sistem request/response. Target lanjutan adalah companion yang dapat memahami konteks aktivitas user dan bereaksi secara proaktif.

### 8.1 Perception

NAIRA dapat menerima sinyal dari:

- active window dan process;
- screen capture;
- optional vision model;
- microphone/STT;
- system/application events;
- game-specific adapter jika tersedia.

Perception tidak boleh langsung memanggil LLM terus-menerus. Gunakan perception murah → event detection → attention manager → LLM.

### 8.2 World State

NAIRA mempertahankan state sementara yang menggambarkan kondisi saat ini:

```text
User activity
Active application
Current game
Detected event
Recent conversation
NAIRA mood
Last interaction
```

World State bukan pengganti long-term memory.

### 8.3 Event-driven autonomy

NAIRA dapat bereaksi tanpa user mengirim pesan terlebih dahulu.

```text
Observe
→ Update World State
→ Detect Event
→ Attention Decision
→ Agent Reasoning
→ Response / Action / Wait
→ Emotion
→ Voice
→ Avatar
```

NAIRA harus memiliki alasan untuk berbicara. Proaktif tidak berarti berbicara terus-menerus.

### 8.4 Screen/game awareness

Fitur screen reaction dan game awareness adalah fase lanjutan dari MVP. Implementasi harus modular dan resource-aware, terutama karena target deployment menggunakan RTX 5060 8GB dan RAM 12GB.

Gunakan:
- active window/process detection untuk sinyal murah;
- specialized detectors/OCR jika memungkinkan;
- vision LLM hanya ketika diperlukan;
- game adapters untuk game-specific context.

Detail kontrak dan implementasi ada di `NAIRA_AI_PERCEPTION_AUTONOMY_SPECIFICATION.md`.

### 8.5 Tool autonomy

NAIRA dapat menggunakan tools, tetapi setiap tool harus memiliki permission boundary. Tidak boleh memberikan akses filesystem, aplikasi, browser, atau command execution tanpa batas kepada LLM.

### 8.6 Target companion

Target perilaku:

> NAIRA mengetahui apa yang sedang user lakukan, memahami perubahan konteks yang relevan, memilih kapan harus diam atau bereaksi, lalu merespons dengan personality, emotion, memory, voice, dan avatar yang konsisten.


---

## 10. Context-Aware Core

Advanced NAIRA adds Sensor Fusion, World Model, Inner/User/Behavior State, attention as a resource, and model routing.

```text
Sensors → Sensor Fusion → World Model → State → Attention → Agent → Behavior → Voice + Avatar
```

See `NAIRA_AI_WORLD_MODEL_INNER_STATE_SENSOR_FUSION.md`.
