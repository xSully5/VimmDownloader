import sqlite3
import csv
import re
import time

from logger import setup_logging
from config import (
    VAULT_DB,
    ROM_HASH_DB,
    OUTPUT_CSV,
    UNIQUE_TAGS_CSV,
    REGIONS,
    REGION_TRANSLATIONS,
    LANGUAGE_CODES,
    DEMO_PHRASES,
    DEVELOPMENT_KEYWORDS,
    PORT_PHRASES,

    TAG_REGEX,
    GAME_TAG_REGEX,
    TRANSLATION_REGEX,
    TR_REGEX,
    DEMO_TAG_REGEX,
    REVISION_REGEX,
    DISC_REGEX,
)


# =============================================================================
# TAG PARSING
# =============================================================================

def get_tag_parts(filename):
    '''
    Extract individual tag components from a filename.

    Tags are identified using TAG_REGEX. Combined tags using '+' or ',' are
    split into separate parts so that each component can be classified
    independently.
    '''

    # Find all tag groups contained in the filename.
    tags = TAG_REGEX.findall(filename)

    parts = []

    # Split combined tags into individual components and remove surrounding
    # whitespace from each component.
    for tag in tags:
        parts.extend(
            x.strip()
            for x in tag.replace("+", ",").split(",")
        )

    # Remove any empty tag components that may have been produced while
    # splitting the tag groups.
    return [x for x in parts if x]


def classify_tag(part):
    '''
    Determine the category of an individual filename tag.

    Returns a category name used by extract_tags() to organize tags into
    their corresponding output fields.
    '''

    lower = part.lower()

    # Region tags identify the geographical release region.
    if part in REGIONS:
        return "region"

    # Language tags identify the languages directly listed in the filename.
    if part in LANGUAGE_CODES:
        return "language"

    # Translation tags such as T-En or T-Fr identify the translated language.
    if TRANSLATION_REGEX.fullmatch(part):
        return "translation"

    # Translation markers such as Tr or Tr1 indicate a translated release.
    if TR_REGEX.fullmatch(part):
        return "translation_marker"

    # Disc tags identify individual discs in multi-disc releases.
    if DISC_REGEX.fullmatch(part):
        return "disc"

    # Identify demo-related tags and phrases.
    if DEMO_TAG_REGEX.search(part) or any(
        phrase in lower for phrase in DEMO_PHRASES
    ):
        return "demo"

    # Identify beta, prototype, development, and other development-related
    # release tags.
    if any(keyword in lower for keyword in DEVELOPMENT_KEYWORDS):
        return "development"

    # Identify ports and other port-related releases.
    if any(phrase in lower for phrase in PORT_PHRASES):
        return "port"

    # Identify revision tags such as Rev A or Final.
    if REVISION_REGEX.fullmatch(part):
        return "revision"

    # Any tag that does not match a known category is considered uncategorized.
    return "other"


def extract_tags(parts):
    '''
    Classify and organize filename tags into their respective categories.

    Returns separate lists for regions, languages, demos, development tags,
    ports, revisions, discs, and uncategorized tags.
    '''

    regions = []
    languages = []
    demos = []
    development = []
    ports = []
    revisions = []
    discs = []
    others = []

    # Classify each extracted tag and add it to the appropriate collection.
    for part in parts:
        tag_type = classify_tag(part)

        # ---------------------------------------------------------------------
        # REGION
        # ---------------------------------------------------------------------
        if tag_type == "region":
            # Convert region abbreviations or alternate names to the
            # standardized region name configured in REGION_TRANSLATIONS.
            region = REGION_TRANSLATIONS.get(part, part)

            if region not in regions:
                regions.append(region)

        # ---------------------------------------------------------------------
        # LANGUAGE
        # ---------------------------------------------------------------------
        elif tag_type == "language":
            if part not in languages:
                languages.append(part)

        # ---------------------------------------------------------------------
        # TRANSLATION LANGUAGE
        # ---------------------------------------------------------------------
        elif tag_type == "translation":
            # Extract the language code from tags such as T-En or T-Fr.
            match = TRANSLATION_REGEX.fullmatch(part)
            lang = match.group(1).title()

            if lang in LANGUAGE_CODES and lang not in languages:
                languages.append(lang)

        # ---------------------------------------------------------------------
        # TRANSLATION MARKER
        # ---------------------------------------------------------------------
        elif tag_type == "translation_marker":
            # A generic translation marker is treated as an English
            # translation unless English has already been recorded.
            if "En" not in languages:
                languages.append("En")

        # ---------------------------------------------------------------------
        # DEMO
        # ---------------------------------------------------------------------
        elif tag_type == "demo":
            demos.append(part)

        # ---------------------------------------------------------------------
        # DEVELOPMENT
        # ---------------------------------------------------------------------
        elif tag_type == "development":
            development.append(part)

        # ---------------------------------------------------------------------
        # REVISION
        # ---------------------------------------------------------------------
        elif tag_type == "revision":
            revisions.append(part)

        # ---------------------------------------------------------------------
        # DISC
        # ---------------------------------------------------------------------
        elif tag_type == "disc":
            discs.append(part)

        # ---------------------------------------------------------------------
        # PORT
        # ---------------------------------------------------------------------
        elif tag_type == "port":
            ports.append(part)

        # ---------------------------------------------------------------------
        # OTHER
        # ---------------------------------------------------------------------
        else:
            # Preserve tags that were not recognized by the classification
            # rules so they can be reviewed separately.
            others.append(part)

    return (
        regions,
        languages,
        demos,
        development,
        ports,
        revisions,
        discs,
        others
    )


