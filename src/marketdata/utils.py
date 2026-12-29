import csv
import datetime
import re
from decimal import Decimal, InvalidOperation
from enum import Enum
from io import StringIO
from typing import Any, Iterator, NoReturn
from urllib.parse import quote

from httpx import Response

from marketdata.exceptions import ParseError
from marketdata.internal_settings import _DEFAULT_TIMEZONE, VALID_STATUS_CODES

# Assigned, not imported: an imported name is not part of the public surface.
DEFAULT_TIMEZONE = _DEFAULT_TIMEZONE


def _exact_number(text: str) -> Decimal:
    """One JSON number as a ``Decimal``, or ``InvalidOperation``.

    Whether an exponent past what a ``Decimal`` holds raises or decodes as
    ``NaN`` is decided by a trap on the caller's thread-local context, which
    a library cannot own. The ``NaN`` literal never gets here (the decoder
    hands it to ``parse_constant``, which refuses it), so a ``NaN`` here can
    only be that overflow, and it is raised whatever the caller set (#50
    review).
    """
    number = Decimal(text)
    if number.is_nan():
        raise InvalidOperation(f"number out of range: {text!r}")
    return number


class _NotFinite(ValueError):
    """A ``NaN``, ``Infinity`` or ``-Infinity`` literal in a body."""


def _refuse_constant(literal: str) -> NoReturn:
    """Refuse the ``NaN``, ``Infinity`` and ``-Infinity`` literals.

    They are not JSON (RFC 8259), yet Python's decoder accepts them and hands
    them to this hook, never to ``parse_float``. The API's renderer refuses
    them, and the call answers ``500``, so one in a body was written by
    something in between. No price, greek or date is one. Refusing it here,
    where every format that decodes a body passes, keeps the output format
    from deciding whether such a body fails: a money model cannot hold one,
    and the float formats would return it (#50 review).
    """
    raise _NotFinite(literal)


def parse_json(response: Response, *, exact: bool = False) -> Any:
    """Decode the response body, or raise ``ParseError`` with support context.

    Every resource decodes through here so an undecodable body is one SDK
    exception (SDK requirements §6.1) instead of a bare ``JSONDecodeError``.

    ``exact=True`` decodes every number with a fraction as a ``Decimal`` built
    from the digits in the body, never through a float. It is for the
    ``OutputFormat.INTERNAL`` path of a resource with money fields, whose
    models give the numbers that are not money back their floats (#50).

    A ``NaN`` or an infinity literal fails the call either way. A number past
    what a float holds does not: the plain parse reads ``1e400`` as ``inf``,
    while the exact parse keeps it, and refuses only a number past what a
    ``Decimal`` holds. Refusing them on the plain parse would take a hook on
    every number, which made the decode about 1.4 to 1.9 times slower on
    bodies of about 50 000 numbers, depending on their digits (option chains
    and quotes built from the test fixtures, bodies of only prices, bodies of
    only 17-digit floats), for a body the renderer behind the API's data
    endpoints does not write: it prints a float by its shortest repr, whose
    exponent stops at 308 (#50 review).
    """
    try:
        if exact:
            return response.json(
                parse_float=_exact_number, parse_constant=_refuse_constant
            )
        return response.json(parse_constant=_refuse_constant)
    except _NotFinite as exc:
        raise ParseError(
            f"Response body has a number that is not finite ({exc}): "
            f"{resume_long_text(response.text, max_length=200)!r}",
            request=response.request,
            response=response,
        ) from exc
    except ValueError as exc:  # json.JSONDecodeError is a ValueError
        raise ParseError(
            "Response body is not valid JSON: "
            f"{resume_long_text(response.text, max_length=200)!r}",
            request=response.request,
            response=response,
        ) from exc
    except ArithmeticError as exc:
        # decimal.InvalidOperation: a number whose exponent is past what a
        # Decimal can hold, where the float parse would have read `inf`.
        raise ParseError(
            "Response body has a number out of range: "
            f"{resume_long_text(response.text, max_length=200)!r}",
            request=response.request,
            response=response,
        ) from exc


