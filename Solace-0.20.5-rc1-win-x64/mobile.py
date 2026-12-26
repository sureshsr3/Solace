"""Start one short-lived, explicitly paired HTTPS listener."""
import argparse
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
import secrets
import socket
import sys
from tempfile import TemporaryDirectory
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
import qrcode
import uvicorn

import api
import configuration
import auth
import security_audit as audit

NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))


def private_ip(value):
    ip = IPv4Address(value)
    if not any(ip in network for network in NETWORKS):
        raise ValueError("Use a private LAN IPv4 address")
    return str(ip)


def certificate(host, folder, password):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, host)])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(minutes=6))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(IPv4Address(host))]), False)
            .sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (folder / "cert.pem").write_bytes(cert.public_bytes(pem))
    (folder / "key.pem").write_bytes(key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.BestAvailableEncryption(password.encode())))
    return cert.fingerprint(hashes.SHA256()).hex()


class MobileServer(uvicorn.Server):
    async def on_tick(self, counter):
        return time.monotonic() >= self.deadline or await super().on_tick(counter)


def prepare(identity, options, port):
    deadline = time.monotonic() + 300
    app = api.create_app(identity, secrets.token_urlsafe(32), mobile=options)
    grant = app.state.grant
    del app.state.grant
    password = secrets.token_urlsafe(32)
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        pin = certificate(options.host, folder, password)
        config = uvicorn.Config(app, host=options.host, port=port, access_log=False,
                                proxy_headers=False, ws="none", timeout_graceful_shutdown=3,
                                ssl_certfile=str(folder / "cert.pem"), ssl_keyfile=str(folder / "key.pem"),
                                ssl_keyfile_password=password)
        config.load()
    server = MobileServer(config)
    server.deadline = deadline
    return server, f"{options.host}:{port}:{pin}:{grant.token}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True, type=private_ip)
    parser.add_argument("--peer", required=True, type=private_ip)
    parser.add_argument("--context", choices=["memory", "documents"], action="append", default=[])
    options = parser.parse_args()
    if options.host == options.peer or not sys.stdout.isatty():
        parser.error("Use distinct laptop and phone addresses in a private terminal")
    options.scopes = sorted({"time", "chat", *options.context})
    audit.start()
    identity = auth.authenticate()
    with socket.socket() as listener:
        listener.bind((options.host, 8443))
        server, code = prepare(identity, options, 8443)
        print("Private pairing code for", options.peer, "valid for five minutes", options.scopes)
        print(code)
        qr = qrcode.QRCode()
        qr.add_data(code)
        qr.print_ascii(invert=True)
        server.run(sockets=[listener])


if __name__ == "__main__":
    configuration.preflight()
    main()
