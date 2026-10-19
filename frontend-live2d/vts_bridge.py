"""
vts_bridge.py -- VTube Studio WebSocket Bridge untuk NAIRA AI
Kirim parameter ekspresi dan lipsync ke VTube Studio secara real-time.

Arsitektur:
- _recv_loop() berjalan sebagai background task, membaca SEMUA pesan dari VTS
- Setiap response di-dispatch ke asyncio.Future yang sesuai (berdasarkan requestID)
- _inject_params() adalah fire-and-forget: kirim dan TIDAK tunggu response
  → response kosong {} dari VTS langsung dibuang oleh recv_loop
- _send_request() untuk auth/query: buat Future, kirim, tunggu Future selesai
"""

import asyncio
import json
import time
import uuid
import math
from pathlib import Path
from typing import Optional
import websockets
from websockets.exceptions import ConnectionClosed


# === Konfigurasi VTube Studio ===
VTS_HOST = "localhost"
VTS_PORT = 8001  # Port default VTube Studio WebSocket API
VTS_API_URL = f"ws://{VTS_HOST}:{VTS_PORT}"

# Nama plugin yang akan tampil di VTube Studio
PLUGIN_NAME = "NAIRA AI Bridge"
PLUGIN_DEVELOPER = "NAIRA Dev"
PLUGIN_ICON = ""  # Opsional: base64 icon

# File untuk menyimpan token autentikasi (agar tidak perlu klik Allow setiap restart)
TOKEN_FILE = Path("./data/.vts_token")

# Token autentikasi in-memory
_AUTH_TOKEN: Optional[str] = None


def _load_saved_token() -> Optional[str]:
    """Baca token yang tersimpan dari file."""
    try:
        if TOKEN_FILE.exists():
            token = TOKEN_FILE.read_text(encoding="utf-8").strip()
            return token if token else None
    except Exception:
        pass
    return None


def _save_token(token: str) -> None:
    """Simpan token ke file agar persist antar restart."""
    try:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(token, encoding="utf-8")
    except Exception as e:
        print(f"[VTSBridge] Gagal simpan token: {e}")



