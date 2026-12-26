import unittest
from unittest.mock import patch

import dependency_review as review


class DependencyReviewTests(unittest.TestCase):
    def test_metadata(self):
        wheel = {"packagetype": "bdist_wheel", "digests": {"sha256": "expected"}, "yanked": False}
        result = {"urls": [wheel], "vulnerabilities": [{"withdrawn": "2025-01-01", "id": "old"}]}
        self.assertEqual(review.review(result, "expected"), [])
        self.assertEqual(review.review(result, "unknown"), ["wheel hash unconfirmed"])
        result["vulnerabilities"].append({"id": "advisory"})
        wheel["yanked"] = True
        self.assertEqual(review.review(result, "expected"), ["yanked wheel", "advisory"])

    def test_unavailable_is_inconclusive(self):
        with patch("dependency_review.urlopen", side_effect=OSError("private")) as fetch:
            self.assertEqual(review.check_pin("malformed"), "Invalid lock entry")
            fetch.assert_not_called()
            value = review.check_pin("example==1.0 --hash=sha256:" + "a"*64)
            self.assertEqual(value, "example 1.0 | metadata unavailable")
