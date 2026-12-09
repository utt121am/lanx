"""Cryptographic primitives: passcode KDF, DH key exchange, and HMAC signing."""

import hashlib
import hmac
import secrets
import time

from .config import DH_P, DH_Q, SALT


def auth_hash(passcode):
    """Derive a 32-byte network key hex string from *passcode*."""
    if not passcode:
        return hashlib.sha256(SALT).hexdigest()
    return hashlib.pbkdf2_hmac(
        "sha256", passcode.encode("utf-8"), SALT, 100_000
    ).hex()


def valid_dh_pub(pub_int):
    """Verify *pub_int* lies in the RFC 3526 Group 14 prime-order subgroup."""
    return isinstance(pub_int, int) and 2 <= pub_int <= DH_P - 2 and pow(pub_int, DH_Q, DH_P) == 1


def derive_pair_key(shared_int, id_a, id_b, auth_hex):
    """Derive a symmetric 32-byte pairwise key from DH output and group key."""
    low, high = sorted((str(id_a), str(id_b)))
    secret_bytes = shared_int.to_bytes(256, "big")
    info = b"LanX-v3-pair|" + low.encode("utf-8") + b"|" + high.encode("utf-8")
    return hashlib.sha256(bytes.fromhex(auth_hex) + secret_bytes + info).digest()


def sign_discovery(auth_bytes, peer_id, name, port, ts, nonce):
    """Compute HMAC-SHA256 for a UDP discovery beacon."""
    msg = f"discover|{peer_id}|{name}|{port}|{ts}|{nonce}".encode("utf-8")
    return hmac.new(auth_bytes, msg, hashlib.sha256).hexdigest()


def sign_http_request(key_bytes, method, path_and_query, sender_id, ts, nonce, body_bytes=b""):
    """Compute HMAC-SHA256 over canonical HTTP request metadata and body digest."""
    body_hash = hashlib.sha256(body_bytes).hexdigest()
    msg = f"{method}\n{path_and_query}\n{sender_id}\n{ts}\n{nonce}\n{body_hash}".encode("utf-8")
    return hmac.new(key_bytes, msg, hashlib.sha256).hexdigest()


def signed_headers(key_bytes, sender_id, method, path_and_query, body_bytes=b""):
    """Return X-LanX-* authentication headers for an outgoing peer HTTP request."""
    ts = "%.3f" % time.time()
    nonce = secrets.token_hex(16)
    sig = sign_http_request(key_bytes, method, path_and_query, sender_id, ts, nonce, body_bytes)
    return {
        "X-LanX-From": sender_id,
        "X-LanX-Ts": ts,
        "X-LanX-Nonce": nonce,
        "X-LanX-Sig": sig,
    }
