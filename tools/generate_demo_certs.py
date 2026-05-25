"""
tools/generate_demo_certs.py
----------------------------
Generate ephemeral self-signed demo certificates for the TLS demo profile.

Outputs three files into <repo-root>/certs/generated/:
  ca.crt        - Self-signed CA certificate (demo use only)
  server.crt    - Server certificate signed by the demo CA
  server.key    - Server private key (NEVER commit this file)

These certs are valid for 365 days and suitable only for local demo / CI use.
They are NOT suitable for any production or internet-facing deployment.

Usage:
    uv run python tools/generate_demo_certs.py [--out-dir PATH]

The default output directory is <repo-root>/certs/generated/.
certs/generated/ and certs/*.key are listed in .gitignore.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "certs" / "generated"


def _require_openssl() -> str:
    """Return the path to the openssl binary, or raise SystemExit."""
    openssl = shutil.which("openssl")
    if not openssl:
        raise SystemExit(
            "openssl not found on PATH.  Install OpenSSL and retry, or generate "
            "certs manually and place them in certs/generated/."
        )
    return openssl


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd)
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        raise SystemExit(f"Command failed (exit {result.returncode}): {' '.join(cmd)}")


def generate_demo_certs(out_dir: Path) -> None:
    openssl = _require_openssl()
    out_dir.mkdir(parents=True, exist_ok=True)

    ca_key = out_dir / "ca.key"
    ca_crt = out_dir / "ca.crt"
    server_key = out_dir / "server.key"
    server_csr = out_dir / "server.csr"
    server_crt = out_dir / "server.crt"

    with tempfile.TemporaryDirectory() as tmp:
        ext_file = Path(tmp) / "server_ext.cnf"
        ext_file.write_text(
            "[req]\n"
            "distinguished_name = req_distinguished_name\n"
            "req_extensions = v3_req\n"
            "prompt = no\n"
            "[req_distinguished_name]\n"
            "CN = EDA Demo Server\n"
            "[v3_req]\n"
            "subjectAltName = @alt_names\n"
            "[alt_names]\n"
            "DNS.1 = localhost\n"
            "IP.1 = 127.0.0.1\n",
            encoding="utf-8",
        )
        san_ext_file = Path(tmp) / "san_ext.cnf"
        san_ext_file.write_text(
            "subjectAltName = DNS:localhost,IP:127.0.0.1\n",
            encoding="utf-8",
        )

        # 1. Generate CA private key
        print("Generating CA private key...")
        _run([openssl, "genrsa", "-out", str(ca_key), "2048"])

        # 2. Generate self-signed CA certificate
        print("Generating self-signed CA certificate...")
        _run([
            openssl, "req", "-new", "-x509",
            "-key", str(ca_key),
            "-out", str(ca_crt),
            "-days", "365",
            "-subj", "/CN=EDA Demo CA/O=Demo/C=US",
        ])

        # 3. Generate server private key
        print("Generating server private key...")
        _run([openssl, "genrsa", "-out", str(server_key), "2048"])

        # 4. Generate server CSR
        print("Generating server CSR...")
        _run([
            openssl, "req", "-new",
            "-key", str(server_key),
            "-out", str(server_csr),
            "-config", str(ext_file),
        ])

        # 5. Sign server certificate with CA
        print("Signing server certificate with CA...")
        _run([
            openssl, "x509", "-req",
            "-in", str(server_csr),
            "-CA", str(ca_crt),
            "-CAkey", str(ca_key),
            "-CAcreateserial",
            "-out", str(server_crt),
            "-days", "365",
            "-extfile", str(san_ext_file),
        ])

        # Remove the CA key and CSR — only the CA cert + server cert + server key are needed
        ca_key.unlink(missing_ok=True)
        server_csr.unlink(missing_ok=True)
        # Remove the CA serial sidecar if created
        ca_srl = out_dir / "ca.srl"
        ca_srl.unlink(missing_ok=True)

    print(f"\nDemo certs written to: {out_dir}")
    print(f"  CA cert:     {ca_crt.relative_to(ROOT)}")
    print(f"  Server cert: {server_crt.relative_to(ROOT)}")
    print(f"  Server key:  {server_key.relative_to(ROOT)}")
    print("\nWARNING: These are DEMO-ONLY ephemeral certificates.")
    print("         DO NOT use them in any production or internet-facing deployment.")
    print("         certs/generated/ and certs/*.key are listed in .gitignore.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Output directory (default: {DEFAULT_OUT.relative_to(ROOT)})",
    )
    args = parser.parse_args()
    generate_demo_certs(args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