# A byte order mark. A proxy may put one in front of a body, where it is not data.
# Built with chr() so no tool can turn an escape into the invisible character.
BOM = chr(0xFEFF)
_BOM_BYTES = BOM.encode()

# The API's CSV rendering of the empty answer (MarketData-App/api#422): a
# one-column table named "0" with one empty cell, the cell alone under
# ``add_headers=False``. Compared on the non-blank lines of the body. The
# second shape is also what a one-column, one-row answer with a null value
# renders as under ``add_headers=False``; the API itself reports an all-null
# answer as ``no_data`` on the JSON path, so reading it as empty agrees.
_CSV_NO_DATA_BODIES = (["0", '""'], ['""'])


def is_no_data(response: Response) -> bool:
    """True for the API's empty answer to a valid question.

    ``MarketDataClient._raise_for_status`` lets exactly one 404 through: the
    one without an ``errmsg``. A ``204`` is a cache-only request the cache
    could not serve. In CSV format the 404 answer arrives as a ``200`` whose
    body is a placeholder table; byte order marks in front of it are ignored.
    """
    if response.status_code in (204, 404):
        return True
    if response.status_code not in VALID_STATUS_CODES:
        return False
    content = response.content
    start = 0
    while content.startswith(_BOM_BYTES, start):
        start += len(_BOM_BYTES)
    if len(content) - start > 16:
        return False
    # Leading marks only: one after a blank line or inside a value is data.
    body = response.text.lstrip(BOM)
    return [line for line in body.splitlines() if line] in _CSV_NO_DATA_BODIES


def column_key(name: str) -> str:
    """A column name the way the API matches it: case-insensitive and without
    spaces, so the human-readable ``Expiration Date`` equals the model's
    ``Expiration_Date``. The API's aliases (``open`` for ``o``, ``price``,
    ``date``) are endpoint-dependent and are not mirrored here."""
    return name.strip().lower().replace(" ", "").replace("_", "")


# The API renders an error in CSV as a two-line table with these columns, the
# same envelope the JSON path sends as ``{"s": ..., "errmsg": ...}``. Under
# ``add_headers=False`` it drops the header row and sends the values alone, so
# that shape is recognised by its ``s`` value instead (both verified live).
_CSV_ERROR_HEADER = ["s", "errmsg"]
_CSV_ERROR_STATUSES = ("error", "no_data")
# The headerless shape is recognised by its `s` value, matched through the same
# `column_key` the header row uses: normalising one and not the other would let
# a differently spelled marker slip through, and a 404 whose message was lost
# reads as the empty answer again, which is the bug of #91.
_CSV_ERROR_STATUS_KEYS = {column_key(status) for status in _CSV_ERROR_STATUSES}
# An error envelope is a short table. A body larger than this is a page, not a
# message, and is reported as the raw body it is.
_CSV_ERROR_MAX_LENGTH = 4096


def _csv_records(text: str) -> Iterator[list[str]]:
    """Yield the rows of a CSV body, blank lines dropped and a BOM taken off.

    Lines ending in a lone CR read as rows, and a quoted value keeps the line
    endings it carries.

    Args:
        text: The body.

    Yields:
        Each row, as the ``csv`` module reads it.

    Raises:
        csv.Error: When the reader reaches something it refuses: a field past
            its size limit, or a NUL byte before Python 3.11.
    """
    first = True
    # Before the parse, so a BOM does not break the quoting of the first value,
    # and after it, for a body that starts with blank lines.
    for row in csv.reader(StringIO(text.lstrip(BOM), newline="")):
        if not row:
            continue
        if first:
            row[0] = row[0].lstrip(BOM)  # a BOM is not data
            first = False
        yield row


