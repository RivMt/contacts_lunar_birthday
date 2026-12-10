import argparse
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
import logging
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from google.auth.exceptions import GoogleAuthError, RefreshError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow, WSGITimeoutError
from korean_lunar_calendar import KoreanLunarCalendar
from logcatter import Log
from oauthlib.oauth2 import OAuth2Error
from requests import HTTPError, RequestException


SCOPES = ["https://www.googleapis.com/auth/contacts"]
PEOPLE_API = "https://people.googleapis.com/v1"
KST = timezone(timedelta(hours=9), "KST")
TIMEOUT = 30
LUNAR_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def config_paths(config_file):
    config = json.loads(config_file.read_text(encoding="utf-8-sig"))
    paths = []
    for key in ("oauth_client_file", "token_file"):
        value = config.get(key) if isinstance(config, dict) else None
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Configuration must specify a path for {key}.")
        paths.append((config_file.parent / value).resolve())
    client_file, token_file = paths
    if client_file == token_file or config_file.resolve() in paths:
        raise ValueError("Use separate files for configuration, OAuth client credentials, and the token.")
    return client_file, token_file


def authorize(client_file, token_file, port):
    # The OAuth callback request URL contains a one-time authorization code.
    logging.getLogger("google_auth_oauthlib.flow").setLevel(logging.WARNING)
    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_file), SCOPES, autogenerate_code_verifier=True
    )
    with Log.redirect(stdout=Log.INFO):
        credentials = flow.run_local_server(
            host="127.0.0.1",
            bind_addr=os.environ.get("OAUTH_BIND_ADDRESS"),
            port=port,
            open_browser=False,
            authorization_prompt_message="Open this Google authorization link in your browser.\n{url}\n",
            prompt="consent",
            timeout_seconds=300,
        )
    if not credentials.refresh_token:
        raise ValueError("Google did not issue a refresh token. Run --authorize again.")

    token_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=token_file.parent, suffix=".tmp", delete=False
    )
    temporary_path = Path(temporary.name)
    try:
        with temporary:
            temporary.write(credentials.to_json(strip=["token", "expiry"]))
        os.replace(temporary_path, token_file)
    finally:
        temporary_path.unlink(missing_ok=True)
    Log.i("Saved the OAuth token to %s", token_file)


def solar_birthday(value, year):
    if not isinstance(value, str) or not LUNAR_DATE.fullmatch(value):
        raise ValueError("lunarBirthday must use the YYYY-MM-DD format.")
    birth_year, month, day = map(int, value.split("-"))
    if birth_year == 0 or not 1 <= month <= 12 or not 1 <= day <= 30:
        raise ValueError("lunarBirthday must contain a valid lunar year, month, and day.")

    calendar = KoreanLunarCalendar()
    if not calendar.setLunarDate(year, month, day, False):
        raise ValueError(f"Cannot convert lunar date {year:04d}-{month:02d}-{day:02d} in a regular month.")
    return date.fromisoformat(calendar.SolarIsoFormat())


def list_contacts(session):
    params = {
        "personFields": "birthdays,metadata,names,userDefined",
        "sources": "READ_SOURCE_TYPE_CONTACT",
        "pageSize": 1000,
    }
    contacts = []
    while True:
        response = session.get(f"{PEOPLE_API}/people/me/connections", params=params, timeout=TIMEOUT)
        response.raise_for_status()
        page = response.json()
        contacts.extend(page.get("connections", []))
        page_token = page.get("nextPageToken")
        if not page_token:
            return contacts
        params["pageToken"] = page_token


def update_birthday(session, resource_name, source, birthday):
    response = session.patch(
        f"{PEOPLE_API}/{resource_name}:updateContact",
        params={"updatePersonFields": "birthdays", "personFields": "birthdays"},
        json={
            "resourceName": resource_name,
            "metadata": {"sources": [source]},
            "birthdays": [{"date": birthday}],
        },
        timeout=TIMEOUT,
    )
    response.raise_for_status()


def format_birthday(birthday):
    month, day = birthday.get("month", 0), birthday.get("day", 0)
    prefix = f"{birthday['year']:04d}" if birthday.get("year") else ""
    parts = [prefix] if prefix else ["-"]
    if month:
        parts.append(f"{month:02d}")
    if day:
        parts.append(f"{day:02d}")
    return "-".join(parts) if birthday else "(none)"


