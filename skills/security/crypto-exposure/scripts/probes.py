"""Thin I/O adapters: run read-only commands and return raw facts for rules.py.

Nothing here writes a file, prints a secret or reads private key bodies: key types
come from `ssh-keygen -l` on public keys and `ssh-add -l`; orphan private-key detection
checks at most the 80-byte PEM header line of extensionless files with no .pub sibling;
secret files are only stat()ed.
"""
from __future__ import annotations

import glob
import ipaddress
import os
import platform
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path

import rules

HOME = Path(os.environ.get("HOME", str(Path.home())))

# Files that hold long-lived credentials, and the host each one is sent to.
SECRET_FILES = [
    (".config/gh/hosts.yml", "GitHub CLI token (or Keychain reference)", "api.github.com"),
    (".git-credentials", "git HTTPS credentials", "github.com"),
    (".netrc", "netrc credentials", ""),
    (".npmrc", "npm token (if it holds _authToken)", "registry.npmjs.org"),
    (".fly/config.yml", "Fly.io token", "api.machines.dev"),
    (".aws/credentials", "AWS keys (SigV4: secret key never crosses the wire; STS tokens do)", ""),
    (".config/gcloud/credentials.db", "Google Cloud credentials", "oauth2.googleapis.com"),
    (".azure/msal_token_cache.json", "Azure CLI token cache", "management.azure.com"),
    (".kube/config", "Kubernetes credentials", ""),
    (".docker/config.json", "Docker registry credentials", ""),
    (".cargo/credentials.toml", "crates.io token", "crates.io"),
    (".pypirc", "PyPI token", "upload.pypi.org"),
    (".gem/credentials", "RubyGems token", "rubygems.org"),
    (".config/stripe/config.toml", "Stripe CLI key", "api.stripe.com"),
    (".sentryclirc", "Sentry token", "sentry.io"),
    ("Library/Application Support/com.vercel.cli/auth.json", "Vercel token", "api.vercel.com"),
    (".local/share/com.vercel.cli/auth.json", "Vercel token", "api.vercel.com"),
    (".claude/.credentials.json", "Claude Code credentials", "api.anthropic.com"),
    (".codex/auth.json", "Codex CLI credentials", "api.openai.com"),
    (".config/supabase/access-token", "Supabase CLI token", "api.supabase.com"),
    (".wrangler/config/default.toml", "Cloudflare Wrangler token", "api.cloudflare.com"),
    ("Library/Preferences/.wrangler/config/default.toml", "Cloudflare Wrangler token", "api.cloudflare.com"),
    (".config/doctl/config.yaml", "DigitalOcean CLI token", "api.digitalocean.com"),
    (".config/hcloud/cli.toml", "Hetzner Cloud CLI token", "api.hetzner.cloud"),
    (".config/glab-cli/config.yml", "GitLab CLI token", "gitlab.com"),
    (".terraform.d/credentials.tfrc.json", "Terraform Cloud token", "app.terraform.io"),
    (".expo/state.json", "Expo / EAS session token", "api.expo.dev"),
    (".config/railway/config.json", "Railway CLI token", "backboard.railway.com"),
    (".vault-token", "HashiCorp Vault token", ""),
    (".pgpass", "PostgreSQL passwords", ""),
    (".my.cnf", "MySQL credentials", ""),
]

WALLET_DIRS = [
    "Library/Application Support/Bitcoin", ".bitcoin", ".electrum", ".sparrow",
    "Library/Application Support/Ledger Live", ".config/Ledger Live",
    "Library/Application Support/Exodus", ".config/Exodus",
    "Library/Application Support/@trezor/suite-desktop",
    ".config/solana/id.json", ".foundry/keystores",
    ".ethereum/keystore", "Library/Ethereum/keystore",
    ".walletwasabi", "Library/Application Support/Frame", "Monero",
]

OPENSSL_CANDIDATES = [
    "openssl", "/opt/homebrew/bin/openssl", "/opt/homebrew/opt/openssl@3/bin/openssl",
    "/usr/local/opt/openssl@3/bin/openssl", "/usr/local/bin/openssl", "/usr/bin/openssl",
]

SCAN_SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "vendor", "dist", "build", ".next",
    "target", "__pycache__", ".venv", "venv", ".tox", ".mypy_cache", ".pytest_cache",
}
SCAN_SKIP_EXTS = {
    ".lock", ".env", ".pem", ".key", ".p8", ".p12", ".pfx", ".jks", ".ppk",
    ".asc", ".gpg", ".kdbx", ".keystore", ".crt", ".cer", ".der",
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".svg", ".pdf", ".zip",
    ".gz", ".tar", ".zst", ".woff", ".woff2", ".ttf", ".otf", ".mp4", ".mov",
    ".pyc", ".pyo", ".so", ".dylib", ".dll", ".exe", ".wasm", ".bin",
}
SCAN_SKIP_NAMES = {
    "id_ed25519", "id_ed25519_sk", "id_ecdsa", "id_ecdsa_sk",
    "id_rsa", "id_dsa", "id_mldsa44_ed25519",
}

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


