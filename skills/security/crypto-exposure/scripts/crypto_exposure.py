#!/usr/bin/env python3
"""crypto-exposure: what on this machine still relies on 256-bit elliptic curves or
classical key exchange, and which fix in references/fixes.md applies. Read-only.

  crypto_exposure.py local [--ssh-host HOST] [--probe] [--allow-match-exec]   this machine (offline unless --probe)
  crypto_exposure.py tls HOST[:PORT] [HOST...]                                post-quantum key exchange + CA chain
  crypto_exposure.py ssh [--allow-match-exec] HOST [HOST...]                  what an ssh connection negotiates
  crypto_exposure.py github USER                                              public SSH keys of a GitHub account
  crypto_exposure.py scan DIR                                                 safe token-only project scan (no secrets printed)
"""
from __future__ import annotations

import os
import platform
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probes  # noqa: E402
import rules  # noqa: E402
from rules import Finding  # noqa: E402

TALLY = Counter()
FIXES = []


def reset_state() -> None:
    TALLY.clear()
    FIXES.clear()


def show(f: Finding) -> None:
    TALLY[f.level] += 1
    if f.fix and f.level in ("ACT", "CHECK") and f.fix not in FIXES:
        FIXES.append(f.fix)
    hint = f"  -> fixes.md#{f.fix}" if f.fix and f.level in ("ACT", "CHECK") else ""
    print(f"  [{f.level:<5}] {f.text}{hint}")


def section(title: str) -> None:
    print(f"\n== {title}")


def summary() -> None:
    section("Summary")
    print(f"  ACT {TALLY['ACT']}  CHECK {TALLY['CHECK']}  OK {TALLY['OK']}  INFO {TALLY['INFO']}")
    if FIXES:
        ordered = sorted(FIXES, key=lambda f: rules.FIX_ORDER.index(f) if f in rules.FIX_ORDER else len(rules.FIX_ORDER))
        print("  fixes to read, in this order: " + ", ".join(ordered))


def parse_local_args(args: list) -> tuple:
    host = "github.com"
    probe = False
    allow_match_exec = False
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--probe":
            probe = True
        elif a == "--allow-match-exec":
            allow_match_exec = True
        elif a == "--ssh-host":
            if i + 1 >= len(args):
                raise ValueError("--ssh-host requires a value")
            host = args[i + 1]
            if not rules.is_valid_host(host):
                raise ValueError(f"invalid --ssh-host: {host!r}")
            i += 1
        else:
            raise ValueError(f"unknown option: {a}")
        i += 1
    return host, probe, allow_match_exec


