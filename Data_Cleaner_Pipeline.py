"""Convert a Qualtrics CSV export into complete and deduplicated Excel files.

The complete workbook keeps every valid response and bolds every row whose
SONA ID occurs more than once. The unique workbook keeps the first response
for each SONA ID, based on the original order of the Qualtrics CSV.

The script uses only Python's standard library. No pip installation is needed.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import tempfile
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from xml.sax.saxutils import escape


# Study configuration
TOTAL_PAIRS = 52

# Matched pairs include both Positive-Positive and Negative-Negative pairs.
MATCHED_IDS = tuple(range(1, 27))

# Mixed pairs contain one positive and one negative adjective.
MIXED_IDS = tuple(range(27, 53))

# Pair-ID groups used to calculate the overall study means.
# Python ranges exclude the final number:
#   range(1, 14) contains IDs 1 through 13.
#   range(14, 27) contains IDs 14 through 26.
#   range(27, 53) contains IDs 27 through 52.
POSITIVE_POSITIVE_IDS = tuple(range(1, 14))
NEGATIVE_NEGATIVE_IDS = tuple(range(14, 27))
POSITIVE_NEGATIVE_IDS = tuple(range(27, 53))


# Required questionnaire and demographic fields
QUESTIONNAIRE_FIELDS = [
    "imc",
    "english",
    "careless",
    "age",
    "gender",
    "gender_text",
    "year_school",
    "year_school_text",
    "ethnicity",
    "ethnicity_text",
    "hispanic",
]


def get_field(row, name):
    """
    Retrieve an embedded-data field from a Qualtrics response.

    The function first searches for the Qualtrics embedded-data format
    beginning with '__js_'. If that column does not exist, it searches
    for the field without the prefix.
    """
    return row.get(f"__js_{name}", row.get(name, ""))


def find_column(headers, *names):
    """Return the first matching Qualtrics column, accepting __js_ aliases."""
    for name in names:
        for candidate in (name, f"__js_{name}"):
            if candidate in headers:
                return candidate
    raise ValueError(
        "Missing required CSV column. Expected one of: "
        + ", ".join(names)
    )


def is_qualtrics_metadata_row(row, trials_column):
    """Identify the two descriptive rows Qualtrics places below the header."""
    trials_value = (row.get(trials_column) or "").strip()
    if trials_value == "__js_trials_json":
        return True
    return trials_value.startswith("{") and '"ImportId"' in trials_value


def calculate_average(times, pair_ids):
    """
    Calculate a participant's mean response time for one condition.

    The average is calculated only when every required pair ID has a
    valid response time. A blank value is returned when the condition
    is incomplete.
    """
    values = [times.get(pair_id) for pair_id in pair_ids]

    # Do not calculate the average if any required RT is missing.
    if any(value is None for value in values):
        return ""

    # Round the participant-level average to three decimal places.
    return round(mean(values), 3)


def normalize_recorded_date(value):
    """Keep the Qualtrics recorded timestamp in a sortable format."""
    text = str(value or "").strip()
    if not text:
        return ""

    formats = (
        "%Y-%m-%d %H:%M:%S",
        "%m/%d/%Y %I:%M %p",
        "%m/%d/%Y %H:%M",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
    )
    for date_format in formats:
        try:
            parsed = datetime.strptime(text, date_format)
            return parsed.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            pass
    return text


def process_response(row):
    """Convert one Qualtrics response into wide format."""

    # Extract participant ID and completion date.
    # The original pipeline used [:10] to keep only YYYY-MM-DD and remove
    # the time. This version keeps the full RecordedDate timestamp so the
    # exact registration time remains available when reviewing attempts.
    result = {
        "SONA ID": get_field(row, "sona_id").strip(),
        "Recorded Date": normalize_recorded_date(
            row.get("RecordedDate")
            or row.get("recordedDate")
            or ""
        ),
    }

    # Initialize the selected-word and response-time columns
    # for all 52 experimental pairs.
    for pair_id in range(1, TOTAL_PAIRS + 1):
        result[f"ID: {pair_id}"] = ""
        result[f"Response time ID: {pair_id}"] = ""

    # Store valid response times and selected words by pair ID.
    response_times = {}
    words = {}

    # Count how many times each pair ID appears in the response.
    pair_counts = Counter()

    # Parse the JSON containing the experimental responses.
    try:
        trials = json.loads(get_field(row, "trials_json"))

        # Reject the payload if it is not a list of trials.
        if not isinstance(trials, list):
            trials = []

    except (json.JSONDecodeError, TypeError, RecursionError):
        trials = []

    # Match every selected word and RT using its original pair ID.
    # This ensures that randomized presentation order does not affect
    # the final column order.
    for trial in trials:

        # Ignore entries that are not dictionaries.
        if not isinstance(trial, dict):
            continue

        # Convert the trial ID to an integer.
        try:
            pair_id = int(trial["id"])
        except (KeyError, ValueError, TypeError):
            continue

        # Ignore IDs outside the expected range of 1 through 52.
        if not 1 <= pair_id <= TOTAL_PAIRS:
            continue

        pair_counts[pair_id] += 1

        word = trial.get("word")
        rt = trial.get("rt", trial.get("response_time"))

        # Validate the selected word.
        if not isinstance(word, str) or not word.strip():
            continue

        # Validate the response time.
        # It must be a finite, nonnegative number.
        if (
            type(rt) not in (int, float)
            or not math.isfinite(rt)
            or rt < 0
        ):
            continue

        words[pair_id] = word.strip()
        response_times[pair_id] = rt

    # Populate the pair columns in numerical order.
    for pair_id in range(1, TOTAL_PAIRS + 1):

        # Use the response only when the pair ID appears exactly once.
        # This prevents the pipeline from silently selecting between
        # duplicated trials.
        if pair_counts[pair_id] == 1:
            result[f"ID: {pair_id}"] = words.get(pair_id, "")
            result[f"Response time ID: {pair_id}"] = (
                response_times.get(pair_id, "")
            )

        else:
            # Remove duplicated pair IDs from valid RT calculations.
            response_times.pop(pair_id, None)

    # Include questionnaire and demographic responses.
    for field in QUESTIONNAIRE_FIELDS:
        result[field] = get_field(row, field)

    # Retain the original Qualtrics Response ID for tracking attempts.
    result["Response ID"] = row.get("ResponseId", "")

    # Count how many of the 52 pairs contain valid response times.
    result["Valid pairs"] = len(response_times)

    # Mark whether the participant has all 52 valid pairs.
    result["Pair validation"] = (
        "Complete"
        if len(response_times) == TOTAL_PAIRS
        else "Incomplete or invalid"
    )

    # Calculate the participant's average matched response time
    # using IDs 1 through 26.
    result["Average matched RT (ms)"] = calculate_average(
        response_times,
        MATCHED_IDS,
    )

    # Calculate the participant's average mixed response time
    # using IDs 27 through 52.
    result["Average mixed RT (ms)"] = calculate_average(
        response_times,
        MIXED_IDS,
    )

    return result


def calculate_overall_pair_mean(responses, pair_ids):
    """
    Calculate the pooled mean response time for a group of pair IDs.

    This function collects every valid response time for the specified
    IDs across all participants. Invalid, missing, or blank response
    times are excluded from the calculation.

    For example, when pair_ids contains IDs 1 through 13, the returned
    value is the overall Positive-Positive response-time mean.
    """
    values = []

    # Examine every processed participant response.
    for response in responses:

        # Collect the response time for each requested pair ID.
        for pair_id in pair_ids:
            value = response.get(
                f"Response time ID: {pair_id}",
                "",
            )

            # Include only valid, finite numeric response times.
            if (
                type(value) in (int, float)
                and math.isfinite(value)
            ):
                values.append(value)

    # Return a blank value if no valid response times were found.
    if not values:
        return ""

    # Return the pooled mean rounded to three decimal places.
    return round(mean(values), 3)


def calculate_column_mean(responses, column):
    """
    Calculate the mean of a participant-level average column.

    This function calculates the overall mean of the participants'
    Average matched RT or Average mixed RT values.

    Blank values are excluded because they represent participants
    with an incomplete condition.
    """
    values = [
        response[column]
        for response in responses

        # Include only valid, finite numeric averages.
        if type(response.get(column)) in (int, float)
        and math.isfinite(response[column])
    ]

    # Return a blank value if the column has no valid averages.
    if not values:
        return ""

    # Return the column mean rounded to three decimal places.
    return round(mean(values), 3)


def output_columns():
    """Define the final column order used by both Excel files."""
    # Define the final column order.
    columns = ["SONA ID", "Recorded Date"]

    # Place each selected word directly before its response time.
    for pair_id in range(1, TOTAL_PAIRS + 1):
        columns.extend([
            f"ID: {pair_id}",
            f"Response time ID: {pair_id}",
        ])

    # Add the questionnaire and demographic fields after the pairs.
    columns.extend(QUESTIONNAIRE_FIELDS)

    # Add participant-level validation, condition averages,
    # and dataset-level summary columns.
    columns.extend([
        "Response ID",
        "Valid pairs",
        "Pair validation",
        "Duplicate SONA ID",
        "Average matched RT (ms)",
        "Average mixed RT (ms)",

        # Dataset-level means calculated using all participants.
        "Overall Positive-Positive Mean RT (ms)",
        "Overall Negative-Negative Mean RT (ms)",
        "Overall Positive-Negative Mean RT (ms)",

        # Means of the participant-level matched and mixed averages.
        "Mean of Average matched RT (ms)",
        "Mean of Average mixed RT (ms)",
    ])
    return columns


def add_dataset_summaries(responses):
    """Add dataset-level results to the first data row only."""
    if not responses:
        return

    summary_columns = [
        "Overall Positive-Positive Mean RT (ms)",
        "Overall Negative-Negative Mean RT (ms)",
        "Overall Positive-Negative Mean RT (ms)",
        "Mean of Average matched RT (ms)",
        "Mean of Average mixed RT (ms)",
    ]
    for response in responses:
        for column in summary_columns:
            response[column] = ""

    # Store each dataset-level result in the first data row only.
    # These results summarize the complete dataset and do not represent
    # the individual participant shown in the first row.
    # The remaining rows in these five columns will be blank.

    # Pooled mean of all valid Positive-Positive RTs from IDs 1–13.
    responses[0]["Overall Positive-Positive Mean RT (ms)"] = (
        calculate_overall_pair_mean(
            responses,
            POSITIVE_POSITIVE_IDS,
        )
    )

    # Pooled mean of all valid Negative-Negative RTs from IDs 14–26.
    responses[0]["Overall Negative-Negative Mean RT (ms)"] = (
        calculate_overall_pair_mean(
            responses,
            NEGATIVE_NEGATIVE_IDS,
        )
    )

    # Pooled mean of all valid Positive-Negative RTs from IDs 27–52.
    responses[0]["Overall Positive-Negative Mean RT (ms)"] = (
        calculate_overall_pair_mean(
            responses,
            POSITIVE_NEGATIVE_IDS,
        )
    )

    # Overall mean of the participants' Average matched RT values.
    # Participants with a blank matched average are excluded.
    responses[0]["Mean of Average matched RT (ms)"] = (
        calculate_column_mean(
            responses,
            "Average matched RT (ms)",
        )
    )

    # Overall mean of the participants' Average mixed RT values.
    # Participants with a blank mixed average are excluded.
    responses[0]["Mean of Average mixed RT (ms)"] = (
        calculate_column_mean(
            responses,
            "Average mixed RT (ms)",
        )
    )


def read_qualtrics_csv(input_path):
    """Read the original Qualtrics CSV and return wide-format responses."""

    # Increase the maximum allowed CSV field size because trials_json
    # may contain a large JSON string.
    csv.field_size_limit(16 * 1024 * 1024)

    responses = []
    metadata_rows = 0

    # Read the original Qualtrics CSV.
    with input_path.open(
        "r",
        encoding="utf-8-sig",
        newline="",
    ) as file:

        reader = csv.DictReader(file, strict=True)
        headers = [header.strip() for header in (reader.fieldnames or [])]
        reader.fieldnames = headers
        trials_column = find_column(headers, "trials_json")
        find_column(headers, "sona_id")
        find_column(headers, "RecordedDate", "recordedDate")

        # Confirm that the export contains the required trials column.
        if not any(
            field in headers
            for field in ["__js_trials_json", "trials_json"]
        ):
            raise ValueError("Missing trials_json column.")

        for row in reader:

            # Skip the descriptive Qualtrics metadata row.
            if row.get("ResponseId") == "Response ID":
                metadata_rows += 1
                continue

            # Skip the Qualtrics ImportId metadata row.
            if '"ImportId"' in row.get("ResponseId", ""):
                metadata_rows += 1
                continue

            # The same metadata rows can also be identified through
            # the trials column when Qualtrics uses different labels.
            if is_qualtrics_metadata_row(row, trials_column):
                metadata_rows += 1
                continue

            # Skip completely empty rows.
            if not any(row.values()):
                continue

            # Convert the response to wide format.
            responses.append(process_response(row))

    return responses, metadata_rows


def excel_column_name(index):
    """Convert a one-based column number to an Excel column name."""
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def xml_cell(reference, value, style_id=0):
    """Create one worksheet cell in Office Open XML format."""
    style = f' s="{style_id}"' if style_id else ""
    if value == "" or value is None:
        return f'<c r="{reference}"{style} t="inlineStr"><is><t></t></is></c>'
    if isinstance(value, bool):
        return f'<c r="{reference}"{style} t="b"><v>{int(value)}</v></c>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{reference}"{style}><v>{value}</v></c>'
    text = str(value)
    preserve = ' xml:space="preserve"' if text != text.strip() else ""
    return (
        f'<c r="{reference}"{style} t="inlineStr"><is>'
        f'<t{preserve}>{escape(text)}</t></is></c>'
    )


def worksheet_xml(columns, responses, bold_ids):
    """Create the worksheet XML and bold rows with repeated SONA IDs."""
    last_column = excel_column_name(len(columns))
    last_row = len(responses) + 1
    rows_xml = []

    header_cells = [
        xml_cell(f"{excel_column_name(column)}1", value, 1)
        for column, value in enumerate(columns, 1)
    ]
    rows_xml.append(
        f'<row r="1" ht="30" customHeight="1">'
        f'{"".join(header_cells)}</row>'
    )

    for excel_row, response in enumerate(responses, 2):
        # Every response belonging to a repeated nonblank SONA ID is
        # bolded in the complete workbook, including its first appearance.
        style_id = 2 if response["SONA ID"] in bold_ids else 0
        cells = [
            xml_cell(
                f"{excel_column_name(column)}{excel_row}",
                response.get(field, ""),
                style_id,
            )
            for column, field in enumerate(columns, 1)
        ]
        rows_xml.append(
            f'<row r="{excel_row}">{"".join(cells)}</row>'
        )

    # Keep participant identifiers and dates visible while allowing
    # long pair and questionnaire headings to wrap.
    column_widths = [
        '<col min="1" max="1" width="14" customWidth="1"/>',
        '<col min="2" max="2" width="21" customWidth="1"/>',
        '<col min="3" max="106" width="18" customWidth="1"/>',
        f'<col min="107" max="{len(columns)}" width="22" customWidth="1"/>',
    ]

    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <dimension ref="A1:{last_column}{last_row}"/>
  <sheetViews>
    <sheetView workbookViewId="0">
      <pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>
      <selection pane="bottomLeft" activeCell="A2" sqref="A2"/>
    </sheetView>
  </sheetViews>
  <sheetFormatPr defaultRowHeight="15"/>
  <cols>{''.join(column_widths)}</cols>
  <sheetData>{''.join(rows_xml)}</sheetData>
  <autoFilter ref="A1:{last_column}{last_row}"/>
</worksheet>'''


def write_xlsx(path, columns, responses, bold_ids):
    """Write one standards-compliant XLSX without third-party packages."""
    path.parent.mkdir(parents=True, exist_ok=True)
    now = (
        datetime.now(timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )

    content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>'''
    root_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
  <Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>
</Relationships>'''
    workbook = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <bookViews><workbookView xWindow="0" yWindow="0" windowWidth="24000" windowHeight="12000"/></bookViews>
  <sheets><sheet name="Responses" sheetId="1" r:id="rId1"/></sheets>
</workbook>'''
    workbook_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>'''
    styles = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <fonts count="2">
    <font><sz val="10"/><name val="Arial"/><family val="2"/></font>
    <font><b/><sz val="10"/><name val="Arial"/><family val="2"/></font>
  </fonts>
  <fills count="3">
    <fill><patternFill patternType="none"/></fill>
    <fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFD9EAF7"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="3">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>
  </cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''
    core = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:creator>Kevin Ayala Vilchis</dc:creator>
  <cp:lastModifiedBy>Kevin Ayala Vilchis</cp:lastModifiedBy>
  <dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created>
  <dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified>
</cp:coreProperties>'''
    app = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">
  <Application>Microsoft Excel</Application>
</Properties>'''

    # Export the cleaned data without leaving a partially written file.
    # The temporary file is moved into place only after the XLSX archive
    # has been completed successfully.
    with tempfile.NamedTemporaryFile(
        dir=path.parent,
        suffix=".xlsx",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)

    try:
        with zipfile.ZipFile(
            temporary_path,
            "w",
            zipfile.ZIP_DEFLATED,
        ) as archive:
            archive.writestr("[Content_Types].xml", content_types)
            archive.writestr("_rels/.rels", root_rels)
            archive.writestr("docProps/core.xml", core)
            archive.writestr("docProps/app.xml", app)
            archive.writestr("xl/workbook.xml", workbook)
            archive.writestr(
                "xl/_rels/workbook.xml.rels",
                workbook_rels,
            )
            archive.writestr("xl/styles.xml", styles)
            archive.writestr(
                "xl/worksheets/sheet1.xml",
                worksheet_xml(columns, responses, bold_ids),
            )
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def run_pipeline(input_file, output_dir=Path("cleaned")):
    """Read a Qualtrics export and create two wide-format Excel files."""
    input_path = Path(input_file)
    output_dir = Path(output_dir)

    responses, metadata_rows = read_qualtrics_csv(input_path)

    # Stop if the input contains no participant responses.
    if not responses:
        print("No responses found.")
        return None

    # Count how many times each nonblank SONA ID appears.
    sona_counts = Counter(
        row["SONA ID"]
        for row in responses
        if row["SONA ID"]
    )

    # Flag responses belonging to a repeated SONA ID.
    # Repeated submissions are preserved rather than deleted.
    # They are removed only from the separate unique-response workbook.
    for row in responses:
        row["Duplicate SONA ID"] = (
            "Yes"
            if row["SONA ID"]
            and sona_counts[row["SONA ID"]] > 1
            else "No"
        )

    duplicate_ids = {
        sona_id
        for sona_id, count in sona_counts.items()
        if count > 1
    }

    # Build the unique dataset in the original Qualtrics CSV order.
    # For a repeated nonblank SONA ID, preserve only its first response.
    # Blank SONA IDs are retained because they cannot be matched safely.
    seen_ids = set()
    unique_responses = []
    for row in responses:
        sona_id = row["SONA ID"]
        if sona_id and sona_id in seen_ids:
            continue
        if sona_id:
            seen_ids.add(sona_id)
        unique_responses.append(dict(row))

    complete_responses = [dict(row) for row in responses]

    # Calculate dataset-level summaries separately so the complete file
    # summarizes every response and the unique file summarizes only the
    # first response for each nonblank SONA ID.
    add_dataset_summaries(complete_responses)
    add_dataset_summaries(unique_responses)

    columns = output_columns()
    output_dir.mkdir(parents=True, exist_ok=True)

    # Create the output filenames using the original filename followed
    # by the suffixes "_all_responses" and "_unique_responses".
    complete_path = output_dir / (
        f"{input_path.stem}_all_responses.xlsx"
    )
    unique_path = output_dir / (
        f"{input_path.stem}_unique_responses.xlsx"
    )

    # Export the cleaned data without overwriting an existing file.
    # As with the original file mode "x", raise an error if either output
    # already exists so an earlier analysis is not silently replaced.
    existing_paths = [
        path
        for path in (complete_path, unique_path)
        if path.exists()
    ]
    if existing_paths:
        existing_names = ", ".join(path.name for path in existing_paths)
        raise FileExistsError(
            f"Output file already exists: {existing_names}"
        )

    write_xlsx(
        complete_path,
        columns,
        complete_responses,
        duplicate_ids,
    )
    write_xlsx(
        unique_path,
        columns,
        unique_responses,
        set(),
    )

    # Count the number of complete participant responses.
    complete = sum(
        row["Valid pairs"] == TOTAL_PAIRS
        for row in complete_responses
    )

    # Print a summary after the pipeline finishes.
    print("\nPipeline completed successfully.")
    print(f"Total responses: {len(complete_responses)}")
    print(f"Complete responses: {complete}")
    print(
        f"Incomplete responses: "
        f"{len(complete_responses) - complete}"
    )
    print(f"Unique responses: {len(unique_responses)}")
    print(f"Repeated SONA IDs: {len(duplicate_ids)}")
    print(
        "Duplicate rows removed: "
        f"{len(complete_responses) - len(unique_responses)}"
    )
    print(f"Qualtrics metadata rows skipped: {metadata_rows}")
    print(f"Complete output file: {complete_path}")
    print(f"Unique output file: {unique_path}")

    return complete_path, unique_path


if __name__ == "__main__":

    # Configure the command-line interface.
    parser = argparse.ArgumentParser(
        description="Qualtrics Wide Data Pipeline"
    )

    # Require the path to the Qualtrics CSV export.
    parser.add_argument(
        "input_file",
        help="Path to the Qualtrics CSV export",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("cleaned"),
        help="Output directory (default: cleaned)",
    )

    args = parser.parse_args()

    # Run the pipeline using the provided CSV file.
    try:
        run_pipeline(args.input_file, args.output_dir)
    except (OSError, ValueError, csv.Error) as error:
        parser.exit(1, f"Error: {error}\n")
