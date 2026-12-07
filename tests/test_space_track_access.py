import unittest

from auth_rules import provider_access


class SpaceTrackAccessTest(unittest.TestCase):
    def test_only_provider_portal(self):
        for operation in ("search", "download"):
            with self.subTest(operation=operation):
                info = provider_access("space_track", operation)
                self.assertEqual(info["status"], "sign_in_required")
                self.assertEqual(info["route"], "registered_api")
                self.assertEqual(info["adapter_state"], "policy_only")
                self.assertEqual(info["portal_url"], "https://www.space-track.org/")
                self.assertEqual(info["registration_url"], "https://www.space-track.org/auth/createAccount")
                self.assertNotIn("local_config_variable", info)
                self.assertNotIn("local_config_variables", info)

    def test_unlisted_route_is_not_available(self):
        info = provider_access("space_track", "download", "privileged")
        self.assertEqual(info["status"], "not_verified")
        self.assertNotIn("portal_url", info)