def _csv_rows(text: str) -> list[list[str]]:
    """Read every row of a CSV body at once, as ``_csv_records`` yields them.

    Args:
        text: The body.

    Returns:
        The rows.

    Raises:
        csv.Error: For a body the reader refuses.
    """
    return list(_csv_records(text))


def parse_csv_errmsg(text: str) -> str | None:
    """The ``errmsg`` of the API's CSV error table, or ``None`` for any other
    body (#91).

    ``format=csv`` renders an error as ``s,errmsg`` and one row, so a client
    that only decodes JSON reads an error as a body it cannot understand. On
    a 404 that is the difference between "the symbol does not exist" and "no
    data for a valid question".

    Never raises: a body the reader refuses (a field past its size limit, or
    a NUL byte before Python 3.11) is simply not an error table, and the
    caller reports it as the raw body.
    Letting ``csv.Error`` out here would replace the SDK's exception for that
    request, and a retryable status would stop being retried.
    """
    if len(text) > _CSV_ERROR_MAX_LENGTH:
        return None
    try:
        rows = _csv_rows(text)
    except csv.Error:
        return None

    if len(rows) == 2:
        if [column_key(name) for name in rows[0]] != _CSV_ERROR_HEADER:
            return None
        row = rows[1]
    elif len(rows) == 1 and column_key(rows[0][0]) in _CSV_ERROR_STATUS_KEYS:
        row = rows[0]
    else:
        return None
    return row[1] if len(row) == len(_CSV_ERROR_HEADER) else None


def parse_error(response: Response, reason: str) -> ParseError:
    """A ``ParseError`` for a body the API answered but the SDK cannot use."""
    return ParseError(
        f"Response body is not a valid answer of this resource ({reason}): "
        f"{resume_long_text(response.text, max_length=200)!r}",
        request=response.request,
        response=response,
    )


_SPREADSHEET_EPOCH = datetime.datetime(1899, 12, 30)
_SPACE_BEFORE_OFFSET = re.compile(r"\s+(?=[+-]\d{2}:?\d{2}$)")


def format_timestamp(
    value: str | int | float | Decimal | datetime.datetime | None,
) -> datetime.datetime:
    """Read a date the API sent as a US/Eastern datetime.

    Args:
        value: A datetime, returned as it is. A number, or a string that reads
            as one even where it could also read as an ISO date
            (``"20240101"``), with the API's own rule: ``10000 <= n < 200000``
            a spreadsheet serial of US/Eastern wall-clock time, from 200000
            Unix seconds, from 1e10 milliseconds and from 1e13 nanoseconds.
            Any other string is a ``dateformat=timestamp`` value: a datetime
            with its UTC offset, or a date or a time with none, which is
            US/Eastern.

    Returns:
        A datetime argument unchanged, with its zone or without one. Any other
        value as a US/Eastern datetime: a date is its midnight there, a serial
        is rounded to the second, and a wall-clock time the clocks pass twice
        is the first one.

    Raises:
        ValueError: If the value is none of those, a number under 10000
            included: the API reads it as a relative range, not as a date.
    """
    if isinstance(value, datetime.datetime):
        return value

    if isinstance(value, str):
        text = value.strip()
        try:
            # A number first: Python 3.11+ also reads "20240101" as an ISO date.
            value = float(text)
        except ValueError:
            text = _SPACE_BEFORE_OFFSET.sub("", text)
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            try:
                moment = datetime.datetime.fromisoformat(text)
            except ValueError:
                raise ValueError("Unrecognized date format") from None
            if moment.tzinfo is not None:
                return moment.astimezone(DEFAULT_TIMEZONE)
            return DEFAULT_TIMEZONE.localize(moment, is_dst=True)

    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
        number = float(value)
        if 10_000 <= number < 200_000:
            wall = _SPREADSHEET_EPOCH + datetime.timedelta(
                seconds=round(number * 86_400)
            )
            return DEFAULT_TIMEZONE.localize(wall, is_dst=True)
        if number >= 200_000:
            scale = 1 if number < 1e10 else 1e3 if number < 1e13 else 1e9
            try:
                return datetime.datetime.fromtimestamp(
                    number / scale, tz=DEFAULT_TIMEZONE
                )
            except (ValueError, OSError, OverflowError):
                pass

    raise ValueError("Unrecognized date format")


