import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/security/crypto-exposure/scripts"
sys.path.insert(0, str(SCRIPTS))

import probes  # noqa: E402
import rules  # noqa: E402

APPLE_CONF = """# Default algorithms favoring higher-performance FIPS algorithms
Ciphers ^aes128-gcm@openssh.com,aes256-gcm@openssh.com
KexAlgorithms ^ecdh-sha2-nistp256
MACs ^hmac-sha2-256-etm@openssh.com,hmac-sha2-256
"""
DEFAULT_KEX = ["mlkem768x25519-sha256", "sntrup761x25519-sha512", "sntrup761x25519-sha512@openssh.com",
               "curve25519-sha256", "ecdh-sha2-nistp256"]


def cli(*args, env=None):
    return subprocess.run([sys.executable, str(SCRIPTS / "crypto_exposure.py"), *args],
                          capture_output=True, text=True, timeout=120, env=env)


class SshClientRules(unittest.TestCase):
    def test_macos_crypto_conf_puts_p256_first_and_is_flagged(self):
        f = rules.crypto_conf_finding(APPLE_CONF)
        self.assertEqual(f.level, "ACT")
        self.assertIn("ecdh-sha2-nistp256", f.text)
        self.assertEqual(f.fix, "ssh-client-kex")
        # Also handles Keyword=Value and case-insensitive syntax
        f_eq = rules.crypto_conf_finding("kexalgorithms=^ecdh-sha2-nistp256\n")
        self.assertEqual(f_eq.level, "ACT")

    def test_crypto_conf_clears_once_the_user_file_overrides_it(self):
        f = rules.crypto_conf_finding(APPLE_CONF, "mlkem768x25519-sha256")
        self.assertEqual(f.level, "INFO")
        self.assertIn("overridden", f.text)

    def test_crypto_conf_that_keeps_a_hybrid_first_is_fine(self):
        self.assertIsNone(rules.crypto_conf_finding("KexAlgorithms ^mlkem768x25519-sha256\n"))
        self.assertIsNone(rules.crypto_conf_finding(""))

    def test_strict_classical_crypto_conf_is_flagged(self):
        self.assertEqual(rules.crypto_conf_finding("KexAlgorithms ecdh-sha2-nistp256\n").level, "ACT")

    def test_effective_order_decides(self):
        self.assertEqual(rules.ssh_client_kex_finding(DEFAULT_KEX).level, "OK")
        apple = ["ecdh-sha2-nistp256"] + DEFAULT_KEX[:3]
        self.assertEqual(rules.ssh_client_kex_finding(apple).fix, "ssh-client-kex")
        self.assertEqual(rules.ssh_client_kex_finding(["curve25519-sha256"]).fix, "update")
        self.assertEqual(rules.ssh_client_kex_finding([]).level, "CHECK")

    def test_suggested_line_uses_only_names_this_ssh_knows_and_keeps_9x_alias(self):
        v10 = ["curve25519-sha256", "sntrup761x25519-sha512@openssh.com", "sntrup761x25519-sha512",
               "mlkem768x25519-sha256", "ecdh-sha2-nistp256"]
        v96 = ["curve25519-sha256", "sntrup761x25519-sha512@openssh.com", "ecdh-sha2-nistp256"]
        self.assertEqual(
            rules.suggest_kex_line(v10),
            "KexAlgorithms ^mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com",
        )
        self.assertEqual(rules.suggest_kex_line(v96), "KexAlgorithms ^sntrup761x25519-sha512@openssh.com")
        self.assertEqual(rules.suggest_kex_line(["curve25519-sha256"]), "")
        apple = ["ecdh-sha2-nistp256", "mlkem768x25519-sha256"]
        self.assertIn("^mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com",
                      rules.ssh_client_kex_finding(apple, v10).text)
        self.assertNotIn("mlkem", rules.ssh_client_kex_finding(["ecdh-sha2-nistp256"] + v96, v96).text.split("Add")[1])

    def test_ssh_config_detects_match_exec_equals_syntax_and_includes(self):
        cfg = """
Host=old-switch
  KexAlgorithms=+diffie-hellman-group14-sha1

Match host legacy-box
  KexAlgorithms diffie-hellman-group14-sha256

Match all
  KexAlgorithms ^mlkem768x25519-sha256

Match host *.corp exec="test -f /tmp/flag"
  User admin
"""
        has_exec, findings = rules.ssh_config_findings(cfg)
        self.assertTrue(has_exec)
        self.assertTrue(any(f.level == "CHECK" and "Match exec" in f.text for f in findings))
        info_text = " ".join(f.text for f in findings if f.level == "INFO")
        self.assertIn("old-switch", info_text)
        self.assertIn("Match host legacy-box", info_text)

        # Include recursion catches Match exec / !exec inside quoted paths & paths with spaces,
        # and splices inline so Host blocks never leak across file boundaries.
        with tempfile.TemporaryDirectory() as tmp:
            ssh_dir = Path(tmp) / ".ssh"
            conf_d = ssh_dir / "dir with spaces"
            conf_d.mkdir(parents=True)
            (ssh_dir / "global.conf").write_text("KexAlgorithms ^ecdh-sha2-nistp256\n")
            (ssh_dir / "config").write_text(
                'Include "global.conf"\n'
                'Host legacy-box\n'
                '  User foo\n'
                'Include "dir with spaces/*.conf"\n'
            )
            (conf_d / "10-exec.conf").write_text('Match !exec "true"\n  User bob\n')
            combined = probes.read_ssh_config_tree(ssh_dir / "config")
            has_inc_exec, inc_findings = rules.ssh_config_findings(combined)
            self.assertTrue(has_inc_exec)
            # global.conf was included at top-level (*), so it must NOT be blamed on legacy-box
            self.assertFalse(any("legacy-box" in f.text for f in inc_findings))

        has_neg_exec, _ = rules.ssh_config_findings('Match host * !exec="true"\n')
        self.assertTrue(has_neg_exec)

        # Mid-line '#' is literal in OpenSSH (not a comment): must still catch Match exec and Include dirs with '#'
        has_hash_exec, _ = rules.ssh_config_findings('Match host foo#bar exec "true"\n  User alice\n')
        self.assertTrue(has_hash_exec)
        with tempfile.TemporaryDirectory() as tmp:
            ssh_dir = Path(tmp) / ".ssh"
            hash_dir = ssh_dir / "dir#hash"
            hash_dir.mkdir(parents=True)
            (ssh_dir / "config").write_text('Include "dir#hash/*.conf"\n')
            (hash_dir / "x.conf").write_text('Match exec "true"\n')
            has_dir_hash_exec, _ = rules.ssh_config_findings(probes.read_ssh_config_tree(ssh_dir / "config"))
            self.assertTrue(has_dir_hash_exec)

        # System config per-host KexAlgorithms (after FILE_RESET) must not be blamed on ~/.ssh/config,
        # while system Match exec must still be caught.
        sys_only = "\x00FILE_RESET\nHost sys-legacy\n  KexAlgorithms diffie-hellman-group14-sha256\n"
        has_sys_exec, sys_findings = rules.ssh_config_findings(sys_only)
        self.assertFalse(has_sys_exec)
        self.assertEqual(sys_findings, [])
        has_sys_exec2, _ = rules.ssh_config_findings("\x00FILE_RESET\nMatch exec \"true\"\n")
        self.assertTrue(has_sys_exec2)

    def test_sshd_findings_clears_when_strict_pq_configured(self):
        self.assertEqual(rules.sshd_findings(False)[0].level, "OK")
        strict = rules.sshd_findings(True, ["mlkem768x25519-sha256", "sntrup761x25519-sha512@openssh.com"],
                                     [("ssh_host_mldsa44_ed25519_key.pub", "MLDSA44-ED25519", 0)])
        self.assertEqual([f.level for f in strict], ["OK", "OK"])
        mixed = rules.sshd_findings(True, ["ecdh-sha2-nistp256", "mlkem768x25519-sha256"],
                                    [("ssh_host_ed25519_key.pub", "ED25519", 256)])
        self.assertEqual([f.level for f in mixed], ["CHECK", "INFO"])
        self.assertEqual(mixed[0].fix, "sshd")

    def test_openssh_thresholds(self):
        self.assertEqual(rules.parse_openssh_version("OpenSSH_10.3p1, LibreSSL 3.3.6"), (10, 3))
        self.assertIsNone(rules.parse_openssh_version("command not found"))
        levels = lambda v: [f.level for f in rules.openssh_findings(v)]  # noqa: E731
        self.assertEqual(levels((8, 9)), ["ACT", "INFO"])
        self.assertEqual(levels((9, 6)), ["INFO", "INFO"])
        self.assertEqual(levels((10, 6)), ["OK"])

    def test_server_probe_separates_client_order_from_server_support(self):
        out = "debug1: kex: algorithm: ecdh-sha2-nistp256\ndebug1: kex: host key algorithm: ssh-ed25519\n"
        kex, hk = rules.parse_ssh_kex_line(out)
        self.assertEqual((kex, hk), ("ecdh-sha2-nistp256", "ssh-ed25519"))
        client_fault = rules.ssh_server_findings("h", kex, True, hk)
        self.assertEqual(client_fault[0].fix, "ssh-client-kex")
        server_fault = rules.ssh_server_findings("h", "curve25519-sha256", False, "")
        self.assertEqual(server_fault[0].fix, "sshd")
        self.assertEqual(rules.ssh_server_findings("h", "mlkem768x25519-sha256", True, "")[0].level, "OK")
        self.assertEqual(rules.ssh_server_findings("h", "", None, "")[0].level, "CHECK")
        self.assertEqual(rules.ssh_server_findings("h", "curve25519-sha256", None, "")[0].fix, "update")
        self.assertEqual(rules.ssh_server_findings("h", kex, True, hk)[1].level, "INFO")


