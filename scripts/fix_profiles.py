"""Fix emotion profile amplitudes in vts_bridge.py"""
import re

path = "frontend-live2d/vts_bridge.py"
content = open(path, "r", encoding="utf-8").read()

# Find and replace _EMO_PROFILES block using regex
old_pattern = r'    _EMO_PROFILES = \{.*?\}'
new_block = '''    _EMO_PROFILES = {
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
    }'''

match = re.search(old_pattern, content, re.DOTALL)
if match:
    content = content[:match.start()] + new_block + content[match.end():]
    open(path, "w", encoding="utf-8").write(content)
    print("OK: _EMO_PROFILES updated")
else:
    print("NOT FOUND - check file manually")
    # Show what we found
    idx = content.find("_EMO_PROFILES")
    print(repr(content[idx:idx+100]))
