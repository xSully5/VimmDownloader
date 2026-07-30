import argparse
import csv
import os
import sqlite3
import sys
import time

from logger import setup_logging
from config import DATABASES_DIR


# =============================================================================
# CSV EXPORT
# =============================================================================

def export_table(conn, table_name, output_path):
    '''
    Export all records from a SQLite table to a CSV file.

    The table's column names are written as the CSV header, followed by all
    rows returned from the table.
    '''

    # Create a cursor and retrieve every record from the selected table.
    cursor = conn.cursor()
    cursor.execute(f'SELECT * FROM "{table_name}"')

    # Open the output CSV using UTF-8 encoding and prevent blank lines from
    # being inserted between rows on systems that use Windows-style line
    # endings.
    with output_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        # Write the SQLite column names as the first row of the CSV.
        writer.writerow([col[0] for col in cursor.description])

        # Write all table records to the CSV.
        writer.writerows(cursor.fetchall())


# =============================================================================
# MAIN PROCESSING
# =============================================================================

def main():
    '''
    Export a selected table from a SQLite database to a CSV file.

    The database must be located in the configured DATABASES_DIR directory.
    If the database contains multiple user-created tables, the user is
    prompted to select which table should be exported.
    '''

    # -------------------------------------------------------------------------
    # COMMAND-LINE ARGUMENTS
    # -------------------------------------------------------------------------
    # Define the command-line interface for specifying the database to export.
    parser = argparse.ArgumentParser(
        description="Export a SQLite database table to CSV."
    )
    parser.add_argument(
        "database",
        help="Database filename (located in the databases folder)"
    )

    args = parser.parse_args()

    # Build the full path to the requested database.
    database_path = DATABASES_DIR / args.database

    # -------------------------------------------------------------------------
    # DATABASE VALIDATION
    # -------------------------------------------------------------------------
    # Verify that the requested database exists before attempting to open it.
    if not database_path.is_file():
        print(f"Error: '{database_path}' does not exist.")
        sys.exit(1)

    # Open the SQLite database and create a cursor for querying its tables.
    conn = sqlite3.connect(database_path)
    cursor = conn.cursor()

    # -------------------------------------------------------------------------
    # FIND AVAILABLE TABLES
    # -------------------------------------------------------------------------
    # Retrieve all user-created tables while excluding SQLite's internal
    # system tables.
    cursor.execute("""
        SELECT name
        FROM sqlite_master
        WHERE type='table'
          AND name NOT LIKE 'sqlite_%'
        ORDER BY name
    """)

    tables = [row[0] for row in cursor.fetchall()]

    # Exit if the database does not contain any user-created tables.
    if not tables:
        print("No tables found.")
        conn.close()
        return

    # -------------------------------------------------------------------------
    # SELECT TABLE
    # -------------------------------------------------------------------------
    # If the database contains only one table, select it automatically.
    if len(tables) == 1:
        table = tables[0]

    else:
        # Display all available tables and allow the user to select one.
        print("Tables found:\n")

        for i, name in enumerate(tables, start=1):
            print(f"{i}. {name}")

        # Continue prompting until the user provides a valid table number.
        while True:
            choice = input("\nSelect a table: ").strip()

            if choice.isdigit():
                choice = int(choice)

                if 1 <= choice <= len(tables):
                    table = tables[choice - 1]
                    break

            print("Invalid selection.")

    # -------------------------------------------------------------------------
    # OUTPUT FILE
    # -------------------------------------------------------------------------
    # Use the database filename and selected table name to construct the CSV
    # output filename.
    db_name = database_path.stem
    output_file = DATABASES_DIR / f"{db_name}_{table}.csv"

    # Export the selected table to the generated CSV file.
    export_table(conn, table, output_file)

    # Close the database connection after the export is complete.
    conn.close()

    print(f"\nExported '{table}' to '{output_file}'")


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