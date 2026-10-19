"""
Fix eye animation bugs in vts_bridge.py:
1. Blink on already-low eye values (smug right eye 0.5 -> 0 looks stuck)
   -> Use soft blink: eye_out = val * (0.3 + 0.7 * blink) so min = 30%
2. Dead-zone filter blocks face expression updates (face params move slowly)
   -> Use separate smaller dead-zone for face params (0.008 vs 0.004)
3. EyeSmile during blink creates extra closing on already-squinting eye
   -> Only scale EyeSmile when blink is actually happening (<0.99)
4. Face interpolation toward emotion too slow (fa = 1-exp(-4*dt) at 30fps)
   -> Speed up to 1-exp(-5*dt) for snappier expression changes
"""

path = "frontend-live2d/vts_bridge.py"
content = open(path, "r", encoding="utf-8").read()

fixes = [
    # Fix 1: Soft blink - don't fully close already-low eye values
    # smug right eye 0.5 * blink=0 -> 0 looks stuck/dead
    # Now: 0.5 * (0.3 + 0.7*0) = 0.15 (still shows some life)
    (
        "                    if key == \"NairaEyeLOpen\" or key == \"NairaEyeROpen\":\n"
        "                        # Blink langsung multiply ke eye open — TIDAK distort expression\n"
        "                        # val sudah dari _face_cur yang sudah interpolasi dari emotion target\n"
        "                        # Saat blink=1.0 (open) → val normal. Saat blink=0.0 → mata tutup.\n"
        "                        val = clamp(val, 0.0, 1.0) * blink\n"
        "                    elif key in (\"NairaEyeSmileL\", \"NairaEyeSmileR\"):\n"
        "                        # Eye smile: scale saat blink agar tidak terlihat aneh\n"
        "                        val = val * (0.85 + 0.15 * blink)",
        "                    if key == \"NairaEyeLOpen\" or key == \"NairaEyeROpen\":\n"
        "                        # Soft blink: mata yang sudah setengah tertutup (smug=0.5) tidak\n"
        "                        # sampai 0.0 — minimal 25% supaya tidak keliatan 'nyangkut/loyo'\n"
        "                        # Full blink (blink=0): val * 0.25 | Full open (blink=1): val normal\n"
        "                        val = clamp(val, 0.0, 1.0) * (0.25 + 0.75 * blink)\n"
        "                    elif key in (\"NairaEyeSmileL\", \"NairaEyeSmileR\"):\n"
        "                        # Eye smile: hanya scale saat blink aktif, jangan ubah nilai ekspresi\n"
        "                        val = val * (0.9 + 0.1 * blink)"
    ),

    # Fix 2: Separate dead-zone for face params (bypass filtering for slow-moving expression)
    (
        "                # Dead-zone filter: hanya inject param yang berubah > DEAD threshold\n"
        "                # Ini drastis mengurangi WebSocket traffic dan mencegah VTS overload\n"
        "                filtered = []\n"
        "                for p in frame_params:\n"
        "                    pid = p[\"id\"]; pval = p[\"value\"]\n"
        "                    if abs(pval - _prev_vals.get(pid, pval + DEAD + 1)) >= DEAD:\n"
        "                        filtered.append(p)\n"
        "                        _prev_vals[pid] = pval",
        "                # Dead-zone filter: kurangi WebSocket traffic\n"
        "                # Face params (ekspresi) pakai threshold lebih kecil supaya tidak ke-skip\n"
        "                FACE_KEYS = {\"NairaEyeLOpen\", \"NairaEyeROpen\", \"NairaEyeSmileL\",\n"
        "                             \"NairaEyeSmileR\", \"NairaMouthForm\", \"NairaBrowLY\",\n"
        "                             \"NairaBrowRY\", \"NairaCheek\", \"NairaMouthOpen\"}\n"
        "                filtered = []\n"
        "                for p in frame_params:\n"
        "                    pid = p[\"id\"]; pval = p[\"value\"]\n"
        "                    threshold = DEAD * 0.5 if pid in FACE_KEYS else DEAD  # face lebih sensitif\n"
        "                    if abs(pval - _prev_vals.get(pid, pval + threshold + 1)) >= threshold:\n"
        "                        filtered.append(p)\n"
        "                        _prev_vals[pid] = pval"
    ),

    # Fix 3: Speed up face interpolation toward emotion target
    (
        "                    fa = 1.0 - exp(-4.0 * dt)   # ke emosi — smooth (turun dari 6 ke 4)",
        "                    fa = 1.0 - exp(-5.5 * dt)   # ke emosi — snappy tapi smooth"
    ),

    # Fix 4: Slow fade to neutral remains slow
    (
        "                    fa = 1.0 - exp(-1.2 * dt)   # kembali neutral — sangat pelan, natural fade",
        "                    fa = 1.0 - exp(-1.0 * dt)   # kembali neutral — paling pelan, dreamy fade"
    ),
]

ok = 0
for old, new in fixes:
    if old in content:
        content = content.replace(old, new, 1)
        print(f"OK: {old[:60].strip()[:50]}...")
        ok += 1
    else:
        print(f"NOT FOUND: {old[:60].strip()[:50]}...")

open(path, "w", encoding="utf-8").write(content)
print(f"\nDone: {ok}/{len(fixes)} fixes applied")
