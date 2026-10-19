"""Debug Chatterbox dengan perth monkey-patch"""
import traceback

# Fix perth bug sebelum apapun
import perth
if not callable(getattr(perth, 'PerthImplicitWatermarker', None)):
    class _NoopWatermarker:
        def apply_watermark(self, wav, sr=None): return wav
    perth.PerthImplicitWatermarker = _NoopWatermarker
    print("[Fix] perth monkey-patch applied!")

try:
    import torch
    print(f"PyTorch: {torch.__version__}, CUDA: {torch.cuda.is_available()}")

    from chatterbox.tts import ChatterboxTTS
    print("ChatterboxTTS import OK")

    print("Loading model (CPU)... ini mungkin butuh beberapa menit...")
    model = ChatterboxTTS.from_pretrained(device="cpu")
    print(f"Model loaded! SR={model.sr}")

    print("Generating test speech...")
    wav = model.generate("halo naldo, aku naira! suaraku sekarang jauh lebih ekspresif!", exaggeration=0.7)
    print(f"Generated WAV: {wav.shape}")

    import torchaudio as ta
    ta.save("test_chatterbox_output.wav", wav.cpu(), model.sr)
    print("Saved: test_chatterbox_output.wav ✅")

except Exception as e:
    print(f"ERROR: {e}")
    traceback.print_exc()
