#!/usr/bin/env python3
"""Print the greeting of a name, in capitals.

Usage::

    python scripts/trial_shout.py <name>

``Ada`` prints ``HELLO, ADA!``; an empty name (empty, or only whitespace) prints ``HELLO!``. A name of several words
is one argument, in quotes.

Exit code: 0 the greeting is printed; 2 the call is wrong: no name, or more than one argument.
"""

from __future__ import annotations

import argparse

from trial_greet import hello


def main() -> int:
    parser = argparse.ArgumentParser(description="Print the greeting of a name, in capitals.")
    parser.add_argument("name", help="the name to greet, in quotes when it holds several words")
    print(hello(parser.parse_args().name).upper())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
