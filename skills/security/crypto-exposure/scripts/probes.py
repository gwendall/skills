"""Thin I/O adapters: run read-only commands and return raw facts for rules.py.

Nothing here writes a file, prints a secret or opens a private key: key types come
from `ssh-keygen -l` on public keys and `ssh-add -l`; secret files are only stat()ed.
"""
from __future__ import annotations

import os
import platform
import shutil
import socket
import ssl
import subprocess
import urllib.request
from pathlib import Path

import rules

HOME = Path(os.environ.get("HOME", str(Path.home())))

# Files that hold long-lived credentials, and the host each one is sent to.
SECRET_FILES = [
    (".config/gh/hosts.yml", "GitHub CLI token", "api.github.com"),
    (".git-credentials", "git HTTPS credentials", "github.com"),
    (".netrc", "netrc credentials", ""),
    (".npmrc", "npm token (if it holds _authToken)", "registry.npmjs.org"),
    (".fly/config.yml", "Fly.io token", "api.machines.dev"),
    (".aws/credentials", "AWS keys (SigV4: the secret key itself never crosses the network)", ""),
    (".config/gcloud/credentials.db", "Google Cloud credentials", "oauth2.googleapis.com"),
    (".kube/config", "Kubernetes credentials", ""),
    (".docker/config.json", "Docker registry credentials", ""),
    (".cargo/credentials.toml", "crates.io token", "crates.io"),
    (".pypirc", "PyPI token", "upload.pypi.org"),
    (".config/stripe/config.toml", "Stripe CLI key", "api.stripe.com"),
    (".sentryclirc", "Sentry token", "sentry.io"),
    ("Library/Application Support/com.vercel.cli/auth.json", "Vercel token", "api.vercel.com"),
    (".local/share/com.vercel.cli/auth.json", "Vercel token", "api.vercel.com"),
]

WALLET_DIRS = [
    "Library/Application Support/Bitcoin", ".bitcoin", ".electrum", ".sparrow",
    "Library/Application Support/Ledger Live", ".config/Ledger Live",
    "Library/Application Support/Exodus", ".config/Exodus",
    "Library/Application Support/@trezor/suite-desktop",
]

OPENSSL_CANDIDATES = [
    "openssl", "/opt/homebrew/bin/openssl", "/opt/homebrew/opt/openssl@3/bin/openssl",
    "/usr/local/opt/openssl@3/bin/openssl", "/usr/local/bin/openssl", "/usr/bin/openssl",
]


# Run from / so project pins (go.mod toolchain, .nvmrc, volta) never trigger a download.
SAFE_ENV = {**os.environ, "GOTOOLCHAIN": "local"}


def run(cmd: list, timeout: int = 15, stdin_text: str = None) -> tuple:
    """(returncode, stdout, stderr); never raises, never waits on a terminal."""
    try:
        p = subprocess.run(cmd, input=stdin_text, stdin=None if stdin_text is not None else subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=timeout, cwd="/", env=SAFE_ENV)
        return p.returncode, p.stdout, p.stderr
    except (OSError, subprocess.TimeoutExpired) as e:
        return 127, "", str(e)


def ssh_version() -> str:
    rc, out, err = run(["ssh", "-V"])
    return (err or out).strip()


def ssh_effective(host: str) -> dict:
    rc, out, _ = run(["ssh", "-G", host])
    conf = {}
    for line in out.splitlines():
        k, _, v = line.partition(" ")
        conf[k.lower()] = v  # OpenSSH 10.4+ prints mixed-case keywords
    return conf


def ssh_supported_kex() -> list:
    _, out, _ = run(["ssh", "-Q", "kex"])
    return out.split()


def tailscale_version() -> str:
    if not shutil.which("tailscale"):
        return ""
    _, out, _ = run(["tailscale", "version"], timeout=5)
    return out.splitlines()[0].strip() if out.strip() else ""