def local(args: list) -> int:
    try:
        host, probe, allow_match_exec = parse_local_args(args)
    except ValueError as e:
        print(f"error: {e}\n")
        print(__doc__.strip())
        return 2

    section("Machine")
    mac = platform.mac_ver()[0]
    print(f"  {platform.system()} {mac or platform.release()} ({platform.machine()})")
    show(Finding("INFO", "keep the OS, OpenSSH, OpenSSL, browsers and runtimes on automatic updates", "update"))

    section(f"SSH client (effective settings for {host})")
    for f in rules.openssh_findings(rules.parse_openssh_version(probes.ssh_version())):
        show(f)
    has_match_exec, cfg_findings = rules.ssh_config_findings(probes.ssh_config_text())
    for f in cfg_findings:
        show(f)
    conf = {} if (has_match_exec and not allow_match_exec) else probes.ssh_effective(host)
    effective = [k for k in conf.get("kexalgorithms", "").split(",") if k]
    conf_finding = rules.crypto_conf_finding(probes.read_small("/etc/ssh/crypto.conf"), effective[0] if effective else "")
    if conf_finding:
        show(conf_finding)
    if not (has_match_exec and not allow_match_exec):
        show(rules.ssh_client_kex_finding(effective, probes.ssh_supported_kex()))
        if conf.get("warnweakcrypto", "").startswith("no"):
            show(Finding("CHECK", f"WarnWeakCrypto is '{conf['warnweakcrypto']}': ssh will not warn on a classical "
                         "key exchange", "ssh-client-kex"))

    section("SSH server on this machine")
    listening = probes.sshd_listening()
    sshd_kex = probes.sshd_effective_kex() if listening else []
    sshd_hk = probes.sshd_host_keys() if listening else []
    for f in rules.sshd_findings(listening, sshd_kex, sshd_hk):
        show(f)

    section("Keys (public keys only; no private key body is read)")
    keys, orphans, cert_cas = probes.ssh_dir_keys(probes.HOME / ".ssh")
    for label, t, bits in keys + probes.agent_keys():
        show(rules.key_finding(label, t, bits))
    for label, ca_type, ca_bits in cert_cas:
        show(rules.ssh_cert_ca_finding(label, ca_type, ca_bits))
    for name in orphans:
        show(Finding("INFO", f"~/.ssh/{name}: private key without .pub next to it (type not read)"))
    if not keys:
        show(Finding("INFO", "no public keys in ~/.ssh"))
    fmt, signing, parsed_ssh = probes.git_signing()
    if signing:
        if parsed_ssh:
            show(rules.key_finding(f"git signing ({fmt})", parsed_ssh[0], parsed_ssh[1]))
        else:
            shown = signing if len(signing) <= 48 else signing[:45] + "..."
            show(Finding("INFO", f"git signs commits with {fmt or 'openpgp'} key {shown}", "keys"))
    gpg_keys, gpg_warn = probes.gpg_secret_keys()
    for kind, algo, bits, curve, validity in gpg_keys:
        show(rules.gpg_finding(kind, algo, bits, curve, validity))
    if gpg_warn:
        show(Finding("CHECK", gpg_warn, "gpg"))

    section("TLS libraries, file encryption and tunnels (what clients here can offer)")
    for name, version in probes.tls_libs():
        show(rules.tls_lib_finding(name, version))
    gv = probes.go_version()
    if gv:
        show(rules.go_finding(gv))
    for tool, av in probes.age_versions():
        show(rules.age_finding(tool, av))
    tv = probes.tailscale_version()
    if tv:
        show(rules.tailscale_finding(tv))

    section("Long-lived secrets on disk (files only stat'ed, never read)")
    found = probes.secret_files()
    openssl = probes.pq_openssl() if probe else ""
    for rel, what, host_ in found:
        if probe and openssl and host_:
            grp = probes.tls_pq_group(host_, openssl)
            if grp:
                show(Finding("INFO", f"~/{rel}: {what}; {host_} takes {grp} (if the tool that sends it does too)",
                             "secrets"))
            elif grp == "":
                show(Finding("ACT", f"~/{rel}: {what}; {host_} classical TLS only: rotate first, shortest lifetime",
                             "secrets"))
            else:
                show(Finding("CHECK", f"~/{rel}: {what}; {host_} unreachable from here (offline or proxy): not measured",
                             "secrets"))
        else:
            show(Finding("CHECK", f"~/{rel}: {what}" + (f" (sent to {host_})" if host_ else ""), "secrets"))
    if not found:
        show(Finding("OK", "none of the usual credential files"))
    elif not probe:
        print("  (run with --probe to test which of these services take post-quantum TLS)")
    elif not openssl:
        show(Finding("CHECK", "no OpenSSL 3.5+ found: install one (brew install openssl@3) to probe services",
                     "tls-clients"))

    section("Wallets")
    wallet_hits = probes.wallets()
    for rel in wallet_hits:
        show(Finding("CHECK", f"~/{rel}: wallet data present", "wallets"))
    if not wallet_hits:
        show(Finding("INFO", "no desktop/CLI wallet folders found (browser and hardware wallets are not visible here)"))
    summary()
    return 0