def synchronize(session, year, dry_run):
    # Fetch all pages first so our writes cannot reorder pending pages.
    contacts = list_contacts(session)
    counts = Counter()
    for person in contacts:
        fields = person.get("userDefined", [])
        flags = {field.get("value") for field in fields if field.get("key") == "useLunarBirthday"}
        if "true" not in flags:
            continue

        counts["target"] += 1
        resource_name = person["resourceName"]
        label = resource_name
        names = person.get("names", [])
        if dry_run and names and names[0].get("displayName"):
            label = f"{names[0]['displayName']!r} ({resource_name})"

        try:
            if flags != {"true"}:
                raise ValueError("Conflicting useLunarBirthday values.")
            values = {field.get("value") for field in fields if field.get("key") == "lunarBirthday"}
            if len(values) != 1 or None in values:
                raise ValueError("Exactly one lunarBirthday value is required.")
            solar = solar_birthday(next(iter(values)), year)
            birthday = {"year": solar.year, "month": solar.month, "day": solar.day}
            birthdays = person.get("birthdays", [])
            current = birthdays[0].get("date", {}) if birthdays else {}
            if current == birthday:
                counts["unchanged"] += 1
                continue
            sources = person.get("metadata", {}).get("sources", [])
            source = next((item for item in sources if item.get("type") == "CONTACT"), {})
            if not source.get("id") or not source.get("etag"):
                raise ValueError("The contact source is missing its ID or etag.")
        except ValueError as error:
            counts["failed"] += 1
            Log.w("Skipped %s (%s)", label, error)
            continue

        if dry_run:
            counts["planned"] += 1
            Log.i("Would update %s from %s to %s", label, format_birthday(current), solar)
            continue

        try:
            update_birthday(
                session, resource_name, {key: source[key] for key in ("type", "id", "etag")}, birthday
            )
        except HTTPError as error:
            status = error.response.status_code # pyright: ignore[reportOptionalMemberAccess]
            if status not in (400, 404, 409, 412):
                raise
            counts["failed"] += 1
            Log.e("Failed to update %s (People API HTTP %s)", resource_name, status)
            continue
        counts["updated"] += 1
        Log.i("Updated %s", resource_name)

    Log.i(
        "Lunar year %s | scanned %s | eligible %s | planned %s | updated %s | unchanged %s | failed %s",
        year, len(contacts), counts["target"], counts["planned"],
        counts["updated"], counts["unchanged"], counts["failed"],
    )
    return int(counts["failed"] > 0)


def main():
    parser = argparse.ArgumentParser(description="Update Google Contacts birthdays using the Korean lunar calendar.")
    parser.add_argument("--config", type=Path, default=Path("config/config.json"), help="Path to the JSON configuration")
    parser.add_argument("command", nargs="?", choices=("authorize", "test"),
                        help="Authorize or preview updates (default: update birthdays)")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--authorize", action="store_true", help="Show the OAuth link and wait for approval")
    action.add_argument("-n", "--dry-run", action="store_true", help="Preview birthday updates")
    parser.add_argument("--oauth-port", type=int, help="OAuth callback port (default: automatic locally, 8765 in Docker)")
    args = parser.parse_args()
    if args.command and (args.authorize or args.dry_run):
        parser.error("Use either a command or --authorize/--dry-run.")
    should_authorize = args.authorize or args.command == "authorize"
    dry_run = args.dry_run or args.command == "test"
    if args.oauth_port is not None:
        if not should_authorize:
            parser.error("--oauth-port requires authorize or --authorize.")
        if not 1 <= args.oauth_port <= 65535:
            parser.error("--oauth-port must be between 1 and 65535.")
    Log.init()
    try:
        client_file, token_file = config_paths(args.config)
        if should_authorize:
            default_port = 8765 if os.environ.get("OAUTH_BIND_ADDRESS") else 0
            authorize(client_file, token_file, args.oauth_port or default_port)
            return 0

        if not token_file.is_file():
            raise ValueError(f"OAuth token file not found ({token_file}). Run --authorize first.")
        credentials = Credentials.from_authorized_user_file(str(token_file), SCOPES)
        with AuthorizedSession(credentials, refresh_timeout=TIMEOUT) as session:
            return synchronize(session, datetime.now(KST).year, dry_run)
    except (RefreshError, OAuth2Error) as error:
        Log.e("Google OAuth authorization or refresh failed (%s). Run --authorize again.", type(error).__name__)
    except WSGITimeoutError:
        Log.e("Google OAuth authorization timed out. Run --authorize again.")
    except HTTPError as error:
        Log.e("People API request failed (HTTP %s)", error.response.status_code) # pyright: ignore[reportOptionalMemberAccess]
    except (GoogleAuthError, RequestException) as error:
        Log.e("Could not connect to Google (%s)", type(error).__name__)
    except (OSError, ValueError) as error:
        Log.e("%s", error)
    finally:
        Log.dispose()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