def _split_include_patterns(val: str) -> list:
    try:
        return shlex.split(val)
    except ValueError:
        return [tok.strip("\"'") for tok in val.split() if tok.strip("\"'")]


def read_ssh_config_tree(root_file: Path = None, max_depth: int = 5, max_files: int = 50,
                         max_bytes: int = 512_000) -> str:
    """Read an ssh_config file and splice Include globs inline (bounded, cycle-safe, quoted paths supported)
    with Host-scope sentinels so Host blocks never leak across file boundaries."""
    start = root_file if root_file is not None else (HOME / ".ssh" / "config")
    base_dir = start.parent
    seen = set()
    out_lines = []

    def visit(path: Path, depth: int) -> None:
        if depth > max_depth or len(seen) >= max_files or not path.is_file():
            return
        real = os.path.realpath(str(path))
        if real in seen:
            return
        seen.add(real)
        text = read_small(str(path), limit=max_bytes)
        if not text:
            return
        for raw in text.splitlines():
            stripped = raw.strip()
            if stripped and not stripped.startswith("#"):
                kw, val = rules._split_ssh_directive(stripped)
                if kw == "include":
                    for pattern in _split_include_patterns(val):
                        p_exp = os.path.expanduser(pattern)
                        if not os.path.isabs(p_exp):
                            p_exp = str(base_dir / p_exp)
                        for match in sorted(glob.glob(p_exp)):
                            out_lines.append("\x00INC_PUSH")
                            visit(Path(match), depth + 1)
                            out_lines.append("\x00INC_POP")
                    continue
            out_lines.append(raw)

    visit(start, 0)
    return "\n".join(out_lines)


def ssh_config_text() -> str:
    """Combined user (~/.ssh/config) and system (/etc/ssh/ssh_config) config trees with file-boundary resets."""
    user_tree = read_ssh_config_tree(HOME / ".ssh" / "config")
    sys_tree = read_ssh_config_tree(Path("/etc/ssh/ssh_config"))
    if user_tree and sys_tree:
        return user_tree + "\n\x00FILE_RESET\n" + sys_tree
    return user_tree or sys_tree


def ssh_effective(host: str) -> dict:
    rc, out, _ = run(["ssh", "-G", "--", host])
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


def age_versions() -> list:
    found = []
    for tool in ("age", "rage"):
        if shutil.which(tool):
            _, out, err = run([tool, "--version"], timeout=5)
            line = (out or err).splitlines()
            if line:
                found.append((tool, line[0].strip()))
    return found


def read_small(path: str, limit: int = 20000) -> str:
    p = Path(path)
    try:
        return p.read_text(errors="replace")[:limit] if p.is_file() else ""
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
    """Public keys in ~/.ssh by type, SSH cert Signing CAs, and orphan private keys without .pub."""
    found, orphans, cert_cas = [], [], []
    if not ssh_dir.is_dir():
        return found, orphans, cert_cas
    for p in sorted(ssh_dir.iterdir()):
        if not p.is_file():
            continue
        if p.suffix == ".pub" or p.name in ("authorized_keys", "authorized_keys2"):
            _, out, _ = run(["ssh-keygen", "-lf", str(p)])
            entries = parse_keygen_lines(out)
            cert_lines = None
            cert_idx = 0
            for bits, comment, t in entries:
                if p.name in ("authorized_keys", "authorized_keys2"):
                    tag = comment if comment and comment not in ("no comment", p.name) else "who can log in here"
                    label = f"{p.name} ({tag})"
                else:
                    label = p.name
                found.append((label, t, bits))
                if "-CERT" in t.upper() or p.name.endswith("-cert.pub"):
                    if cert_lines is None:
                        raw_lines = read_small(str(p), limit=512_000).splitlines()
                        cert_lines = [ln for ln in raw_lines if rules._extract_cert_key_blob(ln)]
                    ca_type, ca_bits = ("", 0)
                    if cert_idx < len(cert_lines):
                        ca_type, ca_bits = rules.parse_ssh_cert_ca_from_pub(cert_lines[cert_idx])
                        cert_idx += 1
                    if not ca_type and p.name.endswith("-cert.pub"):
                        _, cert_out, _ = run(["ssh-keygen", "-Lf", str(p)], timeout=5)
                        ca_type, ca_bits = rules.parse_ssh_cert_ca(cert_out)
                    cert_cas.append((label, ca_type, ca_bits))
        elif not p.name.startswith(("known_hosts", "config", ".")):
            if p.with_name(p.name + ".pub").exists():
                continue  # Never even open private keys that have a .pub sibling
            if "PRIVATE KEY" in read_small_head(p):
                orphans.append(p.name)
    return found, orphans, cert_cas


