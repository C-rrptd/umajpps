"""Protocol codec: MessagePack, JSON, and Gallop.AES256Crypt support.

Observed in dump.cs:
- Gallop.AES256Crypt.KEYSTR = "s%5VNQ(H$&Bqb6#3+78h29!Ft4wSg)ex" (32 bytes = AES-256)
- Gallop.MsgPack.Resolvers.CuteGeneratedResolver (MessagePack serialization)
Note: Live Steam/DMM clients also initialize Coneshell (Gallop.HttpHelper.InitializeConeshell).
For local development without Coneshell native framing, this codec auto-detects raw
MessagePack, JSON, or AES-256-CBC (PKCS7) payloads.
"""

from __future__ import annotations

import base64
import json
from typing import Any

import msgpack
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad, unpad

GALLOP_AES256_KEY = b"s%5VNQ(H$&Bqb6#3+78h29!Ft4wSg)ex"


def encrypt_aes256_cbc(plaintext: bytes, iv: bytes) -> bytes:
    if len(iv) != 16:
        raise ValueError("AES-CBC IV must be 16 bytes")
    cipher = AES.new(GALLOP_AES256_KEY, AES.MODE_CBC, iv)
    return cipher.encrypt(pad(plaintext, AES.block_size))


def decrypt_aes256_cbc(ciphertext: bytes, iv: bytes) -> bytes:
    if len(iv) != 16:
        raise ValueError("AES-CBC IV must be 16 bytes")
    cipher = AES.new(GALLOP_AES256_KEY, AES.MODE_CBC, iv)
    return unpad(cipher.decrypt(ciphertext), AES.block_size)


def decode_request(
    raw_body: bytes,
    content_type: str = "",
    aes_iv: bytes | None = None,
) -> tuple[dict[str, Any], str]:
    """Decode incoming request body and return (payload_dict, detected_format)."""
    if not raw_body:
        return {}, "json"

    if aes_iv is not None:
        raw_body = decrypt_aes256_cbc(raw_body, aes_iv)

    ct = content_type.lower()
    if "json" in ct or raw_body.lstrip().startswith((b"{", b"[")):
        data = json.loads(raw_body.decode("utf-8"))
        return (data if isinstance(data, dict) else {"value": data}), "json"

    if "msgpack" in ct or "x-msgpack" in ct or "octet-stream" in ct:
        data = msgpack.unpackb(raw_body, raw=False)
        return (data if isinstance(data, dict) else {"value": data}), "msgpack"

    # Fallback: try msgpack then JSON then base64-msgpack
    try:
        data = msgpack.unpackb(raw_body, raw=False)
        if isinstance(data, dict):
            return data, "msgpack"
    except Exception:
        pass

    try:
        data = json.loads(raw_body.decode("utf-8"))
        if isinstance(data, dict):
            return data, "json"
    except Exception:
        pass

    try:
        decoded = base64.b64decode(raw_body)
        data = msgpack.unpackb(decoded, raw=False)
        if isinstance(data, dict):
            return data, "msgpack"
    except Exception as exc:
        raise ValueError("Unable to decode request payload as JSON or MessagePack") from exc

    raise ValueError("Decoded request payload must be a map/object")


def encode_response(
    payload: dict[str, Any],
    fmt: str = "msgpack",
    aes_iv: bytes | None = None,
) -> tuple[bytes, str]:
    """Encode response dict to bytes and return (body_bytes, media_type)."""
    if fmt == "json":
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        media_type = "application/json"
    else:
        body = msgpack.packb(payload, use_bin_type=True)
        media_type = "application/x-msgpack"

    if aes_iv is not None:
        body = encrypt_aes256_cbc(body, aes_iv)
        media_type = "application/octet-stream"

    return body, media_type
