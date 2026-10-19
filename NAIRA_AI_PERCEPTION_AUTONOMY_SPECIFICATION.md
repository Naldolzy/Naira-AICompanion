# NAIRA AI — PERCEPTION, WORLD STATE & AUTONOMOUS COMPANION SPECIFICATION

> Dokumen ini adalah spesifikasi tambahan untuk membuat NAIRA menjadi **AI companion proaktif dan context-aware**, bukan chatbot yang hanya merespons ketika user berbicara.
>
> Baca bersama `NAIRA_AI_MASTER_SPECIFICATION.md`, `NAIRA_AI_DEVELOPER_GUIDE.md`, `NAIRA_AI_API_ARCHITECTURE.md`, `NAIRA_AI_MEMORY_EMOTION_VOICE_ANIMATION.md`, dan `NAIRA_AI_PERSONALITY_BIBLE.md`.
>
> Dokumen ini memperluas sistem yang sudah ada. Jangan mengganti kontrak lama tanpa alasan teknis dan pengujian.

---

## 1. Target perilaku

NAIRA harus dapat:

- mengetahui aktivitas utama user di PC berdasarkan sinyal yang tersedia;
- memahami konteks layar secara berkala, bukan mengirim setiap frame ke LLM;
- mengetahui aplikasi/window/game yang sedang aktif;
- menerima input microphone dan mendeteksi percakapan;
- mempertahankan `World State` yang menggambarkan keadaan user dan lingkungan digital saat ini;
- mendeteksi event penting dari perubahan state;
- memutuskan apakah sebuah event cukup penting untuk memicu respons;
- melakukan respons proaktif tanpa harus selalu menunggu user mengirim pesan;
- menyesuaikan respons dengan personality, mood, memory, dan aktivitas user;
- tetap diam ketika tidak ada alasan yang cukup untuk berbicara;
- menggunakan tools secara terkontrol ketika user mengizinkannya.

Target akhirnya adalah perilaku seperti:

```text
User bermain game
        ↓
NAIRA mengetahui game sedang aktif
        ↓
Screen / event perception mendeteksi perubahan penting
        ↓
World State diperbarui
        ↓
Event Detector menghasilkan event
        ↓
Attention Manager menilai penting/tidak
        ↓
Jika penting → Agent Reasoning
        ↓
Personality + Memory + Emotion
        ↓
Response
        ↓
TTS + Avatar
```

---

## 2. Prinsip arsitektur

### 2.1 LLM bukan sensor

Jangan menggunakan LLM sebagai loop vision terus-menerus.

Salah:

```text
Screenshot → LLM → Screenshot → LLM → Screenshot → LLM
```

Benar:

```text
Screen Capture
    ↓
Perception / Detection
    ↓
Event
    ↓
Attention Manager
    ↓
LLM hanya jika diperlukan
```

### 2.2 LLM bukan daemon yang berbicara terus-menerus

NAIRA harus memiliki **attention gate**.

```text
event
  ↓
importance
  ↓
relevance
  ↓
cooldown
  ↓
should_speak?
  ├── NO → ignore / update state
  └── YES → agent reasoning
```

### 2.3 Semua observasi harus memiliki sumber

Setiap fakta di `World State` harus dapat dilacak ke sumber:

- `screen`
- `window`
- `process`
- `microphone`
- `system`
- `game`
- `user_input`
- `tool`

Jangan menganggap inferensi model sebagai fakta pasti.

---

## 3. Perception Layer

Perception Layer mengubah sinyal mentah menjadi informasi terstruktur.

### 3.1 Screen perception

Sumber:

- screen capture;
- active window screenshot;
- optional region-of-interest capture.

Jangan capture seluruh layar pada FPS tinggi untuk dikirim ke LLM.

Default awal:

```yaml
screen_perception:
  enabled: true
  capture_fps: 1
  max_llm_vision_calls_per_minute: 6
  active_window_only: true
```

Angka di atas adalah baseline yang dapat diubah setelah profiling.

### 3.2 Window/process perception

Deteksi:

- aplikasi aktif;
- title window;
- process aktif;
- perubahan aplikasi;
- game start/close;
- fullscreen/windowed state.

Contoh:

```json
{
  "source": "window",
  "application": "Roblox",
  "window_title": "UMA Racing",
  "process": "RobloxPlayerBeta.exe",
  "event": "application_changed"
}
```

### 3.3 Audio perception

Microphone pipeline:

```text
Microphone
   ↓
Voice Activity Detection
   ↓
Speech segment
   ↓
faster-whisper
   ↓
user transcript
```

VAD harus digunakan agar STT tidak terus berjalan ketika user diam.

### 3.4 Optional camera perception

Camera perception adalah fitur opsional dan harus:

- disabled by default;
- meminta consent;
- memiliki indikator status aktif;
- tidak menyimpan frame mentah tanpa alasan yang jelas.

---

## 4. World State

`World State` adalah snapshot konteks saat ini.

Contoh:

```json
{
  "timestamp": "2026-09-21T08:30:00+07:00",
  "user": {
    "activity": "gaming",
    "interaction_mode": "silent"
  },
  "screen": {
    "application": "Roblox",
    "window_title": "UMA Racing",
    "activity": "racing"
  },
  "game": {
    "name": "UMA Racing",
    "state": "race",
    "position": 2,
    "detected_event": "overtaken"
  },
  "conversation": {
    "last_user_message": null,
    "last_naira_message": "..."
  },
  "naira": {
    "mood": "playful",
    "energy": 0.72,
    "last_spoke_at": "..."
  }
}
```

### Aturan

- World State adalah state saat ini, bukan long-term memory.
- Jangan menyimpan semua screen frame ke memory.
- Jangan menganggap data vision sebagai 100% benar.
- Data dengan confidence rendah harus ditandai.
- State harus dapat di-reset tanpa menghapus long-term memory.

---

## 5. Event Detection

Event Detector membandingkan observasi/state sebelumnya dengan state sekarang.

Contoh event:

```text
APPLICATION_STARTED
APPLICATION_CHANGED
GAME_STARTED
GAME_CLOSED
USER_STARTED_TYPING
USER_STOPPED_TYPING
PLAYER_WON
PLAYER_LOST
PLAYER_DIED
PLAYER_LOW_HEALTH
PLAYER_OVERTAKEN
PLAYER_OVERTAKES
IMPORTANT_UI_CHANGE
ERROR_DETECTED
LONG_SILENCE
USER_SPEECH_DETECTED
```

Event harus memiliki format terstruktur:

```json
{
  "event_type": "PLAYER_OVERTAKEN",
  "source": "screen",
  "confidence": 0.91,
  "importance": 0.72,
  "timestamp": "...",
  "context": {
    "game": "UMA Racing",
    "position_before": 1,
    "position_after": 2
  }
}
```

Jangan membuat event game-specific seolah-olah universal. Gunakan adapter/plugin per game jika diperlukan.

---

## 6. Attention Manager

Attention Manager menentukan apakah NAIRA perlu bereaksi.

Input:

- event importance;
- relevance terhadap user;
- confidence;
- current activity;
- current conversation;
- NAIRA cooldown;
- recent speech;
- user preference;
- emotional context.

Output:

```json
{
  "decision": "speak",
  "priority": 0.84,
  "reason": "important_game_event"
}
```

Kemungkinan keputusan:

```text
ignore
observe
remember
speak
ask
act
```

### Cooldown

NAIRA tidak boleh memotong user atau berbicara terlalu sering.

Contoh baseline:

```yaml
attention:
  min_speak_interval_seconds: 8
  high_priority_bypass: true
  repeated_event_cooldown_seconds: 30
```

Nilai ini harus dapat dikonfigurasi.

---

## 7. Autonomous Agent Loop

Loop utama:

```text
OBSERVE
   ↓
UPDATE WORLD STATE
   ↓
DETECT EVENTS
   ↓
UPDATE MEMORY
   ↓
ATTENTION DECISION
   ↓
REASON
   ↓
RESPOND / ACT / WAIT
   ↓
UPDATE EMOTION
   ↓
UPDATE AVATAR
   ↓
WAIT
```

