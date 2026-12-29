# Options Resource

The `options` resource provides access to options market data, including expiration dates, strike prices, option chains, and quotes with various filtering capabilities.

## Accessing the Options Resource

```python
from marketdata import MarketDataClient

client = MarketDataClient()
options = client.options
```

All methods in the options resource include API status checking and automatic retry logic. See the [README](../README.md) for general information about error handling, retry mechanisms, and output formats.

## Columns a model does not declare

With `OutputFormat.INTERNAL`, a column the API sends before the SDK declares it does not fail the call: the result is built from the columns its model declares, and `marketdata.get_extra(result)` returns the others, named as the API sent them, each column whole, since `chain()`, `expirations()`, `lookup()` and `quotes()` each return one object. On `quotes()` every symbol must send such a column, as it must send a declared one, or the call raises `ParseError`. `JSON` and `DATAFRAME` carry it as a column, and `CSV` writes it in the file. See [Columns a model does not declare](../README.md#columns-a-model-does-not-declare) in the README for how long the values last and how they are decoded.

## Methods

### `expirations()`

Fetches available expiration dates for a given symbol. This method includes API status checking and automatic retry logic.

> **Note:** The `symbol` parameter can be passed as the first positional argument or as a keyword argument. All other parameters must be keyword-only.

#### Parameters

- `symbol` (str): Stock symbol (e.g., "AAPL")
- `output_format` (OutputFormat, optional): The format of the returned data. Defaults to `OutputFormat.DATAFRAME`.
  - `OutputFormat.DATAFRAME`: Returns a pandas or polars DataFrame (requires pandas or polars to be installed)
  - `OutputFormat.INTERNAL`: Returns an `OptionsExpirations` object
  - `OutputFormat.JSON`: Returns the decoded JSON as a dictionary
  - `OutputFormat.CSV`: Writes CSV to file and returns filename string
- `strike` (float, optional): Filter by strike price
- `date` (datetime.date, optional): Filter by specific date

**Universal Parameters** (available for all options methods):

- `date_format` (DateFormat, optional): The date format to use. Defaults to `DateFormat.UNIX`.
  - `DateFormat.TIMESTAMP`: ISO timestamp format
  - `DateFormat.UNIX`: Unix timestamp (seconds since epoch)
  - `DateFormat.SPREADSHEET`: Spreadsheet-compatible format
- `columns` (list[str], optional): List of column names to include in the response. The API applies it to the answer it sends, so it is ignored when `output_format=OutputFormat.INTERNAL`, which needs the whole answer to build its model
- `add_headers` (bool, optional): Whether to add headers to the response
- `use_human_readable` (bool, optional): Whether to use human-readable format
- `mode` (Mode, optional): The data feed mode to use (`Mode.LIVE`, `Mode.CACHED`, `Mode.DELAYED`)
- `filename` (str | Path, optional): File path for CSV output (only used with `output_format=OutputFormat.CSV`). Must end with `.csv`, directory must exist, and file must not already exist. If not provided, a timestamped file is created in `output/` directory (the directory is automatically created if it doesn't exist).

#### Returns

- If `output_format=OutputFormat.DATAFRAME`: A pandas or polars DataFrame with expiration dates (indexed by expirations). The DataFrame is automatically processed:
  - The `s` column (status) is removed from the DataFrame
  - The DataFrame is indexed by the `expirations` column if present
  - All timestamp fields are automatically converted to `datetime.datetime` objects
- If `output_format=OutputFormat.INTERNAL`: An `OptionsExpirations` object (or `OptionsExpirationsHumanReadable` if `use_human_readable=True`) (single object, not a list)
- If `output_format=OutputFormat.JSON`: A dictionary with the API's decoded JSON body
- If `output_format=OutputFormat.CSV`: A string containing the filename where CSV data was written
- Raises a `BaseMarketdataException` subclass if an error occurs (rate limits, validation errors, request failures, etc.); see the [README](../README.md#error-handling)

> **Note:** The method returns the requested output, an empty result when the API has no data for the query (`404` with `s: "no_data"`, or `204` for a `Mode.CACHED` request that is not in the cache, see the [README](../README.md#no-data-is-not-an-error)), or raises. On `OutputFormat.INTERNAL` that empty result is `None`, which carries no metadata, so `get_meta(result).cache_miss` cannot tell the two there.

#### Examples

**Get all expirations for a symbol:**

```python
from marketdata import MarketDataClient

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
df = client.options.expirations("AAPL")
# or
df = client.options.expirations(symbol="AAPL")
print(df)
```

**Get expirations as internal object:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
expirations = client.options.expirations("AAPL", output_format=OutputFormat.INTERNAL)
# or
expirations = client.options.expirations(symbol="AAPL", output_format=OutputFormat.INTERNAL)

if expirations:
    print(f"Status: {expirations.s}")
    print(f"Expirations: {expirations.expirations}")
    print(f"Updated: {expirations.updated}")
```

Note: `expirations()` returns a single `OptionsExpirations` object, not a list. The `expirations` property contains a list of expiration dates.

**Get expirations as JSON:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
json_data = client.options.expirations("AAPL", output_format=OutputFormat.JSON)
# or
json_data = client.options.expirations(symbol="AAPL", output_format=OutputFormat.JSON)
print(json_data)
```

**Get expirations as CSV:**

```python
from pathlib import Path
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
# CSV is written to file and filename is returned
# If filename is not provided, a timestamped file is created in output/ directory
csv_file = client.options.expirations("AAPL", output_format=OutputFormat.CSV)
# or with custom filename (directory must exist and file must not exist)
csv_file = client.options.expirations(
    "AAPL",
    output_format=OutputFormat.CSV,
    filename=Path("data/expirations.csv")
)
# or
csv_file = client.options.expirations(
    symbol="AAPL",
    output_format=OutputFormat.CSV,
    filename=Path("data/expirations.csv")
)

if csv_file:
    print(f"CSV saved to: {csv_file}")
```

**Filter by strike and date:**

```python
import datetime
from marketdata import MarketDataClient

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
df = client.options.expirations(
    "AAPL",
    strike=150.0,
    date=datetime.date(2024, 12, 31)
)
# or
df = client.options.expirations(
    symbol="AAPL",
    strike=150.0,
    date=datetime.date(2024, 12, 31)
)
print(df)
```

### `chain()`

Fetches the options chain for a given symbol with extensive filtering options. This method includes API status checking and automatic retry logic.

> **Note:** The `symbol` parameter can be passed as the first positional argument or as a keyword argument. All other parameters must be keyword-only.

#### Parameters

- `symbol` (str): Stock symbol (e.g., "AAPL")
- `output_format` (OutputFormat, optional): The format of the returned data. Defaults to `OutputFormat.DATAFRAME`.
  - `OutputFormat.DATAFRAME`: Returns a pandas or polars DataFrame (requires pandas or polars to be installed)
  - `OutputFormat.INTERNAL`: Returns an `OptionsChain` object
  - `OutputFormat.JSON`: Returns the decoded JSON as a dictionary
  - `OutputFormat.CSV`: Writes CSV to file and returns filename string

**Universal Parameters** (available for all options methods):

- `date_format` (DateFormat, optional): The date format to use. Defaults to `DateFormat.UNIX`.
  - `DateFormat.TIMESTAMP`: ISO timestamp format
  - `DateFormat.UNIX`: Unix timestamp (seconds since epoch)
  - `DateFormat.SPREADSHEET`: Spreadsheet-compatible format
- `columns` (list[str], optional): List of column names to include in the response. The API applies it to the answer it sends, so it is ignored when `output_format=OutputFormat.INTERNAL`, which needs the whole answer to build its model
- `add_headers` (bool, optional): Whether to add headers to the response
- `use_human_readable` (bool, optional): Whether to use human-readable format
- `mode` (Mode, optional): The data feed mode to use (`Mode.LIVE`, `Mode.CACHED`, `Mode.DELAYED`)
- `filename` (str | Path, optional): File path for CSV output (only used with `output_format=OutputFormat.CSV`). Must end with `.csv`, directory must exist, and file must not already exist. If not provided, a timestamped file is created in `output/` directory (the directory is automatically created if it doesn't exist).

**Expiration Filters:**

- `date` (datetime.date, optional): Filter by specific expiration date
- `expiration` (datetime.date, optional): Filter by expiration date
- `days_to_expiration` (str | int, optional): Filter by days until expiration. A
  single value answers with the expiration closest to it; a string is the API's
  expression: `"15,30,45"` for the closest expiration to each value, deduplicated,
  `"0-45"` for a closed range, inclusive at both ends, or `">=30"` / `"<45"` for a
  bound, every expiration whose dte satisfies it, strict for `<` and `>`, inclusive
  for `<=` and `>=`, the same grammar as `strike` and `delta`. A string is passed
  through as written, so the API decides
- `from_date` (datetime.date, optional): Filter expirations from this date
- `to_date` (datetime.date, optional): Filter expirations to this date
- `month` (int, optional): Filter by expiration month (1-12)
- `year` (int, optional): Filter by expiration year
- `weekly` (bool, optional): Filter for weekly expirations
- `monthly` (bool, optional): Filter for monthly expirations
- `quarterly` (bool, optional): Filter for quarterly expirations
- `model` (`"bsm"`, `"bjs"`, `"crr"`, `"baw"`, `"default"`, optional): The pricing
  model of `iv` and the greeks on a historical request (the `date` parameter).
  `bsm` (Black-Scholes-Merton) prices every contract. `bjs` (Bjerksund-Stensland
  2002), `crr` (Cox-Ross-Rubinstein binomial tree) and `baw` (Barone-Adesi-Whaley)
  price the American contracts, and the European contracts keep `bsm`. If omitted
  or `default`, American contracts use `bjs` and European contracts use `bsm`,
  with broker conventions: a contract without a bid is priced from half its ask, a
  contract priced at or below the model's lowest price gets the greeks of an
  option without time value, a contract on its expiration day gets its greeks at
  expiration, and delta stays between -1 and 1. A named model returns its own
  output instead: those contracts get null values, and delta is the model's own.
  Without `date`, the request is rejected with a `400`. Only available on paid
  plans: a free plan, a trial or a call without a token gets a `402`, raised as
  `MarketdataHttpError`

**Strike Filters:**

- `strike` (str | int | float | Decimal, optional): Filter by strike. A number is one
  strike; a string is the API's expression: `"250,255"` for a set, `"250-260"` for an
  inclusive range, `">=250"` or `"<250"` for a bound. `StrikeFilter` builds all of
  them: `StrikeFilter.between(250, 260)`, `StrikeFilter.at_least(250)`. A negative is
  refused: the API reads a number by its absolute value, so `-250` would answer for
  `250`. A number is sent as plain digits, never in exponent form, and one a float cannot
  hold is refused, since the API reads each number with `float()`. A string is passed
  through as written, so `strike="-250"` still reaches the API
  and the API decides. The vocabulary of `range` does not belong here: `strike="ITM"` is
  a `400`
- `delta` (str | int | float | Decimal, optional): Filter by delta, built the same way
  with `DeltaFilter`, whose single-value constructor is `nearest` rather than `exact`.
  Two things the API does with it are worth knowing: it matches the
  **nearest** delta rather than an exact one, so `DeltaFilter.nearest(0.5)` answers with the
  closest strike per side and never with nothing; and it filters on the **absolute value**
  and answers both sides, so `0.5` and `-0.5` give the same rows. A delta is a number from
  -1 to 1, and one outside that, such as `30`, is refused before any request. A negative is
  kept for a single value or a set and refused
  in a range or a bound, where the absolute value would change the question. A small delta
  is sent as plain digits too, `0.00005` rather than `5e-05`: the API answers a query of
  `delta=5e-05` with a `400`, since it splits that text at its minus. A `bool`, a NaN or an
  infinity is refused rather than sent, since the API reads `delta=nan` as no filter and
  answers with the whole chain. The filter is
  skipped entirely if any contract in the chain carries a null delta, and it is a `400`
  together with a historical `date`
- `strike_limit` (int, optional): Limit the number of strikes
- `range` (str, optional): Moneyness filter. The API reads `itm`, `inthemoney`, `otm`,
  `outthemoney` and `outofthemoney`; any other value is dropped without an error, so
  the chain comes back unfiltered

**Price / Liquidity Filters:**

- `min_bid` (float, optional): Minimum bid price
- `max_bid` (float, optional): Maximum bid price
- `min_ask` (float, optional): Minimum ask price
- `max_ask` (float, optional): Maximum ask price
- `max_bid_ask_spread` (float, optional): Maximum bid-ask spread
- `max_bid_ask_spread_pct` (float, optional): Maximum bid-ask spread percentage
- `min_open_interest` (int, optional): Minimum open interest
- `min_volume` (int, optional): Minimum volume

**Other Filters:**

- `nonstandard` (bool, optional): Include non-standard options
- `side` (str, optional): Filter by side ("call" or "put")
- `am` (bool, optional): Filter for AM expirations
- `pm` (bool, optional): Filter for PM expirations

#### Returns

- If `output_format=OutputFormat.DATAFRAME`: A pandas or polars DataFrame with the options chain data (indexed by optionSymbol). The DataFrame is automatically processed:
  - The `s` column (status) is removed from the DataFrame
  - The DataFrame is indexed by the `optionSymbol` column if present
  - All timestamp fields are automatically converted to `datetime.datetime` objects
- If `output_format=OutputFormat.INTERNAL`: An `OptionsChain` object (or `OptionsChainHumanReadable` if `use_human_readable=True`) (single object, not a list)
- If `output_format=OutputFormat.JSON`: A dictionary with the API's decoded JSON body
- If `output_format=OutputFormat.CSV`: A string containing the filename where CSV data was written
- Raises a `BaseMarketdataException` subclass if an error occurs (rate limits, validation errors, request failures, etc.); see the [README](../README.md#error-handling)

> **Note:** The method returns the requested output, an empty result when the API has no data for the query (`404` with `s: "no_data"`, or `204` for a `Mode.CACHED` request that is not in the cache, see the [README](../README.md#no-data-is-not-an-error)), or raises. On `OutputFormat.INTERNAL` that empty result is `None`, which carries no metadata, so `get_meta(result).cache_miss` cannot tell the two there.

#### Examples

**Get full options chain:**

```python
from marketdata import MarketDataClient

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
chain = client.options.chain("AAPL")
# or
chain = client.options.chain(symbol="AAPL")
print(chain)
```

**Filter by expiration date:**

```python
import datetime
from marketdata import MarketDataClient

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
chain = client.options.chain(
    "AAPL",
    expiration=datetime.date(2024, 12, 20)
)
# or
chain = client.options.chain(
    symbol="AAPL",
    expiration=datetime.date(2024, 12, 20)
)
print(chain)
```

**Filter by days to expiration:**

```python
from marketdata import MarketDataClient

client = MarketDataClient()
# a single value: the expiration closest to 30 days out
chain = client.options.chain("AAPL", days_to_expiration=30)
# a comma-separated list: the closest expiration to each value, deduplicated
chain = client.options.chain("AAPL", days_to_expiration="15,30,45")
# a closed range, inclusive at both ends
chain = client.options.chain("AAPL", days_to_expiration="0-45")
# a comparison operator
chain = client.options.chain("AAPL", days_to_expiration=">=30")
print(chain)
```

**Price a historical chain with a named model:**

```python
import datetime
from marketdata import MarketDataClient

client = MarketDataClient()
# model requires a historical `date`
chain = client.options.chain(
    "AAPL",
    date=datetime.date(2024, 12, 31),
    model="crr",
)
print(chain)
```

**Filter by strike and side:**

```python
from marketdata import MarketDataClient, StrikeFilter

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
chain = client.options.chain(
    "AAPL",
    strike=StrikeFilter.exact(250),
    side="call"
)
# or
chain = client.options.chain(
    symbol="AAPL",
    strike=StrikeFilter.exact(250),
    side="call"
)
print(chain)
```

**Filter by liquidity:**

```python
from marketdata import MarketDataClient

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
chain = client.options.chain(
    "AAPL",
    min_open_interest=100,
    min_volume=50,
    max_bid_ask_spread_pct=5.0
)
# or
chain = client.options.chain(
    symbol="AAPL",
    min_open_interest=100,
    min_volume=50,
    max_bid_ask_spread_pct=5.0
)
print(chain)
```

**Complex filtering example:**

```python
import datetime
from marketdata import MarketDataClient

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
chain = client.options.chain(
    "AAPL",
    expiration=datetime.date(2024, 12, 20),
    range="itm",
    side="call",
    min_open_interest=100,
    min_volume=50
)
# or
chain = client.options.chain(
    symbol="AAPL",
    expiration=datetime.date(2024, 12, 20),
    range="itm",
    side="call",
    min_open_interest=100,
    min_volume=50
)
print(chain)
```

**Get chain as internal object:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
chain = client.options.chain("AAPL", output_format=OutputFormat.INTERNAL)
# or
chain = client.options.chain(symbol="AAPL", output_format=OutputFormat.INTERNAL)

if chain:
    print(f"Status: {chain.s}")
    print(f"Number of options: {len(chain.optionSymbol)}")
    print(f"Underlying symbols: {set(chain.underlying)}")
```

Note: `chain()` returns a single `OptionsChain` object, not a list. All properties of `OptionsChain` are lists where each index represents a single option contract.

**Get chain as JSON:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
json_data = client.options.chain("AAPL", output_format=OutputFormat.JSON)
# or
json_data = client.options.chain(symbol="AAPL", output_format=OutputFormat.JSON)
print(json_data)
```

**Get chain as CSV:**

```python
from pathlib import Path
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
# CSV is written to file and filename is returned
# If filename is not provided, a timestamped file is created in output/ directory
csv_file = client.options.chain("AAPL", output_format=OutputFormat.CSV)
# or with custom filename (directory must exist and file must not exist)
csv_file = client.options.chain(
    "AAPL",
    output_format=OutputFormat.CSV,
    filename=Path("data/chain.csv")
)
# or
csv_file = client.options.chain(
    symbol="AAPL",
    output_format=OutputFormat.CSV,
    filename=Path("data/chain.csv")
)

if csv_file:
    print(f"CSV saved to: {csv_file}")
```

**Using universal parameters:**

```python
from marketdata import MarketDataClient, DateFormat, Mode

client = MarketDataClient()
# Use custom date format and mode
chain = client.options.chain(
    "AAPL",
    expiration=datetime.date(2024, 12, 20),
    date_format=DateFormat.TIMESTAMP,
    mode=Mode.LIVE,
    columns=["optionSymbol", "strike", "bid", "ask"]
)
```

### `lookup()`

Fetches the option symbol for a given lookup string. The lookup string should contain the underlying symbol, expiration date, strike price, and option side formatted as a single string (e.g., "AAPL 28-00-2023 200.0 call"). This method includes API status checking and automatic retry logic.

> **Note:** The `lookup` parameter can be passed as the first positional argument or as a keyword argument. All other parameters must be keyword-only.

#### Parameters

- `lookup` (str): The lookup string containing the underlying symbol, expiration date (formatted as "DD-MM-YYYY"), strike price, and option side (e.g., "AAPL 28-00-2023 200.0 call" or "AAPL 20-12-2024 150.0 put")
- `output_format` (OutputFormat, optional): The format of the returned data. Defaults to `OutputFormat.DATAFRAME`.
  - `OutputFormat.DATAFRAME`: Returns a pandas or polars DataFrame (requires pandas or polars to be installed)
  - `OutputFormat.INTERNAL`: Returns an `OptionsLookup` or `OptionsLookupHumanReadable` object
  - `OutputFormat.JSON`: Returns the decoded JSON as a dictionary
  - `OutputFormat.CSV`: Writes CSV to file and returns filename string

**Universal Parameters** (available for all options methods):

- `date_format` (DateFormat, optional): The date format to use. Defaults to `DateFormat.UNIX`.
  - `DateFormat.TIMESTAMP`: ISO timestamp format
  - `DateFormat.UNIX`: Unix timestamp (seconds since epoch)
  - `DateFormat.SPREADSHEET`: Spreadsheet-compatible format
- `columns` (list[str], optional): List of column names to include in the response. The API applies it to the answer it sends, so it is ignored when `output_format=OutputFormat.INTERNAL`, which needs the whole answer to build its model
- `add_headers` (bool, optional): Whether to add headers to the response
- `use_human_readable` (bool, optional): Whether to use human-readable format
- `mode` (Mode, optional): The data feed mode to use (`Mode.LIVE`, `Mode.CACHED`, `Mode.DELAYED`)
- `filename` (str | Path, optional): File path for CSV output (only used with `output_format=OutputFormat.CSV`). Must end with `.csv`, directory must exist, and file must not already exist. If not provided, a timestamped file is created in `output/` directory (the directory is automatically created if it doesn't exist).

#### Returns

- If `output_format=OutputFormat.DATAFRAME`: A pandas or polars DataFrame with the option symbol (indexed by optionSymbol or Symbol). The DataFrame is automatically processed:
  - The `s` column (status) is removed from the DataFrame
  - The DataFrame is indexed by the `optionSymbol` column if present (or `Symbol` if human-readable)
- If `output_format=OutputFormat.INTERNAL`: An `OptionsLookup` object (or `OptionsLookupHumanReadable` if `use_human_readable=True`) (single object, not a list)
- If `output_format=OutputFormat.JSON`: A dictionary with the API's decoded JSON body
- If `output_format=OutputFormat.CSV`: A string containing the filename where CSV data was written
- Raises a `BaseMarketdataException` subclass if an error occurs (rate limits, validation errors, request failures, etc.); see the [README](../README.md#error-handling)

> **Note:** The method returns the requested output, an empty result when the API has no data for the query (`404` with `s: "no_data"`, or `204` for a `Mode.CACHED` request that is not in the cache, see the [README](../README.md#no-data-is-not-an-error)), or raises. On `OutputFormat.INTERNAL` that empty result is `None`, which carries no metadata, so `get_meta(result).cache_miss` cannot tell the two there.

#### Examples

**Get option symbol for specific parameters:**

```python
from marketdata import MarketDataClient

client = MarketDataClient()
# lookup can be passed positionally or as keyword argument
# Format: "SYMBOL DD-MM-YYYY STRIKE SIDE" (e.g., "AAPL 20-12-2024 150.0 call")
lookup_result = client.options.lookup("AAPL 20-12-2024 150.0 call")
# or
lookup_result = client.options.lookup(lookup="AAPL 20-12-2024 150.0 call")
print(lookup_result)
```

**Get lookup as internal object:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# lookup can be passed positionally or as keyword argument
lookup = client.options.lookup(
    "AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.INTERNAL
)
# or
lookup = client.options.lookup(
    lookup="AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.INTERNAL
)

if lookup:
    print(f"Option Symbol: {lookup.optionSymbol}")
    print(f"Status: {lookup.s}")
```

Note: `lookup()` returns a single `OptionsLookup` object, not a list.

**Get lookup as JSON:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# lookup can be passed positionally or as keyword argument
json_data = client.options.lookup(
    "AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.JSON
)
# or
json_data = client.options.lookup(
    lookup="AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.JSON
)
print(json_data)
```

**Get lookup as CSV:**

```python
from pathlib import Path
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# lookup can be passed positionally or as keyword argument
# CSV is written to file and filename is returned
# If filename is not provided, a timestamped file is created in output/ directory
csv_file = client.options.lookup(
    "AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.CSV
)
# or with custom filename (directory must exist and file must not exist)
csv_file = client.options.lookup(
    "AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.CSV,
    filename=Path("data/lookup.csv")
)
# or
csv_file = client.options.lookup(
    lookup="AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.CSV,
    filename=Path("data/lookup.csv")
)

if csv_file:
    print(f"CSV saved to: {csv_file}")
```

### `quotes()`

Fetches options quotes for one or more option symbols. This method includes API status checking, automatic retry logic, and supports concurrent requests for multiple symbols (within the client's 50 request slots). Each symbol's request retries on its own, so a failed symbol never re-sends the healthy ones. A symbol whose response body cannot be decoded raises `ParseError`, as in every other method, on every output format; in CSV output the merged file keeps the header the API sent (the requested `columns`, the human-readable names) and every row of every symbol. On the other formats the symbols are merged on the model's columns among those the API sent, in the order it sent them (the request order under `columns=`), and a symbol whose answer lacks one of them, or carries one that is not a list as long as its others, raises `ParseError` as well, since merging it would put the next symbol's values on its row.

> **Note:** The `symbols` parameter can be passed as the first positional argument or as a keyword argument. All other parameters must be keyword-only.

#### Parameters

- `symbols` (str | list[str]): A single option symbol string (e.g., "AAPL240120C00150000") or a list of option symbols
- `output_format` (OutputFormat, optional): The format of the returned data. Defaults to `OutputFormat.DATAFRAME`.
  - `OutputFormat.DATAFRAME`: Returns a pandas or polars DataFrame (requires pandas or polars to be installed)
  - `OutputFormat.INTERNAL`: Returns an `OptionsQuotes` object
  - `OutputFormat.JSON`: Returns the decoded JSON as a dictionary
  - `OutputFormat.CSV`: Writes CSV to file and returns filename string

**Universal Parameters** (available for all options methods):

- `date_format` (DateFormat, optional): The date format to use. Defaults to `DateFormat.UNIX`.
  - `DateFormat.TIMESTAMP`: ISO timestamp format
  - `DateFormat.UNIX`: Unix timestamp (seconds since epoch)
  - `DateFormat.SPREADSHEET`: Spreadsheet-compatible format
- `columns` (list[str], optional): List of column names to include in the response. The API applies it to the answer it sends, so it is ignored when `output_format=OutputFormat.INTERNAL`, which needs the whole answer to build its model
- `add_headers` (bool, optional): Whether to add headers to the response
- `use_human_readable` (bool, optional): Whether to use human-readable format
- `mode` (Mode, optional): The data feed mode to use (`Mode.LIVE`, `Mode.CACHED`, `Mode.DELAYED`)
- `filename` (str | Path, optional): File path for CSV output (only used with `output_format=OutputFormat.CSV`). Must end with `.csv`, directory must exist, and file must not already exist. If not provided, a timestamped file is created in `output/` directory (the directory is automatically created if it doesn't exist).

**Historical Parameters:**

- `date` (datetime.date, optional): Historical end-of-day quote date (ISO 8601, unix, or spreadsheet)
- `from_date` (datetime.date, optional): Start of date range, inclusive (ISO 8601, unix, or spreadsheet)
- `to_date` (datetime.date, optional): End of date range, exclusive (ISO 8601, unix, or spreadsheet)
- `model` (`"bsm"`, `"bjs"`, `"crr"`, `"baw"`, `"default"`, optional): The pricing
  model of `iv` and the greeks on a historical request (`date`, or `from_date` and
  `to_date`). `bsm` (Black-Scholes-Merton) prices every contract. `bjs`
  (Bjerksund-Stensland 2002), `crr` (Cox-Ross-Rubinstein binomial tree) and `baw`
  (Barone-Adesi-Whaley) price the American contracts, and the European contracts
  keep `bsm`. If omitted or `default`, American contracts use `bjs` and European
  contracts use `bsm`, with broker conventions: a contract without a bid is priced
  from half its ask, a contract priced at or below the model's lowest price gets
  the greeks of an option without time value, a contract on its expiration day
  gets its greeks at expiration, and delta stays between -1 and 1. A named model
  returns its own output instead: those contracts get null values, and delta is
  the model's own. Without `date`, or `from_date` and `to_date`, the request is
  rejected with a `400`. Only available on paid plans: a free plan, a trial or a
  call without a token gets a `402`, raised as `MarketdataHttpError`

#### Returns

- If `output_format=OutputFormat.DATAFRAME`: A pandas or polars DataFrame with options quotes data (indexed by optionSymbol/Symbol). The DataFrame is automatically processed:
  - The `s` column (status) is removed from the DataFrame
  - The DataFrame is indexed by the `optionSymbol` column if present (or `Symbol` if human-readable)
  - All timestamp fields are automatically converted to `datetime.datetime` objects
  - Data from multiple symbols is merged into a single DataFrame
- If `output_format=OutputFormat.INTERNAL`: An `OptionsQuotes` object (or `OptionsQuotesHumanReadable` if `use_human_readable=True`) (single object, not a list) containing merged data from all requested symbols. All properties are lists where each index represents a single option contract.
- If `output_format=OutputFormat.JSON`: A dictionary with the API's JSON, merged across the requested symbols. Under `use_human_readable=True` the keys are the API's (`Expiration Date`), and the status flag `s` is added as `"ok"` when the answers carry none (under `columns=`)
- If `output_format=OutputFormat.CSV`: A string containing the filename where CSV data was written (merged from all requested symbols)
- Raises a `BaseMarketdataException` subclass if an error occurs (rate limits, validation errors, request failures, no valid responses received, etc.); see the [README](../README.md#error-handling)

> **Note:** The method returns the requested output, an empty result when the API has no data for every symbol (`404` with `s: "no_data"`, or `204` for a `Mode.CACHED` request that is not in the cache, see the [README](../README.md#no-data-is-not-an-error)), or raises. A symbol with no data is left out of the result, and `get_meta(result).cache_miss` is `True` when a `204` is the reason. The method uses concurrent requests, within the client's 50 request slots (see the [README](../README.md#concurrent-requests)), to fetch quotes for multiple symbols efficiently. On `OutputFormat.INTERNAL` the empty result is `None`, which carries no metadata, so `get_meta(result).cache_miss` cannot tell the two there.

#### Examples

**Get quotes for a single option symbol:**

```python
from marketdata import MarketDataClient

client = MarketDataClient()
# symbols can be passed positionally or as keyword argument
quotes = client.options.quotes("AAPL240120C00150000")
# or
quotes = client.options.quotes(symbols="AAPL240120C00150000")
print(quotes)
```

**Get quotes for multiple option symbols:**

```python
from marketdata import MarketDataClient

client = MarketDataClient()
# symbols can be passed positionally or as keyword argument
quotes = client.options.quotes([
    "AAPL240120C00150000",
    "AAPL240120P00150000",
    "AAPL240120C00160000"
])
# or
quotes = client.options.quotes(symbols=[
    "AAPL240120C00150000",
    "AAPL240120P00150000",
    "AAPL240120C00160000"
])
print(quotes)
```

**Get quotes as internal object:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbols can be passed positionally or as keyword argument
quotes = client.options.quotes("AAPL240120C00150000", output_format=OutputFormat.INTERNAL)
# or
quotes = client.options.quotes(symbols="AAPL240120C00150000", output_format=OutputFormat.INTERNAL)

if quotes:
    print(f"Status: {quotes.s}")
    print(f"Number of options: {len(quotes.optionSymbol)}")
```

Note: `quotes()` returns a single `OptionsQuotes` object, not a list. All properties of `OptionsQuotes` are lists where each index represents a single option contract. When multiple symbols are requested, the data is merged into a single object.

**Get quotes as JSON:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbols can be passed positionally or as keyword argument
json_data = client.options.quotes("AAPL240120C00150000", output_format=OutputFormat.JSON)
# or
json_data = client.options.quotes(symbols="AAPL240120C00150000", output_format=OutputFormat.JSON)
print(json_data)
```

**Get quotes as CSV:**

```python
from pathlib import Path
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbols can be passed positionally or as keyword argument
# CSV is written to file and filename is returned
# If filename is not provided, a timestamped file is created in output/ directory
csv_file = client.options.quotes("AAPL240120C00150000", output_format=OutputFormat.CSV)
# or with custom filename (directory must exist and file must not exist)
csv_file = client.options.quotes(
    "AAPL240120C00150000",
    output_format=OutputFormat.CSV,
    filename=Path("data/quotes.csv")
)
# or
csv_file = client.options.quotes(
    symbols="AAPL240120C00150000",
    output_format=OutputFormat.CSV,
    filename=Path("data/quotes.csv")
)

if csv_file:
    print(f"CSV saved to: {csv_file}")
```

**Using universal parameters:**

```python
from marketdata import MarketDataClient, DateFormat, Mode

client = MarketDataClient()
# Use custom date format and mode
quotes = client.options.quotes(
    ["AAPL240120C00150000", "AAPL240120P00150000"],
    date_format=DateFormat.TIMESTAMP,
    mode=Mode.LIVE,
    columns=["optionSymbol", "strike", "bid", "ask", "volume"]
)
```

**Price a historical quote with a named model:**

```python
import datetime
from marketdata import MarketDataClient

client = MarketDataClient()
# model requires date, or from_date and to_date
quotes = client.options.quotes(
    "AAPL240120C00150000",
    date=datetime.date(2024, 12, 31),
    model="baw",
)
print(quotes)
```

## OptionsExpirations Object

When using `OutputFormat.INTERNAL` with `expirations()`, the method returns an `OptionsExpirations` object (or `OptionsExpirationsHumanReadable` if `use_human_readable=True`) with the following properties:

### OptionsExpirations Properties

- `s` (str): Status string
- `expirations` (list[datetime.datetime | None]): List of expiration dates
- `updated` (datetime.datetime | None): Last update timestamp

### OptionsExpirationsHumanReadable Properties

When `use_human_readable=True`:
- `Expirations` (list[datetime.datetime | None]): List of expiration dates
- `Date` (datetime.datetime | None): Last update timestamp (replaces `updated`)

### Example Usage

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
expirations = client.options.expirations("AAPL", output_format=OutputFormat.INTERNAL)
# or
expirations = client.options.expirations(symbol="AAPL", output_format=OutputFormat.INTERNAL)

if expirations:
    print(f"Status: {expirations.s}")
    for exp_date in expirations.expirations:
        print(f"Expiration: {exp_date.strftime('%Y-%m-%d')}")
    print(f"Updated: {expirations.updated}")
```

## OptionsChain Object

When using `OutputFormat.INTERNAL` with `chain()`, the method returns an `OptionsChain` object (or `OptionsChainHumanReadable` if `use_human_readable=True`) with the following properties:

### OptionsChain Properties

All properties are lists with the same length, where each index represents a single option contract:

- `s` (str): Status string
- `optionSymbol` (list[str]): List of option symbols
- `underlying` (list[str]): List of underlying stock symbols
- `expiration` (list[datetime.datetime | None]): List of expiration dates
- `side` (list[str]): List of option sides ("call" or "put")
- `strike` (list[Decimal]): List of strike prices
- `firstTraded` (list[datetime.datetime | None]): List of first traded dates
- `dte` (list[int]): List of days to expiration
- `updated` (list[datetime.datetime | None]): List of last update timestamps
- `bid` (list[Decimal]): List of bid prices
- `bidSize` (list[int]): List of bid sizes
- `mid` (list[Decimal]): List of mid prices
- `ask` (list[Decimal]): List of ask prices
- `askSize` (list[int]): List of ask sizes
- `last` (list[Decimal]): List of last trade prices
- `openInterest` (list[int]): List of open interest values
- `volume` (list[int]): List of volume values
- `inTheMoney` (list[bool]): List indicating if options are in the money
- `intrinsicValue` (list[Decimal]): List of intrinsic values
- `extrinsicValue` (list[Decimal]): List of extrinsic values
- `underlyingPrice` (list[Decimal]): List of underlying prices
- `iv` (list[float]): List of implied volatilities
- `delta` (list[float]): List of delta values
- `gamma` (list[float]): List of gamma values
- `theta` (list[float]): List of theta values
- `vega` (list[float]): List of vega values

### Example Usage

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbol can be passed positionally or as keyword argument
chain = client.options.chain("AAPL", output_format=OutputFormat.INTERNAL)
# or
chain = client.options.chain(symbol="AAPL", output_format=OutputFormat.INTERNAL)

if chain:
    print(f"Status: {chain.s}")
    print(f"Total options: {len(chain.optionSymbol)}")

    # Access individual option data by index
    for i in range(min(5, len(chain.optionSymbol))):
        print(f"\nOption {i+1}:")
        print(f"  Symbol: {chain.optionSymbol[i]}")
        print(f"  Strike: ${chain.strike[i]}")
        print(f"  Side: {chain.side[i]}")
        print(f"  Expiration: {chain.expiration[i].strftime('%Y-%m-%d')}")
        print(f"  Bid: ${chain.bid[i]}")
        print(f"  Ask: ${chain.ask[i]}")
        print(f"  Mid: ${chain.mid[i]}")
        print(f"  Volume: {chain.volume[i]}")
        print(f"  Open Interest: {chain.openInterest[i]}")
        print(f"  Delta: {chain.delta[i]}")
        print(f"  IV: {chain.iv[i]}")
```

### OptionsChainHumanReadable Properties

When `use_human_readable=True`, the object uses human-readable field names similar to `OptionsQuotesHumanReadable`:
- `Symbol` (list[str]): List of option symbols (replaces `optionSymbol`)
- `Underlying` (list[str]): List of underlying stock symbols
- `Expiration_Date` (list[datetime.datetime | None]): List of expiration dates (replaces `expiration`)
- `Option_Side` (list[str]): List of option sides (replaces `side`)
- `Strike` (list[Decimal]): List of strike prices
- `First_Traded` (list[datetime.datetime | None]): List of first traded dates (replaces `firstTraded`)
- `Days_To_Expiration` (list[int]): List of days to expiration (replaces `dte`)
- `Date` (list[datetime.datetime | None]): List of last update timestamps (replaces `updated`)
- `Bid`, `Bid_Size`, `Mid`, `Ask`, `Ask_Size`, `Last`, `Open_Interest`, `Volume`, `In_The_Money`, `Intrinsic_Value`, `Extrinsic_Value`, `Underlying_Price`, `IV`, `Delta`, `Gamma`, `Theta`, `Vega`: Same structure as `OptionsQuotesHumanReadable`
```

## OptionsQuotes Object

When using `OutputFormat.INTERNAL` with `quotes()`, the method returns an `OptionsQuotes` object (or `OptionsQuotesHumanReadable` if `use_human_readable=True`) with the following properties:

### OptionsQuotes Properties

All properties are lists with the same length, where each index represents a single option contract:

- `s` (str): Status string
- `optionSymbol` (list[str]): List of option symbols
- `underlying` (list[str]): List of underlying stock symbols
- `expiration` (list[datetime.datetime | None]): List of expiration dates
- `side` (list[str]): List of option sides ("call" or "put")
- `strike` (list[Decimal]): List of strike prices
- `firstTraded` (list[datetime.datetime | None]): List of first traded dates
- `dte` (list[int]): List of days to expiration
- `updated` (list[datetime.datetime | None]): List of last update timestamps
- `bid` (list[Decimal]): List of bid prices
- `bidSize` (list[int]): List of bid sizes
- `mid` (list[Decimal]): List of mid prices
- `ask` (list[Decimal]): List of ask prices
- `askSize` (list[int]): List of ask sizes
- `last` (list[Decimal]): List of last trade prices
- `openInterest` (list[int]): List of open interest values
- `volume` (list[int]): List of volume values
- `inTheMoney` (list[bool]): List indicating if options are in the money
- `intrinsicValue` (list[Decimal]): List of intrinsic values
- `extrinsicValue` (list[Decimal]): List of extrinsic values
- `underlyingPrice` (list[Decimal]): List of underlying prices
- `iv` (list[float]): List of implied volatilities
- `delta` (list[float]): List of delta values
- `gamma` (list[float]): List of gamma values
- `theta` (list[float]): List of theta values
- `vega` (list[float]): List of vega values

### OptionsQuotesHumanReadable Properties

When `use_human_readable=True`:
- `Symbol` (list[str]): List of option symbols (replaces `optionSymbol`)
- `Underlying` (list[str]): List of underlying stock symbols
- `Expiration_Date` (list[datetime.datetime | None]): List of expiration dates (replaces `expiration`)
- `Option_Side` (list[str]): List of option sides (replaces `side`)
- `Strike` (list[Decimal]): List of strike prices
- `First_Traded` (list[datetime.datetime | None]): List of first traded dates (replaces `firstTraded`)
- `Days_To_Expiration` (list[int]): List of days to expiration (replaces `dte`)
- `Date` (list[datetime.datetime | None]): List of last update timestamps (replaces `updated`)
- `Bid` (list[Decimal]): List of bid prices
- `Bid_Size` (list[int]): List of bid sizes (replaces `bidSize`)
- `Mid` (list[Decimal]): List of mid prices
- `Ask` (list[Decimal]): List of ask prices
- `Ask_Size` (list[int]): List of ask sizes (replaces `askSize`)
- `Last` (list[Decimal]): List of last trade prices
- `Open_Interest` (list[int]): List of open interest values (replaces `openInterest`)
- `Volume` (list[int]): List of volume values
- `In_The_Money` (list[bool]): List indicating if options are in the money (replaces `inTheMoney`)
- `Intrinsic_Value` (list[Decimal]): List of intrinsic values (replaces `intrinsicValue`)
- `Extrinsic_Value` (list[Decimal]): List of extrinsic values (replaces `extrinsicValue`)
- `Underlying_Price` (list[Decimal]): List of underlying prices (replaces `underlyingPrice`)
- `IV` (list[float]): List of implied volatilities (replaces `iv`)
- `Delta` (list[float]): List of delta values
- `Gamma` (list[float]): List of gamma values
- `Theta` (list[float]): List of theta values
- `Vega` (list[float]): List of vega values

### Example Usage

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# symbols can be passed positionally or as keyword argument
quotes = client.options.quotes("AAPL240120C00150000", output_format=OutputFormat.INTERNAL)
# or
quotes = client.options.quotes(symbols="AAPL240120C00150000", output_format=OutputFormat.INTERNAL)

if quotes:
    print(f"Status: {quotes.s}")
    print(f"Total options: {len(quotes.optionSymbol)}")

    # Access individual option data by index
    for i in range(min(5, len(quotes.optionSymbol))):
        print(f"\nOption {i+1}:")
        print(f"  Symbol: {quotes.optionSymbol[i]}")
        print(f"  Strike: ${quotes.strike[i]}")
        print(f"  Side: {quotes.side[i]}")
        print(f"  Expiration: {quotes.expiration[i].strftime('%Y-%m-%d')}")
        print(f"  Bid: ${quotes.bid[i]}")
        print(f"  Ask: ${quotes.ask[i]}")
        print(f"  Mid: ${quotes.mid[i]}")
        print(f"  Volume: {quotes.volume[i]}")
        print(f"  Open Interest: {quotes.openInterest[i]}")
        print(f"  Delta: {quotes.delta[i]}")
        print(f"  IV: {quotes.iv[i]}")
```

**Get quotes with human-readable format:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
quotes = client.options.quotes(
    "AAPL240120C00150000",
    output_format=OutputFormat.INTERNAL,
    use_human_readable=True
)

if quotes:
    print(f"Total options: {len(quotes.Symbol)}")
    for i in range(min(5, len(quotes.Symbol))):
        print(f"\nOption {i+1}:")
        print(f"  Symbol: {quotes.Symbol[i]}")
        print(f"  Strike: ${quotes.Strike[i]}")
        print(f"  Option Side: {quotes.Option_Side[i]}")
        print(f"  Expiration Date: {quotes.Expiration_Date[i].strftime('%Y-%m-%d')}")
        print(f"  Bid: ${quotes.Bid[i]}")
        print(f"  Ask: ${quotes.Ask[i]}")
        print(f"  Mid: ${quotes.Mid[i]}")
        print(f"  Volume: {quotes.Volume[i]}")
        print(f"  Open Interest: {quotes.Open_Interest[i]}")
        print(f"  Delta: {quotes.Delta[i]}")
        print(f"  IV: {quotes.IV[i]}")
```

**Note:** When requesting quotes for multiple symbols, the `OptionsQuotes` object merges all data into a single object. All properties remain lists where each index corresponds to a single option contract from any of the requested symbols.

## OptionsLookup Object

When using `OutputFormat.INTERNAL` with `lookup()`, the method returns an `OptionsLookup` object (or `OptionsLookupHumanReadable` if `use_human_readable=True`) with the following properties:

### Properties

- `s` (str): Status string
- `optionSymbol` (str): The option symbol string

### OptionsLookupHumanReadable Properties

When `use_human_readable=True`:
- `Symbol` (str): The option symbol string

### Example Usage

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# lookup can be passed positionally or as keyword argument
lookup = client.options.lookup(
    "AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.INTERNAL
)
# or
lookup = client.options.lookup(
    lookup="AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.INTERNAL
)

if lookup:
    print(f"Status: {lookup.s}")
    print(f"Option Symbol: {lookup.optionSymbol}")
```

**Get lookup with human-readable format:**

```python
from marketdata import MarketDataClient, OutputFormat

client = MarketDataClient()
# Uses Symbol instead of optionSymbol
lookup = client.options.lookup(
    "AAPL 20-12-2024 150.0 call",
    output_format=OutputFormat.INTERNAL,
    use_human_readable=True
)

if lookup:
    print(f"Option Symbol: {lookup.Symbol}")
```

