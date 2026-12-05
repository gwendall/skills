#!/usr/bin/env python3
"""crypto-exposure: what on this machine still relies on 256-bit elliptic curves or
classical key exchange, and which fix in references/fixes.md applies. Read-only.

  crypto_exposure.py local [--ssh-host HOST] [--probe]   this machine (offline unless --probe)
  crypto_exposure.py tls HOST [HOST...]                  post-quantum key exchange + CA chain
  crypto_exposure.py ssh HOST                            what an ssh connection to HOST negotiates
  crypto_exposure.py github USER                         the public SSH keys of a GitHub account
"""
from __future__ import annotations

import os
import platform
import re
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import probes  # noqa: E402
import rules  # noqa: E402
from rules import Finding  # noqa: E402

TALLY = Counter()
FIXES = []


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


def local(args: list) -> None:
    i = args.index("--ssh-host") if "--ssh-host" in args else -1
    host = args[i + 1] if 0 <= i < len(args) - 1 else "github.com"
    probe = "--probe" in args
    section("Machine")
    mac = platform.mac_ver()[0]
    print(f"  {platform.system()} {mac or platform.release()} ({platform.machine()})")
    show(Finding("INFO", "keep the OS, OpenSSH, OpenSSL, browsers and runtimes on automatic updates", "update"))

    section(f"SSH client (effective settings for {host})")
    for f in rules.openssh_findings(rules.parse_openssh_version(probes.ssh_version())):
        show(f)
    conf = probes.ssh_effective(host)
    effective = [k for k in conf.get("kexalgorithms", "").split(",") if k]
    conf_finding = rules.crypto_conf_finding(probes.read_small("/etc/ssh/crypto.conf"), effective[0] if effective else "")
    if conf_finding:
        show(conf_finding)
    show(rules.ssh_client_kex_finding(effective, probes.ssh_supported_kex()))
    if conf.get("warnweakcrypto", "").startswith("no"):
        show(Finding("CHECK", f"WarnWeakCrypto is '{conf['warnweakcrypto']}': ssh will not warn on a classical "
                     "key exchange", "ssh-client-kex"))

    section("SSH server on this machine")
    if probes.sshd_listening():
        show(Finding("CHECK", "port 22 is open here: the client's order decides the key exchange, so a strict "
                     "server list is the only server-side lever", "sshd"))
    else:
        show(Finding("OK", "nothing listens on port 22"))

    section("Keys (types only; no private key is opened)")
    keys, orphans = probes.ssh_dir_keys(probes.HOME / ".ssh")
    for label, t, bits in keys + probes.agent_keys():
        show(rules.key_finding(label, t, bits))
    for name in orphans:
        show(Finding("INFO", f"~/.ssh/{name}: private key without .pub next to it (type not read)"))
    if not keys:
        show(Finding("INFO", "no public keys in ~/.ssh"))
    fmt, signing = probes.git_signing()
    if signing:
        show(Finding("INFO", f"git signs commits with {fmt or 'openpgp'} key {signing}", "keys"))
    for kind, algo, bits, curve in rules.parse_gpg_colons(probes.gpg_secret_keys()):
        show(rules.gpg_finding(kind, algo, bits, curve))

    section("TLS libraries and tunnels (what clients here can offer)")
    for name, version in probes.tls_libs():
        show(rules.tls_lib_finding(name, version))
    gv = probes.go_version()
    if gv:
        show(rules.go_finding(gv))
    tv = probes.tailscale_version()
    if tv:
        show(rules.tailscale_finding(tv))

    section("Long-lived secrets on disk (files only stat'ed, never read)")
    found = probes.secret_files()
    openssl = probes.pq_openssl() if probe else ""
    for rel, what, host_ in found:
        if probe and openssl and host_:
            pq = probes.tls_pq(host_, openssl)
            level, note = {True: ("INFO", "takes post-quantum TLS (if the tool that sends it does too)"),
                           False: ("ACT", "classical TLS only: rotate first, shortest lifetime"),
                           None: ("CHECK", "unreachable from here (offline or proxy): not measured")}[pq]
            show(Finding(level, f"~/{rel}: {what}; {host_} {note}", "secrets"))
        else:
            show(Finding("CHECK", f"~/{rel}: {what}" + (f" (sent to {host_})" if host_ else ""), "secrets"))
    if not found:
        show(Finding("OK", "none of the usual credential files"))
    elif not probe:
        print("  (run with --probe to test which of these services take post-quantum TLS)")
    elif not openssl:
        print("  (no OpenSSL 3.5+ found: install one to test the services)")

    section("Wallets")
    for rel in probes.wallets():
        show(Finding("CHECK", f"~/{rel}: wallet data present", "wallets"))
    if not probes.wallets():
        show(Finding("INFO", "no desktop wallet folders found (browser and hardware wallets are not visible here)"))
    summary()


def tls(hosts: list) -> None:
    openssl = probes.pq_openssl()
    if not openssl:
        print("No OpenSSL 3.5+ found: the post-quantum check needs one (brew install openssl@3, or the distro's).")
        found = probes.find_openssl()
        openssl = found[0][0] if found else ""
    for host in hosts:
        section(host)
        if openssl and probes.pq_openssl():
            pq = probes.tls_pq(host, openssl)
            show({True: Finding("OK", f"{host}: negotiates X25519MLKEM768"),
                  False: Finding("ACT", f"{host}: no post-quantum key exchange (recordings of this traffic are "
                                 "exposed)", "servers"),
                  None: Finding("CHECK", f"{host}: no TLS connection (unreachable, wrong name, proxy)")}[pq])
        for f in rules.chain_findings(host, probes.tls_chain(host, openssl) if openssl else []):
            show(f)
    summary()


def ssh(host: str) -> None:
    section(host)
    negotiated, hostkey = rules.parse_ssh_kex_line(probes.ssh_probe(host))
    line = rules.suggest_kex_line(probes.ssh_supported_kex())
    pq_ok = None
    if line and negotiated and negotiated not in rules.PQ_KEX:
        pq_try, _ = rules.parse_ssh_kex_line(probes.ssh_probe(host, line.split("^", 1)[1]))
        pq_ok = pq_try in rules.PQ_KEX
    for f in rules.ssh_server_findings(host, negotiated, pq_ok, hostkey):
        show(f)
    summary()


def github(user: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})", user):
        print(f"not a GitHub username: {user!r}")
        return
    section(f"github.com/{user}.keys")
    try:
        keys = probes.github_keys(user)
    except OSError as e:
        print(f"  could not read the keys: {e}")
        return
    for label, t, bits in keys:
        show(rules.key_finding(label, t, bits))
    if not keys:
        print("  no public SSH keys on this account")
    summary()


def main(argv: list) -> int:
    cmd, rest = (argv[0], argv[1:]) if argv else ("help", [])
    if cmd == "local":
        local(rest)
    elif cmd == "tls" and rest:
        tls(rest)
    elif cmd == "ssh" and rest:
        ssh(rest[0])
    elif cmd == "github" and rest:
        github(rest[0])
    else:
        print(__doc__.strip())
        return 0 if cmd in ("help", "-h", "--help") else 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
