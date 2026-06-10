#!/usr/bin/env python3
"""Zory leadgen control CLI — run anything yourself.

  python cli.py                      # banner + command menu
  python cli.py stats                # funnel dashboard
  python cli.py send --dry-run       # preview personalized emails (sends nothing)
  python cli.py send                 # send today's batch (warmup-capped)
  python cli.py scrape --all         # fill the pipeline
  python cli.py pipeline             # enrich then send, one shot
"""
import argparse
import asyncio
import shlex
import config
import database as db
import ui


class _Parser(argparse.ArgumentParser):
    """Raise instead of printing/exiting, so a bad line never kills the shell."""
    def error(self, message):
        raise ValueError(message)

COMMANDS = [
    ("scrape", "--all | --niche --city", "pull Google Maps business leads", "build pipeline"),
    ("enrich", "--limit N", "find emails + real site context", "build pipeline"),
    ("send", "--dry-run --max N", "preview, or send today's batch", "outreach"),
    ("pipeline", "--max N", "enrich then send, one shot", "outreach"),
    ("monitor", "", "check inbox: classify + auto-book", "outreach"),
    ("simulate-reply", "--from --kind", "mock a reply end-to-end (sandbox)", "outreach"),
    ("stats", "", "funnel dashboard", "look"),
    ("dashboard", "", "alias for stats", "look"),
    ("run", "", "start the scheduler daemon", "system"),
    ("auth", "", "one-time Gmail OAuth", "system"),
    ("init", "", "create the database", "system"),
]


def _config_line():
    pm = "off" if config.PRIVATEMAIL_DAILY_LIMIT == 0 else config.PRIVATEMAIL_USER
    return (f"gmail {config.GMAIL_USER or '(unset)'} · target {config.GMAIL_DAILY_LIMIT}/day · "
            f"privatemail {pm} · {len(config.SCRAPE_NICHES)}×{len(config.SCRAPE_CITIES)} "
            f"niches×cities · {config.BUSINESS_NAME}")


def cmd_init(a):
    ui.header("init", "database")
    db.init_db()
    ui.ok(f"database ready at [accent]{config.DB_PATH}[/]")


def cmd_scrape(a):
    from scraper import scrape_google_maps
    db.init_db()
    if a.all:
        combos = [(n, c) for n in config.SCRAPE_NICHES for c in config.SCRAPE_CITIES]
    elif a.niche and a.city:
        combos = [(a.niche, a.city)]
    else:
        ui.err("scrape needs [accent]--all[/], or both [accent]--niche[/] and [accent]--city[/]")
        return
    ui.header("scrape", f"google maps · {len(combos)} combo(s)")
    total = 0
    for niche, city in combos:
        ui.step(f"{niche} in {city}")
        try:
            total += asyncio.run(scrape_google_maps(niche, city, max_results=a.max))
        except Exception as e:
            ui.err(f"{niche}/{city}: {e}")
    ui.summary("scrape complete", [("combos", len(combos)), ("new leads", total)], "ok")


def cmd_enrich(a):
    from main import enrich_pipeline
    db.init_db()
    ui.header("enrich", "published emails + site context")
    enrich_pipeline(limit=a.limit)
    ui.ok("enrichment done")


def cmd_send(a):
    from sender import run_outreach_pipeline, build_preview
    db.init_db()
    if a.dry_run:
        ui.header("dry run", "site-grounded previews · nothing is sent")
        with ui.spinner("crafting personalized copy…"):
            emails = build_preview(a.max or 3)
        if not emails:
            ui.warn("no emailable leads yet — run [accent]scrape[/] then [accent]enrich[/] first")
            return
        for i, e in enumerate(emails, 1):
            ui.email_card(e["to"], e["subject"], e["body"], i)
        ui.ok(f"{len(emails)} preview(s) generated · [dim]nothing was sent[/]")
    else:
        ui.header("send", "today's warmup-capped batch")
        run_outreach_pipeline(max_send=a.max)
        ui.ok("send run finished")


def cmd_pipeline(a):
    from main import enrich_pipeline
    from sender import run_outreach_pipeline
    db.init_db()
    ui.header("pipeline", "enrich → send")
    enrich_pipeline()
    run_outreach_pipeline(max_send=a.max)
    ui.ok("pipeline finished")


def cmd_monitor(a):
    from monitor import check_all_inboxes
    db.init_db()
    ui.header("monitor", "inbox sweep")
    check_all_inboxes()
    ui.ok("inbox check complete")


