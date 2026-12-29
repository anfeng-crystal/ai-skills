#!/usr/bin/env python3
"""Recognize a Monitor login captcha with ddddocr; print one 4-character candidate."""
import sys

ALNUM = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
LENGTH = 4
VARIANTS = ((200, 3), (180, 3), (240, 1))

def prepare(image, threshold, scale, cv2):
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, threshold, 255, cv2.THRESH_BINARY)
    binary = cv2.resize(binary, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    ok, buffer = cv2.imencode('.png', binary)
    return buffer.tobytes() if ok else None

def main():
    if len(sys.argv) != 2:
        return 2
    try:
        import cv2
        import ddddocr
        import numpy as np
    except ImportError:
        print('缺少 ddddocr 或 opencv 依赖', file=sys.stderr)
        return 1
    try:
        with open(sys.argv[1], 'rb') as stream:
            raw = stream.read()
        image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            return 1
        engine = ddddocr.DdddOcr(show_ad=False, beta=True)
        engine.set_ranges(ALNUM)
        fallback = ''
        for threshold, scale in VARIANTS:
            prepared = prepare(image, threshold, scale, cv2)
            text = ''.join(ch for ch in engine.classification(prepared or raw) if ch in ALNUM)
            if len(text) == LENGTH:
                print(text)
                return 0
            fallback = fallback or text
    except Exception:
        return 1
    if fallback:
        print(f'识别结果不是 {LENGTH} 位：{fallback}', file=sys.stderr)
    return 2

if __name__ == '__main__':
    raise SystemExit(main())
