"""Terminal design system for the Zory CLI.

A small, cohesive visual language: one violet→teal brand gradient, rounded
panels, a funnel dashboard, and email previews rendered as cards. Everything the
CLI shows on screen routes through here so the look stays consistent."""
from rich.console import Console, Group
from rich.theme import Theme
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.rule import Rule
from rich.columns import Columns
from rich.box import ROUNDED

THEME = Theme({
    "brand": "#8b7cff", "accent": "#2dd4bf", "ok": "#34d399",
    "warn": "#fbbf24", "err": "#fb7185", "muted": "#94a3b8", "dim": "#64748b",
})
console = Console(theme=THEME, highlight=False)

# --- branded wordmark (ANSI-shadow glyphs, assembled in code for alignment) ---
_GLYPHS = {
    "Z": ["███████╗", "╚══███╔╝", "  ███╔╝ ", " ███╔╝  ", "███████╗", "╚══════╝"],
    "O": [" ██████╗ ", "██╔═══██╗", "██║   ██║", "██║   ██║", "╚██████╔╝", " ╚═════╝ "],
    "R": ["██████╗ ", "██╔══██╗", "██████╔╝", "██╔══██╗", "██║  ██║", "╚═╝  ╚═╝"],
    "Y": ["██╗   ██╗", "╚██╗ ██╔╝", " ╚████╔╝ ", "  ╚██╔╝  ", "   ██║   ", "   ╚═╝   "],
}
_GRAD = ["#8b7cff", "#7d83ff", "#6f9bff", "#5bb6f0", "#3fcbd4", "#2dd4bf"]


def _wordmark(word="ZORY"):
    rows = ["" for _ in range(6)]
    for ch in word:
        for i, line in enumerate(_GLYPHS[ch]):
            rows[i] += line + " "
    return rows


def banner(subtitle="lead engine · cold outreach on autopilot · CASL-safe"):
    art = Text()
    for i, row in enumerate(_wordmark()):
        art.append("  " + row + "\n", style=_GRAD[i])
    console.print()
    console.print(art)
    console.print(f"  [accent]▌[/] [muted]{subtitle}[/]\n")


def header(title, subtitle=""):
    label = f"[brand]{title}[/]" + (f"  [dim]{subtitle}[/]" if subtitle else "")
    console.print()
    console.print(Rule(label, style="dim", align="left"))


def ok(m):    console.print(f"  [ok]✓[/] {m}")
def info(m):  console.print(f"  [accent]▸[/] {m}")
def warn(m):  console.print(f"  [warn]▲[/] {m}")
def err(m):   console.print(f"  [err]✗[/] {m}")
def step(m):  console.print(f"    [dim]›[/] [muted]{m}[/]")


def spinner(text):
    return console.status(f"[accent]{text}[/]", spinner="dots")


def _bar(value, maxv, width=26, style="accent"):
    filled = int((value / maxv) * width) if maxv else 0
    return Text("█" * filled + "·" * (width - filled), style=style)


def dashboard(s):
    maxv = max(s["leads_total"], 1)
    funnel = Table.grid(padding=(0, 2))
    funnel.add_column(justify="right", style="muted", no_wrap=True)
    funnel.add_column()
    funnel.add_column(justify="right", style="bold")
    rows = [
        ("scraped", s["leads_total"], "muted"),
        ("emailable", s["with_email"], "accent"),
        ("contacted", s["status_contacted"], "accent"),
        ("replied", s["status_replied"], "ok"),
        ("booked", s["status_booked"], "brand"),
    ]
    for label, val, color in rows:
        funnel.add_row(label, _bar(val, maxv, style=color), f"[{color}]{val}[/]")
    left = Panel(funnel, title="[brand]pipeline funnel[/]", border_style="dim",
                 box=ROUNDED, padding=(1, 2))

    metrics = Table.grid(padding=(0, 3))
    metrics.add_column(style="muted")
    metrics.add_column(justify="right", style="bold")
    metrics.add_row("sent today", f"[accent]{s['sent_today_gmail']}[/]")
    metrics.add_row("sent all-time", str(s["emails_sent_total"]))
    metrics.add_row("calls booked", f"[brand]{s['calls_booked']}[/]")
    metrics.add_row("unsubscribed", f"[warn]{s['suppressed']}[/]")
    metrics.add_row("dead leads", f"[dim]{s['status_dead']}[/]")
    right = Panel(metrics, title="[brand]today & totals[/]", border_style="dim",
                  box=ROUNDED, padding=(1, 2))
    console.print(Columns([left, right], padding=(0, 2)))


def email_card(to, subject, body, idx=None):
    head = Table.grid(padding=(0, 2))
    head.add_column(style="dim", justify="right", no_wrap=True)
    head.add_column()
    head.add_row("to", f"[accent]{to}[/]")
    head.add_row("subject", f"[bold]{subject}[/]")
    inner = Group(head, Rule(style="dim"), Text("\n" + body.strip() + "\n"))
    tag = f"  [dim]#{idx}[/]" if idx else ""
    console.print(Panel(inner, title=f"[brand]✉ preview[/]{tag}", title_align="left",
                        border_style="brand", box=ROUNDED, padding=(1, 2), width=80))


def summary(title, pairs, style="ok"):
    t = Table.grid(padding=(0, 2))
    t.add_column(style="muted")
    t.add_column(justify="right", style="bold")
    for k, v in pairs:
        t.add_row(k, str(v))
    console.print(Panel(t, title=f"[{style}]{title}[/]", title_align="left",
                        border_style=style, box=ROUNDED, padding=(1, 2)))


def help_screen(commands, config_line):
    groups = {}
    for name, args, desc, group in commands:
        groups.setdefault(group, []).append((name, args, desc))
    blocks = []
    for group, items in groups.items():
        t = Table.grid(padding=(0, 2))
        t.add_column(style="accent", no_wrap=True)
        t.add_column(style="muted", no_wrap=True)
        t.add_column(style="white")
        for name, args, desc in items:
            t.add_row(name, args, desc)
        blocks.append(Panel(t, title=f"[brand]{group}[/]", title_align="left",
                            border_style="dim", box=ROUNDED, padding=(0, 1)))
    console.print(*blocks)
    console.print(f"  [dim]{config_line}[/]\n")
