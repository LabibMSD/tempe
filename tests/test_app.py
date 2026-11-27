import io
import os
import tempfile
import unittest
from datetime import date, timedelta

from openpyxl import Workbook
from openpyxl.utils.datetime import from_excel

_storage = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = os.path.join(_storage.name, "test.sqlite")

import app as application


class ForecastAppTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        _storage.cleanup()
        super().tearDownClass()

    def setUp(self):
        self.client = application.app.test_client()
        with application.database() as db:
            db.execute("DELETE FROM parameter_sistem")
            db.execute("DELETE FROM data_penjualan")
            start = date(2026, 1, 1)
            db.executemany(
                "INSERT INTO data_penjualan (tanggal, jumlah_terjual) VALUES (?, ?)",
                [
                    ((start + timedelta(days=index)).isoformat(), amount)
                    for index, amount in enumerate([20, 25, 22, 30, 27, 35])
                ],
            )

    def test_forecast_is_saved_and_keeps_its_snapshot(self):
        response = self.client.post(
            "/api/forecasts",
            json={"jumlah_uji": 2, "mode": "statis", "d1": 2, "d2": 1},
        )
        self.assertEqual(response.status_code, 201)
        forecast = response.get_json()
        self.assertEqual(forecast["train_size"], 4)
        self.assertEqual(len(forecast["predictions"]), 5)

        with application.database() as db:
            db.execute("DELETE FROM data_penjualan WHERE tanggal = ?", ("2026-01-03",))

        detail = self.client.get(f"/api/forecasts/{forecast['id_parameter']}").get_json()
        self.assertEqual(len(detail["predictions"]), 5)
        self.assertEqual(detail["ramalan_berikutnya"], forecast["ramalan_berikutnya"])
        evaluation = self.client.get(
            f"/api/evaluations/{forecast['id_parameter']}"
        ).get_json()
        self.assertEqual(len(evaluation["parameter_matrix"]), 10)
        self.assertEqual(len(evaluation["parameter_matrix"][0]), 10)

    def test_import_preview_and_validation(self):
        response = self.client.post(
            "/api/import/preview",
            data={"file": (io.BytesIO(b"tanggal,jumlah_terjual\n2026-02-01,18\n2026-02-02,21\n"), "sales.csv")},
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["total"], 2)

        imported = self.client.post(
            "/api/import",
            json={"items": response.get_json()["items"], "mode": "append"},
        )
        self.assertEqual(imported.status_code, 200)
        self.assertEqual(self.client.get("/api/sales").get_json()["total"], 8)

        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append(["tanggal", "jumlah_terjual"])
        worksheet.append([46000, 19])
        content = io.BytesIO()
        workbook.save(content)
        excel = self.client.post(
            "/api/import/preview",
            data={"file": (io.BytesIO(content.getvalue()), "sales.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(excel.status_code, 200)
        self.assertEqual(
            excel.get_json()["items"][0]["tanggal"],
            from_excel(46000).date().isoformat(),
        )

        workbook = Workbook()
        workbook.active.title = "RINGKASAN"
        worksheet = workbook.create_sheet("FUZZIFIKASI")
        for line in ("title", "description", "note", "note"):
            worksheet.append([line])
        worksheet.append(["No", "Tanggal", "Data Aktual", "FZ"])
        worksheet.append([1, date(2026, 3, 1), 24, "A2"])
        worksheet.append([2, date(2026, 3, 2), 28, "A4"])
        content = io.BytesIO()
        workbook.save(content)
        processed = self.client.post(
            "/api/import/preview",
            data={"file": (io.BytesIO(content.getvalue()), "processed.xlsx")},
            content_type="multipart/form-data",
        )
        self.assertEqual(processed.status_code, 200)
        self.assertEqual(processed.get_json()["items"], [
            {"tanggal": "2026-03-01", "jumlah_terjual": 24},
            {"tanggal": "2026-03-02", "jumlah_terjual": 28},
        ])

        invalid = self.client.post(
            "/api/forecasts",
            json={"jumlah_uji": 1.5, "mode": "statis", "d1": 2, "d2": 1},
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("bilangan bulat", invalid.get_json()["error"])


if __name__ == "__main__":
    unittest.main()