def read_small(path: str) -> str:
    p = Path(path)
    try:
        return p.read_text(errors="replace")[:20000] if p.is_file() else ""
    except OSError:
        return ""


def parse_keygen_lines(text: str) -> list:
    """`ssh-keygen -l` / `ssh-add -l` lines -> [(bits, comment, type)]."""
    keys = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].isdigit() and parts[-1].startswith("("):
            keys.append((int(parts[0]), " ".join(parts[2:-1]), parts[-1].strip("()")))
    return keys


def ssh_dir_keys(ssh_dir: Path) -> tuple:
    """Public keys in ~/.ssh by type, and private key files that have no .pub next to them."""
    found, orphans = [], []
    if not ssh_dir.is_dir():
        return found, orphans
    for p in sorted(ssh_dir.iterdir()):
        if p.suffix == ".pub" or p.name == "authorized_keys":
            _, out, _ = run(["ssh-keygen", "-lf", str(p)])
            label = p.name if p.name != "authorized_keys" else "authorized_keys (who can log in here)"
            found += [(label, t, bits) for bits, _, t in parse_keygen_lines(out)]
        elif p.is_file() and not p.name.startswith(("known_hosts", "config", ".")):
            head = read_small_head(p)
            if "PRIVATE KEY" in head and not p.with_name(p.name + ".pub").exists():
                orphans.append(p.name)
    return found, orphans


def read_small_head(p: Path) -> str:
    """First line only, to recognise a private key file without reading the key."""
    try:
        with p.open("r", errors="replace") as f:
            return f.readline(80)
    except OSError:
        return ""


def agent_keys() -> list:
    rc, out, _ = run(["ssh-add", "-l"])
    return [(f"agent: {c}", t, bits) for bits, c, t in parse_keygen_lines(out)] if rc == 0 else []


def git_signing() -> tuple:
    _, fmt, _ = run(["git", "config", "--global", "--get", "gpg.format"])
    _, key, _ = run(["git", "config", "--global", "--get", "user.signingkey"])
    return fmt.strip(), key.strip()


def gpg_secret_keys() -> str:
    """Only where GnuPG is already set up, and without starting gpg-agent or keyboxd."""
    home = os.environ.get("GNUPGHOME") or str(HOME / ".gnupg")
    if not shutil.which("gpg") or not os.path.isdir(home):
        return ""
    _, out, _ = run(["gpg", "--batch", "--no-autostart", "--list-secret-keys", "--with-colons"])
    return out


def openssl_version(binary: str) -> str:
    _, out, _ = run([binary, "version"], timeout=5)
    return out.strip()


def find_openssl() -> list:
    seen, found = set(), []
    for c in OPENSSL_CANDIDATES:
        path = shutil.which(c) or (c if os.path.isfile(c) else None)
        if path and os.path.realpath(path) not in seen:
            seen.add(os.path.realpath(path))
            found.append((path, " ".join(openssl_version(path).split()[:2])))
    return found


def pq_openssl() -> str:
    for path, version in find_openssl():
        if rules.tls_lib_finding("", version).level == "OK":
            return path
    return ""


def tls_libs() -> list:
    libs = [(f"openssl ({p})", v) for p, v in find_openssl()]
    libs.append(("python ssl", ssl.OPENSSL_VERSION))
    if shutil.which("node"):
        _, out, _ = run(["node", "-p", "process.versions.openssl"], timeout=10)
        if out.strip():
            libs.append(("node", "OpenSSL " + out.strip()))
    if shutil.which("curl"):
        _, out, _ = run(["curl", "-V"], timeout=5)
        first = out.splitlines()[0] if out else ""
        for token in first.split():
            if token.startswith(("OpenSSL/", "LibreSSL/", "BoringSSL", "SecureTransport", "GnuTLS/")):
                libs.append(("curl", token.replace("/", " ")))
                break
    return libs


