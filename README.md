# Qualtrics Wide Data Cleaning Pipeline

A Python pipeline that converts a Qualtrics CSV export into a wide-format dataset for analyzing responses from the **Desirable Attributes at Work** study.

Each participant is represented by one row containing their SONA ID, completion date, selected words, response times, questionnaire responses, and average response times by experimental condition.

## Requirements

- Python 3.10 or newer
- No external Python libraries are required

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
  "word": "Example_Word",
  "rt": 0000
}