def read_small_head(p: Path) -> str:
    """First line only (at most 80 bytes), to recognise an orphan private key without reading the key body."""
    try:
        with p.open("r", errors="replace") as f:
            return f.readline(80)
    except OSError:
        return ""


def agent_keys() -> list:
    rc, out, _ = run(["ssh-add", "-l"])
    return [(f"agent: {c}", t, bits) for bits, c, t in parse_keygen_lines(out)] if rc == 0 else []


def git_signing() -> tuple:
    """Returns (format, signingkey, parsed_ssh_key_or_None)."""
    _, fmt, _ = run(["git", "config", "--global", "--get", "gpg.format"])
    _, key, _ = run(["git", "config", "--global", "--get", "user.signingkey"])
    fmt, key = fmt.strip(), key.strip()
    parsed_ssh = None
    if fmt == "ssh" and key:
        inline = key[5:].strip() if key.startswith("key::") else (
            key if key.startswith(("ssh-", "ecdsa-", "sk-")) else ""
        )
        if inline:
            _, out, _ = run(["ssh-keygen", "-lf", "-"], stdin_text=inline + "\n", timeout=5)
            parsed = parse_keygen_lines(out)
            if parsed:
                parsed_ssh = (parsed[0][2], parsed[0][0])
        else:
            p = Path(os.path.expanduser(key))
            pub = p if p.suffix == ".pub" else p.with_name(p.name + ".pub")
            if pub.is_file():
                _, out, _ = run(["ssh-keygen", "-lf", str(pub)], timeout=5)
                parsed = parse_keygen_lines(out)
                if parsed:
                    parsed_ssh = (parsed[0][2], parsed[0][0])
    return fmt, key, parsed_ssh


def gpg_secret_keys() -> tuple:
    """Return (parsed_keys, agent_warning). Works even when gpg-agent is not running by
    cross-referencing public keygrips with filenames in private-keys-v1.d (never opens key files)."""
    home = Path(os.environ.get("GNUPGHOME") or str(HOME / ".gnupg"))
    if not shutil.which("gpg") or not home.is_dir():
        return [], ""
    _, out, err = run(["gpg", "--batch", "--no-autostart", "--list-secret-keys", "--with-colons"])
    parsed = rules.parse_gpg_colons(out)
    if parsed:
        return parsed, ""
    priv_dir = home / "private-keys-v1.d"
    keygrips = set()
    if priv_dir.is_dir():
        try:
            keygrips = {p.stem.upper() for p in priv_dir.iterdir() if p.suffix == ".key"}
        except OSError:
            pass
    if keygrips:
        _, pub_out, _ = run(["gpg", "--batch", "--no-autostart", "--list-keys", "--with-colons", "--with-keygrip"])
        fallback = rules.parse_gpg_public_for_keygrips(pub_out, keygrips)
        if fallback:
            return fallback, ""
        return [], f"gpg private keys exist in {priv_dir} ({len(keygrips)} files) but gpg-agent is not running"
    if "no gpg-agent" in (err or "").lower():
        return [], "gpg-agent is not running: run 'gpg --list-secret-keys' to audit GnuPG secret keys"
    return [], ""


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
    libs.append((f"python ssl ({sys.executable})", ssl.OPENSSL_VERSION))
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
    """Read GOROOT/VERSION next to the go binary first; fall back to `go version` with GOTOOLCHAIN=local."""
    go = shutil.which("go")
    if not go:
        return ""
    root = Path(os.path.realpath(go)).parent.parent
    first = read_small(str(root / "VERSION")).splitlines()
    if first:
        return first[0].strip()
    rc, out, _ = run([go, "version"], timeout=5)
    return out.strip() if rc == 0 and out.strip() else "go (version not read)"


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _s_client_base(openssl: str, host: str, port: int) -> list:
    connect = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    cmd = [openssl, "s_client", "-connect", connect]
    if not _is_ip_literal(host):
        cmd += ["-servername", host]
    return cmd


def tls_pq_group(host: str, openssl: str, port: int = 443):
    """Return the negotiated PQ TLS 1.3 group name (e.g. 'X25519MLKEM768', 'SecP384r1MLKEM1024'),
    '' when the server is reachable over TLS but refused all ML-KEM groups,
    or None when no TLS connection succeeded (offline, proxy, DNS)."""
    base = _s_client_base(openssl, host, port)
    groups = ":".join(rules.PQ_TLS_GROUPS)
    rc, out, _ = run(base + ["-tls1_3", "-groups", groups], timeout=15)
    negotiated = rules.parse_negotiated_tls_group(out)
    if negotiated and "MLKEM" in negotiated.upper():
        return negotiated
    rc, out, _ = run(base, timeout=15)
    return "" if ("BEGIN CERTIFICATE" in out or "Server certificate" in out) else None


