# Qualtrics Wide Data Cleaning Pipeline

A Python pipeline that converts a Qualtrics CSV export into a wide-format dataset for analyzing responses from the **Desirable Attributes at Work** study.

Each Qualtrics response is represented by one row containing the participant's SONA ID, completion date, selected words, response times, questionnaire responses, demographic information, validation results, and condition averages.

The pipeline also calculates five dataset-level response-time means.

## Requirements

- Python 3.10 or newer
- No external Python packages are required

The pipeline uses only Python standard-library modules.

## Input

The pipeline expects a Qualtrics CSV export containing:

- `__js_sona_id`
- `__js_trials_json`
- Questionnaire and demographic fields
- Qualtrics response metadata

Each trial inside `__js_trials_json` must contain:

```json
{
  "id": 0,
  "word": "Example",
  "rt": 0000
}
```

The response time (`rt`) must be measured in milliseconds.

## Experimental Conditions

The current question-bank configuration is:

| Condition | Pair IDs |
|---|---:|
| Positive–Positive | 1–13 |
| Negative–Negative | 14–26 |
| Positive–Negative | 27–52 |
| Matched | 1–26 |
| Mixed | 27–52 |

The condition ranges are defined near the beginning of the Python script and must be updated if the question bank changes.

## Output Format

The pipeline creates one row per Qualtrics response.

The output begins with:

- `SONA ID`
- `Date`

The date is saved in `YYYY-MM-DD` format without the time.

Each experimental pair produces two columns:

- `ID: 1`
- `Response time ID: 1`
- `ID: 2`
- `Response time ID: 2`
- Continuing through ID 52

The `ID` column contains the word selected by the participant.

Example:

| SONA ID | Date | ID: 0 | Response time ID: 0 |
|---|---|---|---:|
| 12345 | 2026-11-05 | Example | 1250 |

The pairs are organized using their original pair IDs, regardless of the randomized order in which they were presented.

## Questionnaire and Demographic Columns

The output retains the following fields:

- `imc`
- `english`
- `careless`
- `age`
- `gender`
- `gender_text`
- `year_school`
- `year_school_text`
- `ethnicity`
- `ethnicity_text`
- `hispanic`

These fields retain their original Qualtrics values or numeric codes.

## Validation Columns

The output also includes:

- `Response ID`
- `Valid pairs`
- `Pair validation`
- `Duplicate SONA ID`

### Valid pairs

Reports how many of the 52 pairs contain a valid selected word and response time.

### Pair validation

A response is marked:

- `Complete` when all 52 pairs are valid
- `Incomplete or invalid` when one or more pairs are missing, invalid, or duplicated

### Duplicate SONA ID

A response is marked `Yes` when the same nonblank SONA ID appears more than once in the export.

Duplicate responses are flagged but are not automatically deleted.

## Participant-Level Averages

The pipeline calculates two averages for each participant:

### Average matched RT (ms)

The participant's mean response time across IDs 1–26:

- Positive–Positive: IDs 1–13
- Negative–Negative: IDs 14–26

### Average mixed RT (ms)

The participant's mean response time across IDs 27–52.

A participant-level average is left blank if any required response time in that condition is missing or invalid.

## Dataset-Level Means

The pipeline creates five additional columns:

- `Overall Positive-Positive Mean RT (ms)`
- `Overall Negative-Negative Mean RT (ms)`
- `Overall Positive-Negative Mean RT (ms)`
- `Mean of Average matched RT (ms)`
- `Mean of Average mixed RT (ms)`

These dataset-level results appear only in the **first data row**. The remaining cells in these five columns are blank.

The values summarize the complete dataset and do not represent the individual participant in the first row.

### Overall Positive-Positive Mean RT

The pooled mean of all valid response times from IDs 1–13 across all participants.

### Overall Negative-Negative Mean RT

The pooled mean of all valid response times from IDs 14–26 across all participants.

### Overall Positive-Negative Mean RT

The pooled mean of all valid response times from IDs 27–52 across all participants.

### Mean of Average matched RT

The mean of the participants' `Average matched RT (ms)` values.

Participants with a blank matched average are excluded.

### Mean of Average mixed RT

The mean of the participants' `Average mixed RT (ms)` values.

Participants with a blank mixed average are excluded.

## Running the Pipeline

Place the Python script and Qualtrics CSV export in the same folder.

Open a terminal in that folder and run:

```bash
python3 Data_Cleaner_Pipeline.py "qualtrics_export.csv"
```

Example:

```bash
python3 Data_Cleaner_Pipeline.py "Desirable Attributes at Work_December 7, 2026_13.07.csv"
```

The pipeline creates:

```text
Desirable Attributes at Work_December 7, 2026_13.07_wide.csv
```

The original Qualtrics export is not modified.

## Running the Pipeline Again

The pipeline intentionally does not overwrite an existing output file.

If the `_wide.csv` output already exists, delete or rename the previous output before running the pipeline again.

This behavior helps prevent accidental loss of previously processed results.

## Opening the Output in Excel

The output is a comma-delimited UTF-8 CSV file.

When using Excel's Text Import Wizard:

1. Select `Delimited`.
2. Select `Unicode (UTF-8)`.
3. Choose `Comma` as the delimiter.
4. Use `"` as the text qualifier.
5. Complete the import.

If SONA IDs can begin with zero, import the `SONA ID` column as text so Excel does not remove leading zeros.

## Data Processing Rules

The pipeline:

- Preserves one row per Qualtrics response
- Organizes pairs by their original IDs
- Validates selected words and response times
- Rejects negative or nonnumeric response times
- Detects missing or duplicated pair IDs
- Flags repeated SONA IDs
- Preserves incomplete responses
- Does not impute missing values
- Does not remove response-time outliers
- Does not automatically exclude careless responses
- Does not automatically delete duplicate submissions

Any exclusion rules should be confirmed with the research supervisor before statistical analysis.

## Statistical Analysis

The pipeline prepares participant-level matched and mixed means, but it does not currently perform a dependent-samples statistical test.

The appropriate statistical test and eligibility criteria should be confirmed before analysis.

## Data Privacy

Qualtrics exports may contain participant information and should not be uploaded to GitHub.

Recommended `.gitignore` entries:

```gitignore
*.csv
*.xlsx
*.zip
cleaned/
__pycache__/
*.pyc
.DS_Store
.env
```

## Author

Kevin Ayala Vilchis  
Undergraduate Research Assistant  
The University of Texas at El Paso
