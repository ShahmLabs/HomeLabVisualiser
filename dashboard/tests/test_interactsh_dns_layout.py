import hashlib
import unittest

from network import CALLBACK_IP, ttl_layout, ttl_patch

CALLBACK = (
    "\ncallbacks.lab.home.arpa:53 {\n"
    "    errors\n"
    "    reload 30s 5s\n"
    f"    forward . {CALLBACK_IP}:8053\n"
    "}\n"
)

def original():
    result = []
    for zone in ("home.arpa", "lab.home.arpa"):
        result.extend([
            zone + ":53 {",
            "    errors",
            "    reload 30s 5s",
        ])
        for kind in ("A", "AAAA", "HTTPS"):
            result.append(f"    template IN {kind} {zone} {{")
            result.append(
                '        match "^[^.]+[.]'
                + zone.replace(".", "[.]")
                + '[.]$"'
            )
            if kind == "A":
                result.append(
                    '        answer "{{ .Name }} 60 IN A 100.64.0.1"'
                )
            else:
                result.append("        rcode NOERROR")
            result.append("    }")
        result.append("}")
    return "\n".join(result) + "\n"

def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()

class InteractshDNSLayoutTests(unittest.TestCase):

    def test_original_layout(self):
        text = original()
        ttl_layout(text, digest(text))

    def test_callback_layout(self):
        text = original() + CALLBACK
        nodes, positions = ttl_layout(text, digest(text))
        self.assertEqual(len(nodes["nodes"]), 2)
        self.assertEqual(len(positions), 2)

    def test_preserve_callback(self):
        for ending in ("\n", "\r\n"):
            text = (original() + CALLBACK).replace("\n", ending)
            old, new = ttl_patch(
                text,
                digest(text),
                "dns:*.lab.home.arpa",
                120,
                include_bytes=True,
            )
            self.assertEqual(old, text.encode())
            expected = text.replace(
                '60 IN A 100.64.0.1',
                '120 IN A 100.64.0.1',
                2,
            )
            self.assertEqual(
                new.decode().split("lab.home.arpa:53 {")[0],
                text.split("lab.home.arpa:53 {")[0],
            )
            self.assertTrue(
                new.endswith(CALLBACK.replace("\n", ending).encode())
            )
            self.assertEqual(new.count(b"120 IN A"), 1)

    def test_wrong_upstream_rejected(self):
        text = original() + CALLBACK.replace(
            f"{CALLBACK_IP}:8053", ("192.0.2.4:8053" if CALLBACK_IP != "192.0.2.4" else "192.0.2.5:8053")
        )
        with self.assertRaises(ValueError):
            ttl_layout(text, digest(text))

    def test_duplicate_zone_rejected(self):
        text = original() + CALLBACK + CALLBACK
        with self.assertRaises(ValueError):
            ttl_layout(text, digest(text))

    def test_unknown_directive_rejected(self):
        text = original() + CALLBACK.replace(
            "    errors", "    errors\n    log"
        )
        with self.assertRaises(ValueError):
            ttl_layout(text, digest(text))

    def test_stale_fingerprint_rejected(self):
        text = original() + CALLBACK
        with self.assertRaises(ValueError):
            ttl_patch(text, "0" * 64, "dns:*.lab.home.arpa", 120)

if __name__ == "__main__":
    unittest.main()