def tls_pq(host: str, openssl: str, port: int = 443):
    """True: the server negotiated an ML-KEM TLS 1.3 group. False: reachable but classical. None: unreachable."""
    g = tls_pq_group(host, openssl, port)
    return None if g is None else bool(g)


def tls_chain(host: str, openssl: str, port: int = 443) -> list:
    _, out, _ = run(_s_client_base(openssl, host, port) + ["-showcerts"], timeout=15)
    chain = []
    for pem in rules.split_pems(out):
        _, text, _ = run([openssl, "x509", "-noout", "-text"], stdin_text=pem, timeout=5)
        _, subj, _ = run([openssl, "x509", "-noout", "-subject", "-nameopt", "RFC2253"], stdin_text=pem, timeout=5)
        cn = rules.parse_x509_cn(subj)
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
    ver = rules.parse_openssh_version(ssh_version())
    if ver is not None and ver >= (8, 5):
        cmd += ["-o", "KnownHostsCommand=none"]
    if kex:
        cmd += ["-o", f"KexAlgorithms={kex}"]
    _, out, err = run(cmd + ["--", host, "true"], timeout=20)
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


def _sshd_binary() -> str:
    return shutil.which("sshd") or ("/usr/sbin/sshd" if os.path.isfile("/usr/sbin/sshd") else "")


def _sshd_effective_lines() -> list:
    binary = _sshd_binary()
    if not binary:
        return []
    rc, out, _ = run([binary, "-G"], timeout=5)
    return out.splitlines() if rc == 0 else []


def sshd_effective_kex() -> list:
    """Read sshd's effective KexAlgorithms via `sshd -G` (no root needed on OpenSSH 9.3+)."""
    for line in _sshd_effective_lines():
        k, _, v = line.partition(" ")
        if k.lower() == "kexalgorithms":
            return [x for x in v.strip().split(",") if x]
    return []


def sshd_host_keys() -> list:
    """Inspect active host keys from `sshd -G` `hostkey` lines (falling back to /etc/ssh/ssh_host_*_key.pub)."""
    pub_paths = []
    for line in _sshd_effective_lines():
        k, _, v = line.partition(" ")
        if k.lower() == "hostkey" and v.strip():
            pub = Path(v.strip() + ".pub")
            if pub.is_file() and pub not in pub_paths:
                pub_paths.append(pub)
    if not pub_paths:
        ssh_etc = Path("/etc/ssh")
        if ssh_etc.is_dir():
            pub_paths = [p for p in sorted(ssh_etc.glob("ssh_host_*_key.pub")) if p.is_file()]
    found = []
    for p in pub_paths:
        _, out, _ = run(["ssh-keygen", "-lf", str(p)], timeout=5)
        for bits, _, t in parse_keygen_lines(out):
            found.append((p.name, t, bits))
    return found


def sshd_listening() -> bool:
    """An ssh server runs here: Remote Login on macOS, systemd ssh socket/service, sshd process, or port 22."""
    if platform.system() == "Darwin" and run(["launchctl", "print", "system/com.openssh.sshd"], timeout=5)[0] == 0:
        return True
    if platform.system() == "Linux" and shutil.which("systemctl"):
        for unit in ("ssh.socket", "ssh.service", "sshd.service"):
            if run(["systemctl", "is-active", "--quiet", unit], timeout=5)[0] == 0:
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


def scan_project(root: Path, max_file_bytes: int = 512_000, max_hits: int = 200) -> tuple:
    """Walk a project directory and return (hits, truncated) where each hit is
    (relpath, lineno, category, matched_token). Never reads .env/key/secret files and never returns full lines."""
    hits = []
    truncated = False
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SCAN_SKIP_DIRS)
        for fname in sorted(filenames):
            low = fname.lower()
            if (low.startswith((".env", "secrets", "secret.", "secret_", "secret-"))
                    or ".env." in low
                    or low in SCAN_SKIP_NAMES
                    or low.endswith(".min.js")
                    or Path(low).suffix in SCAN_SKIP_EXTS):
                continue
            p = Path(dirpath) / fname
            try:
                if p.is_symlink() or not p.is_file() or p.stat().st_size > max_file_bytes:
                    continue
                raw = p.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw[:4096]:
                continue  # binary file
            rel = str(p.relative_to(root))
            for lineno, line in enumerate(raw.decode("utf-8", errors="replace").splitlines(), 1):
                for category, token in rules.scan_line(line):
                    hits.append((rel, lineno, category, token))
                    if len(hits) >= max_hits:
                        return hits, True
    return hits, truncated
