"""Entry point for the offline Windows bundle."""

import multiprocessing

from signal_ai.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
