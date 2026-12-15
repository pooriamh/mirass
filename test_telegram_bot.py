import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import product_catalog
from telegram_bot import ProductBot, Telegram


class ProductBotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.catalog = self.root / "products.json"
        self.catalog.write_text('{"existing": {"id": "existing"}}', encoding="utf-8")
        self.patcher = patch.object(product_catalog, "CATALOG_PATH", self.catalog)
        self.patcher.start()
        self.api = Mock()
        self.api.download_image.return_value = b"test-image"
        self.database = self.root / "state.sqlite3"
        self.bot = ProductBot(self.api, {123}, self.database, self.root / "images")
        self.sequence = 0

    def tearDown(self):
        self.bot.db.close()
        self.patcher.stop()
        self.temp.cleanup()

    def send(self, text=None, photo=False, user=123, chat_type="private"):
        self.sequence += 1
        message = {"from": {"id": user}, "chat": {"id": user, "type": chat_type}}
        if text is not None:
            message["text"] = text
        if photo:
            message["photo"] = [{"file_id": "photo", "file_size": 100}]
        self.last_update = {"update_id": self.sequence, "message": message}
        return self.bot.process(self.last_update)

    def fill(self):
        for text in ("/new", "گلدان", "۴", "۲٬۵۰۰٬۰۰۰", "گلدان برنجی", "جنس: برنج", "/skip"):
            self.send(text)

    def test_publish_persists_gallery_and_preserves_existing_catalog(self):
        self.fill()
        self.send(photo=True)
        self.send(photo=True)
        self.assertIn("گلدان", self.send("/preview")[1])
        self.assertEqual(len(product_catalog.load_catalog()), 1)
        self.assertIn("منتشر شد", self.send("/publish")[1])
        catalog = product_catalog.load_catalog()
        self.assertEqual(len(catalog), 2)
        product = next(value for key, value in catalog.items() if key != "existing")
        self.assertEqual(product["basePrice"], 2500000)
        self.assertEqual(product["listing"]["categories"], ["antiques"])
        self.assertEqual(len(product["thumbnails"]), 1)
        self.assertEqual(product["bids"], [])
        self.assertTrue((self.root / "images" / Path(product["primaryImg"]).name).exists())
        self.assertIsNone(self.bot.process(self.last_update))
        self.assertEqual(len(product_catalog.load_catalog()), 2)

    def test_access_control_and_id(self):
        self.assertIn("دسترسی", self.send("/new", user=999)[1])
        self.assertIn("999", self.send("/id", user=999)[1])
        self.assertIsNone(self.send("/new", chat_type="group"))
        self.assertEqual(self.bot.db.execute("SELECT count(*) FROM drafts").fetchone()[0], 0)

    def test_draft_survives_restart_and_cancel_removes_photos(self):
        self.fill()
        self.send(photo=True)
        self.bot.db.close()
        self.bot = ProductBot(self.api, {123}, self.database, self.root / "images")
        self.assertIn("گلدان", self.send("/preview")[1])
        self.send("/cancel")
        self.assertEqual(list((self.root / "images").iterdir()), [])
        self.assertEqual(len(product_catalog.load_catalog()), 1)

    def test_requires_photo_and_valid_price(self):
        for text in ("/new", "محصول", "1"):
            self.send(text)
        self.assertIn("مثبت", self.send("-20")[1])
        for text in ("100", "توضیح", "/skip", "/skip"):
            self.send(text)
        self.assertIn("حداقل یک عکس", self.send("/publish")[1])
        self.assertEqual(len(product_catalog.load_catalog()), 1)

    def test_atomic_publication_is_idempotent(self):
        item = {"id": "unique", "title": "محصول"}
        product_catalog.add_product(item)
        product_catalog.add_product(item)
        self.assertEqual(len(json.loads(self.catalog.read_text(encoding="utf-8"))), 2)

    def test_invalid_image_is_rejected(self):
        api = Telegram("test-token")
        api.call = Mock(return_value={"file_path": "test.jpg"})
        response = Mock()
        response.iter_content.return_value = [b"not an image"]
        api.session.get = MagicMock()
        api.session.get.return_value.__enter__.return_value = response
        with self.assertRaises(ValueError):
            api.download_image("photo")

    def publish_one(self):
        self.fill()
        self.send(photo=True)
        self.send('/publish')
        return next(key for key in product_catalog.load_catalog() if key != 'existing')

    def test_delete_requires_confirmation_and_archives_product(self):
        key = self.publish_one()
        self.assertIn('حذف شود', self.send('/delete ' + key)[1])
        self.assertIn(key, product_catalog.load_catalog())
        self.assertIn('دسترسی', self.send('/confirm', user=999)[1])
        self.assertIn(key, product_catalog.load_catalog())
        self.assertIn('حذف شد', self.send('/confirm')[1])
        self.assertNotIn(key, product_catalog.load_catalog())
        self.assertEqual(self.bot.db.execute('SELECT product_id FROM deleted_products').fetchone()[0], key)
        self.assertEqual(len(list((self.root / 'images').iterdir())), 1)
        self.assertIsNone(self.bot.process(self.last_update))

    def test_cancel_delete_keeps_product(self):
        key = self.publish_one()
        self.send('/delete ' + key)
        self.send('/cancel')
        self.send('/confirm')
        self.assertIn(key, product_catalog.load_catalog())

    def test_edit_updates_price_and_validates_input(self):
        key = self.publish_one()
        self.send('/edit ' + key)
        self.send('۲')
        self.assertIn('مثبت', self.send('-1')[1])
        self.assertIn('ذخیره شد', self.send('۳٬۰۰۰٬۰۰۰')[1])
        product = product_catalog.load_catalog()[key]
        self.assertEqual(product['basePrice'], 3000000)
        self.assertEqual(product['currentBid'], 3000000)
        self.assertEqual(product['title'], 'گلدان')

    def test_changed_product_requires_reselection(self):
        key = self.publish_one()
        self.send('/delete ' + key)
        catalog = product_catalog.load_catalog()
        catalog[key]['title'] = 'تغییر توسط مدیر دیگر'
        product_catalog.write_catalog(catalog)
        self.assertIn('مدیر دیگری', self.send('/confirm')[1])
        self.assertIn(key, product_catalog.load_catalog())

    def test_number_selection_from_list_and_view(self):
        key = self.publish_one()
        # The fixture's original item is intentionally minimal.
        catalog = product_catalog.load_catalog()
        del catalog['existing']
        product_catalog.write_catalog(catalog)
        self.assertIn(key, self.send('/list')[1])
        self.send('/view')
        self.assertIn('گلدان', self.send('۱')[1])
        self.assertIn('ربات فعال', self.send('/status')[1])

    def test_site_reads_products_published_after_startup(self):
        from app import app
        client = app.test_client()
        self.assertEqual(len(client.get('/api/products').get_json()['products']), 1)
        product_catalog.add_product({"id": "later", "title": "جدید"})
        response = client.get('/api/products')
        self.assertEqual(response.status_code, 200)
        self.assertIn('later', response.get_json()['products'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')


if __name__ == "__main__":
    unittest.main()
