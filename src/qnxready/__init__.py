"""qnxready — is your code QNX-ready?

    python3 -m qnxready check .          # static readiness report
    python3 -m qnxready init demo       # scaffold a working QNX 8.0 project
    python3 -m qnxready plan demo       # print the build + run script
    python3 -m qnxready rules           # the rule catalogue
"""

__version__ = "1.0.0"

from .scanner import Scanner, ScanResult, Finding  # noqa: F401
