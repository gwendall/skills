"""Pure rules: turn what a probe saw into findings. No I/O here.

Every finding carries a level and a fix id, an anchor in references/fixes.md.
Levels: ACT (do something), CHECK (look closer), OK, INFO.
"""
from __future__ import annotations

import re
from typing import NamedTuple, Optional

PQ_KEX = (
    "mlkem768x25519-sha256",
    "sntrup761x25519-sha512",
    "sntrup761x25519-sha512@openssh.com",
)
PQ_SIG = ("ssh-mldsa44-ed25519",)
CHROME_P256_CA_DATE = "2027-03-15"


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
    An unknown name makes ssh before 9.9 refuse to start, so never suggest one."""
    if "mlkem768x25519-sha256" in supported:
        names = ["mlkem768x25519-sha256"] + (["sntrup761x25519-sha512"] if "sntrup761x25519-sha512" in supported else [])
    elif "sntrup761x25519-sha512@openssh.com" in supported:
        names = ["sntrup761x25519-sha512@openssh.com"]
    else:
        return ""
    return "KexAlgorithms ^" + ",".join(names)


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


def tailscale_finding(version: str) -> Finding:
    m = re.match(r"\s*(\d+)\.(\d+)", version or "")
    if not m:
        return Finding("INFO", f"tailscale: {version or 'unknown'}")
    v = (int(m.group(1)), int(m.group(2)))
    if v >= (1, 106):
        return Finding("OK", f"tailscale {v[0]}.{v[1]}: ML-KEM on top of WireGuard with peers on 1.106+ "
                       "(control plane still classical)")
    return Finding("ACT", f"tailscale {v[0]}.{v[1]}: post-quantum tunnels need 1.106+ on both peers", "vpn")


def crypto_conf_finding(text: str) -> Optional[Finding]:
    """macOS ships /etc/ssh/crypto.conf, included by ssh_config and sshd_config."""
    for line in (text or "").splitlines():
        m = re.match(r"\s*KexAlgorithms\s+(\S+)", line)
        if not m:
            continue
        value = m.group(1)
        head = value.lstrip("^+-").split(",")[0]
        if value.startswith("^") and head not in PQ_KEX:
            return Finding("ACT", f"/etc/ssh/crypto.conf puts {head} at the head of every ssh connection "
                           "(macOS default)", "ssh-client-kex")
        if not value.startswith(("^", "+", "-")) and not any(k in PQ_KEX for k in value.split(",")):
            return Finding("ACT", f"/etc/ssh/crypto.conf limits key exchange to {value}", "ssh-client-kex")
    return None


def key_finding(label: str, keytype: str, bits: int) -> Finding:
    """keytype as ssh-keygen -l prints it (ED25519, ECDSA, RSA, ...) or an ssh key prefix."""
    t = keytype.upper().replace("SSH-", "")
    m = re.search(r"NISTP(\d+)", t)
    if m and not bits:
        bits = int(m.group(1))
    if "MLDSA" in t:
        return Finding("OK", f"{label}: hybrid post-quantum key ({keytype})")
    if t.startswith("DSA") or t == "DSS":
        return Finding("ACT", f"{label}: DSA key, broken by any measure", "keys")
    if "ED25519" in t:
        return Finding("CHECK", f"{label}: Ed25519 (256-bit curve, in the flagged family)", "keys")
    if "ECDSA" in t or "NISTP" in t:
        if bits and bits >= 384:
            return Finding("OK", f"{label}: ECDSA P-{bits} (acceptable as an interim)")
        return Finding("CHECK", f"{label}: ECDSA P-256 (256-bit curve, in the flagged family)", "keys")
    if "RSA" in t:
        if bits and bits < 2048:
            return Finding("ACT", f"{label}: RSA {bits}, too short", "keys")
        if bits and bits < 3072:
            return Finding("CHECK", f"{label}: RSA {bits} (3072+ is the interim floor)", "keys")
        return Finding("OK", f"{label}: RSA {bits or '?'} (acceptable as an interim)")
    return Finding("INFO", f"{label}: {keytype} {bits or ''}".rstrip())


GPG_ALGOS = {"1": "RSA", "8": "Kyber", "16": "ElGamal", "17": "DSA", "18": "ECDH", "19": "ECDSA", "22": "EdDSA"}


def parse_gpg_colons(text: str) -> list:
    """`gpg --list-secret-keys --with-colons` -> [(kind, algo, bits, curve)] for sec and ssb lines."""
    keys = []
    for line in (text or "").splitlines():
        f = line.split(":")
        if f[0] in ("sec", "ssb") and len(f) > 3:
            curve = f[16] if len(f) > 16 else ""
            keys.append((f[0], GPG_ALGOS.get(f[3], f[3]), int(f[2] or 0), curve))
    return keys


def gpg_finding(kind: str, algo: str, bits: int, curve: str) -> Finding:
    label = "gpg " + ("primary" if kind == "sec" else "subkey")
    c = (curve or "").lower()
    if algo == "Kyber" or "kyber" in c or c.startswith("ky"):
        return Finding("OK", f"{label}: post-quantum composite encryption ({curve or algo})")
    if algo == "RSA":
        return key_finding(label, "RSA", bits)
    if algo in ("EdDSA", "ECDH", "ECDSA"):
        if c in ("nistp384", "nistp521", "brainpoolp384r1", "brainpoolp512r1"):
            return Finding("OK", f"{label}: {algo} {curve} (acceptable as an interim)")
        return Finding("CHECK", f"{label}: {algo} {curve or '?'} (256-bit curve, in the flagged family)", "gpg")
    return Finding("CHECK", f"{label}: {algo} {bits}", "gpg")


def tls_lib_finding(name: str, version: str) -> Finding:
    """Does this TLS library offer X25519MLKEM768? OpenSSL 3.5+ does by default; LibreSSL does not."""
    v = version or ""
    if "LibreSSL" in v or "BoringSSL" in v:
        return Finding("CHECK", f"{name}: {v} (no ML-KEM hybrid in this build: clients using it stay classical)", "tls-clients")
    m = re.search(r"OpenSSL (\d+)\.(\d+)", v)
    if m and (int(m.group(1)), int(m.group(2))) >= (3, 5):
        return Finding("OK", f"{name}: {v} (offers X25519MLKEM768)")
    if m:
        return Finding("ACT", f"{name}: {v} (no ML-KEM: 3.5+ needed)", "tls-clients")
    return Finding("INFO", f"{name}: {v or 'unknown'}")


def go_finding(version: str) -> Finding:
    m = re.search(r"go(\d+)\.(\d+)", version or "")
    if not m:
        return Finding("INFO", f"go: {version or 'unknown'}")
    if (int(m.group(1)), int(m.group(2))) >= (1, 24):
        return Finding("OK", f"go {m.group(1)}.{m.group(2)} (crypto/tls offers X25519MLKEM768)")
    return Finding("ACT", f"go {m.group(1)}.{m.group(2)} (X25519MLKEM768 by default needs 1.24+)", "tls-clients")


def parse_ssh_kex_line(verbose: str) -> tuple:
    """`ssh -v` output -> (kex algorithm, host key algorithm)."""
    kex = re.search(r"kex: algorithm: (\S+)", verbose or "")
    hk = re.search(r"kex: host key algorithm: (\S+)", verbose or "")
    return (kex.group(1) if kex else "", hk.group(1) if hk else "")


def ssh_server_findings(host: str, negotiated: str, pq_ok: bool, hostkey: str) -> list:
    out = []
    if negotiated in PQ_KEX:
        out.append(Finding("OK", f"{host}: default connection negotiates {negotiated}"))
    elif pq_ok:
        out.append(Finding("ACT", f"{host}: server supports post-quantum but this client negotiates "
                           f"{negotiated or '?'}", "ssh-client-kex"))
    else:
        out.append(Finding("ACT", f"{host}: no post-quantum key exchange on the server ({negotiated or '?'})", "sshd"))
    if hostkey and "rsa" in hostkey:
        out.append(Finding("INFO", f"{host} host key: {hostkey} (size not shown by the handshake)"))
    elif hostkey:
        out.append(key_finding(f"{host} host key", hostkey, 0))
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
    return (alg, "")


def chain_findings(host: str, chain: list) -> list:
    """chain: [(common name, algorithm, curve or bits)], leaf first, as the server sent it."""
    out = []
    if not chain:
        return [Finding("CHECK", f"{host}: no certificate chain read", "certs")]
    for i, (cn, alg, size) in enumerate(chain):
        p256 = alg == "EC" and str(size) in ("P-256", "prime256v1", "256")
        if p256 and i > 0:
            out.append(Finding("ACT", f"{host}: CA '{cn}' uses a P-256 key; Chrome plans to stop trusting "
                               f"such chains on {CHROME_P256_CA_DATE}", "certs"))
        elif p256:
            out.append(Finding("INFO", f"{host}: leaf key is P-256 (not covered by Chrome's rule, migration encouraged)", "certs"))
    if not any(f.level == "ACT" for f in out):
        names = " > ".join(f"{cn} ({alg} {size})" for cn, alg, size in chain)
        out.append(Finding("OK", f"{host}: no P-256 CA in the chain sent: {names}"))
    return out