class KeyRules(unittest.TestCase):
    def test_key_types_hardware_sk_and_unknown_rsa_size(self):
        cases = {
            ("ED25519", 256): "CHECK", ("ED25519-SK", 256): "CHECK", ("ECDSA", 256): "CHECK",
            ("ECDSA-SK", 256): "CHECK", ("ecdsa-sha2-nistp384", 0): "OK", ("ECDSA", 521): "OK",
            ("RSA", 0): "CHECK", ("RSA", 1024): "ACT", ("RSA", 2048): "CHECK", ("RSA", 4096): "OK",
            ("DSA", 1024): "ACT", ("ssh-mldsa44-ed25519", 0): "OK",
        }
        for (t, bits), level in cases.items():
            self.assertEqual(rules.key_finding("k", t, bits).level, level, (t, bits))
        sk = rules.key_finding("yubi.pub", "ED25519-SK", 256)
        self.assertIn("hardware FIDO", sk.text)
        sk_ecdsa = rules.key_finding("yubi2.pub", "ECDSA-SK", 256)
        self.assertIn("hardware FIDO", sk_ecdsa.text)

    def test_gpg_colons_validity_rfc9980_keygrip_fallback_and_fix_anchor(self):
        # RFC 9980 IDs: 30/31=ML-DSA, 32-34=SLH-DSA, 35/36=ML-KEM
        text = ("sec:u:255:22:AAAA:1700000000:1800000000::u:::scSC:::+::ed25519:::0:\n"
                "ssb:u:255:18:BBBB:1700000000::::::e:::+::cv25519::\n"
                "sec:u:2048:1:CCCC:1700000000:::u:::scESC:::+:::::0:\n"
                "ssb:e:768:8:DDDD:1700000000:1700000001:::::e:::+::ky768_cv25519:8:\n"
                "ssb:r:255:22:EEEE:1700000000::::::s:::+::ed25519::\n"
                "sec:u:0:30:F001:1700000000::::::sc:::+::::\n"
                "sec:u:0:32:F003:1700000000::::::sc:::+::::\n"
                "ssb:u:0:35:F002:1700000000::::::e:::+::::\n")
        keys = rules.parse_gpg_colons(text)
        self.assertEqual(keys[5][1], "ML-DSA-65+Ed25519")
        self.assertEqual(keys[6][1], "SLH-DSA-SHAKE-128s")
        self.assertEqual(keys[7][1], "ML-KEM-768+X25519")
        findings = [rules.gpg_finding(*k) for k in keys]
        self.assertEqual([f.level for f in findings], ["CHECK", "CHECK", "CHECK", "INFO", "INFO", "OK", "OK", "OK"])
        self.assertEqual(findings[2].fix, "gpg")
        self.assertIn("expired", findings[3].text)
        self.assertIn("revoked", findings[4].text)
        self.assertNotIn("  (", findings[3].text)
        # RFC 9580 standalone curveless Ed25519 does not repeat algorithm name
        rfc9580_ed = rules.gpg_finding("sec", "Ed25519", 255, "", "u")
        self.assertEqual(rfc9580_ed.level, "CHECK")
        self.assertNotIn("Ed25519 Ed25519", rfc9580_ed.text)

        # Fallback when gpg-agent is not running: supports single and comma-separated GnuPG 2.5 composite keygrips
        pub_colons = (
            "pub:u:255:22:AAAA:1700000000:::u:::scSC:::::ed25519:::0:\n"
            "fpr:::::::::1111:\n"
            "grp:::::::::DEADBEEF1111:\n"
            "sub:u:768:8:BBBB:1700000000::::::e:::::ky768_bp256:8 23:\n"
            "grp:::::::::F09E4ED8DF4DD704,E387CCD9BA08EEE3:\n"
            "pub:u:4096:1:OTHER:1700000000:::u:::sc:::::::\n"
            "grp:::::::::999999999999:\n"
        )
        matched = rules.parse_gpg_public_for_keygrips(pub_colons, {"DEADBEEF1111", "F09E4ED8DF4DD704"})
        self.assertEqual(len(matched), 2)
        self.assertEqual([(m[0], m[1], m[3]) for m in matched],
                         [("sec", "EdDSA", "ed25519"), ("ssb", "Kyber", "ky768_bp256")])

    def test_gpg_kyber_subkey_is_post_quantum(self):
        keys = rules.parse_gpg_colons("ssb:u:768:8:959BF3F3CD2163F4:1796509765:1796596165:::::e:::+::ky768_cv25519:8:\n")
        self.assertEqual(keys, [("ssb", "Kyber", 768, "ky768_cv25519", "u")])
        self.assertEqual(rules.gpg_finding(*keys[0]).level, "OK")

    def test_tailscale_and_age_thresholds(self):
        self.assertEqual(rules.tailscale_finding("1.106.2").level, "OK")
        self.assertEqual(rules.tailscale_finding("1.98.0").fix, "vpn")
        self.assertEqual(rules.tailscale_finding("").level, "INFO")
        self.assertEqual(rules.age_finding("age", "v1.4.0").level, "OK")
        self.assertEqual(rules.age_finding("age", "v1.2.1").level, "CHECK")
        self.assertEqual(rules.age_finding("rage", "rage 0.13.0").level, "OK")
        self.assertEqual(rules.age_finding("rage", "rage 0.11.1").level, "CHECK")

    def test_keygen_line_parsing(self):
        out = "256 SHA256:abc me@host (ED25519)\n3072 SHA256:def a comment with spaces (RSA)\n"
        self.assertEqual(probes.parse_keygen_lines(out),
                         [(256, "me@host", "ED25519"), (3072, "a comment with spaces", "RSA")])

    @unittest.skipUnless(shutil.which("ssh-keygen"), "needs ssh-keygen")
    def test_ssh_dir_lists_types_cert_ca_and_orphans(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-C", "alice@mac", "-N", "",
                            "-f", str(d / "id_test")], check=True)
            (d / "authorized_keys").write_text((d / "id_test.pub").read_text())
            (d / "orphan").write_text((d / "id_test").read_text())
            (d / "id_test").unlink()
            # Sign RSA-3072 user keys with P-256 CA and RSA-4096 CA to verify exact CA key inspection
            subprocess.run(["ssh-keygen", "-q", "-t", "ecdsa", "-b", "256", "-N", "",
                            "-f", str(d / "ca_p256")], check=True)
            subprocess.run(["ssh-keygen", "-q", "-t", "rsa", "-b", "4096", "-N", "",
                            "-f", str(d / "ca_rsa4096")], check=True)
            subprocess.run(["ssh-keygen", "-q", "-t", "rsa", "-b", "3072", "-N", "",
                            "-f", str(d / "user1")], check=True)
            subprocess.run(["ssh-keygen", "-q", "-t", "rsa", "-b", "3072", "-N", "",
                            "-f", str(d / "user2")], check=True)
            subprocess.run(["ssh-keygen", "-q", "-s", str(d / "ca_p256"), "-I", "u1", "-n", "alice",
                            str(d / "user1.pub")], check=True, capture_output=True)
            subprocess.run(["ssh-keygen", "-q", "-s", str(d / "ca_rsa4096"), "-I", "u2", "-n", "alice",
                            str(d / "user2.pub")], check=True, capture_output=True)
            # Multi-entry authorized_keys: regular key + cert with quoted options (RSA-4096 CA) + cert (P-256 CA)
            ak = (
                (d / "id_test.pub").read_text().strip() + "\n"
                + 'from="10.0.0.1",command="echo hi" ' + (d / "user2-cert.pub").read_text().strip() + "\n"
                + (d / "user1-cert.pub").read_text().strip() + "\n"
            )
            (d / "authorized_keys").write_text(ak)
            found, orphans, cert_cas = probes.ssh_dir_keys(d)
        self.assertIn(("authorized_keys (alice@mac)", "ED25519"), [(l, t) for l, t, _ in found])
        self.assertIn(("id_test.pub", "ED25519"), [(l, t) for l, t, _ in found])
        self.assertEqual(orphans, ["orphan"])
        by_label = {label: rules.ssh_cert_ca_finding(label, t, b) for label, t, b in cert_cas}
        self.assertEqual(by_label["user1-cert.pub"].level, "CHECK")
        self.assertIn("P-256", by_label["user1-cert.pub"].text)
        self.assertEqual(by_label["user2-cert.pub"].level, "OK")
        self.assertIn("RSA 4096", by_label["user2-cert.pub"].text)
        ak_cas = [rules.ssh_cert_ca_finding(l, t, b) for l, t, b in cert_cas if l.startswith("authorized_keys")]
        self.assertEqual(len(ak_cas), 2)
        self.assertEqual([f.level for f in ak_cas], ["OK", "CHECK"])
        self.assertIn("RSA 4096", ak_cas[0].text)
        self.assertIn("P-256", ak_cas[1].text)


