# NAIRA AI — MEMORY, EMOTION, VOICE & ANIMATION GUIDE

> Detail teknis untuk 4 subsistem yang paling sering bikin bingung solo dev. Baca setelah Master Spec & Developer Guide.

## 1. MEMORY

### Short-term memory
- Simpan N pesan terakhir (mulai dari N=10–15 turn) sebagai rolling buffer dalam RAM/session
- Dikirim sebagai bagian dari context ke LLM setiap request
- Reset saat sesi baru dimulai (atau tetap persist per user, tergantung desain)

### Long-term memory
- Gunakan vector DB (Chroma untuk simple/lokal, Qdrant kalau mau lebih scalable)
- Simpan fakta dalam bentuk kalimat pendek: "User bernama Naldo", "User kuliah jurusan software engineering", "User nggak suka dibangunin pagi"
- Retrieval: sebelum kirim ke LLM, query vector DB dengan pesan user saat ini, ambil top-3 fakta relevan, sisipkan ke context
- Proses "menyimpan fakta baru" bisa dilakukan dengan meminta LLM secara berkala mengekstrak fakta penting dari percakapan (function calling / structured output)

### Kapan menyimpan ke long-term
Jangan simpan semua obrolan — hanya fakta yang stabil (bukan mood sesaat, bukan info sensitif tanpa consent).

## 2. EMOTION ENGINE

### Alur
1. LLM mengeluarkan tag emosi eksplisit di setiap respon (lihat API & Architecture doc)
2. Emotion Engine menerima tag ini, menentukan:
   - Parameter ekspresi avatar (mata, mulut, alis)
   - Intensitas (0.0–1.0) berdasarkan konteks (misal capslock/tanda seru → intensitas naik)
   - Durasi ekspresi bertahan sebelum kembali ke neutral

### Mapping emosi ke parameter Live2D (contoh)
| Emotion tag | Parameter Live2D yang diubah |
|---|---|
| playful | Mata sedikit menyipit + mulut senyum miring |
| smug | Alis naik sebelah + senyum lebar |
| caring | Mata melembut, kepala miring dikit |
| pouty | Mulut cemberut, pipi mengembang |
| excited | Mata membesar, gerakan kepala lebih cepat |
| flustered | Efek blush overlay (jika model punya parameter ini) |

Untuk 3D/Unity: mapping serupa tapi ke blendshape weight pada model VRM.

### State machine sederhana
Emosi tidak langsung loncat — beri transisi halus (lerp 200–400ms) antar state supaya nggak terkesan patah-patah.

## 3. VOICE (STT + TTS)

### STT
- Gunakan `faster-whisper` (model size: `tiny`/`base` untuk latency rendah, `small` kalau akurasi kurang)
- Jalankan di CPU untuk development (laptop kamu tidak punya CUDA), OK untuk model kecil
- Di deployment (RTX 5060), bisa naikkan ke model `small`/`medium` dengan GPU acceleration

### TTS dengan logat Indonesia
Opsi, urut dari paling mudah ke paling custom:

1. **TTS Indonesia siap pakai** (kualitas standar, cepat setup) — cocok untuk MVP awal
2. **Fine-tune XTTS-v2** dengan sample suara (5–10 menit rekaman bersih) untuk kloning suara karakter dengan logat yang lebih pas
3. **RVC (Retrieval-based Voice Conversion)** di atas output TTS dasar untuk mengubah timbre suara menjadi lebih mirip karakter target — ini yang biasanya bikin "suaranya pas banget sama karakternya"

### Rekomendasi jalur untuk solo dev
Mulai dari opsi 1 (TTS siap pakai) di Fase 2 Roadmap, baru upgrade ke opsi 2/3 setelah backend & personality sudah solid — jangan mulai dari voice cloning custom, itu paling makan waktu.

## 4. ANIMATION / AVATAR

### Jalur Live2D + VTube Studio (direkomendasikan untuk MVP)
- Beli/buat model Live2D (Booth, Live2D marketplace, atau komisi artist)
- VTube Studio punya WebSocket API bawaan — backend Python cukup kirim JSON parameter, tidak perlu coding Unity sama sekali
- Lipsync: kirim nilai amplitude audio secara real-time ke parameter `ParamMouthOpenY`

