"""Lets `python -m portraits` run the command frame."""

import sys

from portraits.cli.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
