"""Upload validation and integration checks without calling paid AI services."""

import io
import unittest
from unittest.mock import patch

from PIL import Image
import numpy as np
from app import app
from visual_search import VisualSearch, decode_image, ROOT


class VisualSearchTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def test_requires_file(self):
        self.assertEqual(self.client.post('/api/visual-search').status_code, 400)

    def test_rejects_fake_image(self):
        response = self.client.post('/api/visual-search', data={'image': (io.BytesIO(b'not a photo'), 'fake.jpg')})
        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())

    def test_limits_payload(self):
        response = self.client.post('/api/visual-search', data=b'x' * (6 * 1024 * 1024), content_type='application/octet-stream')
        self.assertEqual(response.status_code, 413)

    def test_valid_upload_reaches_model(self):
        image = io.BytesIO()
        Image.new('RGB', (64, 64), 'gold').save(image, 'PNG')
        image.seek(0)
        with patch('visual_search.visual_search.search', return_value={'matches': []}) as search:
            response = self.client.post('/api/visual-search', data={'image': (image, 'sample.png')})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(search.call_args.args[0].size, (64, 64))

    def test_corrupt_data_rejected_by_decoder(self):
        with self.assertRaises(ValueError):
            decode_image(b'broken')

    def search_scores(self, scores):
        engine = VisualSearch()
        catalog = {key: {'primaryImg': 'images/watch-2.jpg', 'title': key} for key in scores}
        engine._index = [(key, np.array([score, (1 - score ** 2) ** 0.5])) for key, score in scores.items()]
        engine._catalog_signature = tuple((key, product['primaryImg']) for key, product in catalog.items()
                                          if (ROOT / 'static' / product['primaryImg']).is_file())
        with patch.object(engine, '_load'), patch.object(engine, '_encode', return_value=np.array([1., 0.])):
            return engine.search(Image.new('RGB', (64, 64)), catalog)['matches']

    def test_watch_query_excludes_weak_dagger(self):
        matches = self.search_scores({'watch': .852, 'other_watch': .814, 'dagger': .555})
        self.assertEqual([match['id'] for match in matches], ['watch', 'other_watch'])

    def test_no_match_below_minimum_even_if_closest(self):
        self.assertEqual(self.search_scores({'dagger': .555, 'carpet': .50}), [])

    def test_high_but_distant_runner_up_is_excluded(self):
        matches = self.search_scores({'carpet': .882, 'dagger': .778})
        self.assertEqual([match['id'] for match in matches], ['carpet'])

    def test_results_are_not_limited_to_three(self):
        self.assertEqual(len(self.search_scores({'a': .90, 'b': .89, 'c': .88, 'd': .87})), 4)


if __name__ == '__main__':
    unittest.main()
