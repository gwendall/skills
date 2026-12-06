"""Pure rules: turn what a probe saw into findings. No I/O here.

Every finding carries a level and a fix id, an anchor in references/fixes.md.
Levels: ACT (do something), CHECK (look closer), OK, INFO.
"""
from __future__ import annotations

import base64
import ipaddress
import re
import struct
from typing import NamedTuple, Optional

PQ_KEX = (
    "mlkem768x25519-sha256",
    "sntrup761x25519-sha512",
    "sntrup761x25519-sha512@openssh.com",
)
PQ_TLS_GROUPS = (
    "X25519MLKEM768",
    "SecP384r1MLKEM1024",
    "SecP256r1MLKEM768",
    "MLKEM1024",
    "MLKEM768",
)
PQ_SIG = ("ssh-mldsa44-ed25519",)
CHROME_P256_CA_DATE = "2027-03-15"
# The order of SKILL.md's plan: the summary lists fixes in this order, not in the order found.
FIX_ORDER = ("ssh-client-kex", "update", "tls-clients", "vpn", "secrets", "sshd", "servers", "certs",
             "keys", "hybrid-keys", "gpg", "projects", "wallets", "watch")

# Safe, token-only patterns for project scanning (never print full lines).
SCAN_PATTERNS = (
    ("curve-256", re.compile(
        r"@noble/(?:curves|ed25519)|noble/curves|"
        r"(?<!mldsa44-)(?<!mldsa65-)(?<!mldsa87-)(?<!mlkem768-)(?<!mlkem1024-)"
        r"(?<!ml-kem-768-)(?<!ml-kem-1024-)(?<!\+)"
        r"\b(?:ed25519-dalek|ES256K?|EdDSA|Ed25519|secp256k1|secp256r1|prime256v1|nistp256|P-256|"
        r"X25519|curve25519|tweetnacl|libsodium|pynacl|elliptic\.P256|ecdh\.P256|ecdh\.X25519)\b"
        r"(?![+-]ml-?kem)(?![+-]ml-?dsa)",
        re.IGNORECASE,
    )),
    ("tls-pinning", re.compile(
        r"\b(?:CurvePreferences|ecdhCurve|ecdh_curves|set_ecdh_curve|ssl_ecdh_curve|"
        r"ssl-default-bind-curves)\b|SSLOpenSSLConfCmd\s+Curves",
        re.IGNORECASE,
    )),
    ("age-x25519", re.compile(r"\bage1(?!pq1)[0-9a-z]{58}\b")),
    ("pairing", re.compile(r"\b(?:BLS12[-_]?381|BN254|alt_bn128|bn256)\b", re.IGNORECASE)),
    ("auth-signing", re.compile(
        r"\b(?:sigstore|cosign|fulcio|siwe|SiweMessage|webauthn|passkeys?)\b",
        re.IGNORECASE,
    )),
    ("legacy-dh-dsa", re.compile(
        r"\b(?:modp1024|modp1536|modp2048|diffie-hellman-group1-sha1|diffie-hellman-group14-sha1)\b",
        re.IGNORECASE,
    )),
)


class Finding(NamedTuple):
    level: str
    text: str
    fix: str = ""


