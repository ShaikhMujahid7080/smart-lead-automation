import unittest
from unittest.mock import MagicMock

from core.google_storage import GoogleSheets
from core.storage import HEADERS, StorageConflict


class SheetsAdapterTests(unittest.TestCase):
    def setUp(self):
        self.sheets = GoogleSheets(None)
        self.api = MagicMock()
        self.destination = {"spreadsheet_id": "sheet", "tab": "Lead's"}
        self.sheets.api = lambda: self.api
        self.sheets.metadata = lambda *_: {
            "sheetId": 42, "gridProperties": {"rowCount": 100, "columnCount": 6}
        }
        self.sheets.values = MagicMock(side_effect=[[HEADERS], []])
        self.sheets.update = MagicMock()

    def test_write_reserved_row(self):
        row = ["id", "site", "", "time", '{"message":"=1+1"}']
        self.sheets.write_row(self.destination, 8, row)
        self.sheets.update.assert_called_once_with(self.api, self.destination, "A8:F8", row)
        self.assertEqual(GoogleSheets.range_for("Lead's", "A8:E8"), "'Lead''s'!A8:E8")

    def test_refuse_foreign_row(self):
        self.sheets.values = MagicMock(side_effect=[[HEADERS], [["other", "site", ""]]])
        with self.assertRaises(StorageConflict):
            self.sheets.write_row(self.destination, 8, ["id", "site", "", "time", "{}"])
        self.sheets.update.assert_not_called()

    def test_write_uses_raw_input(self):
        adapter = GoogleSheets(None)
        adapter.update(self.api, self.destination, "A2:E2", ["=1+1"])
        self.assertEqual(self.api.values.return_value.update.call_args.kwargs["valueInputOption"], "RAW")
