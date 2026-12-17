from unittest import TestCase
from unittest.mock import patch

from SCHOOL.backend import create_app


class TrackingMapTests(TestCase):
    def page(self, token):
        with patch.dict("os.environ", MAP_PROVIDER="mapbox", MAPBOX_PUBLIC_TOKEN=token,
                        SCHOOL_PORTAL_BEARER_TOKEN="private-portal-test"):
            client = create_app({"TESTING": True}).test_client()
            with client.get("/SCHOOL/") as response:
                return response.get_data(as_text=True)

    def test_public_config(self):
        page = self.page("pk.mock.signature")
        self.assertIn('content="pk.mock.signature"', page)
        self.assertIn("worker-src 'self' blob:", page)
        self.assertNotIn("private-portal-test", page)

    def test_private_or_malformed_tokens_keep_local_policy(self):
        for token in ("sk.mock.signature", 'pk.mock.signature" bad', ""):
            page = self.page(token)
            self.assertIn('name="tracking-mapbox" content=""', page)
            self.assertNotIn("api.mapbox.com", page)
            self.assertNotIn("mock.signature", page)
