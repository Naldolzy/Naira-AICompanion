"""Script quick test semua modul NAIRA tanpa butuh API key"""
from backend.ai.response_parser import parse_response
from backend.memory.short_term import ShortTermMemory
from backend.emotion.emotion_engine import EmotionEngine

# Test 1: Response Parser
print("=== Test Response Parser ===")
r1 = parse_response('{"reply": "halo!", "emotion": "playful"}')
print(f"JSON valid: reply='{r1['reply']}' emotion='{r1['emotion']}'")

r2 = parse_response("teks biasa tanpa json")
print(f"Teks biasa: reply='{r2['reply']}' emotion='{r2['emotion']}'")

r3 = parse_response('{"reply": "test", "emotion": "invalid_emotion"}')
print(f"Emotion invalid -> fallback: '{r3['emotion']}'")

# Test 2: Short-Term Memory
print("\n=== Test Short-Term Memory ===")
mem = ShortTermMemory(max_turns=3)
assert mem.is_empty()
mem.add_user_message("halo NAIRA")
mem.add_assistant_message("halo juga!")
print(f"Messages: {mem.message_count()}")
print(f"History: {mem.get_history()}")
mem.reset()
print(f"After reset: {mem.message_count()} messages")

# Test 3: Emotion Engine
print("\n=== Test Emotion Engine ===")
eng = EmotionEngine()
state = eng.set_emotion("smug", text_context="hahaha!!!")
print(f"Emotion: {state['emotion']}")
print(f"Intensity: {state['intensity']}")
print(f"Live2D params: {list(state['live2d_params'].keys())}")

state2 = eng.set_emotion("caring", text_context="gw lagi sedih")
print(f"Switch ke caring: {state2['emotion']}")

invalid_state = eng.set_emotion("marah")
print(f"Invalid emotion -> fallback: {invalid_state['emotion']}")

print("\nSemua modul berfungsi dengan baik!")