# =============================================================================
# MAIN PROCESSING
# =============================================================================

def main():
    '''
    Parse tags from all filenames in vault_log and export the results to CSV.

    The main output CSV contains one row per vault entry with recognized tags
    organized into categories. Uncategorized tags are placed into dynamically
    generated Tag columns.

    A second CSV contains a unique list of all uncategorized tags, allowing
    new or unexpected tags to be reviewed and categorized later.
    '''

    # -------------------------------------------------------------------------
    # DATABASE CONNECTION
    # -------------------------------------------------------------------------
    # Open the vault database and retrieve all entries that contain a filename.
    conn = sqlite3.connect(VAULT_DB)
    cursor = conn.cursor()

    rows = cursor.execute("""
        SELECT vault_id, system, filename
        FROM vault_log
        WHERE filename IS NOT NULL
    """).fetchall()

    parsed_rows = []

    # Track the largest number of uncategorized tags found on any single file.
    # This determines how many "Tag X" columns are needed in the output CSV.
    max_other_tags = 0

    # Store every unique uncategorized tag for the secondary output CSV.
    all_other_tags = set()

    print(f"Processing {len(rows):,} entries...")

    # -------------------------------------------------------------------------
    # PARSE FILENAMES
    # -------------------------------------------------------------------------
    # Process every filename and classify its individual tags.
    for vault_id, system, filename in rows:
        parts = get_tag_parts(filename)

        (
            regions,
            languages,
            demos,
            development,
            ports,
            revisions,
            discs,
            others
        ) = extract_tags(parts)

        # Add uncategorized tags to the global set used for the unique tag
        # report.
        all_other_tags.update(others)

        # Track the maximum number of uncategorized tags found on one file.
        max_other_tags = max(
            max_other_tags,
            len(others)
        )

        # Store the parsed results for later CSV generation.
        parsed_rows.append((
            vault_id,
            system,
            filename,
            ",".join(regions),
            ",".join(languages),
            ",".join(sorted(set(demos))),
            ",".join(sorted(set(development))),
            ",".join(sorted(set(revisions))),
            ",".join(sorted(set(discs))),
            ",".join(sorted(set(ports))),
            others
        ))

    # -------------------------------------------------------------------------
    # BUILD OUTPUT HEADERS
    # -------------------------------------------------------------------------
    # Define the fixed columns containing the recognized tag categories.
    headers = [
        "vault_id",
        "system",
        "filename",
        "regions",
        "languages",
        "demo_tags",
        "development_tags",
        "revision_tags",
        "disc_tags",
        "port_tags",
    ]

    # Add enough dynamic Tag columns to accommodate the file with the most
    # uncategorized tags.
    headers.extend(
        f"Tag {i}"
        for i in range(1, max_other_tags + 1)
    )

    # -------------------------------------------------------------------------
    # WRITE PARSED TAG CSV
    # -------------------------------------------------------------------------
    # Write all parsed filename information and categorized tags to the main
    # output CSV.
    with open(
        OUTPUT_CSV,
        "w",
        newline="",
        encoding="utf-8"
    ) as f:
        writer = csv.writer(f)

        # Write the column headers first.
        writer.writerow(headers)

        # Write each parsed database entry as a CSV row.
        for (
            vault_id,
            system,
            filename,
            regions,
            languages,
            demos,
            development,
            revisions,
            discs,
            ports,
            others
        ) in parsed_rows:

            row = [
                vault_id,
                system,
                filename,
                regions,
                languages,
                demos,
                development,
                revisions,
                discs,
                ports,
            ]

            # Add the uncategorized tags to the row.
            row.extend(others)

            # Pad the row with empty values so every row has the same number
            # of columns as the CSV header.
            row.extend(
                [""] * (max_other_tags - len(others))
            )

            writer.writerow(row)

    # -------------------------------------------------------------------------
    # WRITE UNIQUE UNCATEGORIZED TAG CSV
    # -------------------------------------------------------------------------
    # Create a separate CSV containing every unique tag that was not assigned
    # to one of the recognized categories.
    with open(
        UNIQUE_TAGS_CSV,
        "w",
        newline="",
        encoding="utf-8"
    ) as f:
        writer = csv.writer(f)

        writer.writerow(["tag"])

        # Sort the tags alphabetically to make the output easier to review.
        for tag in sorted(all_other_tags):
            writer.writerow([tag])

    # Close the database connection after all processing and exports are
    # complete.
    conn.close()

    # -------------------------------------------------------------------------
    # SUMMARY
    # -------------------------------------------------------------------------
    # Display a summary of the processing results and generated output files.
    print(f"Wrote {len(parsed_rows):,} rows")
    print(f"Maximum other tags on a single file: {max_other_tags}")
    print(f"CSV exported to: {OUTPUT_CSV}")
    print(f"Unique tags exported to: {UNIQUE_TAGS_CSV}")


# =============================================================================
# SCRIPT ENTRY POINT
# =============================================================================

if __name__ == "__main__":
    # Configure logging before starting the script.
    setup_logging()
    start_time = time.perf_counter()

    main()

    # Calculate and display the total script runtime.
    end_time = time.perf_counter()
    elapsed = end_time - start_time

    hours, remainder = divmod(elapsed, 3600)
    minutes, seconds = divmod(remainder, 60)

    print()
    print(
        f"Total runtime: {int(hours):02d}:{int(minutes):02d}:{seconds:05.2f}"
    )