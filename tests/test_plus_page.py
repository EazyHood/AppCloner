"""La pagina de AppCloner Plus, la configuracion de la tienda y la publicacion casan.

Tres sitios dicen donde se compra Plus: `plus_config.py` (lo usa la app),
`docs/plus.html` (el boton de la pagina publica) y la guarda de `release.yml`
(que se niega a publicar sin tienda). Si uno cambia y otro no, la app y la pagina
venden cosas distintas, o sale una version con una prueba de 14 dias y ninguna
forma de pagar al terminarla.
"""
import importlib.util
import re
import shutil
from html.parser import HTMLParser
from pathlib import Path

from appcloner.core import plus_config as cfg

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / "docs" / "plus.html"


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.buy = []
        self.images = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "a" and a.get("class") == "buy":
            self.buy.append(a)
        if tag == "img":
            self.images.append(a)


def _page():
    p = _Page()
    p.feed(PAGE.read_text(encoding="utf-8"))
    return p


def _tool():
    spec = importlib.util.spec_from_file_location("plus_store_tool", ROOT / "tools" / "plus_store.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_buy_button_matches_the_store_config():
    page = _page()
    assert len(page.buy) == 1, "la pagina tiene que tener un solo boton de compra"
    href = page.buy[0]["href"]
    if cfg.CHECKOUT_URL:
        assert href == cfg.CHECKOUT_URL
        assert page.buy[0]["data-checkout"] == cfg.PROVIDER
    else:
        assert href == "#checkout-pending" and page.buy[0]["data-checkout"] == "pending"
        # Sin tienda el boton no puede llevar a ninguna parte: se oculta, y el
        # ancla existe y dice cuando abre la tienda.
        text = PAGE.read_text(encoding="utf-8")
        assert 'id="checkout-pending"' in text
        assert '.buy[data-checkout="pending"]' in text


def test_the_app_points_at_this_page():
    assert cfg.INFO_URL.endswith("/" + PAGE.name)
    assert cfg.INFO_URL.startswith("https://eazyhood.github.io/AppCloner/")


def test_every_image_on_the_page_exists_and_has_alt_text():
    page = _page()
    assert page.images
    for img in page.images:
        assert (PAGE.parent / img["src"]).is_file(), img["src"]
        assert img.get("alt") is not None, img["src"]
        if img["src"].startswith("plus-"):
            assert len(img["alt"]) > 30, img["src"]            # describe lo que se ve


def test_the_release_workflow_refuses_without_a_store():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "release_ready()" in wf
    # Va antes de compilar: si falla, no se gasta una compilacion ni se crea nada.
    assert wf.index("release_ready()") < wf.index("Build exe")


def test_store_tool_writes_both_places_and_the_result_is_release_ready(tmp_path):
    for rel in ("appcloner/core/plus_config.py", "docs/plus.html"):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)
    tool = _tool()
    org = "11111111-1111-4111-8111-111111111111"
    benefit = "33333333-3333-4333-8333-333333333333"
    url = "https://buy.polar.sh/polar_cl_ejemplo"
    assert tool.main(["--root", str(tmp_path), "polar", "--org", org.upper(), "--benefit", benefit,
                      "--checkout", url, "--price", "15", "--offline"]) == 0
    got = tool.read(tmp_path)
    assert got["PROVIDER"] == "polar" and got["CHECKOUT_URL"] == url
    assert got["POLAR_ORGANIZATION_ID"] == org and got["POLAR_BENEFIT_ID"] == benefit
    assert got["page_href"] == url and got["page_price"] == "15"

    spec = importlib.util.spec_from_file_location("cfg_copy", tmp_path / "appcloner/core/plus_config.py")
    copy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(copy)
    assert copy.release_ready() == (True, "")

    # Cambiar a Gumroad limpia los datos de Polar en vez de dejarlos mezclados.
    assert tool.main(["--root", str(tmp_path), "gumroad", "--product", "SDGgCnivv6gTTHfVRfUBxQ==",
                      "--checkout", "https://eazyhood.gumroad.com/l/plus", "--offline"]) == 0
    got = tool.read(tmp_path)
    assert got["PROVIDER"] == "gumroad" and got["POLAR_ORGANIZATION_ID"] == ""
    assert got["page_price"] == "12"


def test_store_tool_refuses_bad_input_without_touching_anything(tmp_path, capsys):
    for rel in ("appcloner/core/plus_config.py", "docs/plus.html"):
        dst = tmp_path / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, dst)
    before = [(tmp_path / r).read_bytes() for r in ("appcloner/core/plus_config.py", "docs/plus.html")]
    tool = _tool()
    root = ["--root", str(tmp_path)]
    assert tool.main(root + ["polar", "--org", "no-es-uuid", "--checkout", "https://x", "--offline"]) == 1
    assert tool.main(root + ["polar", "--org", "11111111-1111-4111-8111-111111111111",
                             "--checkout", "http://sin-tls.example", "--price", "12"]) == 1
    assert tool.main(root + ["polar", "--org", "11111111-1111-4111-8111-111111111111",
                             "--checkout", "https://x", "--price", "1000", "--offline"]) == 1
    assert "https://" in capsys.readouterr().err
    after = [(tmp_path / r).read_bytes() for r in ("appcloner/core/plus_config.py", "docs/plus.html")]
    assert before == after


def test_page_keeps_its_promises_in_plain_sight():
    text = re.sub(r"<[^>]+>", " ", PAGE.read_text(encoding="utf-8"))
    text = " ".join(text.split())
    for promise in ("One payment. No subscription.", "Free, as it has always been",
                    "Nothing moves from the left column to this one.",
                    "does not contact the store at any other time"):
        assert promise in text, promise
    # Lo que la segunda revision encontro prometido sin respaldo en el codigo, o
    # leible como herramienta de multicuenta: que no vuelva.
    for gone in ("up to five activations", "Proxy and user agent", "cannot take over a shortcut",
                 "checked once over the internet", "Your key keeps working."):
        assert gone not in text, gone
