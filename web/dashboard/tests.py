from django.test import SimpleTestCase
from django.urls import reverse


class IndexViewTests(SimpleTestCase):
    def test_index_renders(self):
        """Strona startowa odpowiada kodem 200 i zawiera nazwę aplikacji."""
        response = self.client.get(reverse("dashboard:index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "MarketAnalyzer")
