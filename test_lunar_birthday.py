import json
import unittest
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from logcatter import Log
from requests import Response

from lunar_birthday import authorize, solar_birthday, synchronize


def response(data=None, status=200):
    result = Response()
    result.status_code = status
    result._content = json.dumps(data).encode("utf-8")
    return result


def contact(person_id, flag="true", lunar="1971-10-28", birthday=None):
    return {
        "resourceName": f"people/{person_id}",
        "names": [{"displayName": "Test Contact"}],
        "metadata": {"sources": [{"type": "CONTACT", "id": person_id, "etag": "observed"}]},
        "userDefined": [
            {"key": "useLunarBirthday", "value": flag},
            {"key": "lunarBirthday", "value": lunar},
        ],
        "birthdays": [{"date": birthday}] if birthday else [],
    }


class CalendarTest(unittest.TestCase):
    def test_korean_conversion_with_year_rollover(self):
        self.assertEqual(solar_birthday("1971-10-28", 2026), date(2026, 12, 6))
        self.assertEqual(solar_birthday("1971-12-01", 2026), date(2027, 1, 8))

    def test_rejects_bad_format_and_missing_lunar_day(self):
        for value in ("1971-2-28", "1971-02-30", "1971-02-31"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                solar_birthday(value, 2026)


class AuthorizationTest(unittest.TestCase):
    def test_authorize_prints_a_link_and_waits_on_the_forwarded_port(self):
        def mock_server(**options):
            print(options["authorization_prompt_message"].format(url="https://example.test/oauth"))
            return Mock(to_json=Mock(return_value='{"refresh_token":"example"}'))

        with TemporaryDirectory() as directory:
            client_file = Path(directory) / "client_secret.json"
            token_file = Path(directory) / "token.json"
            with patch("lunar_birthday.InstalledAppFlow.from_client_secrets_file") as init_flow:
                run_server = init_flow.return_value.run_local_server
                run_server.side_effect = mock_server
                with self.assertLogs(Log.get_logger(), level="INFO") as logs:
                    authorize(client_file, token_file, port=8765)

            options = run_server.call_args.kwargs
            self.assertEqual(options["host"], "127.0.0.1")
            self.assertEqual(options["port"], 8765)
            self.assertFalse(options["open_browser"])
            self.assertIn("https://example.test/oauth", logs.output[1])
            self.assertEqual(json.loads(token_file.read_text()), {"refresh_token": "example"})


class SynchronizeTest(unittest.TestCase):
    def test_dry_run_paginates_and_never_patches(self):
        session = Mock()
        session.get.side_effect = [
            response({"connections": [contact("c1", flag="false")], "nextPageToken": "page2"}),
            response({"connections": [contact("c2")]}),
        ]

        with self.assertLogs(Log.get_logger(), level="INFO") as logs:
            self.assertEqual(synchronize(session, 2026, dry_run=True), 0)

        self.assertEqual(session.get.call_count, 2)
        self.assertEqual(session.get.call_args.kwargs["params"]["pageToken"], "page2")
        session.patch.assert_not_called()
        self.assertIn("people/c2", logs.output[0])
        self.assertIn("2026-12-06", logs.output[0])

    def test_live_update_reuses_etag_and_touches_only_birthdays(self):
        session = Mock()
        expected = {"year": 2026, "month": 12, "day": 6}
        session.get.return_value = response({"connections": [
            contact("c1", flag="TRUE"),
            contact("c2", birthday=expected),
            contact("c3"),
        ]})
        session.patch.return_value = response()

        self.assertEqual(synchronize(session, 2026, dry_run=False), 0)

        session.patch.assert_called_once()
        args, kwargs = session.patch.call_args
        self.assertTrue(args[0].endswith("/people/c3:updateContact"))
        self.assertEqual(kwargs["params"]["updatePersonFields"], "birthdays")
        self.assertEqual(kwargs["json"], {
            "resourceName": "people/c3",
            "metadata": {"sources": [{"type": "CONTACT", "id": "c3", "etag": "observed"}]},
            "birthdays": [{"date": expected}],
        })

    def test_invalid_date_and_stale_etag_do_not_block_other_contacts(self):
        session = Mock()
        session.get.return_value = response({"connections": [
            contact("invalid", lunar="1971-02-30"), contact("stale"), contact("valid"),
        ]})
        session.patch.side_effect = [response(status=400), response()]

        with self.assertLogs(Log.get_logger(), level="INFO") as logs:
            self.assertEqual(synchronize(session, 2026, dry_run=False), 1)

        self.assertEqual(session.patch.call_count, 2)
        self.assertTrue(session.patch.call_args.args[0].endswith("/people/valid:updateContact"))
        self.assertIn("failed 2", logs.output[-1])
