"""Standalone phone client. Requires only Python 3 standard library."""
import getpass
import hashlib
import hmac
import http.client
from ipaddress import IPv4Address
import json
import ssl
import warnings


def query(code, question, mode="local"):
    host, port, pin, token = code.strip().split(":")
    # Trust only the exact certificate scanned on the laptop.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(str(IPv4Address(host)), int(port), context=context, timeout=125)
    try:
        conn.connect()
        actual = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if not hmac.compare_digest(pin, actual):
            raise ssl.SSLError("Laptop certificate mismatch")
        conn.auto_open = False
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
        if question == "/time":
            conn.request("GET", "/api/v1/time", headers=headers)
        else:
            body = json.dumps({"question": question, "mode": mode})
            conn.request("POST", "/api/v1/chat", body, headers)
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Request refused (HTTP {response.status})")
        data = json.load(response)
        return data.get("answer", data.get("time"))
    finally:
        conn.close()


if __name__ == "__main__":
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        pairing = getpass.getpass("Private pairing code: ")
    while True:
        line = input("Question (/time, /memory ..., /documents ..., /quit): ").strip()
        if line == "/quit":
            break
        mode = "local"
        if line.startswith(("/memory ", "/documents ")):
            mode, line = line[1:].split(" ", 1)
        try:
            answer = query(pairing, line, mode)
            print("".join(c for c in answer if c.isprintable() or c == "\n"))
        except ssl.SSLError:
            raise SystemExit("TLS verification failed. Stop and check the laptop pairing code.") from None
        except RuntimeError as error:
            print(error)
        except (OSError, ValueError, http.client.HTTPException) as error:
            print("Connection or request failed.", type(error).__name__)