def cmd_simulate_reply(a):
    import simulator
    if not a.from_ or a.kind not in simulator.ACTIONS:
        ui.err("usage: [accent]simulate-reply --from a@b.com "
               "--kind positive|negative|unsubscribe|question[/]")
        return
    ui.header("simulate-reply", "sandbox · nothing sent · real DB untouched")
    with ui.spinner("running the reply through the real routing path…"):
        r = simulator.simulate_reply(a.from_, a.kind, a.body or "")
    ui.info(f"from [accent]{r['addr']}[/] · classified [bold]{r['kind']}[/] → {r['action']}")
    if r["email"]:
        ui.email_card(r["email"]["to"], r["email"]["subject"], r["email"]["body"])
    ui.ok(f"sandbox lead status would become: [brand]{r['final_status'] or '—'}[/]")


def cmd_stats(a):
    db.init_db()
    ui.header("dashboard", "pipeline funnel")
    ui.dashboard(db.get_stats())


def cmd_run(a):
    from main import main as run_scheduler
    run_scheduler()


def cmd_auth(a):
    import auth_gmail
    ui.header("auth", "one-time Gmail OAuth")
    auth_gmail.main()


def cmd_help(a):
    ui.banner()
    ui.help_screen(COMMANDS, _config_line())


def build_parser():
    p = _Parser(prog="zory", add_help=True, description="Zory leadgen control")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("shell")
    sub.add_parser("init")
    sp = sub.add_parser("scrape")
    sp.add_argument("--niche"); sp.add_argument("--city")
    sp.add_argument("--all", action="store_true")
    sp.add_argument("--max", type=int, default=20)
    se = sub.add_parser("enrich"); se.add_argument("--limit", type=int, default=500)
    ss = sub.add_parser("send")
    ss.add_argument("--dry-run", action="store_true")
    ss.add_argument("--max", type=int, default=None)
    spi = sub.add_parser("pipeline"); spi.add_argument("--max", type=int, default=None)
    sim = sub.add_parser("simulate-reply")
    sim.add_argument("--from", dest="from_"); sim.add_argument("--kind")
    sim.add_argument("--body", default="")
    sub.add_parser("monitor"); sub.add_parser("stats"); sub.add_parser("dashboard")
    sub.add_parser("run"); sub.add_parser("auth"); sub.add_parser("help")
    return p


HANDLERS = {
    "init": cmd_init, "scrape": cmd_scrape, "enrich": cmd_enrich, "send": cmd_send,
    "pipeline": cmd_pipeline, "monitor": cmd_monitor, "stats": cmd_stats,
    "simulate-reply": cmd_simulate_reply,
    "dashboard": cmd_stats, "run": cmd_run, "auth": cmd_auth, "help": cmd_help,
}


def repl():
    """Interactive shell. Type commands like `stats`, `send --dry-run`, `exit`."""
    ui.banner()
    ui.help_screen(COMMANDS, _config_line())
    ui.console.print("  [dim]type a command · [/][accent]help[/][dim] for the menu · "
                     "[/][accent]exit[/][dim] to quit[/]\n")
    db.init_db()
    parser = build_parser()
    while True:
        try:
            line = ui.console.input("  [brand]zory[/] [dim]›[/] ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        low = line.lower()
        if low in ("exit", "quit", "q"):
            break
        if low in ("help", "?", "menu"):
            ui.help_screen(COMMANDS, _config_line())
            continue
        if low in ("clear", "cls"):
            ui.console.clear(); ui.banner(); continue
        try:
            args = parser.parse_args(shlex.split(line))
        except ValueError as e:
            msg = f"unknown command: {shlex.split(line)[0]}" if "invalid choice" in str(e) else str(e)
            ui.warn(f"{msg} — type [accent]help[/]"); continue
        except SystemExit:
            continue  # argparse printed -h for a subcommand
        if not args.cmd or args.cmd == "shell":
            continue
        if args.cmd == "run":
            ui.warn("start the daemon in its own terminal: [accent]zory run[/]"); continue
        try:
            HANDLERS[args.cmd](args)
        except KeyboardInterrupt:
            ui.warn("cancelled")
        except Exception as e:
            ui.err(str(e))
    ui.console.print("\n  [muted]see you 👋[/]\n")


def main():
    try:
        args = build_parser().parse_args()
    except ValueError as e:
        ui.err(str(e)); return
    if not args.cmd or args.cmd == "shell":
        repl()
        return
    try:
        HANDLERS[args.cmd](args)
    except KeyboardInterrupt:
        ui.warn("interrupted")


if __name__ == "__main__":
    main()
