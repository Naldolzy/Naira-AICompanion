"""
Master fix script — multiple bugs sekaligus:
1. Eye "nyangkut": fade ke neutral terlalu lambat (exp(-1.0) = 6+ detik untuk normalize)
2. Audio temp tidak terhapus saat clear chat
3. Spontan tabrakan dengan response user
"""
import re

# ================================================================
# FIX 1: vts_bridge.py — percepat fade ke neutral
# ================================================================
path_vts = "frontend-live2d/vts_bridge.py"
content = open(path_vts, "r", encoding="utf-8").read()

fixes_vts = [
    # Neutral fade: exp(-1.0) terlalu lambat → EyeROpen 0.55→1.0 butuh 6+ detik
    # exp(-2.5) = ~1.6 detik lebih wajar  
    (
        "                    fa = 1.0 - exp(-1.0 * dt)   # kembali neutral — paling pelan, dreamy fade",
        "                    fa = 1.0 - exp(-2.5 * dt)   # kembali neutral — smooth tapi tidak lambat"
    ),
    # Smug emosi di _FACE_NEUTRAL tidak asimetris → hapus eye offset saat idle
    # (tidak ada, ini sudah benar)
]

ok = 0
for old, new in fixes_vts:
    if old in content:
        content = content.replace(old, new, 1)
        print(f"[VTS] OK: {old.strip()[:60]}")
        ok += 1
    else:
        print(f"[VTS] NOT FOUND: {old.strip()[:60]}")

open(path_vts, "w", encoding="utf-8").write(content)
print(f"[VTS] {ok}/{len(fixes_vts)} fixes applied\n")

# ================================================================
# FIX 2: emotion_engine.py — smug EyeROpen 0.55 → 0.75
# Mata yang lebih terbuka = fade ke neutral lebih cepat keliatan natural
# ================================================================
path_eng = "backend/emotion/emotion_engine.py"
content_eng = open(path_eng, "r", encoding="utf-8").read()

old_smug = '        "NairaEyeROpen":  0.55,  # squint \u2014 tapi EyeSmileR = 0 (tidak konflik)'
new_smug = '        "NairaEyeROpen":  0.72,  # squint halus \u2014 lebih cepat balik normal saat fade'

if old_smug in content_eng:
    content_eng = content_eng.replace(old_smug, new_smug, 1)
    print("[EMO] OK: smug EyeROpen 0.55 → 0.72")
else:
    # try alternate
    old2 = '"NairaEyeROpen":  0.55,  # squint'
    for line in content_eng.split('\n'):
        if '0.55' in line and 'EyeROpen' in line:
            content_eng = content_eng.replace(line, line.replace('0.55', '0.72'), 1)
            print(f"[EMO] OK alt: {line.strip()}")
            break

open(path_eng, "w", encoding="utf-8").write(content_eng)
print()
