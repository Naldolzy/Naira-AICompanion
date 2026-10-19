# NAIRA AI — API & ARCHITECTURE

> Kontrak teknis komunikasi antar modul. Semua kode yang dibuat Antigravity untuk backend maupun frontend (Unity/VTube Studio bridge) harus mengikuti skema pesan di sini.

## 1. Diagram arsitektur (high level)

```
[Mic Input] --> [STT] --\
                          \
[Text Input] -------------> [Backend Orchestrator (FastAPI)] --> [LLM] --> [Response Parser]
                                      |                                          |
                                      |                                   (text + emotion tag)
                                      v                                          |
                              [Memory (short+long term)]                        v
                                      |                                  [TTS] --> audio file
                                      v                                          |
                              [Emotion Engine] <------------------------------- +
                                      |
                                      v
                         WebSocket message ke Frontend
                                      |
                  +-------------------+-------------------+
                  v                                       v
        [VTube Studio (Live2D)]                  [Unity (3D/VRM)]
        - update parameter ekspresi               - trigger animasi/blendshape
        - lipsync dari amplitude audio             - lipsync via uLipSync
```

## 2. Alur satu interaksi (turn)

1. User bicara/mengetik → masuk ke backend via `/ws/chat` (WebSocket) atau `/api/chat` (REST, untuk teks saja)
2. Jika suara: audio → STT → teks
3. Teks user + context (dari Memory) → dikirim ke LLM dengan system prompt dari Personality Bible
4. LLM mengembalikan respon dalam format terstruktur (lihat schema di bawah)
5. Response Parser memisahkan teks jawaban dan tag emosi
6. Teks jawaban → TTS → file/stream audio
7. Backend kirim WebSocket message ke frontend berisi: teks, url/stream audio, emotion tag
8. Frontend (VTube Studio bridge / Unity) update ekspresi & mainkan audio dengan lipsync
9. Memory disimpan: short-term selalu, long-term hanya jika ada fakta baru yang layak diingat

## 3. Schema pesan WebSocket: Backend → Frontend

```json
{
  "type": "speak",
  "payload": {
    "text": "ya iyalah, emang lo kira gw dibikin buat apaan",
    "emotion": "smug",
    "audio_url": "/audio/temp/response_00123.wav",
    "duration_ms": 2400
  }
}
```

Field `emotion` harus salah satu dari daftar di Personality Bible (`neutral`, `playful`, `smug`, `caring`, `pouty`, `excited`, `flustered`).

## 4. Schema pesan Frontend → Backend

```json
{
  "type": "user_input",
  "payload": {
    "input_mode": "voice",
    "text": null,
    "audio_base64": "..."
  }
}
```

atau untuk input teks langsung:

```json
{
  "type": "user_input",
  "payload": {
    "input_mode": "text",
    "text": "gw laper nih tapi males masak",
    "audio_base64": null
  }
}
```

## 5. Format output LLM yang diminta (prompt engineering)

Sistem prompt harus meminta LLM mengembalikan JSON, bukan teks bebas, contoh instruksi di system prompt:

```
Selalu balas dalam format JSON:
{
  "reply": "<teks balasan kamu, gaya bicara sesuai personality>",
  "emotion": "<salah satu: neutral|playful|smug|caring|pouty|excited|flustered>"
}
Jangan tambahkan teks lain di luar JSON ini.
```

Response Parser di backend wajib validasi JSON ini (fallback ke `emotion: neutral` jika parsing gagal).

## 6. Endpoint REST (untuk debugging/tools eksternal)

| Method | Path | Fungsi |
|---|---|---|
| GET | `/health` | cek server hidup |
| POST | `/api/chat` | kirim teks, terima balasan teks+emotion (tanpa audio, untuk testing cepat) |
| GET | `/api/memory/summary` | lihat isi memory saat ini (debug) |
| POST | `/api/memory/reset` | reset short-term memory |

## 7. Modul yang bertanggung jawab apa

