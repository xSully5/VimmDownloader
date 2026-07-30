from pathlib import Path
from datetime import datetime
import os
import sys
import traceback

from config import LOGS_DIR


# =============================================================================
# LOGGING SETUP
# =============================================================================

def setup_logging():
    # Create a timestamp for the log filename so each script execution
    # generates its own unique log file.
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    # Get the name of the currently running script without its file extension.
    # This is used as part of the log filename.
    script_name = Path(sys.argv[0]).stem

    # Build the full path to the log file using the configured logs directory.
    log_file = Path(LOGS_DIR) / f"{script_name}_log_{timestamp}.log"

    # Create the logs directory if it does not already exist.
    os.makedirs(LOGS_DIR, exist_ok=True)

    # -------------------------------------------------------------------------
    # TEE OUTPUT CLASS
    # -------------------------------------------------------------------------
    # The Tee class sends console output to both the original terminal stream
    # and the log file.
    class Tee:
        def __init__(self, *streams):
            # Store all output streams that should receive the console output.
            self.streams = streams

        def write(self, message):
            # Write the message to each configured output stream.
            for stream in self.streams:
                stream.write(message)

            # Append the message to the log file when there is output to write.
            if message:
                with open(log_file, "a", encoding="utf-8") as f:
                    f.write(message)

        def flush(self):
            # Flush each output stream so buffered console output is written
            # immediately.
            for stream in self.streams:
                stream.flush()

    # Replace standard output with the Tee class so normal print() output is
    # displayed in the terminal and written to the log file.
    sys.stdout = Tee(sys.__stdout__)

    # Replace standard error with the Tee class so error output is displayed
    # in the terminal and written to the log file.
    sys.stderr = Tee(sys.__stderr__)

    # -------------------------------------------------------------------------
    # UNHANDLED EXCEPTION HANDLER
    # -------------------------------------------------------------------------
    # Define a custom exception handler so unhandled errors are captured by
    # the logging system instead of only being displayed in the terminal.
    def handle_exception(exc_type, exc_value, exc_traceback):
        # Allow Ctrl+C to behave normally by using Python's original exception
        # handler for KeyboardInterrupt.
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(
                exc_type,
                exc_value,
                exc_traceback
            )
            return

        # Convert the complete exception and traceback information into a
        # formatted string for display and logging.
        error = "".join(
            traceback.format_exception(
                exc_type,
                exc_value,
                exc_traceback
            )
        )

        # Print the exception information. Because stdout is handled by Tee,
        # this output is displayed in the terminal and written to the log file.
        print("\nUNHANDLED EXCEPTION:")
        print(error)

    # Register the custom exception handler as Python's global exception hook.
    sys.excepthook = handle_exception

    # Display the location of the log file when logging is initialized.
    print(f"Logging to: {log_file}")