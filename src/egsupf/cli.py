import argparse
import sys
from pathlib import Path

from egsupf import __version__

BOOK = "Sargiotis, D. City of the Future: Data-Driven Urban Design and AI Innovation. Springer, forthcoming."

LAYERS = [
    ("Layer 1", "Spatio-demographic data integration", "census grid 2021, communities and municipalities, hospitals, road travel times, THRIVE hazards", "egsupf data (this release)"),
    ("Layer 2", "Graph-based representation learning", "graph neural network over the 1 km cells", "next release"),
    ("Layer 3", "Equity-oriented forecasting objective", "population and vulnerability weighted loss", "next release"),
    ("Layer 4", "Infrastructure allocation prioritization", "softmax ranking of intervention priorities", "next release"),
    ("Layer 5", "Model generalization control", "L2 regularisation", "next release"),
    ("Layer 6", "Post-hoc interpretability", "Shapley value attribution", "next release"),
    ("Layer 7", "Urban planner decision interface", "interactive results page", "egsupf site (this release)"),
]


def _info() -> str:
    lines = [f"EGSUPF {__version__}", "Equity-Aware Graph Spatio-Demographic Urban Planning Framework", "", "Companion software to the book:", f"  {BOOK}", "", "Companion of THRIVE: https://github.com/uomoathens/thrive", ""]
    for layer, name, what, status in LAYERS:
        lines.append(f"{layer}  {name}")
        lines.append(f"         {what} [{status}]")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="egsupf", description="EGSUPF: where are older people and children farthest from the services they need?")
    parser.add_argument("--version", action="version", version=f"egsupf {__version__}")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("info", help="show the layers of the framework and what this release covers")
    sub.add_parser("cite", help="print the citation of the book")
    d = sub.add_parser("data", help="build the 1 km table of Greece from official sources and check it against the census")
    d.add_argument("--config", default="config/greece.toml")
    d.add_argument("--out", default="results/data")
    s = sub.add_parser("site", help="build the interactive page docs/index.html from the results")
    s.add_argument("--results", default="results/data")
    s.add_argument("--out", default="docs/index.html")
    args = parser.parse_args(argv)
    if args.command == "info":
        print(_info())
        return 0
    if args.command == "cite":
        print(BOOK)
        return 0
    if args.command == "data":
        from egsupf.data import run

        summary = run(Path(args.config), Path(args.out))
        return 0 if summary["checks_passed"] else 2
    if args.command == "site":
        from egsupf.site import write

        print(write(Path(args.results), Path(args.out)))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
