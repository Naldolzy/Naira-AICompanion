"""
screenshot_helper.py — Helper process untuk ambil screenshot dari interactive session.

Cara kerja:
- Dijalankan sebagai subprocess terpisah oleh screen_capture.py
- Berjalan di DETACHED process / context sendiri yang punya akses ke display
- Menerima output path via argv, tulis screenshot ke sana
- Exit code 0 = sukses, 1 = gagal

Usage: python screenshot_helper.py <output_path>
"""
import sys
import os

def main():
    if len(sys.argv) < 2:
        print("Usage: screenshot_helper.py <output_path>", file=sys.stderr)
        sys.exit(1)

    output_path = sys.argv[1]

    # Method 1: PIL ImageGrab (paling kompatibel jika session interaktif)
    try:
        from PIL import ImageGrab, Image
        img = ImageGrab.grab(all_screens=False)
        img = img.convert("RGB")
        # Resize ke max 1024x768
        img.thumbnail((1024, 768), Image.LANCZOS)
        img.save(output_path, "JPEG", quality=75, optimize=True)
        print(f"OK PIL {img.size[0]}x{img.size[1]}")
        sys.exit(0)
    except Exception as e:
        print(f"PIL gagal: {e}", file=sys.stderr)

    # Method 2: mss
    try:
        import mss
        from PIL import Image
        with mss.MSS() as sct:
            monitor = sct.monitors[1]
            sct_img = sct.grab(monitor)
            img = Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")
            img.thumbnail((1024, 768), Image.LANCZOS)
            img.save(output_path, "JPEG", quality=75, optimize=True)
            print(f"OK mss {img.size[0]}x{img.size[1]}")
            sys.exit(0)
    except Exception as e:
        print(f"mss gagal: {e}", file=sys.stderr)

    # Method 3: win32 GDI manual
    try:
        import win32gui, win32ui, win32con, win32api
        from PIL import Image
        import ctypes

        # Pastikan kita di interactive session
        hwnd = win32gui.GetDesktopWindow()
        w = win32api.GetSystemMetrics(win32con.SM_CXSCREEN)
        h = win32api.GetSystemMetrics(win32con.SM_CYSCREEN)

        hwndDC = win32gui.GetWindowDC(hwnd)
        mfcDC  = win32ui.CreateDCFromHandle(hwndDC)
        saveDC = mfcDC.CreateCompatibleDC()
        saveBitMap = win32ui.CreateBitmap()
        saveBitMap.CreateCompatibleBitmap(mfcDC, w, h)
        saveDC.SelectObject(saveBitMap)
        saveDC.BitBlt((0, 0), (w, h), mfcDC, (0, 0), win32con.SRCCOPY)

        bmpinfo = saveBitMap.GetInfo()
        bmpstr  = saveBitMap.GetBitmapBits(True)

        win32gui.DeleteObject(saveBitMap.GetHandle())
        saveDC.DeleteDC()
        mfcDC.DeleteDC()
        win32gui.ReleaseDC(hwnd, hwndDC)

        img = Image.frombuffer(
            "RGB",
            (bmpinfo["bmWidth"], bmpinfo["bmHeight"]),
            bmpstr, "raw", "BGRX", 0, 1
        )
        img.thumbnail((1024, 768), Image.LANCZOS)
        img.save(output_path, "JPEG", quality=75, optimize=True)
        print(f"OK win32 {img.size[0]}x{img.size[1]}")
        sys.exit(0)
    except Exception as e:
        print(f"win32 gagal: {e}", file=sys.stderr)

    sys.exit(1)


if __name__ == "__main__":
    main()