def check_is_date(value: datetime.date | str | None) -> bool:
    if value is None:
        return False
    if isinstance(value, datetime.date):
        return True
    if isinstance(value, str):
        return "-" in value or "/" in value
    return False


def validate_single_param(param: str, value: Any) -> Any:
    if isinstance(value, bool):
        return str(value).lower()
    if isinstance(value, list):
        return ",".join(str(validate_single_param(param, v)) for v in value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime.datetime):
        return value.strftime("%Y-%m-%d")
    return value


def csv_header(columns: list[str]) -> str:
    """The header row of a CSV file, rendered by the same writer that renders
    a merged fan-out body, so an empty answer and a populated one quote and
    terminate their header identically."""
    output = StringIO()
    csv.writer(output).writerow(columns)
    return output.getvalue()


def merge_csv_responses(
    responses: list[Response], known_columns: list[str], *, with_header: bool = True
) -> str:
    """Merge the CSV bodies of a fan-out into one CSV text.

    Each body is read and written a row at a time, so the merge holds the
    output and one row rather than every row of every body.

    Args:
        responses: The answers, in the order their rows go in the file.
        known_columns: The resource's column names. A header must carry at
            least one of them, matched through ``column_key``, which also
            compares the headers of two answers, so a different spelling of
            the same column still merges. A column of the header that matches
            none of them is kept.
        with_header: Whether the bodies start with a header row. Without one,
            only the row width is checked, against the first row seen, and an
            answer labeled or shaped as JSON or HTML is refused.

    Returns:
        The first answer's header, if any, then every row of every answer,
        written by ``csv.writer``. A BOM at the start of a body and blank
        lines are dropped.

    Raises:
        ParseError: Naming the offending response, for a body the ``csv``
            module cannot read, a body with no header row, a header with none
            of the resource's columns or with other columns, or in another
            order, than the first answer's, an answer without a header row
            labeled or shaped as JSON or HTML, or a row not as wide as the
            header.
    """
    known = {column_key(name) for name in known_columns}
    header: list[str] | None = None
    header_key: list[str] | None = None
    width: int | None = None
    output = StringIO()
    writer = csv.writer(output)

    for response in responses:
        if not with_header and _reads_as_json_or_html(response):
            raise parse_error(response, "JSON or HTML, not CSV")
        rows = _csv_records(response.text)
        try:
            if with_header:
                incoming = next(rows, None)
                if incoming is None:
                    raise parse_error(response, "no header row")
                if not any(column_key(name) in known for name in incoming):
                    raise parse_error(response, f"unknown columns {incoming!r}")
                incoming_key = [column_key(name) for name in incoming]
                if header is None:
                    header, header_key, width = incoming, incoming_key, len(incoming)
                    writer.writerow(header)
                elif incoming_key != header_key:
                    raise parse_error(
                        response, f"header {incoming!r} differs from {header!r}"
                    )
            for row in rows:
                if width is None:
                    width = len(row)
                if len(row) != width:
                    raise parse_error(
                        response, f"row {row!r} does not have {width} values"
                    )
                writer.writerow(row)
        except csv.Error as exc:
            raise _unreadable_csv(response, exc) from exc
        except ParseError:
            # A body the reader refuses is reported as such even when a check
            # failed first on an earlier row.
            try:
                for _ in rows:
                    pass
            except csv.Error as exc:
                raise _unreadable_csv(response, exc) from exc
            raise
    return output.getvalue()


def _unreadable_csv(response: Response, error: csv.Error) -> ParseError:
    """Build the ``ParseError`` for a body the ``csv`` module refuses.

    Args:
        response: The answer whose body was read.
        error: What the reader raised.

    Returns:
        The exception to raise.
    """
    return parse_error(response, f"unreadable CSV: {error}")


