"""Offline checks for the bounded opt-in NTRS expiry verification."""
from io import BytesIO
import unittest
from urllib.error import HTTPError
from unittest.mock import patch

from live_ntrs_lunar_expiry import ID, ORIGIN, PATH, STORAGE, denial, original_location


class NtrsExpiryTransportTests(unittest.TestCase):
    @patch("live_ntrs_lunar_expiry.request")
    def test_redirect_must_stay_on_the_exact_public_object(self, request):
        expiry = "1796671200"
        query = "?Expires=" + expiry
        genuine = f"https://{STORAGE}/archive/{ID}.pdf" + query
        request.side_effect = HTTPError(ORIGIN + PATH, 302, "", {"Location": genuine}, BytesIO())
        locator, when, path = original_location()
        self.assertEqual((locator, when, path), (genuine, int(expiry), f"/archive/{ID}.pdf"))
        request.assert_called_once_with(ORIGIN + PATH)
        for wrong in (
            f"https://{STORAGE}.example.invalid/archive/{ID}.pdf" + query,
            f"https://{STORAGE}/archive/{ID}.pdf/another.pdf" + query,
            f"https://{STORAGE}/../{ID}.pdf" + query,
            f"http://{STORAGE}/archive/{ID}.pdf" + query,
            genuine + "#fragment",
        ):
            with self.subTest(wrong=wrong):
                request.side_effect = HTTPError(ORIGIN + PATH, 302, "", {"Location": wrong}, BytesIO())
                with self.assertRaises(AssertionError):
                    original_location()

    @patch("live_ntrs_lunar_expiry.request")
    def test_generic_403_is_not_proof_of_expiry(self, request):
        fake = "https://archive.example.invalid/example.pdf"
        for message, is_expired in (("Request has expired", True), ("Access denied", False)):
            body = f"<Error><Code>AccessDenied</Code><Message>{message}</Message></Error>".encode()
            request.side_effect = HTTPError(fake, 403, "", {}, BytesIO(body))
            if is_expired:
                self.assertEqual(denial(fake), "AccessDenied")
            else:
                with self.assertRaises(AssertionError):
                    denial(fake)


if __name__ == "__main__":
    unittest.main()