Pseudocode:

```python
while naira_running:
    observations = perception.observe()

    world_state.update(observations)

    events = event_detector.detect(
        previous_state=previous_state,
        current_state=world_state
    )

    memory.update(events)

    for event in events:
        decision = attention_manager.evaluate(
            event=event,
            world_state=world_state,
            memory=memory,
        )

        if decision.action in ["speak", "ask", "act"]:
            result = agent.reason(
                event=event,
                world_state=world_state,
                memory=memory,
            )

            executor.execute(result)

    avatar.update(world_state)
    previous_state = world_state.copy()
```

Implementasi aktual boleh berbeda, tetapi tanggung jawab layer harus tetap terpisah.

---

## 8. Agent Reasoning Context

Ketika LLM dipanggil karena event, context harus berisi seperlunya:

```text
PERSONALITY
+
CURRENT WORLD STATE
+
RELEVANT MEMORY
+
CURRENT EVENT
+
RECENT CONVERSATION
+
AVAILABLE TOOLS
+
OUTPUT SCHEMA
```

Jangan memasukkan seluruh database memory atau seluruh history setiap kali.

---

## 9. Proactive conversation

NAIRA boleh memulai percakapan jika:

- ada event relevan;
- ada perubahan konteks signifikan;
- ada alasan personality yang wajar;
- user tidak sedang berada dalam kondisi yang membutuhkan konsentrasi;
- cooldown mengizinkan.

Contoh:

```text
User membuka game
→ NAIRA boleh menyapa.

User sedang mengetik kode
→ NAIRA sebaiknya tidak menyela hanya karena melihat perubahan kecil.

Game selesai
→ NAIRA boleh bereaksi.

User kalah 10 kali
→ NAIRA dapat berkomentar jika event detector dan attention manager menilai relevan.
```

Proaktif bukan berarti random chatter.

---

## 10. Screen understanding strategy

Gunakan tiga tingkat:

### Level 0 — Cheap signals

Tidak memakai LLM vision:

- active window;
- process;
- title;
- screen changes;
- OCR sederhana;
- system events.

### Level 1 — Specialized detection

Gunakan detector ringan:

- OCR;
- template matching;
- object/event detector;
- game-specific adapter.

### Level 2 — Vision LLM

Gunakan hanya jika:

- event tidak dapat dipahami Level 0/1;
- perlu memahami konteks visual;
- confidence rendah;
- agent memang membutuhkan visual reasoning.

```text
Cheap signal
    ↓
Specialized detector
    ↓
Vision LLM
```

Bukan sebaliknya.

---

## 11. Game awareness

Game awareness harus modular.

```text
game_adapters/
├── generic/
├── roblox/
├── hogwarts_legacy/
└── ...
```

Generic adapter hanya mendeteksi hal yang aman dan umum.

Game-specific adapter boleh menyediakan:

```text
game_started
game_state
player_status
match_state
victory
defeat
score
position
```

Jika data tidak tersedia secara resmi, jangan mengasumsikan akses internal game. Gunakan screen/audio/window signals atau integrasi yang memang diizinkan.

---

## 12. Tool execution dan safety

Tools harus memiliki permission boundary.

Contoh:

```yaml
tools:
  filesystem:
    read:
      allowed_paths:
        - "D:/Projects/NAIRA"
    write:
      allowed_paths:
        - "D:/Projects/NAIRA"

  applications:
    allowed:
      - "code.exe"
      - "chrome.exe"
      - "spotify.exe"
```

NAIRA tidak boleh memiliki akses tak terbatas hanya karena LLM meminta tool.

Setiap tool harus:

1. validasi input;
2. cek permission;
3. jalankan;
4. return structured result;
5. catat event penting.

---

## 13. Observability

Sistem harus menyediakan log terstruktur:

```text
[PERCEPTION]
[WORLD_STATE]
[EVENT]
[ATTENTION]
[AGENT]
[TOOL]
[MEMORY]
[VOICE]
[AVATAR]
[ERROR]
```

