"""Pruebas de la activacion contra la tienda (Polar y Gumroad), sin tocar la red.

Las respuestas de ejemplo siguen el contrato publicado por cada tienda el
2-dic-2026: el OpenAPI de Polar (`ValidatedLicenseKey`,
`LicenseKeyActivationCreated`, `ResourceNotFound`) y el ejemplo de respuesta del
articulo «License keys» de Gumroad. La unica red que se usa aqui es un servidor
HTTP local, para comprobar que `_post` trata un 404 como respuesta y no como
fallo de conexion.
"""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from appcloner.core import license as lic
from appcloner.core import license_online as online
from appcloner.core import plus_config as cfg

ORG = "11111111-1111-4111-8111-111111111111"
BENEFIT = "33333333-3333-4333-8333-333333333333"
KEY = "APPCLONER-1C285B2D-6CE6-4BC7-B8BE-ADB6A7E304DA"

# Lo que devuelve Polar junto a la clave: datos personales del comprador. Nada
# de esto debe acabar guardado en el equipo.
CUSTOMER = {"id": "c0000000-0000-4000-8000-000000000001", "email": "ana@example.com",
            "name": "Ana Ruiz", "billing_name": "Ana Ruiz",
            "billing_address": {"line1": "Calle Falsa 123", "country": "CO"}}


def polar_key(**over):
    base = {"id": "a0000000-0000-4000-8000-00000000000a", "organization_id": ORG,
            "customer_id": CUSTOMER["id"], "customer": CUSTOMER, "benefit_id": BENEFIT,
            "key": KEY, "display_key": "****-E304DA", "status": "granted",
            "limit_activations": 5, "usage": 0, "limit_usage": None, "validations": 1,
            "last_validated_at": None, "expires_at": None}
    base.update(over)
    return base


def polar_activation(**over):
    base = {"id": "ac000000-0000-4000-8000-0000000000ac",
            "license_key_id": "a0000000-0000-4000-8000-00000000000a",
            "label": "PC", "meta": {}, "created_at": "2026-12-02T18:00:00Z",
            "modified_at": None, "license_key": polar_key()}
    base.update(over)
    return base


NOT_FOUND = (404, {"error": "ResourceNotFound", "detail": "Not found"})