def _reads_as_json_or_html(response: Response) -> bool:
    """Tell whether a CSV answer is a JSON value or an HTML page instead.

    Args:
        response: The answer.

    Returns:
        Whether its ``Content-Type`` names JSON or HTML or, under any other
        type or none, its body, past a BOM and white space, starts with
        ``[``, ``{`` or ``<``, or is ``null``.
    """
    # A one-cell CSV can be valid JSON (1790740800), so only the label tells a
    # JSON scalar apart.
    media_type = response.headers.get("content-type", "").partition(";")[0]
    media_type = media_type.strip().lower()
    if media_type.endswith(("/json", "+json")) or media_type in (
        "text/html",
        "application/xhtml+xml",
    ):
        return True
    body = response.text.lstrip(BOM).strip()
    return body[:1] in ("[", "{", "<") or body == "null"


def json_answer_columns(
    responses: list[Response], answers: list[Any], keys: list[str]
) -> list[str]:
    """List the columns a fan-out merges from its decoded JSON answers.

    Every answer must carry every column as a list, all of one length, since
    the merge concatenates column by column and a missing or short column
    would shift every later row into the wrong symbol or chunk.

    Args:
        responses: The answers, in merge order.
        answers: Their decoded bodies.
        keys: The model's columns.

    Returns:
        The ``keys`` any answer carries, and every other key but the status
        flag ``s`` that holds a list, in the order the answers first carry
        them: under ``columns=``, the order the columns were requested in.

    Raises:
        ParseError: Naming the offending response, for a body that is not a
            JSON object, answers with none of ``keys`` (a proxy's JSON error
            page), an answer missing a column another one carries, or a
            column that is not a list as long as the others.
    """
    for response, answer in zip(responses, answers, strict=True):
        if not isinstance(answer, dict):
            raise parse_error(response, "not a JSON object")
    known = set(keys)
    columns: list[str] = []
    for answer in answers:
        for key, value in answer.items():
            if key not in columns and (
                key in known or (key != "s" and isinstance(value, list))
            ):
                columns.append(key)
    if not any(key in known for key in columns):
        raise parse_error(responses[0], "none of this resource's fields")
    for response, answer in zip(responses, answers):
        missing = [key for key in columns if key not in answer]
        if missing:
            raise parse_error(response, f"missing columns {missing!r}")
        not_lists = [key for key in columns if not isinstance(answer[key], list)]
        if not_lists:
            raise parse_error(response, f"columns {not_lists!r} are not lists")
        _check_column_lengths(response, answer, columns)
    return columns


def _check_column_lengths(
    response: Response, answer: Any, columns: list[str] | None = None
) -> None:
    """Refuse a column-oriented answer whose columns differ in length.

    Args:
        response: The answer, named in the error.
        answer: Its decoded body. A body that is not an object passes.
        columns: The keys to compare, in the order the error lists them; by
            default every key but the status flag ``s`` that holds a list.

    Raises:
        ParseError: If two of those keys hold lists of different lengths.
    """
    if not isinstance(answer, dict):
        return
    if columns is None:
        columns = [
            key
            for key, value in answer.items()
            if key != "s" and isinstance(value, list)
        ]
    lengths = {key: len(answer[key]) for key in columns}
    if len(set(lengths.values())) > 1:
        raise parse_error(response, f"columns of different lengths {lengths!r}")


_ONE_DAY = datetime.timedelta(days=1)


def _start_of_day(day: datetime.date, like: datetime.datetime) -> datetime.datetime:
    return datetime.datetime.combine(day, datetime.time.min, tzinfo=like.tzinfo)