Contoh:

```text
[PERCEPTION] Active window changed → Roblox
[EVENT] GAME_STARTED confidence=0.98
[ATTENTION] priority=0.61 decision=speak
[AGENT] generating response
[TTS] generating audio
[AVATAR] emotion=excited
```

Jangan log isi sensitif secara berlebihan.

---

## 14. Performance budget

Target awal:

- perception murah harus berjalan terus;
- vision LLM tidak boleh menjadi polling loop utama;
- LLM dipanggil event-driven;
- STT menggunakan VAD;
- TTS dapat di-load on-demand;
- memory retrieval hanya mengambil context relevan;
- semua interval dan model dapat dikonfigurasi.

Target deployment mengikuti hardware di Master Specification. Jangan mengasumsikan semua subsistem berat dapat resident sekaligus pada VRAM/RAM terbatas.

---

## 15. MVP autonomy

MVP autonomy tidak perlu langsung memahami semua game.

Minimum:

```text
✓ active window detection
✓ process detection
✓ screen capture
✓ event detector dasar
✓ world state
✓ attention manager
✓ proactive response
✓ voice input/output
✓ existing memory
✓ existing emotion/avatar pipeline
```

Contoh MVP:

```text
User membuka Roblox
→ NAIRA tahu Roblox aktif.

User membuka VS Code
→ NAIRA tahu aktivitas berubah.

User berbicara
→ STT → Agent.

Game berubah secara signifikan
→ event detector.

Event penting
→ attention manager.

Attention mengizinkan
→ LLM.

LLM response
→ existing response parser.

Emotion
→ existing emotion engine.

TTS
→ existing TTS.

Avatar
→ existing WebSocket/VTube Studio pipeline.
```

---

## 16. Non-goals untuk fase awal

Jangan langsung implementasi:

- continuous full-resolution vision;
- unrestricted computer control;
- camera monitoring;
- semua game-specific integrations;
- autonomous browsing tanpa permission;
- autonomous code execution tanpa sandbox;
- menyimpan seluruh screen recording;
- membuat NAIRA berbicara setiap beberapa detik.

Tujuannya adalah **context-aware**, bukan **surveillance bot** atau agent yang tidak terkendali.

---

## 17. Definition of done — Autonomous Companion

Fitur ini dianggap berhasil jika:

- NAIRA dapat mengetahui aplikasi aktif;
- NAIRA dapat mempertahankan World State;
- perubahan penting dapat menjadi event;
- event dapat difilter oleh Attention Manager;
- NAIRA dapat berbicara tanpa user mengirim chat terlebih dahulu;
- NAIRA tidak terus-menerus berbicara karena event kecil;
- respons proaktif tetap mengikuti Personality Bible;
- response tetap menggunakan schema API yang sudah ada;
- emotion tetap diproses oleh Emotion Engine;
- audio tetap melalui TTS;
- avatar tetap melalui frontend/VTube Studio/Unity;
- memory tetap dipisahkan dari World State;
- tool access dibatasi oleh permission.

---

## 18. Aturan untuk Antigravity

1. Jangan mengubah API contract lama hanya untuk menambahkan perception.
2. Jangan memasukkan screen capture loop ke `main.py`.
3. Buat modul terpisah untuk perception, event detection, world state, dan attention.
4. Jangan membuat LLM dipanggil setiap frame.
5. Jangan mengarang kemampuan game-specific tanpa adapter atau sumber data.
6. Semua autonomous action harus memiliki permission boundary.
7. Semua modul harus dapat dimatikan melalui config.
8. Implementasikan satu vertical slice terlebih dahulu:
   `active window → event → attention → LLM → speak`.
9. Setelah vertical slice stabil, baru tambahkan screen vision.
10. Setelah screen vision stabil, baru tambahkan game-specific adapters.
11. Jangan mengganti personality tanpa membaca Personality Bible.
12. Jangan mengganti WebSocket message schema tanpa memperbarui API & Architecture.
13. Setiap fitur baru harus memiliki test atau minimal reproducible debug mode.
