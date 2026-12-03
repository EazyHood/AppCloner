"""Conecta AppCloner Plus con la tienda: un solo comando cuando la tienda exista.

Escribe los datos de venta en los dos sitios que los usan y comprueba que casan:

- `appcloner/core/plus_config.py`: proveedor, identificadores y enlace de pago.
- `docs/plus.html`: el boton de compra de la pagina publica y su precio.

    py tools/plus_store.py show
    py tools/plus_store.py polar --org <uuid> --benefit <uuid> --checkout <url> [--price 12]
    py tools/plus_store.py gumroad --product <id> --checkout <url> [--price 12]

Antes de escribir nada, pide el enlace de pago y exige que responda: un enlace
mal copiado en una version publicada es un boton de «Comprar» que da error a
quien queria pagar. `--offline` se salta esa comprobacion (solo para pruebas).
"""
from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
PENDING_HREF = "#checkout-pending"
_BUY = re.compile(r'(<a class="buy" href=")([^"]*)(" data-checkout=")([^"]*)(">Get Plus for US\$)(\d+)(</a>)')


def _paths(root: Path) -> tuple[Path, Path]:
    return root / "appcloner" / "core" / "plus_config.py", root / "docs" / "plus.html"


def _set(text: str, name: str, value: str) -> str:
    pattern = re.compile(rf'^({name} = )"[^"\n]*"', re.M)
    if not pattern.search(text):
        raise ValueError(f"plus_config.py no tiene la linea {name} = \"...\"")
    return pattern.sub(lambda m: f'{m.group(1)}"{value}"', text, count=1)


def read(root: Path) -> dict:
    cfg_path, page_path = _paths(root)
    cfg = cfg_path.read_text(encoding="utf-8")
    out = {}
    for name in ("PROVIDER", "CHECKOUT_URL", "POLAR_ORGANIZATION_ID", "POLAR_BENEFIT_ID",
                 "GUMROAD_PRODUCT_ID"):
        m = re.search(rf'^{name} = "([^"\n]*)"', cfg, re.M)
        out[name] = m.group(1) if m else None
    m = _BUY.search(page_path.read_text(encoding="utf-8"))
    out["page_href"] = m.group(2) if m else None
    out["page_price"] = m.group(6) if m else None
    return out


def check_url(url: str, timeout: int = 20) -> str:
    """"" si el enlace responde; si no, el motivo."""
    if not url.startswith("https://"):
        return "el enlace de pago tiene que empezar por https://"
    req = urllib.request.Request(url, headers={"User-Agent": "AppCloner-plus-store"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status >= 400:
                return f"el enlace de pago responde {resp.status}"
    except urllib.error.HTTPError as exc:
        return f"el enlace de pago responde {exc.code}"
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return f"no se pudo abrir el enlace de pago: {exc}"
    return ""


def write(root: Path, provider: str, checkout: str, price: int, org: str = "",
          benefit: str = "", product: str = "") -> None:
    cfg_path, page_path = _paths(root)
    cfg = cfg_path.read_text(encoding="utf-8")
    cfg = _set(cfg, "PROVIDER", provider)
    cfg = _set(cfg, "CHECKOUT_URL", checkout)
    cfg = _set(cfg, "POLAR_ORGANIZATION_ID", org)
    cfg = _set(cfg, "POLAR_BENEFIT_ID", benefit)
    cfg = _set(cfg, "GUMROAD_PRODUCT_ID", product)
    page = page_path.read_text(encoding="utf-8")
    if not _BUY.search(page):
        raise ValueError("docs/plus.html no tiene el boton de compra esperado")
    page = _BUY.sub(lambda m: f"{m.group(1)}{checkout}{m.group(3)}{provider}{m.group(5)}"
                              f"{price}{m.group(7)}", page, count=1)
    # Los dos o ninguno: escribir uno y fallar en el otro deja la app y la
    # pagina vendiendo cosas distintas.
    cfg_path.write_text(cfg, encoding="utf-8", newline="\n")
    page_path.write_text(page, encoding="utf-8", newline="\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Datos de la tienda de AppCloner Plus.")
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[1]),
                    help="carpeta del repositorio (por defecto, este)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="ensena lo que hay configurado")
    p = sub.add_parser("polar", help="tienda en Polar")
    p.add_argument("--org", required=True, help="Organization ID (Settings -> Identifiers)")
    p.add_argument("--benefit", default="", help="ID del beneficio License Keys (opcional)")
    p.add_argument("--checkout", required=True, help="enlace de pago (Checkout Link)")
    p.add_argument("--price", type=int, default=12, help="precio en USD que dice la pagina")
    p.add_argument("--offline", action="store_true", help="no comprobar el enlace")
    g = sub.add_parser("gumroad", help="tienda en Gumroad")
    g.add_argument("--product", required=True, help="product_id del bloque License key")
    g.add_argument("--checkout", required=True, help="enlace del producto")
    g.add_argument("--price", type=int, default=12)
    g.add_argument("--offline", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.root)

    if args.cmd == "show":
        for k, v in read(root).items():
            print(f"{k:22} {v}")
        return 0

    checkout = args.checkout.strip()
    if not 5 <= args.price <= 99:
        print("Error: el precio tiene que estar entre 5 y 99 USD.", file=sys.stderr)
        return 1
    if args.cmd == "polar":
        org, benefit = args.org.strip().lower(), args.benefit.strip().lower()
        if not UUID.match(org) or (benefit and not UUID.match(benefit)):
            print("Error: los identificadores de Polar son UUID (8-4-4-4-12).", file=sys.stderr)
            return 1
        extra = {"org": org, "benefit": benefit}
    else:
        if not args.product.strip():
            print("Error: falta el product_id de Gumroad.", file=sys.stderr)
            return 1
        extra = {"product": args.product.strip()}
    if not args.offline:
        why = check_url(checkout)
        if why:
            print(f"Error: {why}. No se ha cambiado nada.", file=sys.stderr)
            return 1
    write(root, args.cmd, checkout, args.price, **extra)
    print(f"Tienda: {args.cmd} · {checkout} · US${args.price}")
    print("Comprueba con: py -m pytest -q tests/test_plus_page.py tests/test_license_online.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