class VTSBridge:
    """
    Jembatan komunikasi antara NAIRA backend dan VTube Studio.
    Menggunakan VTube Studio API (WebSocket) dengan message dispatcher.
    """

    def __init__(self):
        self._ws: Optional[websockets.WebSocketClientProtocol] = None
        self._connected = False
        self._auth_token: Optional[str] = None
        # requestID → asyncio.Future (untuk _send_request)
        self._pending_requests: dict[str, asyncio.Future] = {}
        # Background task untuk recv loop & idle
        self._recv_task: Optional[asyncio.Task] = None
        self._lipsync_task: Optional[asyncio.Task] = None
        self._idle_task: Optional[asyncio.Task] = None
        self._idle_enabled: bool = True
        self._is_speaking: bool = False
        self._current_face_params: dict = {}  # face expression params untuk re-inject setiap frame
        # Animation engine state
        self._speak: Optional[dict] = None
        self._face_hold = None
        self._face_hold_end: float = 0.0        # timestamp kapan hold berakhir
        self._face_hold_start: float = 0.0      # timestamp kapan hold mulai
        self._face_hold_emotion: dict = {}      # target emosi yang di-hold
        self._sp_pos: dict = {}
        self._sp_vel: dict = {}
        self._face_cur: dict = dict(self._FACE_NEUTRAL)
        self._face_tgt: dict = dict(self._FACE_NEUTRAL)
        self._mouse_dx = 0.0
        self._mouse_dy = 0.0
        self._mouse_ts = 0.0
        self._mouse_w = 0.0
        self._mouse_last_inject = 0.0

    # ================================================================
    # KONEKSI & AUTH
    # ================================================================

    async def connect(self) -> bool:
        """
        Sambungkan ke VTube Studio dan mulai recv loop.
        Return True jika berhasil.
        """
        try:
            self._ws = await websockets.connect(VTS_API_URL, ping_interval=20)
            self._connected = True
            print(f"[VTSBridge] Terhubung ke VTube Studio di {VTS_API_URL}")

            # Mulai background recv loop SEBELUM auth
            self._recv_task = asyncio.create_task(self._recv_loop())

            # Autentikasi dengan VTube Studio
            auth_success = await self._authenticate()
            if auth_success:
                # Buat custom params untuk fitur body/breath/eye smile
                await self._ensure_custom_params()
                # Mulai idle loop otomatis
                if self._idle_enabled:
                    self.start_idle_loop()
            return auth_success

        except (ConnectionRefusedError, OSError) as e:
            print(f"[VTSBridge] Gagal terhubung ke VTube Studio: {e}")
            print("[VTSBridge] Pastikan VTube Studio sudah dibuka dan plugin API aktif")
            self._connected = False
            return False

    async def disconnect(self) -> None:
        """Putuskan koneksi dari VTube Studio."""
        self.stop_idle_loop()

        if self._lipsync_task:
            self._lipsync_task.cancel()

        if self._recv_task:
            self._recv_task.cancel()
            try:
                await self._recv_task
            except asyncio.CancelledError:
                pass

        if self._ws and self._connected:
            await self._ws.close()
            self._connected = False
            print("[VTSBridge] Koneksi ditutup")

    # ================================================================
    # MESSAGE DISPATCHER (BACKGROUND RECV LOOP)
    # ================================================================

    async def _recv_loop(self) -> None:
        """
        Background task: terus-menerus baca pesan dari VTube Studio.
        - Jika ada requestID yang cocok di _pending_requests -> set Future
        - Jika VTS return APIError -> log ke console
        - Selain itu (response inject kosong) -> buang
        """
        try:
            async for raw in self._ws:
                try:
                    msg = json.loads(raw)
                    req_id = msg.get("requestID")
                    msg_type = msg.get("messageType", "")

                    # Log error dari VTS
                    if msg_type == "APIError":
                        err = msg.get("data", {})
                        print(f"[VTSBridge] ERROR dari VTS: ID={err.get('errorID')} msg={err.get('message')}")

                    if req_id and req_id in self._pending_requests:
                        fut = self._pending_requests.pop(req_id)
                        if not fut.done():
                            fut.set_result(msg)
                    # Response lain (inject ack, dll) -> buang
                except (json.JSONDecodeError, Exception):
                    pass
        except ConnectionClosed:
            print("[VTSBridge] Koneksi ke VTube Studio terputus")
            self._connected = False
        except asyncio.CancelledError:
            pass
        except Exception as e:
            print(f"[VTSBridge] recv_loop error: {e}")
            self._connected = False

    # ================================================================
    # REQUEST-RESPONSE (untuk auth & query)
    # ================================================================

    async def _send_request(self, request_type: str, data: dict = None) -> Optional[dict]:
        """
        Kirim request ke VTube Studio dan tunggu response spesifik.
        Gunakan HANYA untuk auth dan query — BUKAN untuk animasi loop.
        """
        if not self._ws or not self._connected:
            return None

        msg_id = str(uuid.uuid4())[:8]
        payload = {
            "apiName": "VTubeStudioPublicAPI",
            "apiVersion": "1.0",
            "requestID": msg_id,
            "messageType": request_type,
            "data": data or {},
        }

        # Buat Future yang akan di-resolve oleh _recv_loop
        loop = asyncio.get_event_loop()
        fut: asyncio.Future = loop.create_future()
        self._pending_requests[msg_id] = fut

        try:
            await self._ws.send(json.dumps(payload))
            timeout = 30.0 if request_type in ("AuthenticationTokenRequest", "AuthenticationRequest") else 5.0
            return await asyncio.wait_for(fut, timeout=timeout)
        except asyncio.TimeoutError:
            self._pending_requests.pop(msg_id, None)
            print(f"[VTSBridge] Timeout menunggu response untuk {request_type}")
            return None
        except ConnectionClosed:
            self._pending_requests.pop(msg_id, None)
            self._connected = False
            return None
        except Exception as e:
            self._pending_requests.pop(msg_id, None)
            print(f"[VTSBridge] Error send_request {request_type}: {e}")
            return None

    # ================================================================
    # FIRE AND FORGET (untuk animasi)
    # ================================================================

    async def _inject_params(self, param_values: list) -> None:
        """
        Fire-and-forget: kirim InjectParameterDataRequest TANPA tunggu response.
        Response dari VTS akan di-log jika ada error (via _recv_loop).
        param_values: list of {"id": str, "value": float}
        """
        if not self._ws or not self._connected:
            return

        payload = {
            "apiName": "VTubeStudioPublicAPI",
            "apiVersion": "1.0",
            "requestID": str(uuid.uuid4())[:8],
            "messageType": "InjectParameterDataRequest",
            "data": {
                "faceFound": True,
                "mode": "set",
                "parameterValues": param_values,
            }
        }
        try:
            await self._ws.send(json.dumps(payload))
        except ConnectionClosed:
            self._connected = False
            print("[VTSBridge] Koneksi putus saat inject params")
        except Exception as e:
            print(f"[VTSBridge] Gagal kirim inject: {e}")

    async def inject_parameter_data(self, param_values: list) -> None:
        """Public wrapper untuk inject custom parameter values ke VTube Studio.
        param_values: list of {"id": str, "value": float}
        """
        # Tandai mouse aktif agar idle loop tidak override
        _MOUSE_PARAMS = {"NairaAngleX", "NairaAngleY", "NairaEyeBallX", "NairaEyeBallY", "NairaBodyAngleX"}
        if any(p.get("id") in _MOUSE_PARAMS for p in param_values):
            self._mouse_last_inject = time.time()
        await self._inject_params(param_values)

    def set_mouse(self, dx: float, dy: float) -> None:
        """Update posisi mouse. Idle loop akan inject ke VTS setiap frame.
        Ini lebih reliable daripada inject langsung dari WS handler.
        dx, dy: normalized -0.5..0.5 range dari viewport
        """
        self._mouse_dx = max(-1.0, min(1.0, dx))
        self._mouse_dy = max(-1.0, min(1.0, dy))
        self._mouse_ts = time.time()


    async def _inject_and_check(self, param_values: list) -> dict:
        """
        DEBUG: inject params dan tunggu response dari VTS.
        Gunakan ini untuk verifikasi apakah VTS menerima params.
        """
        if not self._ws or not self._connected:
            return {"error": "not connected"}

        resp = await self._send_request("InjectParameterDataRequest", {
            "faceFound": True,
            "mode": "set",
            "parameterValues": param_values,
        })
        return resp or {"error": "no response"}


    async def _ensure_custom_params(self) -> None:
        """
        Auto-create SEMUA custom tracking parameters untuk NAIRA di VTube Studio.
        Karena tidak ada face tracker, kita perlu custom param untuk SEMUA kontrol.

        Setelah dibuat, USER perlu bind di VTS Model Settings:
          -- WAJIB (animasi dasar) --
          NairaMouthOpen  -> ParamMouthOpenY   (0 to 1)
          NairaMouthForm  -> ParamMouthForm    (-1 to 1)
          NairaAngleX     -> ParamAngleX       (-30 to 30)
          NairaAngleY     -> ParamAngleY       (-30 to 30)
          NairaAngleZ     -> ParamAngleZ       (-30 to 30)
          NairaEyeLOpen   -> ParamEyeLOpen     (0 to 1)
          NairaEyeROpen   -> ParamEyeROpen     (0 to 1)
          NairaEyeBallX   -> ParamEyeBallX     (-1 to 1)
          NairaEyeBallY   -> ParamEyeBallY     (-1 to 1)
          NairaBrowLY     -> ParamBrowLY       (-1 to 1)
          NairaBrowRY     -> ParamBrowRY       (-1 to 1)
          NairaCheek      -> ParamCheek        (0 to 1)
          -- OPSIONAL (ekspresi extra) --
          NairaBodyAngleX -> ParamBodyAngleX   (-10 to 10)
          NairaBodyAngleY -> ParamBodyAngleY   (-10 to 10)
          NairaBodyAngleZ -> ParamBodyAngleZ   (-10 to 10)
          NairaBreath     -> ParamBreath       (0 to 1)
          NairaEyeSmileL  -> ParamEyeLSmile    (0 to 1)
          NairaEyeSmileR  -> ParamEyeRSmile    (0 to 1)
          NairaAhogeTwitch-> AhogeTwitch       (0 to 1)
        """
        CUSTOM_PARAMS = [
            # === WAJIB: animasi dasar ===
            {"parameterName": "NairaMouthOpen",  "explanation": "NAIRA mulut terbuka",    "min":  0,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaMouthForm",  "explanation": "NAIRA bentuk mulut",      "min": -1,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaAngleX",     "explanation": "NAIRA kepala kiri-kanan", "min": -30,  "max":  30,  "defaultValue": 0},
            {"parameterName": "NairaAngleY",     "explanation": "NAIRA kepala atas-bawah", "min": -30,  "max":  30,  "defaultValue": 0},
            {"parameterName": "NairaAngleZ",     "explanation": "NAIRA kepala miring",     "min": -30,  "max":  30,  "defaultValue": 0},
            {"parameterName": "NairaEyeLOpen",   "explanation": "NAIRA mata kiri terbuka", "min":  0,   "max":  1,   "defaultValue": 1},
            {"parameterName": "NairaEyeROpen",   "explanation": "NAIRA mata kanan terbuka","min":  0,   "max":  1,   "defaultValue": 1},
            {"parameterName": "NairaEyeBallX",   "explanation": "NAIRA arah mata X",       "min": -1,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaEyeBallY",   "explanation": "NAIRA arah mata Y",       "min": -1,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaBrowLY",     "explanation": "NAIRA alis kiri naik",    "min": -1,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaBrowRY",     "explanation": "NAIRA alis kanan naik",   "min": -1,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaCheek",      "explanation": "NAIRA pipi merah/blush",  "min":  0,   "max":  1,   "defaultValue": 0},
            # === OPSIONAL: ekspresi extra ===
            {"parameterName": "NairaBodyAngleX", "explanation": "NAIRA badan goyang X",    "min": -10,  "max":  10,  "defaultValue": 0},
            {"parameterName": "NairaBodyAngleY", "explanation": "NAIRA badan goyang Y",    "min": -10,  "max":  10,  "defaultValue": 0},
            {"parameterName": "NairaBodyAngleZ", "explanation": "NAIRA badan goyang Z",    "min": -10,  "max":  10,  "defaultValue": 0},
            {"parameterName": "NairaBreath",     "explanation": "NAIRA napas",              "min":  0,   "max":  1,   "defaultValue": 0.5},
            {"parameterName": "NairaEyeSmileL",  "explanation": "NAIRA senyum mata kiri",  "min":  0,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaEyeSmileR",  "explanation": "NAIRA senyum mata kanan", "min":  0,   "max":  1,   "defaultValue": 0},
            {"parameterName": "NairaAhogeTwitch","explanation": "NAIRA ahoge bergetar",     "min":  0,   "max":  1,   "defaultValue": 0},
        ]
        created, skipped = [], []
        for p in CUSTOM_PARAMS:
            resp = await self._send_request("ParameterCreationRequest", p)
            if resp and resp.get("messageType") == "ParameterCreationResponse":
                created.append(p["parameterName"])
            else:
                skipped.append(p["parameterName"])  # sudah ada
        total = len(CUSTOM_PARAMS)
        print(f"[VTSBridge] Custom params: {len(created)} baru dibuat, {len(skipped)} sudah ada ({total} total)")
        if created:
            print("[VTSBridge] PENTING: Bind custom params ke Live2D di VTS Model Settings!")
        print(f"[VTSBridge] Params aktif: {[p['parameterName'] for p in CUSTOM_PARAMS]}")


    async def _authenticate(self) -> bool:
        """
        Autentikasi plugin ke VTube Studio.
        - Cek token tersimpan di file dulu
        - Kalau gagal, minta token baru (user approve di VTS -- ada 30 detik)
        - Simpan token baru ke file setelah berhasil
        """
        global _AUTH_TOKEN

        # Load dari file jika belum ada di memory
        if not _AUTH_TOKEN:
            _AUTH_TOKEN = _load_saved_token()
            if _AUTH_TOKEN:
                print(f"[VTSBridge] Token ditemukan di file: {_AUTH_TOKEN[:20]}...")

        if _AUTH_TOKEN:
            # Coba auth dengan token yang ada
            response = await self._send_request("AuthenticationRequest", {
                "pluginName": PLUGIN_NAME,
                "pluginDeveloper": PLUGIN_DEVELOPER,
                "authenticationToken": _AUTH_TOKEN,
            })
            if response and response.get("data", {}).get("authenticated"):
                print("[VTSBridge] Autentikasi berhasil dengan token tersimpan!")
                self._auth_token = _AUTH_TOKEN
                return True
            else:
                print("[VTSBridge] Token tersimpan tidak valid, minta token baru...")
                _AUTH_TOKEN = None
                # Hapus token file yang expired
                try:
                    TOKEN_FILE.unlink(missing_ok=True)
                except Exception:
                    pass

        # Minta token baru -- user punya 30 detik untuk approve di VTS
        print("[VTSBridge] Meminta token autentikasi baru dari VTube Studio...")
        print("[VTSBridge] >> PERGI KE VTUBE STUDIO DAN KLIK 'Allow' pada popup! (30 detik) <<")

        response = await self._send_request("AuthenticationTokenRequest", {
            "pluginName": PLUGIN_NAME,
            "pluginDeveloper": PLUGIN_DEVELOPER,
            "pluginIcon": PLUGIN_ICON,
        })

        if not response:
            print("[VTSBridge] Gagal mendapat token (timeout atau koneksi putus)")
            return False

        token = response.get("data", {}).get("authenticationToken", "")

        # Token kosong bisa berarti VTS tidak require auth
        if not token:
            print("[VTSBridge] Token kosong -- mencoba auth tanpa token...")
            auth_resp = await self._send_request("AuthenticationRequest", {
                "pluginName": PLUGIN_NAME,
                "pluginDeveloper": PLUGIN_DEVELOPER,
                "authenticationToken": "",
            })
            if auth_resp and auth_resp.get("data", {}).get("authenticated"):
                print("[VTSBridge] Autentikasi berhasil tanpa token!")
                self._connected = True
                return True
            print("[VTSBridge] Cek: Settings > Plugin API > 'Allow plugins' harus ON")
            return False

        # Simpan token secara global DAN ke file
        _AUTH_TOKEN = token
        self._auth_token = token
        _save_token(token)
        print(f"[VTSBridge] Token diterima dan disimpan: {token[:20]}...")

        # Auth dengan token baru
        auth_response = await self._send_request("AuthenticationRequest", {
            "pluginName": PLUGIN_NAME,
            "pluginDeveloper": PLUGIN_DEVELOPER,
            "authenticationToken": token,
        })

        if auth_response and auth_response.get("data", {}).get("authenticated"):
            print("[VTSBridge] Autentikasi berhasil!")
            return True

        print(f"[VTSBridge] Autentikasi gagal. Response: {auth_response}")
        return False

    # ================================================================
    # SET PARAMETER & EMOTION
    # ================================================================

    async def set_parameter(self, param_name: str, value: float) -> bool:
        """Set satu parameter VTube Studio via fire-and-forget."""
        if not self._connected:
            return False
        await self._inject_params([{"id": param_name, "value": value}])
        return True

    async def set_emotion_params(self, live2d_params: dict, hold_seconds: float = 3.0) -> None:
        """
        Set beberapa parameter sekaligus dari emotion state.
        live2d_params: dict {param_name: value}
        hold_seconds: berapa lama ekspresi dipertahankan sebelum fade ke neutral
        """
        if not self._connected or not live2d_params:
            return

        for k, v in live2d_params.items():
            if k in self._FACE_NEUTRAL:
                self._face_tgt[k] = v
        # Update hold state agar ekspresi bertahan
        self._face_hold_emotion = {k: v for k, v in live2d_params.items() if k in self._FACE_NEUTRAL}
        self._face_hold_end = time.time() + hold_seconds

    async def trigger_hotkey(self, hotkey_id: str) -> bool:
        """Trigger hotkey VTube Studio (untuk animasi preset)."""
        if not self._connected:
            return False
        response = await self._send_request("HotkeyTriggerRequest", {
            "hotkeyID": hotkey_id,
        })
        return response is not None

    async def activate_expression(self, expression_file: str, active: bool = True) -> bool:
        """
        Aktifkan/nonaktifkan expression VTube Studio.
        expression_file: nama file expression (misal: 'blush.exp3.json')
        """
        if not self._connected:
            return False
        response = await self._send_request("ExpressionActivationRequest", {
            "expressionFile": expression_file,
            "active": active,
        })
        return response is not None

    async def get_hotkey_list(self) -> list:
        """Ambil daftar semua hotkey yang ada di model saat ini."""
        if not self._connected:
            return []
        response = await self._send_request("HotkeyListRequest", {})
        if response:
            return response.get("data", {}).get("availableHotkeys", [])
        return []

    async def get_expression_list(self) -> list:
        """Ambil daftar semua expression yang ada di model saat ini."""
        if not self._connected:
            return []
        response = await self._send_request("ExpressionListRequest", {})
        if response:
            return response.get("data", {}).get("expressions", [])
        return []

    async def get_input_parameters(self) -> list:
        """Ambil daftar semua parameter input Live2D yang tersedia."""
        if not self._connected:
            return []
        response = await self._send_request("InputParameterListRequest", {})
        if response:
            return response.get("data", {}).get("parameters", [])
        return []

    async def get_live2d_parameters(self) -> list:
        """Ambil daftar parameter Live2D yang ada di model saat ini."""
        if not self._connected:
            return []
        response = await self._send_request("Live2DParameterListRequest", {})
        if response:
            return response.get("data", {}).get("parameters", [])
        return []


    # ================================================================
    # ANIMASI UTAMA
    # ================================================================

    # Wajah netral (target saat tidak ada emosi)
    _FACE_NEUTRAL = {
        "NairaEyeLOpen": 1.0, "NairaEyeROpen": 1.0,
        "NairaMouthForm": 0.0,
        "NairaBrowLY": 0.0, "NairaBrowRY": 0.0,
        "NairaCheek": 0.0,
        "NairaEyeSmileL": 0.0, "NairaEyeSmileR": 0.0,
    }

    # Waktu (detik) ekspresi emosi BERTAHAN setelah bicara selesai sebelum fade ke netral
    _FACE_HOLD_DURATION = 4.5

    # Profil gerak per emosi. Tuple = (amplitudo, frekuensi Hz).
    # ay0/az0/by0/ex0/ey0 = offset postur dasar. nod = kekuatan "beat" anggukan,
    # beat = rata-rata jeda antar beat (detik), brow = goyangan alis halus.
    _EMO_PROFILES = {
        # Amplitudo lebih besar = gerakan speaking terlihat jelas di VTS
        "neutral":   dict(ax=(4.0, .35), ay=(3.0, .45), az=(2.0, .30), bx=(2.5, .30), bz=(1.2, .25),
                          ay0=0.0, az0=0.0, by0=0.0, ex0=0.0, ey0=0.0, eye=.08, ahoge=(.10, .10),
                          nod=3.5, beat=1.8, brow=.04),
        "excited":   dict(ax=(9.0, 1.8), ay=(6.0, 1.4), az=(3.5, 1.1), bx=(5.5, 1.8), bz=(2.5, 1.3),
                          ay0=2.5, az0=0.0, by0=1.5, ex0=0.0, ey0=.03, eye=.18, ahoge=(.50, .50),
                          nod=6.5, beat=.75, brow=.12),
        "playful":   dict(ax=(4.0, .90), ay=(3.5, .80), az=(8.0, 1.1), bx=(2.5, .90), bz=(4.0, 1.0),
                          ay0=0.0, az0=3.0, by0=0.0, ex0=.03, ey0=0.0, eye=.15, ahoge=(.30, .25),
                          nod=4.5, beat=1.1, brow=.08),
        "caring":    dict(ax=(2.5, .40), ay=(2.5, .50), az=(3.5, .40), bx=(1.5, .40), bz=(2.0, .40),
                          ay0=-1.5, az0=-7.0, by0=0.0, ex0=0.0, ey0=-.06, eye=.07, ahoge=(.06, .10),
                          nod=4.0, beat=1.5, brow=.05),
        "smug":      dict(ax=(2.0, .35), ay=(2.0, .30), az=(2.0, .50), bx=(1.2, .30), bz=(1.2, .30),
                          ay0=-4.5, az0=6.0, by0=-2.0, ex0=.06, ey0=-.05, eye=.05, ahoge=(.10, .15),
                          nod=3.0, beat=1.9, brow=.05),
        "pouty":     dict(ax=(2.0, .50), ay=(1.5, .40), az=(3.5, .70), bx=(1.2, .50), bz=(1.8, .50),
                          ay0=-7.0, az0=0.0, by0=-3.0, ex0=0.0, ey0=-.10, eye=.04, ahoge=(.06, .10),
                          nod=2.5, beat=2.2, brow=.03),
        "flustered": dict(ax=(5.0, 2.2), ay=(3.0, 1.5), az=(4.0, 1.6), bx=(2.5, 1.8), bz=(2.0, 1.4),
                          ay0=-3.0, az0=-5.0, by0=-2.0, ex0=-.08, ey0=-.06, eye=.20, ahoge=(.30, .40),
                          nod=3.0, beat=.9, brow=.10),
    }

    # Variasi gaya bicara — dipilih acak tiap kali NAIRA merespon
    _STYLE_VARIANTS = {
        "lively": dict(amp=1.25, freq=1.10, beat=.80),
        "calm":   dict(amp=.70,  freq=.85,  beat=1.30),
        "bouncy": dict(ay_amp=1.7, ay_freq=1.5, nod=1.4),
        "sway":   dict(ax_amp=1.6, bx_amp=1.6, freq=.80),
        "leaner": dict(lean=True),
        "plain":  dict(),
    }

    # Gestur pembuka: (dAngleX, dAngleY, dAngleZ, dBodyZ, dBrow)
    _INTRO_GESTURES = {
        "nod":      (0.0, -4.0, 0.0, 0.0, 0.00),   # anggukan lembut
        "tilt":     (0.0, 0.0, 5.0, 2.0, 0.00),     # miring kepala halus
        "surprise": (0.0, 3.5, 0.0, 0.0, 0.18),     # sedikit ngangkat
        "swing":    (5.0, -1.5, 2.0, 1.5, 0.04),    # goyang halus
        "none":     (0.0, 0.0, 0.0, 0.0, 0.00),
    }

    # ----------------------------------------------------------------
    # Helper smoothing
    # ----------------------------------------------------------------

    def _sd(self, name: str, target: float, omega: float, dt: float) -> float:
        """Critically-damped spring (SmoothDamp). Halus, tanpa patah, frame-rate independent."""
        pos = self._sp_pos.get(name, target)
        vel = self._sp_vel.get(name, 0.0)
        x = omega * dt
        e = 1.0 / (1.0 + x + 0.48 * x * x + 0.235 * x * x * x)
        change = pos - target
        temp = (vel + omega * change) * dt
        vel = (vel - omega * temp) * e
        pos = target + (change + temp) * e
        self._sp_pos[name] = pos
        self._sp_vel[name] = vel
        return pos

    def _build_profile(self, emotion: str) -> dict:
        """Buat profil gerak unik untuk satu respons (variasi acak)."""
        import random
        base = self._EMO_PROFILES.get(emotion, self._EMO_PROFILES["neutral"])
        P = {k: (list(v) if isinstance(v, tuple) else v) for k, v in base.items()}

        names = random.sample(list(self._STYLE_VARIANTS.keys()), k=random.choice((1, 2)))
        for n in names:
            v = self._STYLE_VARIANTS[n]
            amp = v.get("amp", 1.0); fr = v.get("freq", 1.0)
            for key in ("ax", "ay", "az", "bx", "bz"):
                P[key][0] *= amp * v.get(f"{key}_amp", 1.0)
                P[key][1] *= fr * v.get(f"{key}_freq", 1.0)
            P["beat"] *= v.get("beat", 1.0)
            P["nod"] *= v.get("nod", 1.0)
            if v.get("lean"):
                P["az0"] += random.choice((-1, 1)) * random.uniform(4, 7)
                P["by0"] -= random.uniform(1, 3)

        # jitter acak + mirror kiri/kanan supaya tidak selalu sama
        side = random.choice((-1.0, 1.0))
        P["az0"] *= side if emotion in ("playful", "smug", "neutral", "excited") else 1.0
        P["ex0"] *= side if emotion in ("smug", "playful", "excited") else 1.0
        for key in ("ax", "ay", "az", "bx", "bz"):
            P[key][0] *= random.uniform(0.85, 1.2)
            P[key][1] *= random.uniform(0.9, 1.15)
        P["names"] = names
        P["intro"] = random.choice(list(self._INTRO_GESTURES.keys()))
        return P

    # ================================================================
    # ANIMASI UTAMA — satu engine 30fps yang memegang SEMUA parameter
    # ================================================================

    async def animate_speaking(self, emotion: str, face_params: dict,
                               duration: float, amplitude: float = 0.85,
                               audio_curve: list = None, priority: int = 0) -> None:
        """
        Mulai sesi bicara. Engine animasi (_idle_loop) berjalan terus di 30fps
        dan menghaluskan semua gerakan (spring) — fungsi ini hanya mengatur "adegan":
        emosi, profil gerak acak, wajah target, dan durasi.

        - audio_curve : list amplitudo (30fps) hasil analisis TTS (opsional).
                        Jika kosong, mulut memakai generator suku-kata prosedural.
        """
        import random
        if not self._connected:
            print("[VTSBridge] animate_speaking dipanggil tapi tidak connected!")
            return

        duration = max(0.6, float(duration))
        # Arbitrasi: respons ke user (priority 2) tidak boleh ditimpa animasi spontan (priority 0)
        waited = 0.0
        while (self._speak is not None and self._speak.get("priority", 0) > priority
               and (self._speak["start"] + self._speak["duration"] - time.time()) > 0.05 and waited < 30.0):
            await asyncio.sleep(0.1)
            waited += 0.1
        if audio_curve:
            duration = max(duration, len(audio_curve) / 30.0 + 0.4)   # durasi audio asli (30fps)
        profile = self._build_profile(emotion)
        face = dict(face_params or {})
        now = time.time()
        sp = {
            "emotion": emotion, "start": now, "duration": duration, "priority": priority,
            "amplitude": amplitude, "curve": list(audio_curve or []),
            "profile": profile,
            "phase": [random.uniform(0, 6.283) for _ in range(5)],
            "next_beat": now + random.uniform(0.4, 0.9), "beat_t0": -10.0, "beat_side": 1.0,
            "syl_next": now, "syl_amp": 0.0,
        }
        print(f"[VTSBridge] SPEAK emotion={emotion} dur={duration:.1f}s styles={profile['names']} "
              f"intro={profile['intro']} face={ {k: round(v, 2) for k, v in face.items()} }")

        self._speak = sp
        self._is_speaking = True
        self._current_face_params = face
        self._face_tgt = {**self._FACE_NEUTRAL, **face}
        # Catat waktu mulai emosi (digunakan oleh idle loop untuk fade)
        self._face_hold_start = time.time()
        self._face_hold_emotion = dict(face)  # simpan target emosi untuk hold
        self._ensure_anim_loop()
        try:
            await asyncio.sleep(duration)
        finally:
            if self._speak is sp:
                self._speak = None
                self._is_speaking = False
                # Ekspresi BERTAHAN selama _FACE_HOLD_DURATION detik setelah bicara
                # Idle loop yang akan pelan-pelan fade ke neutral (bukan di-cancel langsung)
                self._face_hold_end = time.time() + self._FACE_HOLD_DURATION

    # ================================================================
    # ANIMATION ENGINE (idle + speaking dalam satu loop)
    # ================================================================

    def _ensure_anim_loop(self) -> None:
        if not self._idle_task or self._idle_task.done():
            self._idle_task = asyncio.create_task(self._idle_loop())

    def start_idle_loop(self) -> None:
        """Mulai engine animasi (idle + speaking) di background."""
        self._idle_enabled = True
        self._ensure_anim_loop()
        print("[VTSBridge] Animation engine AKTIF (30fps, spring-smoothed)!")

    def stop_idle_loop(self) -> None:
        """Matikan gerak idle (engine tetap hidup jika sedang bicara)."""
        self._idle_enabled = False
        print("[VTSBridge] [STOP] Idle animation DIHENTIKAN.")

    async def _idle_loop(self) -> None:
        """
        Engine animasi tunggal:
        - 30fps inject ke VTS (cukup smooth, tidak overload VTS di CPU-only laptop)
        - Idle: napas, sway berlapis, gaze saccade, kedip (kadang dobel), ahoge
        - Bicara: gerak per emosi + variasi acak, intro gesture, beat anggukan,
                  mulut audio-driven / suku-kata prosedural, alis hidup
        - Mouse: blend halus (bukan switch) dari idle/bicara ke arah kursor
        - Ekspresi wajah: di-interpolasi pelan (tidak pop)
        - Dead-zone filter: skip inject jika nilai tidak berubah signifikan
        """
        import random
        FRAME = 1.0 / 30.0   # 30fps — cukup smooth, tidak overload VTS di laptop
        DEAD = 0.004          # threshold minimum perubahan nilai untuk inject
        exp = math.exp; sin = math.sin; pi2 = 2.0 * math.pi

        def clamp(v, lo, hi):
            return lo if v < lo else hi if v > hi else v

        def smooth(x):
            x = clamp(x, 0.0, 1.0)
            return x * x * (3.0 - 2.0 * x)

        t = 0.0
        last = time.time()
        next_frame = last
        next_blink = last + random.uniform(2.0, 4.0)
        blink_t0 = -10.0
        pending_double = False
        next_gaze = last + random.uniform(1.0, 2.5)
        gaze_x = 0.0; gaze_y = 0.0
        mouth = 0.0
        _MOUSE_TIMEOUT = 3.0
        _prev_vals: dict = {}   # cache nilai frame sebelumnya untuk dead-zone filter
        print("[VTSBridge] Animation loop berjalan (30fps).")

        while self._connected:
            try:
                now = time.time()
                dt = clamp(now - last, 0.001, 0.1)
                last = now
                sp = self._speak

                if not self._idle_enabled and sp is None:
                    await asyncio.sleep(0.1)
                    next_frame = time.time()
                    continue

                t += dt

                # ---------- Mouse blend weight ----------
                mouse_age = now - self._mouse_ts
                self._mouse_w += ((1.0 if mouse_age < _MOUSE_TIMEOUT else 0.0) - self._mouse_w) * (1.0 - exp(-10.0 * dt))
                mw = self._mouse_w
                mdx = clamp(self._mouse_dx, -1.0, 1.0)
                mdy = clamp(self._mouse_dy, -1.0, 1.0)

                # ---------- Idle base (selalu dihitung, jadi transisi mulus) ----------
                # Amplitudo lebih besar supaya gerakannya terlihat di VTS (setara browser)
                i_ax = 4.5 * sin(pi2 * 0.15 * t) + 2.0 * sin(pi2 * 0.37 * t + 1.3)
                i_ay = 3.2 * sin(pi2 * 0.20 * t + 0.5) + 1.5 * sin(pi2 * 0.43 * t)
                i_az = 2.5 * sin(pi2 * 0.12 * t + 1.0) + 1.2 * sin(pi2 * 0.31 * t + 2.0)
                i_bx = 2.0 * sin(pi2 * 0.15 * t + 0.4)
                i_bz = 1.5 * sin(pi2 * 0.11 * t)
                i_by = 1.2 * sin(pi2 * 0.25 * t + 0.8)
                i_ahoge = 0.35 * max(0.0, sin(pi2 * 0.3 * t))

                # Gaze saccade: mata melirik acak — range dikurangi agar tidak terlalu extreme di VTS
                if now >= next_gaze:
                    if random.random() < 0.45:
                        # Micro-saccade: mata tetap dekat center
                        gaze_x, gaze_y = random.uniform(-0.04, 0.04), random.uniform(-0.02, 0.02)
                    else:
                        # Normal saccade: range max dikurangi dari 0.35 → 0.22 untuk VTS
                        gaze_x, gaze_y = random.uniform(-0.30, 0.30), random.uniform(-0.20, 0.20)
                    next_gaze = now + random.uniform(1.5, 4.5)  # interval lebih lama

                ax_t, ay_t, az_t = i_ax, i_ay, i_az
                bx_t, by_t, bz_t = i_bx, i_by, i_bz
                ex_t, ey_t = gaze_x, gaze_y
                ahoge_t = i_ahoge
                breath = 0.5 + 0.35 * sin(pi2 * 0.25 * t)
                brow_add = 0.0
                mouth_tgt = 0.0
                mouth_form_add = 0.0

                # ---------- Speaking layer ----------
                if sp is not None:
                    st = now - sp["start"]
                    prog = clamp(st / sp["duration"], 0.0, 1.0)
                    P = sp["profile"]; ph = sp["phase"]
                    ramp = smooth(st / 0.6)                       # offset postur masuk halus
                    env = smooth(st / 0.4) * (1.0 if prog < 0.92 else max(0.3, (1.0 - prog) / 0.08))

                    ax_t = P["ax"][0] * sin(pi2 * P["ax"][1] * st + ph[0]) * env
                    ay_t = P["ay0"] * ramp + P["ay"][0] * sin(pi2 * P["ay"][1] * st + ph[1]) * env
                    az_t = P["az0"] * ramp + P["az"][0] * sin(pi2 * P["az"][1] * st + ph[2]) * env
                    bx_t = P["bx"][0] * sin(pi2 * P["bx"][1] * st + ph[3]) * env
                    bz_t = P["bz"][0] * sin(pi2 * P["bz"][1] * st + ph[4]) * env
                    by_t = P["by0"] * ramp + 0.8 * sin(pi2 * 0.5 * st) * env
                    # Saat bicara: eye ball TIDAK oscillate — cukup pakai gaze offset yang stabil
                    # Eye oscillation bikin mata keliatan "melayang" dan buggy di VTS
                    ex_t = P["ex0"] * ramp + gaze_x * 0.4   # gaze pelan memengaruhi, tanpa sin
                    ey_t = P["ey0"] * ramp + gaze_y * 0.4
                    ahoge_t = P["ahoge"][0] + P["ahoge"][1] * abs(sin(pi2 * 2.5 * st)) * env
                    breath = 0.5 + 0.30 * sin(pi2 * 0.45 * t)      # napas sedikit lebih cepat saat bicara
                    brow_add = P["brow"] * sin(pi2 * 1.3 * st + ph[2]) * env

                    # Blend idle head ke speaking: transisi halus (tidak langsung cut)
                    idle_blend = clamp(1.0 - ramp, 0.0, 1.0)  # idle influence semakin hilang saat masuk speak
                    ax_t += i_ax * idle_blend * 0.3
                    ay_t += i_ay * idle_blend * 0.3
                    az_t += i_az * idle_blend * 0.2

                    # Gestur pembuka
                    ig = self._INTRO_GESTURES[P["intro"]]
                    ik = sin(3.14159 * clamp(st / 0.8, 0.0, 1.0))
                    ax_t += ig[0] * ik; ay_t += ig[1] * ik; az_t += ig[2] * ik
                    bz_t += ig[3] * ik; brow_add += ig[4] * ik

                    # Beat anggukan acak (penekanan kata) — lebih halus dari sebelumnya
                    if now >= sp["next_beat"]:
                        sp["beat_t0"] = now
                        sp["beat_side"] = random.choice((-1.0, 1.0))
                        sp["next_beat"] = now + P["beat"] * random.uniform(0.6, 1.5)
                    bk = now - sp["beat_t0"]
                    if bk < 0.4:
                        kick = sin(3.14159 * bk / 0.4) * env * 0.7  # 30% lebih lembut
                        ay_t -= P["nod"] * kick
                        az_t += sp["beat_side"] * P["nod"] * 0.35 * kick
                        bz_t += sp["beat_side"] * P["nod"] * 0.18 * kick
                        by_t -= 0.8 * kick
                        brow_add += 0.09 * kick
                        ahoge_t += 0.25 * kick
                        ey_t += 0.03 * kick

                    # Mulut
                    curve = sp["curve"]
                    if curve:
                        fi = st * 30.0
                        i0 = int(fi)
                        if i0 < len(curve) - 1:
                            fr = fi - i0
                            v = curve[i0] * (1.0 - fr) + curve[i0 + 1] * fr
                        elif i0 < len(curve):
                            v = curve[i0]
                        else:
                            v = 0.0
                    else:
                        if now >= sp["syl_next"]:
                            r = random.random()
                            if r < 0.07:       # jeda napas antar kalimat
                                sp["syl_amp"] = 0.0
                                sp["syl_next"] = now + random.uniform(0.18, 0.40)
                            elif r < 0.20:     # suku kata kecil
                                sp["syl_amp"] = random.uniform(0.15, 0.4)
                                sp["syl_next"] = now + random.uniform(0.07, 0.14)
                            else:              # suku kata normal / besar
                                sp["syl_amp"] = random.uniform(0.45, 1.0)
                                sp["syl_next"] = now + random.uniform(0.09, 0.2)
                        v = sp["syl_amp"]
                    mouth_tgt = clamp(v, 0.0, 1.0) * sp["amplitude"] * (1.0 - 0.2 * prog)
                    mouth_form_add = 0.10 * sin(pi2 * 1.1 * st) * env

                # Mulut: buka cepat, tutup agak lambat → terasa natural
                rate = 32.0 if mouth_tgt > mouth else 15.0
                mouth += (mouth_tgt - mouth) * (1.0 - exp(-rate * dt))

                # ---------- Mouse layer (blend halus) ----------
                # Mouse aktif baru-baru ini (< 0.4 detik)?
                mouse_fresh = mouse_age < 0.4
                k = 0.7 if sp is not None else 1.0
                # Head: range lebih besar agar terlihat mengikuti mouse seperti browser
                ax_t = ax_t * (1.0 - 0.75 * mw) + mw * mdx * 35.0 * k
                ay_t = ay_t * (1.0 - 0.75 * mw) + mw * mdy * -22.0 * k
                bx_t = bx_t * (1.0 - 0.55 * mw) + mw * mdx * 12.0 * k
                # Eye ball: lebih responsif ke mouse
                ex_t = ex_t * (1.0 - mw * 0.85) + mw * mdx * 0.80
                ey_t = ey_t * (1.0 - mw * 0.85) + mw * mdy * -0.80

                # ---------- Adaptive Spring smoothing ----------
                # Saat mouse aktif: omega tinggi = responsif (seperti browser real-time)
                # Saat idle/gaze: omega rendah = smooth natural
                if mouse_fresh and mw > 0.5:
                    # Mouse baru bergerak: spring cepat supaya tidak terasa delay
                    o_ax = 16.0; o_ay = 16.0; o_az = 8.0
                    o_bx = 10.0; o_by = 8.0; o_bz = 8.0
                    o_ex = 18.0; o_ey = 18.0  # mata paling cepat ikut mouse
                elif mw > 0.1:
                    # Mouse ada tapi tidak baru digerakkan: medium responsiveness
                    o_ax = 10.0; o_ay = 10.0; o_az = 7.0
                    o_bx = 7.0; o_by = 6.0; o_bz = 6.0
                    o_ex = 12.0; o_ey = 12.0
                else:
                    # Idle / gaze saccade: smooth dan natural
                    o_ax = 6.5; o_ay = 6.5; o_az = 5.5
                    o_bx = 4.5; o_by = 4.0; o_bz = 4.0
                    o_ex = 8.0; o_ey = 8.0

                ax = self._sd("ax", clamp(ax_t, -30, 30), o_ax, dt)
                ay = self._sd("ay", clamp(ay_t, -20, 20), o_ay, dt)
                az = self._sd("az", az_t, o_az, dt)
                bx = self._sd("bx", clamp(bx_t, -15, 15), o_bx, dt)
                by_ = self._sd("by", by_t, o_by, dt)
                bz = self._sd("bz", bz_t, o_bz, dt)
                ex = self._sd("ex", clamp(ex_t, -0.80, 0.80), o_ex, dt)
                ey = self._sd("ey", clamp(ey_t, -0.65, 0.65), o_ey, dt)
                ahoge = clamp(self._sd("ah", ahoge_t, 9.0, dt), 0.0, 1.0)

                # ---------- Wajah: target berdasarkan hold state ----------
                # Saat bicara: tgt = emosi penuh
                # Setelah bicara: tgt tetap emosi penuh selama hold, lalu fade ke neutral
                if sp is not None:
                    # Aktif bicara — pakai face target langsung
                    face_tgt_now = self._face_tgt
                elif now < self._face_hold_end and self._face_hold_emotion:
                    # Fase hold: emosi bertahan penuh
                    face_tgt_now = {**self._FACE_NEUTRAL, **self._face_hold_emotion}
                    # Update _face_tgt agar interpolasi tetap smooth
                    self._face_tgt = face_tgt_now
                else:
                    # Fase fade ke neutral (setelah hold selesai atau dari awal)
                    face_tgt_now = self._FACE_NEUTRAL
                    self._face_tgt = dict(self._FACE_NEUTRAL)

                # Kecepatan interpolasi: lebih cepat ke emosi, lebih lambat kembali neutral
                if sp is not None or now < self._face_hold_end:
                    fa = 1.0 - exp(-5.5 * dt)   # ke emosi — snappy tapi smooth
                else:
                    fa = 1.0 - exp(-2.5 * dt)   # kembali neutral — smooth tapi tidak lambat

                for key in set(self._face_cur) | set(face_tgt_now):
                    cur = self._face_cur.get(key, self._FACE_NEUTRAL.get(key, 0.0))
                    tgt = face_tgt_now.get(key, self._FACE_NEUTRAL.get(key, 0.0))
                    self._face_cur[key] = cur + (tgt - cur) * fa
                fc = self._face_cur

                # ---------- Blink (kadang dobel, mulus) ----------
                if now >= next_blink:
                    blink_t0 = now
                    if pending_double:
                        pending_double = False
                        next_blink = now + random.uniform(3.0, 6.0)
                    elif random.random() < 0.2:
                        pending_double = True
                        next_blink = now + 0.28
                    else:
                        next_blink = now + random.uniform(2.5, 5.5)
                bt = now - blink_t0
                # Blink: tutup dalam 0.08s, buka dalam 0.09s (asimetris natural)
                if 0.0 <= bt < 0.08:
                    blink = 1.0 - (bt / 0.08)
                elif 0.08 <= bt < 0.17:
                    blink = (bt - 0.08) / 0.09
                else:
                    blink = 1.0
                blink = clamp(blink, 0.0, 1.0)

                frame_params = [
                    {"id": "NairaBreath",      "value": round(breath, 3)},
                    {"id": "NairaAngleX",      "value": round(ax, 2)},
                    {"id": "NairaAngleY",      "value": round(ay, 2)},
                    {"id": "NairaAngleZ",      "value": round(az, 2)},
                    {"id": "NairaBodyAngleX",  "value": round(bx, 2)},
                    {"id": "NairaBodyAngleY",  "value": round(by_, 2)},
                    {"id": "NairaBodyAngleZ",  "value": round(bz, 2)},
                    {"id": "NairaEyeBallX",    "value": round(ex, 3)},
                    {"id": "NairaEyeBallY",    "value": round(ey, 3)},
                    {"id": "NairaMouthOpen",   "value": round(clamp(mouth, 0.0, 1.0), 3)},
                    {"id": "NairaAhogeTwitch", "value": round(ahoge, 3)},
                ]
                for key, val in fc.items():
                    if key == "NairaEyeLOpen" or key == "NairaEyeROpen":
                        # Blink: scale langsung oleh blink factor sehingga mata bisa
                        # tutup penuh (val*0) saat blink=0, dan tetap di val saat blink=1
                        # Floor 0.08 hanya saat blink hampir selesai agar tidak stuck
                        val = clamp(val, 0.0, 1.0) * blink
                    elif key in ("NairaEyeSmileL", "NairaEyeSmileR"):
                        # EyeSmile HARUS fade ke 0 saat blink agar tidak konflik
                        # Jika EyeSmile tetap tinggi sementara EyeOpen=0, Live2D bisa
                        # stuck di posisi aneh → ini root cause mata nyangkut/loyo
                        val = val * blink
                    elif key == "NairaMouthForm":
                        val = clamp(val + mouth_form_add, -1.0, 1.0)
                    elif key in ("NairaBrowLY", "NairaBrowRY"):
                        val = clamp(val + brow_add, -1.0, 1.0)
                    frame_params.append({"id": key, "value": round(val, 3)})

                # Dead-zone filter: kurangi WebSocket traffic
                # Face params (ekspresi) pakai threshold lebih kecil supaya tidak ke-skip
                FACE_KEYS = {"NairaEyeLOpen", "NairaEyeROpen", "NairaEyeSmileL",
                             "NairaEyeSmileR", "NairaMouthForm", "NairaBrowLY",
                             "NairaBrowRY", "NairaCheek", "NairaMouthOpen"}
                filtered = []
                for p in frame_params:
                    pid = p["id"]; pval = p["value"]
                    threshold = DEAD * 0.5 if pid in FACE_KEYS else DEAD  # face lebih sensitif
                    if abs(pval - _prev_vals.get(pid, pval + threshold + 1)) >= threshold:
                        filtered.append(p)
                        _prev_vals[pid] = pval

                if filtered:
                    await self._inject_params(filtered)

                next_frame += FRAME
                delay = next_frame - time.time()
                if delay < -0.05:  # toleransi lebih ketat di 30fps
                    next_frame = time.time()
                    delay = 0.0
                await asyncio.sleep(max(0.0, delay))

            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[VTSBridge] Animation loop error: {e}")
                await asyncio.sleep(0.2)

    # Alias
    async def animate_lipsync(self, duration_seconds: float, amplitude: float = 0.8) -> None:
        """Legacy alias -- gunakan animate_speaking() untuk animasi penuh."""
        await self.animate_speaking("neutral", {}, duration_seconds, amplitude)



    async def start_lipsync_background(self, duration_seconds: float) -> None:
        """Jalankan lipsync di background (non-blocking)."""
        if self._lipsync_task and not self._lipsync_task.done():
            self._lipsync_task.cancel()
        self._lipsync_task = asyncio.create_task(
            self.animate_lipsync(duration_seconds)
        )

    @property
    def is_connected(self) -> bool:
        return self._connected

    def __repr__(self) -> str:
        status = "connected" if self._connected else "disconnected"
        return f"<VTSBridge {status}>"


# Singleton instance
_vts_bridge = VTSBridge()


def get_vts_bridge() -> VTSBridge:
    """Ambil instance VTube Studio bridge global."""
    return _vts_bridge


async def _system_mouse_loop(vts: "VTSBridge") -> None:
    """
    Background loop: baca posisi cursor system-wide via win32api.
    Berjalan terus selama VTS connected, tidak peduli window mana yang aktif.
    Update set_mouse() setiap 30ms.
    """
    try:
        import win32api
        sw = win32api.GetSystemMetrics(0)  # lebar layar
        sh = win32api.GetSystemMetrics(1)  # tinggi layar
        print(f"[SysMouse] System mouse tracker aktif | resolusi {sw}x{sh}")
    except ImportError:
        print("[SysMouse] pywin32 tidak tersedia — system mouse tracker dinonaktifkan")
        return

    prev_x, prev_y = -1, -1
    try:
        while vts._connected:
            try:
                x, y = win32api.GetCursorPos()
                dx = round((x / sw) - 0.5, 4)
                dy = round((y / sh) - 0.5, 4)
                if x != prev_x or y != prev_y:
                    vts.set_mouse(dx, dy)
                    prev_x, prev_y = x, y
                    # Broadcast posisi ke browser Live2D via WS
                    if _mouse_ws_broadcast:
                        try:
                            await _mouse_ws_broadcast(dx, dy)
                        except Exception:
                            pass
            except Exception:
                pass
            await asyncio.sleep(0.05)  # ~20fps ke browser (lerp akan smooth-kan di browser)
    except asyncio.CancelledError:
        pass  # Shutdown normal — tidak perlu traceback


def start_system_mouse_tracker(vts: "VTSBridge") -> None:
    """Mulai system-wide mouse tracker sebagai background task."""
    asyncio.create_task(_system_mouse_loop(vts))
    print("[SysMouse] Background task dimulai.")



# Global callback: daftarkan via set_mouse_ws_broadcast()
_mouse_ws_broadcast = None


def set_mouse_ws_broadcast(fn) -> None:
    """Daftarkan async callback fn(dx, dy) untuk broadcast mouse ke browser WS."""
    global _mouse_ws_broadcast
    _mouse_ws_broadcast = fn


# === Quick test ===
if __name__ == "__main__":
    async def test_bridge():
        bridge = VTSBridge()
        connected = await bridge.connect()
        if connected:
            print("Test: Set ekspresi excited...")
            await bridge.animate_speaking("excited", {
                "EyeOpenLeft": 1.2, "EyeOpenRight": 1.2,
                "MouthSmile": 0.8, "BrowLeftY": 0.3, "BrowRightY": 0.3,
            }, duration=3.0)
            await bridge.disconnect()
        else:
            print("Gagal konek ke VTube Studio. Pastikan VTS sudah dibuka!")

    asyncio.run(test_bridge())
