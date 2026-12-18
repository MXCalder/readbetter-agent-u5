"""python -m readbetter.web  →  http://127.0.0.1:8000

HOST (por defecto 127.0.0.1) y READBETTER_PORT (por defecto 8000) se leen del entorno."""
import os

import uvicorn

from ..config import get_model
from .app import create_app

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def main() -> None:
    host = os.getenv("HOST", "127.0.0.1").strip() or "127.0.0.1"
    port = int(os.getenv("READBETTER_PORT", "8000"))
    shown = f"[{host}]" if ":" in host else host
    print(f"ReadBetter · interfaz gráfica en http://{shown}:{port}  (Ctrl-C para salir)")
    if host not in LOOPBACK:
        # Fuera de 127.0.0.1 la app queda visible para otros equipos de la red y no tiene autenticación.
        print(f"[aviso] HOST={host}: la interfaz queda expuesta a la red y no pide contraseña. Úsalo solo en una red de confianza.")
    try:
        app = create_app(model=get_model())  # falla aquí, con mensaje claro, si falta la llave
    except Exception as exc:
        raise SystemExit(f"[error] {exc}") from None
    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    main()