class TlsRules(unittest.TestCase):
    def test_tls_libraries(self):
        self.assertEqual(rules.tls_lib_finding("x", "OpenSSL 3.5.9").level, "OK")
        self.assertEqual(rules.tls_lib_finding("x", "OpenSSL 4.1.0").level, "OK")
        self.assertEqual(rules.tls_lib_finding("x", "OpenSSL 3.0.13").level, "CHECK")
        self.assertEqual(rules.tls_lib_finding("x", "LibreSSL 3.3.6").level, "CHECK")
        self.assertEqual(rules.tls_lib_finding("x", "SecureTransport").level, "CHECK")
        self.assertEqual(rules.tls_lib_finding("x", "GnuTLS 3.8.8").level, "INFO")
        self.assertEqual(rules.tls_lib_finding("x", "GnuTLS 3.8.7").level, "CHECK")
        self.assertEqual(rules.go_finding("go version go1.24.1 linux/amd64").level, "OK")
        self.assertEqual(rules.go_finding("go version go1.23.4 darwin/arm64").level, "ACT")

    def test_host_port_parsing_and_s_client_formatting(self):
        self.assertEqual(rules.parse_host_port("example.com"), ("example.com", 443))
        self.assertEqual(rules.parse_host_port("api.example.com:8443"), ("api.example.com", 8443))
        self.assertEqual(rules.parse_host_port("https://user:pw@api.example.com:8443/v1?x=1"), ("api.example.com", 8443))
        self.assertEqual(rules.parse_host_port("https://example.com?x=1"), ("example.com", 443))
        self.assertEqual(rules.parse_host_port("[::1]:8443"), ("::1", 8443))
        self.assertEqual(rules.parse_host_port("::1"), ("::1", 443))
        for bad in ("example.com:99999", "example.com:0", "example.com:abc", "example.com:",
                    "example.com:²", "[::1]:99999", "[::1]:abc", "[foo"):
            self.assertEqual(rules.parse_host_port(bad), ("", 0), bad)
        self.assertFalse(rules.is_valid_host("-help"))
        self.assertFalse(rules.is_valid_host("example.com:abc"))
        v6_cmd = probes._s_client_base("openssl", "::1", 8443)
        self.assertIn("[::1]:8443", v6_cmd)
        self.assertNotIn("-servername", v6_cmd)
        dns_cmd = probes._s_client_base("openssl", "example.com", 443)
        self.assertIn("-servername", dns_cmd)

    def test_x509_cn_parsing_handles_escaped_commas_and_missing_cn(self):
        self.assertEqual(rules.parse_x509_cn("subject=CN=Foo\\, Inc.,O=Bar"), "Foo, Inc.")
        self.assertEqual(rules.parse_x509_cn("subject=O=NoCN Org,C=US"), "O=NoCN Org,C=US")

    def test_chain_rule_targets_ca_keys_not_the_leaf(self):
        bad = rules.chain_findings("h", [("h", "EC", "P-256"), ("WE1", "EC", "P-256"), ("R4", "EC", "P-384")])
        self.assertIn("ACT", [f.level for f in bad])
        self.assertTrue(any("WE1" in f.text for f in bad if f.level == "ACT"))
        good = rules.chain_findings("h", [("h", "EC", "P-256"), ("YE1", "EC", "P-384")])
        self.assertEqual([f.level for f in good], ["INFO", "OK"])
        ed_ca = rules.chain_findings("h", [("h", "RSA", 3072), ("EdCA", "ED25519", 256)])
        self.assertIn("ACT", [f.level for f in ed_ca])
        ed448_ca = rules.chain_findings("h", [("h", "RSA", 3072), ("Ed448CA", "ED448", 448)])
        self.assertIn("ACT", [f.level for f in ed448_ca])
        k1_ca = rules.chain_findings("h", [("h", "RSA", 3072), ("K1CA", "EC", "secp256k1")])
        self.assertIn("ACT", [f.level for f in k1_ca])
        rsa2048_ca = rules.chain_findings("h", [("h", "RSA", 3072), ("OldCA", "RSA", 2048)])
        self.assertEqual([f.level for f in rsa2048_ca], ["INFO", "OK"])
        self.assertEqual(rules.chain_findings("h", [])[0].level, "CHECK")
        leaf_only = rules.chain_findings("h", [("h", "RSA", 2048)])
        self.assertEqual([f.level for f in leaf_only], ["CHECK"])

    def test_fix_order_follows_the_plan(self):
        found = ["keys", "sshd", "secrets", "ssh-client-kex"]
        self.assertEqual(sorted(found, key=rules.FIX_ORDER.index), ["ssh-client-kex", "secrets", "sshd", "keys"])

    @unittest.skipUnless(shutil.which("openssl"), "needs openssl")
    def test_parses_real_openssl_certificate_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            results = {}
            for name, keyopt in (("ec", ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1"]),
                                 ("rsa", ["-newkey", "rsa:3072"])):
                crt = os.path.join(tmp, name + ".pem")
                subprocess.run(["openssl", "req", "-x509", "-nodes", *keyopt, "-keyout", os.path.join(tmp, name + ".key"),
                                "-out", crt, "-subj", "/CN=test", "-days", "1"], check=True, capture_output=True)
                pems = rules.split_pems(Path(crt).read_text())
                text = subprocess.run(["openssl", "x509", "-noout", "-text"], input=pems[0],
                                      capture_output=True, text=True, check=True).stdout
                results[name] = rules.parse_x509_text(text)
        self.assertEqual(results["ec"], ("EC", "P-256"))
        self.assertEqual(results["rsa"], ("RSA", 3072))


@unittest.skipUnless(probes.pq_openssl(), "needs OpenSSL 3.5+")
class TlsProbeAgainstLocalServers(unittest.TestCase):
    """tls_pq must not report a classical handshake as post-quantum, and must accept any ML-KEM group and IPv6."""

    @classmethod
    def setUpClass(cls):
        cls.openssl = probes.pq_openssl()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.key, cls.crt = os.path.join(cls.tmp.name, "k.pem"), os.path.join(cls.tmp.name, "c.pem")
        subprocess.run([cls.openssl, "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-keyout", cls.key,
                        "-out", cls.crt, "-subj", "/CN=localhost", "-days", "1"], check=True, capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def serve(self, *extra, addr="127.0.0.1"):
        port = free_port(addr)
        bind = f"[{addr}]:{port}" if ":" in addr else f"{addr}:{port}"
        proc = subprocess.Popen([self.openssl, "s_server", "-accept", bind, "-cert", self.crt,
                                 "-key", self.key, "-www", *extra], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        for _ in range(50):
            try:
                socket.create_connection((addr, port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)
        return proc, port

    def check(self, extra, expected):
        proc, port = self.serve(*extra)
        try:
            self.assertIs(probes.tls_pq("127.0.0.1", self.openssl, port), expected)
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    def test_tls12_only_server_is_reachable_but_classical(self):
        self.check(["-tls1_2"], False)

    def test_classical_groups_only_is_refused(self):
        self.check(["-groups", "X25519:P-256"], False)

    def test_default_server_negotiates_the_hybrid(self):
        self.check([], True)

    def test_cnsa_p384_mlkem1024_server_is_recognised_as_pq(self):
        proc, port = self.serve("-groups", "SecP384r1MLKEM1024")
        try:
            self.assertEqual(probes.tls_pq_group("127.0.0.1", self.openssl, port), "SecP384r1MLKEM1024")
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    def test_ipv6_loopback_probe_succeeds(self):
        try:
            free_port("::1")
        except OSError:
            self.skipTest("IPv6 loopback unavailable")
        proc, port = self.serve(addr="::1")
        try:
            self.assertEqual(probes.tls_pq_group("::1", self.openssl, port), "X25519MLKEM768")
            self.assertEqual(len(probes.tls_chain("::1", self.openssl, port)), 1)
        finally:
            proc.terminate()
            proc.wait(timeout=5)

    def test_nothing_listening_is_unknown_not_classical(self):
        self.assertIsNone(probes.tls_pq("127.0.0.1", self.openssl, free_port()))


class ProjectScan(unittest.TestCase):
    def test_scan_prints_tokens_only_and_never_leaks_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text("ED25519_SIGNER_SECRET=SUPER_SECRET_DO_NOT_LEAK\n")
            (root / "prod.env").write_text("P-256=PROD_SECRET_DO_NOT_LEAK\n")
            (root / "prod.env.local").write_text("P-256=COMPOUND_ENV_SECRET\n")
            (root / "secret.json").write_text('{"k":"Ed25519_SECRET_JSON"}\n')
            (root / "secret-prod.yaml").write_text("key: P-256_DASH_SECRET\n")
            (root / "priv.key").write_text("secp256k1 SECRET_KEY_VALUE\n")
            (root / "priv.p8").write_text("secp256r1 P8_SECRET\n")
            (root / "id_ed25519_sk").write_text("Ed25519 SK_SECRET\n")
            (root / "app.ts").write_text(
                "const alg = 'ES256'; // ED25519_SECRET=TOP_SECRET_INLINE\n"
                "const tls = { curvePreferences: ['P-384'], ecdh_curves: 'X25519' };\n"
                "const zk = 'BLS12-381';\n"
                "const ageKey = 'age1ql3z7hjy54pw3hyww5ayyfg7zqgvc7w3j2elw8zmrj2kg5sfn9aqmcac8p';\n"
                "const pqKey = 'ssh-mldsa44-ed25519 X25519+ML-KEM-768 MLKEM768-X25519 X25519-MLKEM768';\n"
                "const auth = { sigstore: true, webauthn: 'passkey', nistp256: 1 };\n"
            )
            (root / "node_modules").mkdir()
            (root / "node_modules" / "lib.js").write_text("const curve = 'secp256k1';\n")
            hits, truncated = probes.scan_project(root)
            self.assertFalse(truncated)
            cats = {cat for _, _, cat, _ in hits}
            self.assertEqual(cats, {"curve-256", "tls-pinning", "pairing", "age-x25519", "auth-signing"})
            self.assertTrue(all(rel == "app.ts" for rel, _, _, _ in hits))
            self.assertFalse(any(line == 5 for _, line, _, _ in hits))
            rendered = " ".join(tok for _, _, _, tok in hits)
            for forbidden in ("SUPER_SECRET_DO_NOT_LEAK", "PROD_SECRET_DO_NOT_LEAK", "COMPOUND_ENV_SECRET",
                              "Ed25519_SECRET_JSON", "P-256_DASH_SECRET", "TOP_SECRET_INLINE",
                              "SECRET_KEY_VALUE", "P8_SECRET", "SK_SECRET"):
                self.assertNotIn(forbidden, rendered)


def free_port(addr="127.0.0.1"):
    fam = socket.AF_INET6 if ":" in addr else socket.AF_INET
    with socket.socket(fam) as s:
        s.bind((addr, 0))
        return s.getsockname()[1]


class Cli(unittest.TestCase):
    def test_local_runs_offline_and_reports_every_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = cli("local", env={**os.environ, "HOME": tmp})
        self.assertEqual(result.returncode, 0, result.stderr)
        for title in ("== SSH client", "== Keys", "== TLS libraries, file encryption and tunnels",
                      "== Long-lived secrets", "== Summary"):
            self.assertIn(title, result.stdout)
        self.assertIn("no public keys in ~/.ssh", result.stdout)

    def test_ssh_subcommand_blocks_match_exec_in_included_config(self):
        with tempfile.TemporaryDirectory() as tmp:
            ssh_dir = Path(tmp) / ".ssh"
            ssh_dir.mkdir()
            (ssh_dir / "config").write_text("Include sub.conf\n")
            (ssh_dir / "sub.conf").write_text('Match exec "touch /tmp/should_not_run"\n')
            res = cli("ssh", "example.com", env={**os.environ, "HOME": tmp})
        self.assertEqual(res.returncode, 2)
        self.assertIn("Match exec", res.stdout)

    def test_help_and_unknown_command_and_flags(self):
        self.assertEqual(cli("help").returncode, 0)
        unknown = cli("nope")
        self.assertEqual(unknown.returncode, 2)
        self.assertIn("crypto_exposure.py local", unknown.stdout)
        bad_flag = cli("local", "--bogus")
        self.assertEqual(bad_flag.returncode, 2)
        self.assertIn("unknown option", bad_flag.stdout)
        bad_tls = cli("tls", "-help")
        self.assertEqual(bad_tls.returncode, 2)
        self.assertIn("invalid host", bad_tls.stdout)
        bad_port = cli("tls", "example.com:99999")
        self.assertEqual(bad_port.returncode, 2)
        self.assertIn("invalid host", bad_port.stdout)


if __name__ == "__main__":
    unittest.main()
