"""TraceScope — protocol validation and readable reports for agent transcripts."""
__version__ = "0.1.0"

from .analyzer import Issue, TraceReport, analyze

__all__ = ["Issue", "TraceReport", "analyze"]

