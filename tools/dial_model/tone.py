import numpy as np
from PIL import Image
def srgb(x): x = np.clip(x, 0, None); return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)
def lin(x): x = np.asarray(x, np.float32); return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)
def film(x, ev=0.0, shoulder=0.72):
    """Straight up to `shoulder`, then rolls off gently instead of clipping."""
    x = np.asarray(x, np.float32) * 2 ** ev; s = shoulder; return np.where(x < s, x, s + (1 - s) * (1 - np.exp(-(x - s) / (1 - s))))
def down(a, k): h, w = a.shape[:2]; return a.reshape(h // k, k, w // k, k, -1).mean((1, 3))
def im8(x): return Image.fromarray((np.clip(x, 0, 1) * 255 + 0.5).astype("uint8"))
