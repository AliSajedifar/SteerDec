"""Run the SteerDec CLI from a source extraction."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from steerdec.cli import main

if __name__ == "__main__":
    main()