def go_version() -> str:
    """Read GOROOT/VERSION next to the go binary instead of running go (which may download)."""
    go = shutil.which("go")
    if not go:
        return ""
    root = Path(os.path.realpath(go)).parent.parent
    first = read_small(str(root / "VERSION")).splitlines()
    return first[0].strip() if first else "go (version not read: shim or custom layout)"


def tls_pq(host: str, openssl: str, port: int = 443):
    """True: the server negotiated X25519MLKEM768. False: it is reachable but refused it.
    None: no TLS connection at all (offline, proxy, DNS), which says nothing about the server."""
    base = [openssl, "s_client", "-connect", f"{host}:{port}", "-servername", host]
    rc, out, _ = run(base + ["-tls1_3", "-groups", "X25519MLKEM768"], timeout=15)
    if "Negotiated TLS1.3 group: X25519MLKEM768" in out:
        return True
    rc, out, _ = run(base, timeout=15)
    return False if "BEGIN CERTIFICATE" in out or "Server certificate" in out else None


def tls_chain(host: str, openssl: str, port: int = 443) -> list:
    _, out, _ = run([openssl, "s_client", "-connect", f"{host}:{port}", "-servername", host, "-showcerts"],
                    timeout=15)
    chain = []
    for pem in rules.split_pems(out):
        _, text, _ = run([openssl, "x509", "-noout", "-text"], stdin_text=pem, timeout=5)
        _, subj, _ = run([openssl, "x509", "-noout", "-subject", "-nameopt", "RFC2253"], stdin_text=pem, timeout=5)
        cn = subj.split("CN=", 1)[1].split(",")[0].strip() if "CN=" in subj else subj.strip()
        alg, size = rules.parse_x509_text(text)
        chain.append((cn, alg, size))
    return chain


def ssh_probe(host: str, kex: str = "") -> str:
    """Connect without authenticating: the key exchange happens before any credential."""
    cmd = ["ssh", "-v", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", "-o", "ControlPath=none",
           "-o", "UserKnownHostsFile=/dev/null", "-o", "StrictHostKeyChecking=no",
           "-o", "PubkeyAuthentication=no", "-o", "PasswordAuthentication=no",
           "-o", "KbdInteractiveAuthentication=no", "-o", "GSSAPIAuthentication=no",
           "-o", "ProxyJump=none", "-o", "ProxyCommand=none", "-o", "RemoteCommand=none",
           "-o", "RequestTTY=no", "-o", "PermitLocalCommand=no"]
    if kex:
        cmd += ["-o", f"KexAlgorithms={kex}"]
    _, out, err = run(cmd + [host, "true"], timeout=20)
    return out + err


def github_keys(user: str) -> list:
    req = urllib.request.Request(f"https://github.com/{user}.keys", headers={"User-Agent": "crypto-exposure"})
    with urllib.request.urlopen(req, timeout=10) as r:
        lines = [l for l in r.read().decode().splitlines() if l.strip()]
    keys = []
    for i, line in enumerate(lines, 1):
        _, out, _ = run(["ssh-keygen", "-lf", "-"], stdin_text=line + "\n", timeout=5)
        parsed = parse_keygen_lines(out)
        bits, _, t = parsed[0] if parsed else (0, "", line.split()[0])
        keys.append((f"key {i}", t, bits))
    return keys


def secret_files() -> list:
    return [(rel, what, host) for rel, what, host in SECRET_FILES if (HOME / rel).exists()]


def wallets() -> list:
    return [rel for rel in WALLET_DIRS if (HOME / rel).exists()]


def sshd_listening() -> bool:
    """An ssh server runs here: Remote Login on macOS, an sshd process, or port 22 open locally."""
    if platform.system() == "Darwin" and run(["launchctl", "print", "system/com.openssh.sshd"], timeout=5)[0] == 0:
        return True
    if shutil.which("pgrep") and run(["pgrep", "-x", "sshd"], timeout=5)[0] == 0:
        return True
    for addr in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((addr, 22), timeout=1):
                return True
        except OSError:
            pass
    return False
