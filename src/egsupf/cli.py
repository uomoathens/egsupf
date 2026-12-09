import argparse
import sys
from pathlib import Path

from egsupf import __version__

BOOK = "Sargiotis, D. City of the Future: Data-Driven Urban Design and AI Innovation. Springer, forthcoming."

LAYERS = [
    ("Layer 1", "Spatio-demographic data integration", "census grid 2021, communities and municipalities, hospitals, road travel times, THRIVE hazards", "egsupf data (this release)"),
    ("Layer 2", "Graph-based representation learning", "graph neural network over the 1 km cells", "egsupf model (this release)"),
    ("Layer 3", "Equity-oriented forecasting objective", "loss weighted by the older people and children around each cell", "egsupf model (this release)"),
    ("Layer 4", "Infrastructure allocation prioritization", "softmax priority, with places chosen by the counted need", "egsupf model (this release)"),
    ("Layer 5", "Model generalization control", "L2 penalty and checks on unseen regions", "egsupf model (this release)"),
    ("Layer 6", "Post-hoc interpretability", "exact Shapley values over eight features", "egsupf model (this release)"),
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
    m = sub.add_parser("model", help="train the graph network of the book on the results of the data step, check it on unseen regions and explain it")
    m.add_argument("--results", default="results/data")
    m.add_argument("--out", default="results/model")
    m.add_argument("--epochs", type=int, default=400)
    pl = sub.add_parser("plan", help="choose where new health units would bring the most older people and children within reach, with road times")
    pl.add_argument("--config", default="config/greece.toml")
    pl.add_argument("--results", default="results/data")
    pl.add_argument("--out", default="results/plan")
    rg = sub.add_parser("regions", help="write one workbook per region, in Greek, for regional and municipal authorities")
    rg.add_argument("--results", default="results")
    rg.add_argument("--out", default="results/regions")
    dc = sub.add_parser("disaster-closures", help="download the flood of THRIVE and the wildfires of Copernicus EFFIS and list every road inside each affected area")
    dc.add_argument("--config", default="config/greece.toml")
    dc.add_argument("--pbf", required=True)
    dc.add_argument("--work", required=True)
    dr = sub.add_parser("disaster-route", help="check that the network of an event avoids its closed roads, then route every square near the event to the nearest open hospital")
    dr.add_argument("--config", default="config/greece.toml")
    dr.add_argument("--results", default="results/data")
    dr.add_argument("--work", required=True)
    dr.add_argument("--scenario", required=True)
    dr.add_argument("--service", required=True)
    dr.add_argument("--base", required=True)
    da = sub.add_parser("disaster", help="compare every event with the normal network and write results/disaster")
    da.add_argument("--config", default="config/greece.toml")
    da.add_argument("--results", default="results/data")
    da.add_argument("--work", required=True)
    da.add_argument("--base", required=True)
    da.add_argument("--out", default="results/disaster")
    b = sub.add_parser("boundaries", help="write the outlines of the municipalities and regions for the map of the page")
    b.add_argument("--config", default="config/greece.toml")
    b.add_argument("--results", default="results/data")
    v = sub.add_parser("vacancies", help="download from Diavgeia the calls and results of the Health Regions for doctors of regional surgeries")
    v.add_argument("--out", default="data/vacancies")
    v.add_argument("--since", default=None)
    v.add_argument("--reference", default="data/reference")
    v.add_argument("--only-build", action="store_true")
    m = sub.add_parser("summer", help="download the ELSTAT nights in tourist accommodation and estimate the visitors of each municipality in July and August")
    m.add_argument("--out", default="data/summer")
    m.add_argument("--year", type=int, default=None)
    m.add_argument("--reference", default="data/reference")
    m.add_argument("--only-build", action="store_true")
    s = sub.add_parser("site", help="build the interactive page docs/index.html from the results")
    s.add_argument("--results", default="results/data")
    s.add_argument("--out", default="docs/index.html")
    tz = sub.add_parser("teaser", help="build the public preview page with the three figures of every municipality")
    tz.add_argument("--results", default="results/data")
    tz.add_argument("--out", default="docs/index.html")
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
    if args.command == "model":
        from egsupf.model import run as run_model

        run_model(Path(args.results), Path(args.out), epochs=args.epochs)
        return 0
    if args.command == "plan":
        from egsupf.data import load_config
        from egsupf.plan import run as run_plan

        conf = load_config(Path(args.config))
        run_plan(Path(args.results), Path(args.out), {**conf.get("plan", {}), "exclude": conf.get("roads", {}).get("exclude")})
        return 0
    if args.command in ("disaster-closures", "disaster-route", "disaster"):
        import json as _json

        from egsupf import disaster as dis
        from egsupf.data import load_config

        conf = load_config(Path(args.config))
        cfg = conf["disaster"]
        exclude = conf.get("roads", {}).get("exclude")
        work = Path(args.work)
        if args.command == "disaster-closures":
            paths = dis.fetch_sources(cfg, work, conf.get("regions"))
            dis.closures(cfg, paths, Path(args.pbf), work)
            return 0
        if args.command == "disaster-route":
            probes = _json.loads((work / args.scenario / "probes.json").read_text(encoding="utf-8"))
            check = dis.verify_closure(probes, args.base, args.service)
            (work / args.scenario / "verify.json").write_text(_json.dumps(check), encoding="utf-8")
            print(f"disaster {args.scenario}: closure checked on {check['tested']} roads, all avoided", flush=True)
            dis.route_scenario(Path(args.results), cfg, work, args.scenario, args.service, exclude, int(conf.get("roads", {}).get("batch", 100)))
            return 0
        dis.assemble(Path(args.results), Path(args.out), cfg, work, args.base, float(conf.get("plan", {}).get("minutes", 45)), exclude, int(conf.get("roads", {}).get("batch", 100)))
        return 0
    if args.command == "regions":
        from egsupf.regions import run as run_regions

        run_regions(Path(args.results), Path(args.out))
        return 0
    if args.command == "boundaries":
        from egsupf.boundaries import run as run_boundaries

        run_boundaries(Path(args.config), Path(args.results))
        return 0
    if args.command == "vacancies":
        from egsupf.vacancies import build as build_vacancies
        from egsupf.vacancies import run as run_vacancies

        if not args.only_build:
            print(run_vacancies(Path(args.out), args.since))
        print(build_vacancies(Path(args.out), Path(args.reference)))
        return 0
    if args.command == "summer":
        from egsupf.summer import build as build_summer
        from egsupf.summer import fetch as fetch_summer

        if not args.only_build:
            try:
                print(fetch_summer(Path(args.out), args.year))
            except RuntimeError as e:
                if not (Path(args.out) / "sources.xlsx").exists():
                    raise
                print(f"summer: {e}; the tables already in {args.out} are kept")
        print(build_summer(Path(args.out), Path(args.reference)))
        return 0
    if args.command == "teaser":
        from egsupf.teaser import write as write_teaser

        print(write_teaser(Path(args.results), Path(args.out)))
        return 0
    if args.command == "site":
        from egsupf.site import write

        print(write(Path(args.results), Path(args.out)))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
