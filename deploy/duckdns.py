import os
import re
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

SUBDOMAIN = os.environ.get("DUCKDNS_SUBDOMAIN", "")
TOKEN_FILE = Path("/run/secrets/duckdns_token")
INTERVAL_SECONDS = 300


def update_ipv4(subdomain, token):
    query = urlencode({"domains": subdomain, "token": token, "ip": ""})
    with urlopen("https://www.duckdns.org/update?" + query, timeout=15) as response:
        return response.read(32).strip() == b"OK"


def main():
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", SUBDOMAIN):
        raise SystemExit("DuckDNS: informe somente o prefixo do subdomínio, em minúsculas.")

    while True:
        try:
            token = TOKEN_FILE.read_text(encoding="utf-8-sig").strip()
            if not token:
                print("DuckDNS: arquivo de token vazio.")
            elif update_ipv4(SUBDOMAIN, token):
                print(f"DuckDNS: IPv4 confirmado para {SUBDOMAIN}.duckdns.org.")
            else:
                print("DuckDNS: atualização recusada. Confira o subdomínio e o token.")
        except OSError as error:
            print(f"DuckDNS: falha temporária ({type(error).__name__}).")

        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