def dict_to_csv(data: dict, exclude_keys: list[str] | None = None) -> str:
    """Render a decoded JSON object as CSV text.

    Column-oriented payloads (values are lists) become one row per entry;
    a flat object becomes a single row. Used for the endpoints that only
    speak JSON, so ``OutputFormat.CSV`` still produces a file.
    """
    if not data:
        return ""
    records = get_data_records(data, exclude_keys=exclude_keys)
    output = StringIO()
    # RFC 4180 line endings, the same the API uses for its own CSV; the file
    # writer stores the bytes verbatim on every platform.
    writer = csv.writer(output)
    if records:
        writer.writerow(list(records[0].keys()))
        writer.writerows(list(row.values()) for row in records)
    return output.getvalue()


def split_dates_by_timeframe(
    start: datetime.datetime,
    end: datetime.datetime,
    timeframe: datetime.timedelta,
) -> list[tuple[datetime.datetime, datetime.datetime]]:
    """Split ``[start, end]`` into consecutive ranges of at most ``timeframe`` days.

    The ranges never share a calendar day: each one ends the day before the
    next starts. ``from``/``to`` travel on the wire as dates and the API treats
    ``to`` as inclusive, so two ranges sharing a boundary day would fetch that
    day twice (#51). The first range keeps ``start`` and the last keeps ``end``
    untouched; interior boundaries are midnight in the timezone of ``start``.
    """
    if start > end:
        raise ValueError("start must not be after end")
    if timeframe < _ONE_DAY:
        raise ValueError("timeframe must be at least one day")

    end_day = end.date()
    ranges: list[tuple[datetime.datetime, datetime.datetime]] = []
    range_start = start

    while True:
        last_day = range_start.date() + timeframe - _ONE_DAY
        if last_day >= end_day:
            ranges.append((range_start, end))
            break
        ranges.append((range_start, _start_of_day(last_day, start)))
        range_start = _start_of_day(last_day + _ONE_DAY, start)

    return ranges


def resume_long_text(text: str, max_length: int = 100) -> str:
    if len(text) <= max_length:
        return text
    return text[:max_length] + "..."


def get_data_records(data: dict, exclude_keys: list[str] = None) -> list[dict]:
    exclude_keys = exclude_keys or []

    keys = [k for k in data if k not in exclude_keys]

    values = []
    max_len = max(
        len(v) if hasattr(v, "__iter__") and not isinstance(v, (str, bytes)) else 1
        for v in (data[k] for k in keys)
    )

    for k in keys:
        v = data[k]
        if hasattr(v, "__iter__") and not isinstance(v, (str, bytes)):
            values.append(v)
        else:
            values.append([v] * max_len)

    return [dict(zip(keys, row)) for row in zip(*values)]


def format_duration_log(duration_ms: float) -> str:
    if duration_ms < 1000:
        return f"{int(duration_ms):03d}ms"
    elif duration_ms < 10000:
        return f"{duration_ms / 1000:.2f}s"
    elif duration_ms < 100000:
        return f"{duration_ms / 1000:04.1f}s"
    return f"{duration_ms / 1000:.0f}s".rjust(5)


def obfuscate_token(token: str) -> str:
    # Fixed-width mask so the log output never reveals the token length,
    # and the last 4 chars are only shown when they are a small fraction of the token.
    if not isinstance(token, str):
        return str(token)
    if len(token) <= 8:
        return "****"
    return "****" + token[-4:]


def encode_path_segment(value: Any) -> str:
    # Percent-encode a single URL path segment so caller-supplied input
    # (e.g. a symbol) cannot smuggle extra path segments ("AAPL/../../user"),
    # query params or fragments into the request. Valid symbols
    # (alphanumerics, ".", "-", "_") are unaffected.
    return quote(str(value), safe="")


def encode_path(value: str) -> str:
    # Percent-encode a multi-segment URL path (e.g. an options lookup string,
    # where "/" is valid inside dates). Literal slashes are kept, but
    # dot-segments ("." / "..") are neutralized so caller-supplied input
    # cannot traverse to a different endpoint.
    quoted = quote(str(value))
    segments = [
        s.replace(".", "%2E") if s and s.strip(".") == "" else s
        for s in quoted.split("/")
    ]
    return "/".join(segments)
