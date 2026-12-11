import unittest

from clipforge.studio.licensing import (
    DEFAULT_SIGNING_SECRET,
    generate_license_key,
    get_machine_fingerprint,
    verify_license_key,
)


class TestLicensing(unittest.TestCase):
    def test_machine_fingerprint_is_deterministic(self):
        fp1 = get_machine_fingerprint()
        fp2 = get_machine_fingerprint()
        self.assertEqual(fp1, fp2)
        self.assertGreaterEqual(len(fp1), 10)

    def test_valid_device_bound_key_verifies_and_mismatched_machine_fails(self):
        fp = get_machine_fingerprint()
        key = generate_license_key(
            customer_name="Ali Raza",
            machine_id=fp,
            tier="PRO",
            secret=DEFAULT_SIGNING_SECRET,
        )
        self.assertTrue(key.startswith("CF2-"))
        ok, info = verify_license_key(key, machine_id=fp, secret=DEFAULT_SIGNING_SECRET)
        self.assertTrue(ok, msg=info)
        self.assertEqual(info["tier"], "PRO")
        self.assertEqual(info["customer"], "ALIRAZA")

        # Tamper or wrong machine must fail
        ok_wrong, msg_wrong = verify_license_key(key, machine_id="OTHERPC9999", secret=DEFAULT_SIGNING_SECRET)
        self.assertFalse(ok_wrong)
        self.assertIn("machine", msg_wrong["reason"].lower())

        tampered = key[:-4] + "XXXX"
        ok_tamper, _ = verify_license_key(tampered, machine_id=fp, secret=DEFAULT_SIGNING_SECRET)
        self.assertFalse(ok_tamper)

    def test_revoked_or_wildcard_keys(self):
        key = generate_license_key(
            customer_name="Creator",
            machine_id="*",
            tier="AGENCY",
            secret=DEFAULT_SIGNING_SECRET,
        )
        ok, info = verify_license_key(key, machine_id="ANYMACHINE123", secret=DEFAULT_SIGNING_SECRET)
        self.assertTrue(ok)
        self.assertEqual(info["machine"], "*")

        ok_rev, info_rev = verify_license_key(
            key,
            machine_id="ANYMACHINE123",
            secret=DEFAULT_SIGNING_SECRET,
            revoked_keys={key},
        )
        self.assertFalse(ok_rev)
        self.assertIn("revoked", info_rev["reason"].lower())


if __name__ == "__main__":
    unittest.main()
