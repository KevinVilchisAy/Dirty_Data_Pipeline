# This Data Cleaning pipeline has been created to do a basic cleaning of the data collected from the Attributes study
# Date of Creation: 12-07-26
#

# Readibility and creation of CSV files
import csv
# Converts JSON text into Python dictionaries/lists and vice verse
import json
import math 
import argparse 
from pathlib import Path
from collections import Counter
from statistics import mean


# Study configuration:

TOTAL_PAIRS = 52

MATCHED_IDS = range(1,27)
MIXED_IDS = range(27,53)


# Required fields from questionaire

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


# Method to retrieve embedded data field from QUALTRICS

def get_field(row,name):

    return row.get(f"__js_{name}",row.get(name,""))

# Method to calculate average Response Time if the condition is reached

def calculate_average(times,pair_ids):

    values = [times.get(i) for i in pair_ids]

    # In case no response time is given

    if any(value is None for value in values):

        return ""

    # Returns the mean of the sum of responses 

    return round(mean(values),3)


# Method to convert QUALTRICS responses into a wide format

def process_response(row):

    # Extract participant ID and completion date

    result = {

        "SONA ID": get_field(row,"sona_id").strip(),
        "Date": (

            row.get("EndDate")
            or row.get("RecordedDate")
            or row.get("StartDate")
            or ""
        )[:10]
    }

    # Initializing all 52 pair columns for ID and Response Time

    for pair_id in range(1, TOTAL_PAIRS +1):
        result[f"ID: {pair_id}"] = ""
        result[f"Response time ID: {pair_id}"] = ""

        response_times = {}
        words = {}
        pair_counts = Counter()
        