def tls(hosts: list) -> int:
    parsed = []
    for spec in hosts:
        host, port = rules.parse_host_port(spec)
        if not port or not rules.is_valid_host(host):
            print(f"invalid host or port: {spec!r}")
            return 2
        parsed.append((host, port))
    pq_ssl = probes.pq_openssl()
    openssl = pq_ssl
    if not openssl:
        found = probes.find_openssl()
        openssl = found[0][0] if found else ""
    for host, port in parsed:
        label = host if port == 443 else (f"[{host}]:{port}" if ":" in host else f"{host}:{port}")
        section(label)
        if pq_ssl:
            grp = probes.tls_pq_group(host, pq_ssl, port)
            if grp:
                show(Finding("OK", f"{label}: negotiates {grp}"))
            elif grp == "":
                show(Finding("ACT", f"{label}: no post-quantum key exchange (recordings of this traffic are "
                             "exposed)", "servers"))
            else:
                show(Finding("CHECK", f"{label}: no TLS connection (unreachable, wrong name, proxy)"))
                continue
        else:
            show(Finding("CHECK", "no OpenSSL 3.5+ found: post-quantum key exchange not checked "
                         "(brew install openssl@3)", "tls-clients"))
        for f in rules.chain_findings(label, probes.tls_chain(host, openssl, port) if openssl else []):
            show(f)
    summary()
    return 0


def ssh(args: list) -> int:
    allow_match_exec = False
    hosts = []
    for a in args:
        if a == "--allow-match-exec":
            allow_match_exec = True
        elif a.startswith("-"):
            print(f"unknown option: {a}")
            return 2
        elif not rules.is_valid_host(a):
            print(f"invalid host: {a!r}")
            return 2
        else:
            hosts.append(a)
    if not hosts:
        print(__doc__.strip())
        return 2
    has_match_exec, cfg_findings = rules.ssh_config_findings(probes.ssh_config_text())
    if has_match_exec and not allow_match_exec:
        section("SSH config guard")
        for f in cfg_findings:
            if f.level == "CHECK":
                show(f)
        summary()
        return 2
    supported = probes.ssh_supported_kex()
    line = rules.suggest_kex_line(supported)
    pq_list = line.split("^", 1)[1] if line else ""
    for host in hosts:
        section(host)
        negotiated, hostkey = rules.parse_ssh_kex_line(probes.ssh_probe(host))
        pq_ok = None
        if pq_list and negotiated and negotiated not in rules.PQ_KEX:
            pq_try, _ = rules.parse_ssh_kex_line(probes.ssh_probe(host, pq_list))
            pq_ok = pq_try in rules.PQ_KEX
        for f in rules.ssh_server_findings(host, negotiated, pq_ok, hostkey):
            show(f)
    summary()
    return 0


def github(user: str) -> int:
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", user):
        print(f"not a GitHub username: {user!r}")
        return 2
    section(f"github.com/{user}.keys")
    try:
        keys = probes.github_keys(user)
    except OSError as e:
        print(f"  could not read the keys: {e}")
        return 1
    for label, t, bits in keys:
        show(rules.key_finding(label, t, bits))
    if not keys:
        print("  no public SSH keys on this account")
    summary()
    return 0


def scan(target: str) -> int:
    root = Path(target)
    if not root.is_dir():
        print(f"not a directory: {target!r}")
        return 2
    section(f"Project scan: {root} (matched tokens only; secrets/keys skipped)")
    hits, truncated = probes.scan_project(root)
    if not hits:
        show(Finding("OK", "no weak-curve, TLS-pinning, age-X25519, pairing, auth-signing or legacy-DH tokens matched"))
        summary()
        return 0
    by_cat = Counter(cat for _, _, cat, _ in hits)
    for cat, count in sorted(by_cat.items()):
        level = "ACT" if cat in ("tls-pinning", "legacy-dh-dsa") else "CHECK"
        fix = "tls-clients" if cat == "tls-pinning" else "projects"
        show(Finding(level, f"{cat}: {count} match(es)", fix))
    for rel, lineno, cat, token in hits:
        print(f"    {rel}:{lineno}  [{cat}] {token}")
    if truncated:
        print("  (output capped at 200 matches; narrow the directory to see more)")
    summary()
    return 0


def main(argv: list) -> int:
    reset_state()
    cmd, rest = (argv[0], argv[1:]) if argv else ("help", [])
    if cmd == "local":
        return local(rest)
    if cmd == "tls" and rest:
        return tls(rest)
    if cmd == "ssh" and rest:
        return ssh(rest)
    if cmd == "github" and len(rest) == 1:
        return github(rest[0])
    if cmd == "scan" and len(rest) == 1:
        return scan(rest[0])
    print(__doc__.strip())
    return 0 if cmd in ("help", "-h", "--help") else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
