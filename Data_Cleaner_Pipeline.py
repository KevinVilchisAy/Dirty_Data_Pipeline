
import csv
import json
import math
import argparse
from pathlib import Path
from collections import Counter
from statistics import mean

# Study configuration
TOTAL_PAIRS = 52

MATCHED_IDS = range(1, 27)
MIXED_IDS = range(27, 53)

#For Mean Calculations
POSITIVE_POSITIVE_IDS = range(1, 14)
NEGATIVE_NEGATIVE_IDS = range(14, 27)
POSITIVE_NEGATIVE_IDS = range(27, 53)

# Required questionnaire fields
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
    "hispanic"
]


def get_field(row, name):
    """Retrieve an embedded data field from Qualtrics."""
    return row.get(f"__js_{name}", row.get(name, ""))


def calculate_average(times, pair_ids):
    """Calculate the average RT only if the condition is complete."""
    values = [times.get(i) for i in pair_ids]

    if any(value is None for value in values):
        return ""

    return round(mean(values), 3)


def process_response(row):
    """Convert one Qualtrics response into wide format."""

    # Extract participant ID and completion date
    result = {
        "SONA ID": get_field(row, "sona_id").strip(),
        "Date": (
            row.get("EndDate")
            or row.get("RecordedDate")
            or row.get("StartDate")
            or ""
        )[:10]
    }

    # Initialize all 52 pair columns
    for pair_id in range(1, TOTAL_PAIRS + 1):
        result[f"ID: {pair_id}"] = ""
        result[f"Response time ID: {pair_id}"] = ""

    response_times = {}
    words = {}
    pair_counts = Counter()

    # Parse the experimental responses
    try:
        trials = json.loads(get_field(row, "trials_json"))

        if not isinstance(trials, list):
            trials = []

    except (json.JSONDecodeError, TypeError):
        trials = []

    # Match every selected word and RT using its original pair ID
    for trial in trials:

        if not isinstance(trial, dict):
            continue

        try:
            pair_id = int(trial["id"])
        except (KeyError, ValueError, TypeError):
            continue

        if not 1 <= pair_id <= TOTAL_PAIRS:
            continue

        pair_counts[pair_id] += 1

        word = trial.get("word")
        rt = trial.get("rt")

        # Validate the selected word and response time
        if not isinstance(word, str) or not word.strip():
            continue

        if (
            type(rt) not in (int, float)
            or not math.isfinite(rt)
            or rt < 0
        ):
            continue

        words[pair_id] = word
        response_times[pair_id] = rt

    # Populate columns in numerical order
    for pair_id in range(1, TOTAL_PAIRS + 1):

        # Do not silently select a response if a pair is duplicated
        if pair_counts[pair_id] == 1:
            result[f"ID: {pair_id}"] = words.get(pair_id, "")
            result[f"Response time ID: {pair_id}"] = (
                response_times.get(pair_id, "")
            )
        else:
            response_times.pop(pair_id, None)

    # Include questionnaire and demographic responses
    for field in QUESTIONNAIRE_FIELDS:
        result[field] = get_field(row, field)

    # Retain response identifier for tracking individual attempts
    result["Response ID"] = row.get("ResponseId", "")

    # Data quality validation
    result["Valid pairs"] = len(response_times)

    result["Pair validation"] = (
        "Complete"
        if len(response_times) == TOTAL_PAIRS
        else "Incomplete or invalid"
    )

    # Calculate mean response times by experimental condition
    result["Average matched RT (ms)"] = calculate_average(
        response_times, MATCHED_IDS
    )

    result["Average mixed RT (ms)"] = calculate_average(
        response_times, MIXED_IDS
    )

    return result

def calculate_overall_pair_mean(responses, pair_ids):
    """Calculate the mean of all valid RTs belonging to selected pair IDs."""
    values = []

    for response in responses:
        for pair_id in pair_ids:
            value = response.get(f"Response time ID: {pair_id}", "")

            if type(value) in (int, float) and math.isfinite(value):
                values.append(value)

    if not values:
        return ""

    return round(mean(values), 3)