| Modul | Tanggung jawab | TIDAK bertanggung jawab atas |
|---|---|---|
| Backend Orchestrator | Routing, koordinasi antar modul | Logic personality itu sendiri |
| LLM Client | Panggil model, format prompt | Menyimpan memory permanen |
| Memory | Simpan & retrieve context | Menentukan emosi |
| Emotion Engine | Terjemahkan tag emosi ke parameter avatar (intensitas, durasi) | Generate teks balasan |
| TTS | Teks → audio | Menentukan apa yang diucapkan |
| Frontend (VTS/Unity) | Render visual, mainkan audio, lipsync | Logic percakapan |


---

## 8. Perception & Autonomous Event Messages

Fitur autonomy **tidak mengganti** message `speak` yang sudah ada. Event internal digunakan untuk mengaktifkan orchestrator, kemudian hasil akhirnya tetap dapat dikirim sebagai `speak`.

### 8.1 Internal event schema

```json
{
  "type": "context_event",
  "payload": {
    "event_id": "evt_001",
    "event_type": "APPLICATION_CHANGED",
    "source": "window",
    "confidence": 0.98,
    "importance": 0.55,
    "timestamp": "2026-09-21T08:30:00+07:00",
    "context": {
      "application": "Roblox",
      "window_title": "UMA Racing"
    }
  }
}
```

### 8.2 Attention decision

```json
{
  "type": "attention_decision",
  "payload": {
    "event_id": "evt_001",
    "decision": "speak",
    "priority": 0.72,
    "reason": "activity_change"
  }
}
```

Decision yang valid:

```text
ignore
observe
remember
speak
ask
act
```

### 8.3 World State

World State adalah internal backend state. Jangan kirim seluruh World State ke frontend setiap perubahan kecuali frontend memang membutuhkan data tersebut.

Contoh:

```json
{
  "user_activity": "gaming",
  "active_application": "Roblox",
  "game": "UMA Racing",
  "conversation_active": false,
  "naira_emotion": "playful"
}
```

### 8.4 Autonomous `speak`

Setelah agent memutuskan untuk berbicara, gunakan schema existing:

```json
{
  "type": "speak",
  "payload": {
    "text": "WOI dia nyalip lagi jir 😭",
    "emotion": "excited",
    "audio_url": "/audio/temp/response_00124.wav",
    "duration_ms": 2100
  }
}
```

Frontend tidak perlu tahu apakah response berasal dari:
- user request;
- proactive event;
- game event;
- tool result.

Semua hasil percakapan final harus tetap menggunakan kontrak `speak` yang sama.

### 8.5 Modul baru

| Modul | Tanggung jawab | TIDAK bertanggung jawab |
|---|---|---|
| Perception | Mengambil sinyal lingkungan | Menentukan respons |
| World State | Menyimpan konteks saat ini | Long-term memory |
| Event Detector | Mengubah perubahan state menjadi event | Generate teks |
| Attention Manager | Menentukan apakah perlu bereaksi | Generate teks |
| Agent/Planner | Reasoning dan memilih response/tool | Render avatar |
| Tool Registry | Menyediakan tools terkontrol | Menentukan personality |
| Game Adapter | Memahami sinyal game tertentu | Mengontrol seluruh agent |

### 8.6 Prinsip kompatibilitas

Backend lama:

```text
user_input
→ LLM
→ parser
→ TTS
→ speak
```

tetap valid.

Backend baru:

```text
perception
→ event
→ attention
→ LLM
→ parser
→ TTS
→ speak
```

Dengan demikian autonomy ditambahkan sebagai jalur input baru, bukan mengganti seluruh sistem.



---

## 10. Context-Aware Internal Contracts

Observation:

```json
{
  "source": "window",
  "type": "active_application",
  "value": {"application": "Roblox", "window_title": "UMA Racing"},
  "confidence": 0.98,
  "timestamp": "..."
}
```

World State:

```json
{
  "activity": "gaming",
  "application": "Roblox",
  "game": "UMA Racing",
  "confidence": 0.93
}
```

Inner State:

```json
{
  "mood": "playful",
  "energy": 0.78,
  "curiosity": 0.81,
  "attention": 0.82
}
```

Behavior decision:

```json
{
  "decision": "micro_react",
  "priority": 0.71
}
```

These are internal contracts. The existing frontend `speak` message remains the final output contract.
