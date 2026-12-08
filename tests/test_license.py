"""Pruebas de la licencia de AppCloner Plus: firma, clave, almacen y prueba.

La parte de la tienda (red) esta en `test_license_online.py`.
"""
import json
import os
from datetime import date, timedelta
from pathlib import Path

import pytest

from appcloner.core import ed25519
from appcloner.core import license as lic

# Vectores del RFC 8032, seccion 7.1 (semilla, publica, mensaje, firma).
RFC_VECTORS = [
    ("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60",
     "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a",
     "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
     "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb",
     "3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c",
     "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
     "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("c5aa8df43f9f837bedb7442f31dcb7b166d38535076f094b85ce3a2e0b4458f7",
     "fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025",
     "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac"
     "18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]

SEED = bytes(range(32))                    # semilla de PRUEBA, no la del autor
PUB = ed25519.public_key(SEED).hex()


class FakeSettings:
    def __init__(self, **data):
        self.data = dict(data)

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value


@pytest.fixture()
def clean(monkeypatch):
    """Sin licencia guardada y con la clave publica de prueba."""
    def wipe():
        f = lic._file()
        for cand in (f, f.with_suffix(f.suffix + ".bak")):
            try:
                cand.unlink()
            except OSError:
                pass
        lic._forget_cache()
    wipe()
    monkeypatch.setattr(lic, "PUBLIC_KEYS", (PUB,))
    yield
    wipe()


# ------------------------------------------------------------------ Ed25519 ---
@pytest.mark.parametrize("seed,pub,msg,sig", RFC_VECTORS)
def test_ed25519_matches_rfc8032_vectors(seed, pub, msg, sig):
    seed, pub, msg, sig = (bytes.fromhex(x) for x in (seed, pub, msg, sig))
    assert ed25519.public_key(seed) == pub
    assert ed25519.sign(seed, msg) == sig
    assert ed25519.verify(pub, msg, sig)


def test_ed25519_rejects_anything_changed():
    seed, pub, msg, sig = (bytes.fromhex(x) for x in RFC_VECTORS[2])
    for i in (0, 31, 32, 63):
        bad = bytearray(sig)
        bad[i] ^= 1
        assert not ed25519.verify(pub, msg, bytes(bad))
    assert not ed25519.verify(pub, msg + b"\x00", sig)
    other = ed25519.public_key(SEED)
    assert not ed25519.verify(other, msg, sig)


def test_ed25519_rejects_malleable_signature():
    # s y s+L firman lo mismo en la aritmetica de la curva. Si se aceptaran las
    # dos, de una clave buena se sacaria otra «distinta» igual de buena.
    order = 2**252 + 27742317777372353535851937790883648493
    for seed_hex, pub_hex, msg_hex, sig_hex in RFC_VECTORS:
        pub, msg, sig = (bytes.fromhex(x) for x in (pub_hex, msg_hex, sig_hex))
        s = int.from_bytes(sig[32:], "little") + order
        if s < 2**256:
            assert not ed25519.verify(pub, msg, sig[:32] + s.to_bytes(32, "little"))
            return
    pytest.fail("ningun vector permite construir s+L en 32 bytes")


def test_ed25519_never_raises_on_garbage():
    pub = bytes.fromhex(RFC_VECTORS[0][1])
    assert ed25519.verify(b"", b"", b"") is False
    assert ed25519.verify(pub, b"x", b"\xff" * 64) is False
    assert ed25519.verify(b"\xff" * 32, b"x", b"\x00" * 64) is False
    assert ed25519.verify(pub[:31], b"x", b"\x00" * 64) is False


def test_ed25519_agrees_with_a_reference_implementation():
    crypto = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.ed25519")
    from cryptography.hazmat.primitives import serialization as ser
    for i in range(8):
        seed = os.urandom(32)
        msg = os.urandom(i * 11)
        ref = crypto.Ed25519PrivateKey.from_private_bytes(seed)
        pub = ref.public_key().public_bytes(ser.Encoding.Raw, ser.PublicFormat.Raw)
        assert ed25519.public_key(seed) == pub
        assert ed25519.sign(seed, msg) == ref.sign(msg)
        assert ed25519.verify(pub, msg, ref.sign(msg))
        # y al reves: lo que firma este modulo lo acepta la referencia
        ref.public_key().verify(ed25519.sign(seed, msg), msg)


# ------------------------------------------------------------- clave firmada ---
def test_signed_key_roundtrip(clean):
    token = lic.build_token(SEED, "Ana Ruiz", "P-0001", "2026-12-02")
    got = lic.parse_signed(token)
    assert (got.kind, got.holder, got.serial, got.issued) == (
        "signed", "Ana Ruiz", "P-0001", "2026-12-02")
    assert token.startswith("ACP1.") and len(token) < 260


def test_signed_key_holder_with_accents_and_other_scripts(clean):
    for name in ("José Ñandú", "王小明", "Zoë O'Brien-Müller"):
        assert lic.parse_signed(lic.build_token(SEED, name, "P-1")).holder == name


def test_signed_key_from_another_signer_is_rejected(clean):
    other = lic.build_token(bytes(reversed(range(32))), "Ana", "P-1")
    with pytest.raises(lic.LicenseError) as exc:
        lic.parse_signed(other)
    assert exc.value.code == "signature"


def test_signed_key_tampering_is_rejected(clean):
    token = lic.build_token(SEED, "Ana", "P-1")
    head, payload, sig = token.split(".")
    # Cambiar el titular sin poder volver a firmar.
    forged = lic._b64e(json.dumps({"v": 1, "p": "plus", "id": "P-1", "n": "Otro",
                                   "d": "2026-12-02"}).encode())
    cases = {
        f"{head}.{forged}.{sig}": "signature",
        f"{head}.{payload}.{sig[:-4]}AAAA": "signature",
        f"ACP2.{payload}.{sig}": "format",
        f"{head}.{payload}": "format",
        "hola": "format",
        f"{head}.###.{sig}": "format",
        token + "A": "signature",
    }
    for bad, code in cases.items():
        with pytest.raises(lic.LicenseError) as exc:
            lic.parse_signed(bad)
        assert exc.value.code == code, bad[:30]


def test_signed_key_for_another_product_or_format_is_rejected(clean):
    def make(data):
        raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        return f"ACP1.{lic._b64e(raw)}.{lic._b64e(ed25519.sign(SEED, raw))}"

    with pytest.raises(lic.LicenseError) as exc:
        lic.parse_signed(make({"v": 1, "p": "otra-cosa", "id": "X", "n": "Ana"}))
    assert exc.value.code == "product"
    # Un formato futuro no se interpreta a ciegas con las reglas de hoy.
    with pytest.raises(lic.LicenseError) as exc:
        lic.parse_signed(make({"v": 2, "p": "plus", "id": "X", "n": "Ana"}))
    assert exc.value.code == "format"
    with pytest.raises(lic.LicenseError) as exc:
        lic.parse_signed(make(["no", "es", "un", "objeto"]))
    assert exc.value.code == "format"


def test_old_keys_stay_valid_after_rotating_the_signing_key(clean, monkeypatch):
    old_seed = bytes([7] * 32)
    old_token = lic.build_token(old_seed, "Cliente antiguo", "P-OLD")
    # Rotar es ANADIR la clave nueva; la vieja se queda en la lista.
    monkeypatch.setattr(lic, "PUBLIC_KEYS", (ed25519.public_key(old_seed).hex(), PUB))
    assert lic.parse_signed(old_token).serial == "P-OLD"
    assert lic.parse_signed(lic.build_token(SEED, "Nuevo", "P-NEW")).serial == "P-NEW"
    # Una entrada mal escrita en la lista no tumba a las demas.
    monkeypatch.setattr(lic, "PUBLIC_KEYS", ("no-es-hex", PUB))
    assert lic.parse_signed(lic.build_token(SEED, "Nuevo", "P-NEW")).serial == "P-NEW"


def test_clean_key_undoes_what_email_does_to_a_long_key():
    token = lic.build_token(SEED, "Ana", "P-1")
    wrapped = "  \"" + token[:50] + "\r\n   " + token[50:120] + "\n\t" + token[120:] + "\"  "
    assert lic.clean_key(wrapped) == token
    assert lic.clean_key("<" + token + ">") == token
    assert lic.clean_key("") == "" and lic.clean_key(None) == ""
    assert lic.looks_signed(token) and lic.looks_signed("acp1.x.y")
    assert not lic.looks_signed("APPCLONER-1C285B2D-6CE6-4BC7-B8BE-ADB6A7E304DA")


def test_the_shipped_public_keys_are_real_curve_points():
    # La clave publica que viaja en la app tiene que ser un punto valido: con un
    # hex mal copiado ninguna licencia firmada valdria y nada lo diria.
    assert lic.PUBLIC_KEYS
    for hexkey in lic.PUBLIC_KEYS:
        raw = bytes.fromhex(hexkey)
        assert len(raw) == 32 and ed25519._decode(raw) is not None
        assert raw != bytes(32)


# ------------------------------------------------------------------ almacen ---
def test_activating_a_signed_key_persists_and_needs_no_network(clean):
    def no_network(*_a, **_k):
        raise AssertionError("una clave firmada no debe tocar la red")

    token = lic.build_token(SEED, "Ana Ruiz", "P-0042")
    got = lic.activate("  " + token + "\n", post=no_network)
    assert got.kind == "signed" and got.holder == "Ana Ruiz" and got.activated
    lic._forget_cache()                       # como si se reabriera la app
    again = lic.current()
    assert again is not None and again.serial == "P-0042"
    assert lic.status(FakeSettings()).state == "licensed"
    assert lic.active(FakeSettings())


def test_a_hand_edited_license_file_does_not_unlock(clean):
    token = lic.build_token(SEED, "Ana", "P-1")
    lic.activate(token)
    f = lic._file()
    rec = json.loads(f.read_text(encoding="utf-8"))
    rec["key"] = lic.build_token(bytes([9] * 32), "Pirata", "P-X")   # otra firma
    f.write_text(json.dumps(rec), encoding="utf-8")
    f.with_suffix(f.suffix + ".bak").unlink(missing_ok=True)
    lic._forget_cache()
    assert lic.current() is None
    assert lic.status(FakeSettings()).state == "free"


def test_garbage_in_the_license_file_is_no_license(clean):
    f = lic._file()
    for content in ("{", "[]", '{"kind": "signed"}', '{"kind": "nope", "key": "x"}', ""):
        f.write_text(content, encoding="utf-8")
        lic._forget_cache()
        assert lic.current() is None, content


def test_rejected_key_does_not_replace_a_good_license(clean):
    lic.activate(lic.build_token(SEED, "Ana", "P-GOOD"))
    with pytest.raises(lic.LicenseError):
        lic.activate("ACP1.aaaa.bbbb")
    with pytest.raises(lic.LicenseError) as exc:
        lic.activate("   ")
    assert exc.value.code == "empty"
    assert lic.current().serial == "P-GOOD"


def test_remove_forgets_the_license(clean):
    lic.activate(lic.build_token(SEED, "Ana", "P-1"))
    assert lic.remove() is True
    assert lic.current() is None
    assert lic.remove() is True              # quitar dos veces no falla


def test_a_license_file_held_open_is_not_reported_as_removed(clean, monkeypatch):
    """En Windows un archivo abierto por otro (el antivirus, otro hilo leyendolo)
    no se deja borrar. Antes eso se tragaba en silencio: la app decia «Licencia
    quitada» y la licencia seguia puesta."""
    lic.activate(lic.build_token(SEED, "Ana", "P-1"))
    monkeypatch.setattr(lic, "_RETRY_SECONDS", 0.2)
    real = Path.unlink

    def busy(self, *a, **k):
        if self.name == "license.json":
            raise PermissionError(13, "en uso")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", busy)
    with pytest.raises(lic.LicenseError) as exc:
        lic.remove()
    assert exc.value.code == "locked"
    assert lic.current() is not None                # sigue puesta, y se ha dicho

    # Un bloqueo de un instante se espera, no se convierte en error.
    tries = {"n": 0}

    def flaky(self, *a, **k):
        if self.name == "license.json" and tries["n"] < 2:
            tries["n"] += 1
            raise PermissionError(13, "en uso")
        return real(self, *a, **k)
    monkeypatch.setattr(Path, "unlink", flaky)
    assert lic.remove() is True and lic.current() is None and tries["n"] == 2


def test_a_store_key_without_a_store_says_so(clean):
    # Esta rama del codigo no trae tienda configurada: una clave que no es
    # firmada tiene que explicarlo, no decir «clave incorrecta».
    with pytest.raises(lic.LicenseError) as exc:
        lic.activate("APPCLONER-1C285B2D-6CE6-4BC7-B8BE-ADB6A7E304DA",
                     post=lambda *a, **k: pytest.fail("sin tienda no hay red"))
    assert exc.value.code == "unavailable"


# ------------------------------------------------------------------- prueba ---
def test_trial_runs_fourteen_days_and_cannot_be_restarted(clean):
    s = FakeSettings()
    day0 = date(2026, 12, 2)
    assert lic.status(s, day0).state == "free" and not lic.active(s, day0)
    assert lic.trial_days_left(s, day0) is None
    assert lic.start_trial(s, day0) is True
    assert lic.status(s, day0) == lic.Status("trial", None, 14)
    assert lic.status(s, day0 + timedelta(days=13)).trial_days_left == 1
    assert lic.active(s, day0 + timedelta(days=13))
    over = lic.status(s, day0 + timedelta(days=14))
    assert over.state == "trial_over" and not over.active
    assert lic.start_trial(s, day0 + timedelta(days=30)) is False
    assert lic.status(s, day0 + timedelta(days=400)).state == "trial_over"


def test_trial_days_follow_the_local_calendar(clean):
    # Con UTC, en Colombia la prueba vencia a las 19:00 mientras decia «1 dia».
    assert lic._today() == date.today()


def test_trial_is_not_extended_by_a_clock_set_back_or_a_broken_value(clean):
    s = FakeSettings()
    lic.start_trial(s, date(2026, 12, 2))
    # Reloj atrasado: no regala mas de los 14 dias.
    assert lic.trial_days_left(s, date(2026, 11, 1)) == 14
    s.set("plus_trial_started", "ayer por la tarde")
    assert lic.trial_days_left(s, date(2026, 12, 3)) == 0
    assert lic.status(s, date(2026, 12, 3)).state == "trial_over"


def test_a_license_wins_over_an_expired_trial(clean):
    s = FakeSettings(plus_trial_started="2020-01-01")
    assert lic.status(s).state == "trial_over"
    lic.activate(lic.build_token(SEED, "Ana", "P-1"))
    assert lic.status(s).state == "licensed" and lic.active(s)