def calculate_column_mean(responses, column):
    """Calculate the mean of all valid numeric values in one column."""
    values = [
        response[column]
        for response in responses
        if type(response.get(column)) in (int, float)
        and math.isfinite(response[column])
    ]

    if not values:
        return ""

    return round(mean(values), 3)

def run_pipeline(input_file):

    csv.field_size_limit(16 * 1024 * 1024)

    input_path = Path(input_file)
    output_path = input_path.with_name(
        f"{input_path.stem}_wide.csv"
    )

    responses = []

    # Read original Qualtrics CSV
    with input_path.open(
        "r", encoding="utf-8-sig", newline=""
    ) as file:

        reader = csv.DictReader(file)

        headers = reader.fieldnames or []

        if not any(
            field in headers
            for field in ["__js_trials_json", "trials_json"]
        ):
            raise ValueError("Missing trials_json column.")

        for row in reader:

            # Skip Qualtrics metadata rows
            if row.get("ResponseId") == "Response ID":
                continue

            if '"ImportId"' in row.get("ResponseId", ""):
                continue

            if not any(row.values()):
                continue

            responses.append(process_response(row))

    if not responses:
        print("No responses found.")
        return

    # Identify participants with multiple submissions
    sona_counts = Counter(
        row["SONA ID"]
        for row in responses
        if row["SONA ID"]
    )

    for row in responses:
        row["Duplicate SONA ID"] = (
            "Yes"
            if sona_counts[row["SONA ID"]] > 1
            else "No"
        )

    # Define the final column order
    columns = ["SONA ID", "Date"]

    for pair_id in range(1, TOTAL_PAIRS + 1):
        columns.extend([
            f"ID: {pair_id}",
            f"Response time ID: {pair_id}"
        ])

    columns.extend(QUESTIONNAIRE_FIELDS)

    columns.extend([
    "Response ID",
    "Valid pairs",
    "Pair validation",
    "Duplicate SONA ID",
    "Average matched RT (ms)",
    "Average mixed RT (ms)",
    "Summary statistic",
    "Summary mean (ms)"
    
    ])

    summary_rows = [
    {
        "SONA ID": "SUMMARY",
        "Summary statistic": "Mean Positive-Positive RT (IDs 1-13)",
        "Summary mean (ms)": calculate_overall_pair_mean(
            responses, POSITIVE_POSITIVE_IDS
        )
    },
    {
        "SONA ID": "SUMMARY",
        "Summary statistic": "Mean Negative-Negative RT (IDs 14-26)",
        "Summary mean (ms)": calculate_overall_pair_mean(
            responses, NEGATIVE_NEGATIVE_IDS
        )
    },
    {
        "SONA ID": "SUMMARY",
        "Summary statistic": "Mean Positive-Negative RT (IDs 27-52)",
        "Summary mean (ms)": calculate_overall_pair_mean(
            responses, POSITIVE_NEGATIVE_IDS
        )
    },
    {
        "SONA ID": "SUMMARY",
        "Summary statistic": "Mean of Average matched RT",
        "Summary mean (ms)": calculate_column_mean(
            responses, "Average matched RT (ms)"
        )
    },
    {
        "SONA ID": "SUMMARY",
        "Summary statistic": "Mean of Average mixed RT",
        "Summary mean (ms)": calculate_column_mean(
            responses, "Average mixed RT (ms)"
        )
    }
]

    # Export cleaned data without overwriting existing files
    with output_path.open(
        "x", encoding="utf-8-sig", newline=""
    ) as file:

        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(responses)
        writer.writerows(summary_rows)

    # Print pipeline summary
    complete = sum(
        row["Valid pairs"] == TOTAL_PAIRS
        for row in responses
    )

    print("\nPipeline completed successfully.")
    print(f"Total responses: {len(responses)}")
    print(f"Complete responses: {complete}")
    print(f"Incomplete responses: {len(responses) - complete}")
    print(f"Output file: {output_path}")


if __name__ == "__main__":

    parser = argparse.ArgumentParser(
        description="Qualtrics Wide Data Pipeline"
    )

    parser.add_argument(
        "input_file",
        help="Path to the Qualtrics CSV export"
    )

    args = parser.parse_args()

    run_pipeline(args.input_file)