class FakePost:
    """Tienda de mentira: responde lo programado y apunta cada llamada."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, url, payload, form=False):
        self.calls.append((url, dict(payload), form))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


@pytest.fixture()
def polar(monkeypatch):
    monkeypatch.setattr(cfg, "PROVIDER", "polar")
    monkeypatch.setattr(cfg, "POLAR_ORGANIZATION_ID", ORG)
    monkeypatch.setattr(cfg, "POLAR_BENEFIT_ID", "")


@pytest.fixture()
def gumroad(monkeypatch):
    monkeypatch.setattr(cfg, "PROVIDER", "gumroad")
    monkeypatch.setattr(cfg, "GUMROAD_PRODUCT_ID", "SDGgCnivv6gTTHfVRfUBxQ==")


@pytest.fixture()
def no_license():
    def wipe():
        f = lic._file()
        for cand in (f, f.with_suffix(f.suffix + ".bak")):
            try:
                cand.unlink()
            except OSError:
                pass
        lic._forget_cache()
    wipe()
    yield
    wipe()


# -------------------------------------------------------------------- Polar ---
def test_polar_activation_keeps_ids_and_no_personal_data(polar):
    post = FakePost((200, polar_activation()))
    rec = online.activate("  " + KEY + " ", post)
    assert rec == {"kind": "polar", "key": KEY,
                   "activation_id": "ac000000-0000-4000-8000-0000000000ac",
                   "license_key_id": "a0000000-0000-4000-8000-00000000000a",
                   "display": "****-E304DA"}
    url, payload, form = post.calls[0]
    assert url == "https://api.polar.sh/v1/customer-portal/license-keys/activate"
    assert payload["key"] == KEY and payload["organization_id"] == ORG
    assert payload["label"] and not form
    stored = json.dumps(rec)
    for private in ("ana@example.com", "Ana Ruiz", "Calle Falsa"):
        assert private not in stored


def test_polar_unknown_key(polar):
    with pytest.raises(online.OnlineError) as exc:
        online.activate(KEY, FakePost(NOT_FOUND))
    assert exc.value.code == "not_found"


def test_polar_benefit_without_activations_falls_back_to_validate(polar):
    # Sin «Limit Activations», /activate responde 403 y la doc manda usar /validate.
    post = FakePost((403, {"error": "NotPermitted", "detail": "does not support activations"}),
                    (200, polar_key(limit_activations=None)))
    rec = online.activate(KEY, post)
    assert rec["kind"] == "polar" and rec["activation_id"] == ""
    assert post.calls[1][0].endswith("/license-keys/validate")
    assert "activation_id" not in post.calls[1][1]


def test_polar_key_at_its_activation_limit_is_not_let_in_through_validate(polar):
    # Polar devuelve el mismo 403 cuando la clave ya agoto sus activaciones, y
    # su /validate sin activation_id la da por buena (su servidor solo mira las
    # activaciones si se le pasa una). Aceptarla ahi seria activarla en equipos
    # sin limite.
    post = FakePost((403, {"error": "NotPermitted",
                           "detail": "License key activation limit already reached"}),
                    (200, polar_key(limit_activations=5)))
    with pytest.raises(online.OnlineError) as exc:
        online.activate(KEY, post)
    assert exc.value.code == "refused"


def test_polar_key_out_of_activations_or_revoked_is_refused(polar):
    post = FakePost((403, {"error": "NotPermitted", "detail": "limit reached"}), NOT_FOUND)
    with pytest.raises(online.OnlineError) as exc:
        online.activate(KEY, post)
    assert exc.value.code == "refused"


def test_polar_key_of_another_product_is_rejected_and_its_slot_released(polar, monkeypatch):
    monkeypatch.setattr(cfg, "POLAR_BENEFIT_ID", BENEFIT)
    other = polar_activation(license_key=polar_key(benefit_id="99999999-9999-4999-8999-999999999999"))
    post = FakePost((200, other), (204, None))
    with pytest.raises(online.OnlineError) as exc:
        online.activate(KEY, post)
    assert exc.value.code == "not_found"
    assert post.calls[1][0].endswith("/license-keys/deactivate")
    assert post.calls[1][1]["activation_id"] == other["id"]


def test_polar_right_product_passes_the_benefit_check(polar, monkeypatch):
    monkeypatch.setattr(cfg, "POLAR_BENEFIT_ID", BENEFIT)
    assert online.activate(KEY, FakePost((200, polar_activation())))["activation_id"]


def test_polar_unexpected_answers_are_server_errors_not_a_license(polar):
    for reply in ((500, None), (200, None), (422, {"detail": []}), (302, None)):
        with pytest.raises(online.OnlineError) as exc:
            online.activate(KEY, FakePost(reply))
        assert exc.value.code == "server", reply
    # 403 y luego algo raro al validar: tampoco se da por buena.
    with pytest.raises(online.OnlineError) as exc:
        online.activate(KEY, FakePost((403, None), (200, polar_key(status="revoked"))))
    assert exc.value.code == "server"


def test_network_failure_is_reported_as_such(polar):
    with pytest.raises(online.OnlineError) as exc:
        online.activate(KEY, FakePost(online.OnlineError("network", "sin red")))
    assert exc.value.code == "network"


def test_polar_deactivate_frees_the_slot(polar):
    rec = {"kind": "polar", "key": KEY, "activation_id": "ac-1"}
    post = FakePost((204, None))
    assert online.deactivate(rec, post) is True
    assert post.calls[0][1] == {"key": KEY, "organization_id": ORG, "activation_id": "ac-1"}
    assert online.deactivate(rec, FakePost(NOT_FOUND)) is True      # ya no existia
    assert online.deactivate(rec, FakePost(online.OnlineError("network"))) is False
    assert online.deactivate(rec, FakePost((500, None))) is False
    # Sin activacion (beneficio sin limite) no hay nada que liberar ni que llamar.
    silent = FakePost()
    assert online.deactivate({"kind": "polar", "key": KEY, "activation_id": ""}, silent) is True
    assert silent.calls == []


# ------------------------------------------------------------------ Gumroad ---
GUMROAD_OK = {"success": True, "uses": 1, "purchase": {
    "seller_id": "kL0psVL2admJSYRNs-OCMg==", "product_id": "SDGgCnivv6gTTHfVRfUBxQ==",
    "email": "customer@example.com", "sale_id": "FO8TXN-dbxYaBdahG97Y-Q==",
    "refunded": False, "disputed": False, "chargebacked": False,
    "license_key": "A1B2C3D4-E5F60718-9ABCDEF0-1234ABCD"}}


def test_gumroad_verify(gumroad):
    post = FakePost((200, GUMROAD_OK))
    rec = online.activate("A1B2C3D4-E5F60718-9ABCDEF0-1234ABCD", post)
    assert rec["kind"] == "gumroad" and rec["display"] == "…34ABCD"
    assert "customer@example.com" not in json.dumps(rec)
    url, payload, form = post.calls[0]
    assert url == "https://api.gumroad.com/v2/licenses/verify" and form is True
    assert payload == {"product_id": "SDGgCnivv6gTTHfVRfUBxQ==",
                       "license_key": "A1B2C3D4-E5F60718-9ABCDEF0-1234ABCD",
                       "increment_uses_count": "true"}


def test_gumroad_rejections(gumroad):
    def code_for(reply):
        with pytest.raises(online.OnlineError) as exc:
            online.activate("K", FakePost(reply))
        return exc.value.code

    missing = {"success": False, "message": "That license does not exist for the provided product."}
    assert code_for((404, missing)) == "not_found"
    assert code_for((200, missing)) == "not_found"
    for flag in ("refunded", "chargebacked", "disputed"):
        bad = json.loads(json.dumps(GUMROAD_OK))
        bad["purchase"][flag] = True
        assert code_for((200, bad)) == "refused", flag
    shared = dict(GUMROAD_OK, uses=online.GUMROAD_MAX_USES + 1)
    assert code_for((200, shared)) == "refused"
    assert code_for((500, None)) == "server"
    assert code_for((200, {"uses": 1})) == "server"          # sin «success»
    # Gumroad no tiene activaciones: «desactivar» no llama a nadie.
    silent = FakePost()
    assert online.deactivate({"kind": "gumroad", "key": "K"}, silent) is True
    assert silent.calls == []


# ------------------------------------------------------------ sin configurar ---
def test_without_a_configured_store_nothing_is_sent(monkeypatch):
    monkeypatch.setattr(cfg, "PROVIDER", "")
    silent = FakePost()
    with pytest.raises(online.OnlineError) as exc:
        online.activate(KEY, silent)
    assert exc.value.code == "unavailable" and silent.calls == []
    # Un identificador a medias tampoco cuenta como configurado.
    monkeypatch.setattr(cfg, "PROVIDER", "polar")
    monkeypatch.setattr(cfg, "POLAR_ORGANIZATION_ID", "no-es-uuid")
    assert not online.configured()
    with pytest.raises(online.OnlineError):
        online.activate(KEY, silent)
    assert silent.calls == []


def test_release_guard(monkeypatch):
    monkeypatch.setattr(cfg, "CHECKOUT_URL", "")
    monkeypatch.setattr(cfg, "PROVIDER", "")
    ok, why = cfg.release_ready()
    assert not ok and "CHECKOUT_URL" in why
    assert cfg.buy_url() == cfg.INFO_URL
    monkeypatch.setattr(cfg, "CHECKOUT_URL", "https://buy.polar.sh/polar_cl_x")
    assert not cfg.release_ready()[0]                        # falta el proveedor
    monkeypatch.setattr(cfg, "PROVIDER", "polar")
    monkeypatch.setattr(cfg, "POLAR_ORGANIZATION_ID", "")
    assert not cfg.release_ready()[0]                        # y su identificador
    monkeypatch.setattr(cfg, "POLAR_ORGANIZATION_ID", ORG)
    assert cfg.release_ready() == (True, "")
    assert cfg.buy_url() == "https://buy.polar.sh/polar_cl_x"


# ------------------------------------------------- licencia + tienda, juntas ---
def test_store_key_activation_is_saved_and_never_called_again(polar, no_license):
    post = FakePost((200, polar_activation()))
    got = lic.activate(KEY, post)
    assert got.kind == "polar" and got.activation_id and got.display == "****-E304DA"
    saved = lic._file().read_text(encoding="utf-8")
    assert "ana@example.com" not in saved and "Ana Ruiz" not in saved
    lic._forget_cache()
    assert lic.current().kind == "polar"                     # sin red al releer
    # Pegar la MISMA clave otra vez no gasta otra activacion.
    again = lic.activate(KEY, post)
    assert again.activation_id == got.activation_id and len(post.calls) == 1


def test_changing_the_key_releases_the_previous_activation(polar, no_license):
    lic.activate(KEY, FakePost((200, polar_activation())))
    other_key = "APPCLONER-FFFFFFFF-0000-4000-8000-000000000000"
    second = polar_activation(id="ac000000-0000-4000-8000-0000000000bb")
    post = FakePost((200, second), (204, None))
    got = lic.activate(other_key, post)
    assert got.key == other_key and got.activation_id.endswith("bb")
    released = post.calls[1]
    assert released[0].endswith("/deactivate") and released[1]["key"] == KEY


def test_a_refused_store_key_keeps_the_current_license(polar, no_license):
    lic.activate(KEY, FakePost((200, polar_activation())))
    with pytest.raises(lic.LicenseError) as exc:
        lic.activate("APPCLONER-OTRA", FakePost(NOT_FOUND))
    assert exc.value.code == "not_found"
    assert lic.current().key == KEY


def test_the_dialog_knows_beforehand_which_steps_talk_to_the_store(polar, no_license, monkeypatch):
    """El dialogo decide con esto si la espera va en un hilo: lo que diga aqui
    «sin red» se hace en el hilo de la interfaz, asi que no puede equivocarse."""
    from appcloner.core import ed25519
    seed = bytes(range(32))
    monkeypatch.setattr(lic, "PUBLIC_KEYS", (ed25519.public_key(seed).hex(),))
    signed = lic.build_token(seed, "Ana", "P-1")
    assert lic.stored_kind() == ""
    assert lic.activation_goes_online(KEY)                  # una clave de la tienda, siempre
    assert not lic.activation_goes_online(signed)          # una firmada sola, nunca
    lic.activate(KEY, FakePost((200, polar_activation())))
    assert lic.stored_kind() == "polar"
    # Una firmada encima de una de Polar libera por red la anterior: va al hilo.
    assert lic.activation_goes_online(signed)
    post = FakePost((204, None))
    lic.activate(signed, post)
    assert post.calls and post.calls[0][0].endswith("/deactivate")
    assert lic.stored_kind() == "signed" and not lic.activation_goes_online(signed)
    # La ficha se lee aunque ya no valga: quitarla tiene que avisar a la tienda igual.
    lic._file().write_text(json.dumps({"kind": "polar"}), encoding="utf-8")
    lic._forget_cache()
    assert lic.current() is None and lic.stored_kind() == "polar"


def test_remove_releases_the_activation_and_reports_when_it_could_not(polar, no_license):
    lic.activate(KEY, FakePost((200, polar_activation())))
    post = FakePost((204, None))
    assert lic.remove(post) is True and lic.current() is None
    assert post.calls[0][0].endswith("/deactivate")
    # Sin red: la licencia se quita igual, y se avisa de que el hueco no se libero.
    lic.activate(KEY, FakePost((200, polar_activation())))
    assert lic.remove(FakePost(online.OnlineError("network"))) is False
    assert lic.current() is None


# --------------------------------------------- `_post` contra un HTTP de verdad ---
class _Handler(BaseHTTPRequestHandler):
    seen: list = []

    def do_POST(self):          # noqa: N802 - nombre impuesto por http.server
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length).decode("utf-8")
        type(self).seen.append((self.path, self.headers.get("Content-Type"), body,
                                self.headers.get("User-Agent")))
        if self.path == "/ok":
            out, code = json.dumps({"hola": "mundo"}).encode(), 200
        elif self.path == "/nada":
            out, code = b"", 204
        elif self.path == "/html":
            out, code = b"<html>mantenimiento</html>", 200
        elif self.path == "/corto":
            # Promete 100 bytes, manda 5 y cierra: una respuesta cortada a medias.
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b'{"a":')
            self.wfile.flush()
            self.close_connection = True
            return
        else:
            out, code = json.dumps({"error": "ResourceNotFound", "detail": "Not found"}).encode(), 404
        self.send_response(code)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_args):
        pass


@pytest.fixture()
def server():
    _Handler.seen = []
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def test_post_speaks_json_and_form_and_reads_error_bodies(server):
    assert online._post(server + "/ok", {"key": "k"}) == (200, {"hola": "mundo"})
    path, ctype, body, agent = _Handler.seen[-1]
    assert ctype == "application/json" and json.loads(body) == {"key": "k"}
    assert agent.startswith("AppCloner/")
    assert online._post(server + "/ok", {"license_key": "a b"}, form=True)[0] == 200
    assert _Handler.seen[-1][1] == "application/x-www-form-urlencoded"
    assert _Handler.seen[-1][2] == "license_key=a+b"
    # Un 404 es una RESPUESTA (trae el motivo), no un fallo de red.
    assert online._post(server + "/no-existe", {}) == (
        404, {"error": "ResourceNotFound", "detail": "Not found"})
    assert online._post(server + "/nada", {}) == (204, None)
    assert online._post(server + "/html", {}) == (200, None)      # no es JSON


def test_post_treats_an_answer_cut_off_halfway_as_a_network_failure(server):
    # `IncompleteRead` no es un OSError: sin capturarlo, el hilo de activacion
    # moria y el boton se quedaba en «Comprobando…».
    with pytest.raises(online.OnlineError) as exc:
        online._post(server + "/corto", {})
    assert exc.value.code == "network"


def test_post_reports_an_unreachable_store_as_network():
    with pytest.raises(online.OnlineError) as exc:
        online._post("http://127.0.0.1:9/cerrado", {}, timeout=2)
    assert exc.value.code == "network"