def parse_openssh_version(banner: str) -> Optional[tuple]:
    """'OpenSSH_10.3p1, LibreSSL 3.3.6' -> (10, 3)."""
    m = re.search(r"OpenSSH_(\d+)\.(\d+)", banner or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def openssh_findings(version: Optional[tuple]) -> list:
    if version is None:
        return [Finding("CHECK", "OpenSSH client not found or version unreadable", "update")]
    v = "%d.%d" % version
    out = []
    if version < (9, 0):
        out.append(Finding("ACT", f"OpenSSH {v} has no post-quantum key exchange by default (9.0+ needed)", "update"))
    elif version < (9, 9):
        out.append(Finding("INFO", f"OpenSSH {v}: sntrup761 hybrid available, mlkem768 needs 9.9+", "update"))
    else:
        out.append(Finding("OK", f"OpenSSH {v} supports mlkem768x25519-sha256"))
    if version < (10, 6):
        out.append(Finding("INFO", f"OpenSSH {v}: hybrid ssh-mldsa44-ed25519 keys need 10.6+ on both ends", "hybrid-keys"))
    return out


def suggest_kex_line(supported: list) -> str:
    """The ~/.ssh/config line to add, built only from names this ssh knows (`ssh -Q kex`).
    An unknown name makes ssh before 9.9 refuse to start, so never suggest one.
    Keep sntrup761x25519-sha512@openssh.com when supported so 9.0-9.8 servers still get PQ."""
    names = [k for k in PQ_KEX if k in supported]
    if not names:
        return ""
    return "KexAlgorithms ^" + ",".join(names)


def _split_ssh_directive(line: str) -> tuple:
    """Parse OpenSSH 'Keyword Value', 'Keyword=Value', or 'Keyword = Value' -> (keyword_lower, value)."""
    m = re.match(r"^(\S+?)(?:\s*=\s*|\s+)(.+)$", line)
    return (m.group(1).lower(), m.group(2).strip()) if m else ("", "")


def ssh_config_findings(text: str) -> tuple:
    """Scan ssh_config (and inline-resolved Include files, read-only) for Match [!]exec and custom KexAlgorithms.
    Returns (has_match_exec, findings). File boundary sentinels prevent Host scope leaking across files."""
    has_match_exec = False
    legacy_kex_hosts = []
    host_stack = ["*"]
    in_user_config = True
    for raw in (text or "").splitlines():
        if raw == "\x00INC_PUSH":
            host_stack.append(host_stack[-1])
            continue
        if raw == "\x00INC_POP":
            if len(host_stack) > 1:
                host_stack.pop()
            continue
        if raw == "\x00FILE_RESET":
            host_stack = ["*"]
            in_user_config = False
            continue
        # OpenSSH ssh_config(5): '#' only starts a comment as the first non-whitespace character.
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        kw, val = _split_ssh_directive(line)
        if not kw:
            continue
        if kw == "match":
            if re.search(r'(?i)(?:^|\s|,)"?!?exec"?(?:\s|=|$)', val):
                has_match_exec = True
            host_stack[-1] = "*" if val.lower() == "all" else f"Match {val}"
            continue
        if kw == "host":
            host_stack[-1] = val
            continue
        if kw == "kexalgorithms" and in_user_config:
            tok = val.split()[0]
            head = tok.lstrip("^+-").split(",")[0]
            current_host = host_stack[-1]
            if current_host != "*" and head not in PQ_KEX:
                legacy_kex_hosts.append(f"{current_host} ({tok})")
    out = []
    if has_match_exec:
        out.append(Finding("CHECK", "ssh config (or an Included/system file) contains 'Match exec': read it before "
                           "running ssh/ssh -G (skipped automatically; pass --allow-match-exec once inspected)",
                           "ssh-client-kex"))
    if legacy_kex_hosts:
        out.append(Finding("INFO", "~/.ssh/config has per-host KexAlgorithms ("
                           + ", ".join(legacy_kex_hosts[:3])
                           + "): keep legacy host blocks above 'Host *' so they are not shadowed", "ssh-client-kex"))
    return has_match_exec, out


def ssh_client_kex_finding(kex: list, supported: list = None) -> Finding:
    """kex: the effective KexAlgorithms list from `ssh -G`, in order; supported: `ssh -Q kex`."""
    if not kex:
        return Finding("CHECK", "could not read the effective KexAlgorithms (ssh -G)", "ssh-client-kex")
    first = kex[0]
    if first in PQ_KEX:
        return Finding("OK", f"ssh client offers {first} first")
    line = suggest_kex_line(supported if supported is not None else kex)
    if line:
        return Finding("ACT", f"ssh client offers {first} first: every server that accepts it gets a classical "
                       f"key exchange. Add at the top of ~/.ssh/config: 'Host *' then '  {line}'", "ssh-client-kex")
    return Finding("ACT", "ssh client offers no post-quantum key exchange", "update")


def sshd_findings(listening: bool, effective_kex: list = None, host_keys: list = None) -> list:
    """Evaluate local sshd posture when running, including effective KexAlgorithms from `sshd -G`."""
    if not listening:
        return [Finding("OK", "no SSH server detected on this machine")]
    out = []
    kex = [k for k in (effective_kex or []) if k]
    if kex:
        classical = [k for k in kex if k not in PQ_KEX]
        if not classical:
            out.append(Finding("OK", "sshd enforces post-quantum key exchange only (" + ", ".join(kex) + ")"))
        else:
            out.append(Finding("CHECK", f"sshd is active and still accepts classical key exchange (first: {kex[0]}); "
                               "once every client is ready, set a strict server list", "sshd"))
    else:
        out.append(Finding("CHECK", "SSH server is active here: the client's order decides the key exchange, "
                           "so a strict server list is the only server-side lever", "sshd"))
    if host_keys:
        has_hybrid = any("MLDSA" in t.upper() for _, t, _ in host_keys)
        if has_hybrid:
            out.append(Finding("OK", "sshd has a hybrid post-quantum host key"))
        else:
            summary = ", ".join(f"{t} {bits}" if bits else t for _, t, bits in host_keys)
            out.append(Finding("INFO", f"sshd host keys: {summary} (no hybrid host key yet; needs OpenSSH 10.6+)",
                               "hybrid-keys"))
    return out


def tailscale_finding(version: str) -> Finding:
    m = re.match(r"\s*(\d+)\.(\d+)", version or "")
    if not m:
        return Finding("INFO", f"tailscale: {version or 'unknown'}")
    v = (int(m.group(1)), int(m.group(2)))
    if v >= (1, 106):
        return Finding("OK", f"tailscale {v[0]}.{v[1]}: ML-KEM on top of WireGuard with peers on 1.106+ "
                       "(control plane still classical)")
    return Finding("ACT", f"tailscale {v[0]}.{v[1]}: post-quantum tunnels need 1.106+ on both peers", "vpn")


def age_finding(tool: str, version: str) -> Finding:
    """age 1.4.0+ and rage 0.13.0+ default to ML-KEM-768+X25519 hybrid keys."""
    m = re.search(r"(\d+)\.(\d+)", version or "")
    if not m:
        return Finding("INFO", f"{tool}: {version or 'unknown'}")
    v = (int(m.group(1)), int(m.group(2)))
    floor = (0, 13) if tool == "rage" else (1, 4)
    if v >= floor:
        return Finding("OK", f"{tool} {v[0]}.{v[1]}: post-quantum ML-KEM hybrid by default")
    return Finding("CHECK", f"{tool} {v[0]}.{v[1]}: classical X25519 only (upgrade to "
                   f"{tool} {floor[0]}.{floor[1]}+ for ML-KEM hybrid)", "gpg")


def crypto_conf_finding(text: str, effective_first: str = "") -> Optional[Finding]:
    """macOS ships /etc/ssh/crypto.conf, included by ssh_config and sshd_config.
    effective_first: the head of `ssh -G`; when a hybrid leads, the user file already overrides it."""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        kw, val = _split_ssh_directive(line)
        if kw != "kexalgorithms":
            continue
        value = val.split()[0]
        head = value.lstrip("^+-").split(",")[0]
        if effective_first in PQ_KEX and head not in PQ_KEX:
            return Finding("INFO", f"/etc/ssh/crypto.conf asks for {head} first; overridden here "
                           f"(effective list starts with {effective_first})")
        if value.startswith("^") and head not in PQ_KEX:
            return Finding("ACT", f"/etc/ssh/crypto.conf puts {head} at the head of every ssh connection "
                           "(macOS default)", "ssh-client-kex")
        if not value.startswith(("^", "+", "-")) and not any(k in PQ_KEX for k in value.split(",")):
            return Finding("ACT", f"/etc/ssh/crypto.conf limits key exchange to {value}", "ssh-client-kex")
    return None


def _read_ssh_str(buf: bytes, pos: int) -> tuple:
    if pos + 4 > len(buf):
        raise ValueError("truncated ssh string")
    n = struct.unpack(">I", buf[pos:pos + 4])[0]
    end = pos + 4 + n
    if end > len(buf):
        raise ValueError("truncated ssh string body")
    return buf[pos + 4:end], end


def _extract_cert_key_blob(pub_line: str) -> Optional[str]:
    """Find the base64 blob following a '*-cert*' key type on a single pub/authorized_keys line,
    handling leading authorized_keys options (including quoted values like command=\"a b\")."""
    s = (pub_line or "").strip()
    if not s or s.startswith("#"):
        return None
    # Split respecting quoted option values (authorized_keys syntax)
    tokens = []
    i, n = 0, len(s)
    while i < n:
        while i < n and s[i].isspace():
            i += 1
        if i >= n:
            break
        start = i
        in_quote = False
        while i < n and (in_quote or not s[i].isspace()):
            if s[i] == "\\" and in_quote and i + 1 < n:
                i += 2
                continue
            if s[i] == '"':
                in_quote = not in_quote
            i += 1
        tokens.append(s[start:i])
    for idx, tok in enumerate(tokens[:-1]):
        if "-cert" in tok and tok.startswith(("ssh-", "ecdsa-", "sk-")):
            return tokens[idx + 1]
    return None


def parse_ssh_cert_ca_from_pub(pub_line: str) -> tuple:
    """Decode a single OpenSSH certificate public line (with or without authorized_keys options) to
    extract the exact Signing CA (type, bits), including exact RSA modulus bits. Returns ('', 0) if invalid."""
    b64_blob = _extract_cert_key_blob(pub_line)
    if not b64_blob:
        return ("", 0)
    try:
        blob = base64.b64decode(b64_blob)
        cert_type_b, pos = _read_ssh_str(blob, 0)
        cert_type = cert_type_b.decode("ascii")
        # nonce + key-specific fields (PROTOCOL.certkeys)
        if cert_type == "ssh-rsa-cert-v01@openssh.com":
            key_fields = 3  # nonce, e, n
        elif cert_type in ("ssh-ed25519-cert-v01@openssh.com", "ssh-mldsa44-ed25519-cert-v01@openssh.com",
                           "ssh-mldsa44-ed25519-cert"):
            key_fields = 2  # nonce, pk
        elif cert_type.startswith("ecdsa-sha2-nistp") and cert_type.endswith("-cert-v01@openssh.com"):
            key_fields = 3  # nonce, curve, Q
        elif cert_type == "sk-ssh-ed25519-cert-v01@openssh.com":
            key_fields = 3  # nonce, pk, application
        elif cert_type == "sk-ecdsa-sha2-nistp256-cert-v01@openssh.com":
            key_fields = 4  # nonce, curve, Q, application
        else:
            return ("", 0)
        for _ in range(key_fields):
            _, pos = _read_ssh_str(blob, pos)
        pos += 12  # uint64 serial + uint32 type
        for _ in range(2):  # key_id, valid_principals
            _, pos = _read_ssh_str(blob, pos)
        pos += 16  # uint64 valid_after + uint64 valid_before
        for _ in range(3):  # critical_options, extensions, reserved
            _, pos = _read_ssh_str(blob, pos)
        sig_key, pos = _read_ssh_str(blob, pos)
        _, pos = _read_ssh_str(blob, pos)  # signature
        if pos != len(blob):
            return ("", 0)
        ca_type_b, kpos = _read_ssh_str(sig_key, 0)
        ca_type = ca_type_b.decode("ascii")
        if ca_type == "ssh-rsa":
            _, kpos = _read_ssh_str(sig_key, kpos)  # e
            n_bytes, _ = _read_ssh_str(sig_key, kpos)  # n
            bits = int.from_bytes(n_bytes.lstrip(b"\x00"), "big").bit_length()
            return ("RSA", bits)
        bm = re.search(r"nistp(\d+)", ca_type, re.IGNORECASE)
        return (ca_type, int(bm.group(1)) if bm else (256 if "ed25519" in ca_type.lower() else 0))
    except Exception:
        return ("", 0)


def parse_ssh_cert_ca(cert_details: str) -> tuple:
    """`ssh-keygen -Lf <cert>` output -> (ca_type, ca_bits) or ('', 0)."""
    for line in (cert_details or "").splitlines():
        m = re.search(r"Signing CA:\s+(\S+)\s+\S+(?:\s+\(using\s+(\S+)\))?", line)
        if m:
            ca_type = m.group(2) or m.group(1)
            bits = 0
            bm = re.search(r"nistp(\d+)", ca_type, re.IGNORECASE)
            if bm:
                bits = int(bm.group(1))
            return (ca_type, bits)
    return ("", 0)


def key_finding(label: str, keytype: str, bits: int, fix: str = "keys") -> Finding:
    """keytype as ssh-keygen -l prints it (ED25519, ECDSA, RSA, ...) or an ssh key prefix."""
    t = keytype.upper().replace("SSH-", "")
    is_sk = "-SK" in t or t.startswith("SK-") or "WEBAUTHN-SK" in t
    m = re.search(r"NISTP(\d+)", t)
    if m and not bits:
        bits = int(m.group(1))
    if "MLDSA" in t:
        return Finding("OK", f"{label}: hybrid post-quantum key ({keytype})")
    if t.startswith("DSA") or t == "DSS":
        return Finding("ACT", f"{label}: DSA key, broken by any measure", fix)
    if "ED25519" in t:
        if is_sk:
            return Finding("CHECK", f"{label}: Ed25519-SK hardware FIDO key (256-bit curve, resists theft/phishing: "
                           "do not downgrade to a software key lightly)", fix)
        return Finding("CHECK", f"{label}: Ed25519 (256-bit curve, in the flagged family)", fix)
    if "ECDSA" in t or "NISTP" in t:
        if bits and bits >= 384:
            return Finding("OK", f"{label}: ECDSA P-{bits} (acceptable as an interim)")
        if is_sk:
            return Finding("CHECK", f"{label}: ECDSA-SK P-256 hardware FIDO key (256-bit curve, resists theft/phishing: "
                           "do not downgrade to a software key lightly)", fix)
        return Finding("CHECK", f"{label}: ECDSA P-256 (256-bit curve, in the flagged family)", fix)
    if "RSA" in t:
        if not bits:
            return Finding("CHECK", f"{label}: RSA (key size unreadable; verify 3072+)", fix)
        if bits < 2048:
            return Finding("ACT", f"{label}: RSA {bits}, too short", fix)
        if bits < 3072:
            return Finding("CHECK", f"{label}: RSA {bits} (3072+ is the interim floor)", fix)
        return Finding("OK", f"{label}: RSA {bits} (acceptable as an interim)")
    return Finding("INFO", f"{label}: {keytype} {bits or ''}".rstrip())


def ssh_cert_ca_finding(label: str, ca_type: str, ca_bits: int) -> Finding:
    """Evaluate the Signing CA of an SSH certificate (`*-cert.pub`)."""
    if not ca_type:
        return Finding("CHECK", f"{label}: SSH certificate CA not inspected (check with ssh-keygen -Lf)", "keys")
    f = key_finding(f"{label} (Signing CA)", ca_type, ca_bits, fix="keys")
    if f.level == "INFO":
        return Finding("CHECK", f"{label} (Signing CA): {ca_type} (verify CA key strength)", "keys")
    return f


# OpenPGP / RFC 9580 / RFC 9980 (June 2026) / GnuPG LibrePGP algorithm IDs.
GPG_ALGOS = {
    "1": "RSA", "8": "Kyber", "16": "ElGamal", "17": "DSA",
    "18": "ECDH", "19": "ECDSA", "22": "EdDSA",
    "25": "X25519", "26": "X448", "27": "Ed25519", "28": "Ed448",
    "30": "ML-DSA-65+Ed25519", "31": "ML-DSA-87+Ed448",
    "32": "SLH-DSA-SHAKE-128s", "33": "SLH-DSA-SHAKE-128f", "34": "SLH-DSA-SHAKE-256s",
    "35": "ML-KEM-768+X25519", "36": "ML-KEM-1024+X448",
}
GPG_INACTIVE = {"e": "expired", "r": "revoked", "d": "disabled"}


def parse_gpg_colons(text: str) -> list:
    """`gpg --list-secret-keys --with-colons` -> [(kind, algo, bits, curve, validity)] for sec and ssb lines."""
    keys = []
    for line in (text or "").splitlines():
        f = line.split(":")
        if f[0] in ("sec", "ssb") and len(f) > 3:
            validity = f[1] if len(f) > 1 else ""
            curve = f[16] if len(f) > 16 else ""
            keys.append((f[0], GPG_ALGOS.get(f[3], f[3]), int(f[2] or 0), curve, validity))
    return keys


def parse_gpg_public_for_keygrips(text: str, private_keygrips: set) -> list:
    """Fallback when gpg-agent is not running: match `gpg --list-keys --with-colons --with-keygrip`
    pub/sub records whose following `grp` field (possibly comma-separated for GnuPG 2.5 composite
    PQC keys) overlaps `$GNUPGHOME/private-keys-v1.d/*.key`."""
    if not private_keygrips:
        return []
    keys = []
    pending = None
    for line in (text or "").splitlines():
        f = line.split(":")
        if f[0] in ("pub", "sub") and len(f) > 3:
            kind = "sec" if f[0] == "pub" else "ssb"
            validity = f[1] if len(f) > 1 else ""
            curve = f[16] if len(f) > 16 else ""
            pending = (kind, GPG_ALGOS.get(f[3], f[3]), int(f[2] or 0), curve, validity)
        elif f[0] == "grp" and pending is not None and len(f) > 9:
            grips = [g.strip().upper() for g in f[9].split(",") if g.strip()]
            if any(g in private_keygrips for g in grips):
                keys.append(pending)
            pending = None
    return keys


def gpg_finding(kind: str, algo: str, bits: int, curve: str, validity: str = "") -> Finding:
    label = "gpg " + ("primary" if kind == "sec" else "subkey")
    if validity in GPG_INACTIVE:
        detail = " ".join(str(x) for x in (algo, curve or bits or "") if x)
        return Finding("INFO", f"{label}: {detail} ({GPG_INACTIVE[validity]}, inactive)")
    c = (curve or "").lower()
    if algo == "Kyber" or algo.startswith(("ML-KEM", "ML-DSA", "SLH-DSA")) or "kyber" in c or c.startswith("ky"):
        return Finding("OK", f"{label}: post-quantum ({curve or algo})")
    if algo == "RSA":
        return key_finding(label, "RSA", bits, fix="gpg")
    if algo == "DSA":
        return Finding("ACT", f"{label}: DSA, broken by any measure", "gpg")
    if algo in ("EdDSA", "ECDH", "ECDSA", "X25519", "X448", "Ed25519", "Ed448"):
        if c in ("nistp384", "nistp521"):
            return Finding("OK", f"{label}: {algo} {curve} (acceptable as an interim)")
        detail = f"{algo} {curve}" if curve else algo
        return Finding("CHECK", f"{label}: {detail} (a curve other than P-384/P-521: on the NSA's "
                       "flag list)", "gpg")
    return Finding("CHECK", f"{label}: {algo} {bits}", "gpg")


def tls_lib_finding(name: str, version: str) -> Finding:
    """Does this TLS library offer X25519MLKEM768? OpenSSL 3.5+ does by default; LibreSSL/SecureTransport do not."""
    v = version or ""
    if "BoringSSL" in v:
        return Finding("INFO", f"{name}: {v} (X25519MLKEM768 depends on the build)")
    if "SecureTransport" in v:
        return Finding("CHECK", f"{name}: {v} (deprecated, never offers ML-KEM: clients using it stay classical)",
                       "tls-clients")
    if "LibreSSL" in v:
        return Finding("CHECK", f"{name}: {v} (no ML-KEM hybrid here: clients using it stay classical)", "tls-clients")
    m = re.search(r"OpenSSL (\d+)\.(\d+)", v)
    if m and (int(m.group(1)), int(m.group(2))) >= (3, 5):
        return Finding("OK", f"{name}: {v} (offers X25519MLKEM768)")
    if m:
        return Finding("CHECK", f"{name}: {v} (no ML-KEM before 3.5: clients using it stay classical)", "tls-clients")
    gm = re.search(r"GnuTLS (\d+)\.(\d+)\.(\d+)", v)
    if gm:
        if (int(gm.group(1)), int(gm.group(2)), int(gm.group(3))) >= (3, 8, 8):
            return Finding("INFO", f"{name}: {v} (supports ML-KEM when built with leancrypto/liboqs and enabled in policy)")
        return Finding("CHECK", f"{name}: {v} (no ML-KEM before GnuTLS 3.8.8/3.8.9)", "tls-clients")
    return Finding("INFO", f"{name}: {v or 'unknown'}")


def go_finding(version: str) -> Finding:
    m = re.search(r"go(\d+)\.(\d+)", version or "")
    if not m:
        return Finding("INFO", f"go: {version or 'unknown'}")
    if (int(m.group(1)), int(m.group(2))) >= (1, 24):
        return Finding("OK", f"go {m.group(1)}.{m.group(2)} (crypto/tls offers X25519MLKEM768)")
    return Finding("ACT", f"go {m.group(1)}.{m.group(2)} (X25519MLKEM768 by default needs 1.24+)", "tls-clients")


def parse_host_port(spec: str, default_port: int = 443) -> tuple:
    """'https://api.example.com:8443/v1?x=1' -> ('api.example.com', 8443); '[::1]:8443' -> ('::1', 8443).
    Returns ('', 0) on malformed bracket or non-numeric/out-of-range port."""
    s = (spec or "").strip()
    s = re.sub(r"^https?://", "", s, flags=re.IGNORECASE)
    s = re.split(r"[/?#]", s, maxsplit=1)[0]
    if "@" in s:
        s = s.rsplit("@", 1)[1]
    if not s:
        return "", 0
    if s.startswith("["):
        m = re.match(r"^\[([^\]]+)\](?::(.+))?$", s)
        if not m:
            return "", 0
        host, port_s = m.group(1), m.group(2)
        if port_s is None:
            return host, default_port
        if not (port_s.isascii() and port_s.isdigit()):
            return "", 0
        port = int(port_s)
        return (host, port) if 1 <= port <= 65535 else ("", 0)
    if "[" in s or "]" in s:
        return "", 0
    if ":" in s:
        try:
            ipaddress.IPv6Address(s)
            return s, default_port
        except ValueError:
            pass
        if s.count(":") != 1:
            return "", 0
        host, port_s = s.rsplit(":", 1)
        if not (port_s.isascii() and port_s.isdigit()):
            return "", 0
        port = int(port_s)
        return (host, port) if 1 <= port <= 65535 else ("", 0)
    return s, default_port


def is_valid_host(host: str) -> bool:
    if not host or host.startswith("-") or any(c.isspace() for c in host):
        return False
    if "[" in host or "]" in host:
        return False
    if ":" in host:
        try:
            ipaddress.IPv6Address(host)
            return True
        except ValueError:
            return False
    return True


def parse_negotiated_tls_group(output: str) -> str:
    """`openssl s_client` output -> negotiated TLS 1.3 group name, or ''."""
    m = re.search(r"Negotiated TLS1\.3 group:\s*(\S+)", output or "")
    return m.group(1) if m else ""


def parse_ssh_kex_line(verbose: str) -> tuple:
    """`ssh -v` output -> (kex algorithm, host key algorithm)."""
    kex = re.search(r"kex: algorithm: (\S+)", verbose or "")
    hk = re.search(r"kex: host key algorithm: (\S+)", verbose or "")
    return (kex.group(1) if kex else "", hk.group(1) if hk else "")


def ssh_server_findings(host: str, negotiated: str, pq_ok, hostkey: str) -> list:
    """pq_ok: True or False from a retry limited to hybrids, None when this client knows none."""
    out = []
    if not negotiated:
        return [Finding("CHECK", f"{host}: no key exchange seen (unreachable, DNS, or only via a jump host)")]
    if negotiated in PQ_KEX:
        out.append(Finding("OK", f"{host}: default connection negotiates {negotiated}"))
    elif pq_ok:
        out.append(Finding("ACT", f"{host}: server supports post-quantum but this client negotiates "
                           f"{negotiated or '?'}", "ssh-client-kex"))
    elif pq_ok is None:
        out.append(Finding("ACT", f"{host}: negotiated {negotiated}, and this client knows no hybrid to test", "update"))
    else:
        out.append(Finding("ACT", f"{host}: no post-quantum key exchange on the server ({negotiated})", "sshd"))
    if hostkey:
        out.append(Finding("INFO", f"{host} host key: {hostkey} (the server's own key: its owner migrates it)"))
    return out


def split_pems(text: str) -> list:
    return re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", text or "", re.S)


def parse_x509_text(text: str) -> tuple:
    """`openssl x509 -noout -text` -> (algorithm, curve or bits): ('EC', 'P-256'), ('RSA', 2048)."""
    t = text or ""
    alg_m = re.search(r"Public Key Algorithm: (\S+)", t)
    alg = alg_m.group(1) if alg_m else "?"
    if alg == "id-ecPublicKey":
        nist = re.search(r"NIST CURVE: (\S+)", t)
        oid = re.search(r"ASN1 OID: (\S+)", t)
        names = {"prime256v1": "P-256", "secp384r1": "P-384", "secp521r1": "P-521"}
        return ("EC", nist.group(1) if nist else names.get(oid.group(1), oid.group(1)) if oid else "?")
    if alg == "rsaEncryption":
        bits = re.search(r"Public-Key: \((\d+) bit\)", t)
        return ("RSA", int(bits.group(1)) if bits else 0)
    if alg.upper() in ("ED25519", "ID-ED25519"):
        return ("ED25519", 256)
    if alg.upper() in ("ED448", "ID-ED448"):
        return ("ED448", 448)
    if "ML-DSA" in alg.upper():
        return (alg, "")
    return (alg, "")


def parse_x509_cn(subject_line: str) -> str:
    """`openssl x509 -noout -subject -nameopt RFC2253` -> CN value (handling escaped commas) or clean subject."""
    s = (subject_line or "").strip()
    s = re.sub(r"^subject=\s*", "", s)
    m = re.search(r"(?:^|(?<!\\),)CN=((?:\\.|[^,])*)", s)
    if m:
        return re.sub(r"\\([,+=\"\\<>;# ])", r"\1", m.group(1)).strip()
    return s


def chain_findings(host: str, chain: list) -> list:
    """chain: [(common name, algorithm, curve or bits)], leaf first, as the server sent it."""
    out = []
    if not chain:
        return [Finding("CHECK", f"{host}: no certificate chain read", "certs")]
    allowed_ec = {"P-384", "secp384r1", "384", "P-521", "secp521r1", "521"}
    for i, (cn, alg, size) in enumerate(chain):
        p256 = alg == "EC" and str(size) in ("P-256", "prime256v1", "256")
        other_flagged_ec = alg == "EC" and not p256 and str(size) not in allowed_ec
        eddsa = alg.upper() in ("ED25519", "ED448")
        if p256 and i > 0:
            out.append(Finding("ACT", f"{host}: CA '{cn}' uses a P-256 key; Chrome and Edge plan to stop trusting "
                               f"such chains on {CHROME_P256_CA_DATE}", "certs"))
        elif (eddsa or other_flagged_ec) and i > 0:
            label = alg if eddsa else f"EC {size}"
            out.append(Finding("ACT", f"{host}: CA '{cn}' uses {label} (on the NSA's flag list)", "certs"))
        elif p256 or eddsa or other_flagged_ec:
            label = "P-256" if p256 else (alg if eddsa else f"EC {size}")
            out.append(Finding("INFO", f"{host}: leaf key is {label} (not covered by Chrome's CA rule, "
                               "migration encouraged)", "certs"))
        elif alg == "RSA" and i > 0 and isinstance(size, int) and 0 < size < 3072:
            level = "ACT" if size < 2048 else "INFO"
            out.append(Finding(level, f"{host}: CA '{cn}' uses RSA {size} (NSA interim floor for roots is 3072+)",
                               "certs"))
    names = " > ".join(f"{cn} ({alg} {size})".replace(" )", ")") for cn, alg, size in chain)
    if len(chain) == 1:
        out.append(Finding("CHECK", f"{host}: the server sent no intermediate, so the CA key was not seen: {names}", "certs"))
    elif not any(f.level == "ACT" for f in out):
        out.append(Finding("OK", f"{host}: no flagged EC/EdDSA CA in the chain sent: {names}"))
    return out


def scan_line(line: str) -> list:
    """Return [(category, matched_token)] for a line of source code; never returns the full line."""
    hits = []
    for category, pattern in SCAN_PATTERNS:
        for m in pattern.finditer(line):
            hits.append((category, m.group(0)))
    return hits