### Jalur Unity + 3D (VRM/VRoid)
- Import model VRM ke Unity pakai package `UniVRM`
- Gunakan `uLipSync` untuk viseme/lipsync otomatis dari audio
- Buat `EmotionController.cs` yang menerima emotion tag via WebSocket, lalu set blendshape weight sesuai mapping
- Kamera & lighting setup terpisah dari logic AI — treat sebagai scene Unity biasa

### Kapan pilih yang mana
- Live2D → lebih cepat MVP, biaya asset lebih murah, cocok untuk solo dev pemula coding
- Unity 3D → lebih fleksibel (bisa gerak badan penuh, environment 3D) tapi kurva belajar Unity + C# lebih curam

## 5. Prioritas implementasi untuk solo dev pemula

1. Live2D + VTube Studio (bukan Unity 3D) untuk avatar
2. TTS siap pakai dulu, voice cloning belakangan
3. Emotion dengan 3-4 state dulu (neutral, playful, caring, excited), baru tambah state lain
4. Memory short-term dulu, long-term vector DB belakangan setelah chat loop stabil


---

## 6. WORLD STATE

World State adalah konteks sementara tentang apa yang sedang terjadi sekarang. Ini berbeda dari long-term memory.

Contoh:

```json
{
  "activity": "gaming",
  "application": "Roblox",
  "game": "UMA Racing",
  "event": "player_overtaken",
  "conversation_active": false,
  "naira_mood": "playful"
}
```

World State:
- boleh berubah setiap beberapa detik;
- tidak otomatis masuk long-term memory;
- harus memiliki sumber/tingkat confidence bila berasal dari perception;
- dapat di-reset tanpa menghapus memory jangka panjang.

---

## 7. EVENT & ATTENTION

Memory tidak hanya menerima percakapan. Event penting dari perception dapat menjadi input ke memory dan agent.

Contoh:

```text
Screen
 ↓
Event: GAME_STARTED
 ↓
Attention
 ↓
"NAIRA perlu bereaksi?"
```

Attention Manager harus mempertimbangkan:
- importance;
- relevance;
- confidence;
- cooldown;
- aktivitas user;
- recent conversation;
- mood/emotion NAIRA.

Kemungkinan keputusan:

```text
ignore
observe
remember
speak
ask
act
```

### Jangan spam

Event kecil tidak boleh membuat NAIRA terus berbicara. Event berulang harus memiliki cooldown/debounce.

---

## 8. MEMORY VS WORLD STATE

Gunakan pemisahan:

```text
WORLD STATE
"User sedang main Roblox sekarang."

LONG-TERM MEMORY
"User suka bermain Roblox."
```

Jangan menyimpan setiap observasi layar sebagai memory permanen.

Hanya simpan event/fakta yang:
- stabil;
- relevan;
- memang layak dipakai kembali;
- tidak sensitif tanpa consent.

---

## 9. PROACTIVE MEMORY

Event dapat menghasilkan kandidat memory:

```text
GAME_STARTED
 ↓
event context
 ↓
memory evaluator
 ↓
layak diingat?
```

Contoh yang mungkin layak:

```text
"User sedang mengembangkan project game Roblox."
```

Contoh yang tidak perlu:

```text
"User membuka Roblox pada 08:31."
```

---

## 10. CONTEXT RETRIEVAL UNTUK AUTONOMOUS RESPONSE

Saat event memicu LLM, context dapat disusun:

```text
Personality
+
World State
+
Current Event
+
Recent Conversation
+
Relevant Long-term Memory
+
Available Tools
```

Jangan memasukkan seluruh vector DB.

---

## 11. EMOTION DARI EVENT

Emotion NAIRA tidak hanya dipicu oleh user text. Event lingkungan dapat menjadi input.

Contoh:

```text
PLAYER_WON
→ excited

PLAYER_DIED
→ playful / smug / caring tergantung konteks

USER_ERROR_DETECTED
→ playful atau caring sesuai personality/context
```

Mapping final tetap harus konsisten dengan emotion states di Personality Bible dan API Architecture.

---

## 12. VOICE & AUTONOMOUS RESPONSE

Proactive response memakai pipeline TTS yang sama dengan response biasa:

```text
Event
→ Attention
→ LLM
→ Response Parser
→ TTS
→ Audio
→ Avatar
```

Jangan membuat jalur TTS kedua khusus untuk autonomy.
