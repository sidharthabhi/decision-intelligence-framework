"""Employee performance report as a one-file PDF (fpdf2, pure Python).

Built from the same dict that the employee detail endpoint returns, so the
PDF and the UI panel never disagree.
"""
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from fpdf import FPDF, FontFace
from fpdf.enums import XPos, YPos

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FONT = "DejaVu"   # Unicode TTF: ₹, accents, curly quotes etc. render correctly

BLUE = (37, 99, 235)
GREY = (100, 116, 139)
DARK = (30, 41, 59)
LIGHT = (241, 245, 249)
SUG_COLOURS = {
    "Hike": (22, 163, 74),
    "Retain": (202, 138, 4),
    "Under Review": (220, 38, 38),
}

# symbols the font lacks (emoji) or that read better as words
_REPLACE = {"↗": "up", "↘": "down", "→": "flat", "✓": "", "⚠️": "", "⚠": ""}


def _safe(text: Any) -> str:
    s = "" if text is None else str(text)
    for k, v in _REPLACE.items():
        s = s.replace(k, v)
    return s.strip()


def _title(s: str) -> str:
    return s.replace("_", " ").title()


class _Report(FPDF):
    def __init__(self, business_name: str):
        super().__init__(format="A4")
        self.business_name = business_name
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(15, 15, 15)
        self.add_font(FONT, "", str(FONT_DIR / "DejaVuSans.ttf"))
        self.add_font(FONT, "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
        self.add_font(FONT, "I", str(FONT_DIR / "DejaVuSans-Oblique.ttf"))

    def header(self):
        self.set_font(FONT, "B", 9)
        self.set_text_color(*BLUE)
        self.cell(0, 6, "DECISION INTELLIGENCE FRAMEWORK", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font(FONT, "", 8)
        self.set_text_color(*GREY)
        self.cell(0, 4, _safe(f"{self.business_name}  |  generated {datetime.now():%d %b %Y}"),
                  new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(226, 232, 240)
        self.line(15, self.get_y() + 2, 195, self.get_y() + 2)
        self.ln(6)

    def footer(self):
        self.set_y(-14)
        self.set_font(FONT, "I", 7)
        self.set_text_color(*GREY)
        self.multi_cell(
            0, 3.5,
            "Advisory only. This report is decision support, not an employment decision. "
            f"All decisions remain with authorised personnel.   Page {self.page_no()}",
            align="C",
        )

    # ── building blocks ──────────────────────────────────────────────────────
    def section(self, label: str):
        self.ln(3)
        self.set_font(FONT, "B", 11)
        self.set_text_color(*DARK)
        self.cell(0, 7, _safe(label), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_font(FONT, "", 9.5)

    def bullets(self, items: List[str], empty: str = "None"):
        self.set_text_color(*DARK)
        if not items:
            self.set_text_color(*GREY)
            self.cell(0, 5, empty, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            return
        for item in items:
            self.multi_cell(0, 5, "-  " + _safe(item), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    def data_table(self, headers: List[str], rows: List[List[str]], widths: List[float]):
        """Table whose cells wrap, so long text is never cut off."""
        self.set_font(FONT, "", 8.5)
        self.set_text_color(*DARK)
        self.set_fill_color(255, 255, 255)   # don't inherit the bar chart's fill
        head = FontFace(emphasis="BOLD", color=GREY, fill_color=LIGHT)
        with self.table(  # fpdf2 table API
            col_widths=widths, width=sum(widths), align="LEFT",
            headings_style=head, line_height=5, padding=1.2,
            borders_layout="HORIZONTAL_LINES", first_row_as_headings=True,
            cell_fill_mode="NONE", text_align="LEFT",
        ) as t:
            t.row([_safe(h) for h in headers])
            for r in rows:
                t.row([_safe(v) for v in r])
        self.ln(1)

    def score_bars(self, history: List[Dict[str, Any]]):
        """Tiny bar chart of monthly scores (last 12)."""
        data = history[-12:]
        if not data:
            return
        x0, y0, h = 15, self.get_y() + 2, 32
        bar_w = min(12, 170 / len(data) - 2)
        self.set_draw_color(226, 232, 240)
        self.line(x0, y0 + h, x0 + 180, y0 + h)
        self.set_font(FONT, "", 6.5)
        for i, rec in enumerate(data):
            score = float(rec.get("score") or 0)
            bh = h * max(0.0, min(score, 100.0)) / 100
            x = x0 + 2 + i * (bar_w + 2)
            self.set_fill_color(*BLUE)
            self.rect(x, y0 + h - bh, bar_w, bh, style="F")
            self.set_text_color(*DARK)
            self.set_xy(x - 1, y0 + h - bh - 3.5)
            self.cell(bar_w + 2, 3, f"{score:.0f}", align="C")
            self.set_text_color(*GREY)
            self.set_xy(x - 2, y0 + h + 0.5)
            self.cell(bar_w + 4, 3, _safe(rec.get("month", ""))[:8], align="C")
        self.set_xy(15, y0 + h + 6)


def build_employee_report(detail: Dict[str, Any], business_name: str) -> bytes:
    pdf = _Report(business_name)
    pdf.add_page()

    # ── identity ─────────────────────────────────────────────────────────────
    pdf.set_font(FONT, "B", 18)
    pdf.set_text_color(*DARK)
    pdf.cell(0, 9, _safe(detail.get("name")), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_font(FONT, "", 9.5)
    pdf.set_text_color(*GREY)
    pdf.cell(
        0, 5,
        _safe(
            f"{detail.get('employee_id')}  |  {_title(detail.get('role') or '')}  |  "
            f"{detail.get('status', '').title()}  |  {detail.get('months_tracked', 0)} month(s) tracked"
        ),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT,
    )

    # ── suggestion box ───────────────────────────────────────────────────────
    sug = detail.get("current_suggestion") or "No suggestion yet"
    sd = detail.get("suggestion_detail") or {}
    exp = sd.get("explanation") or {}
    trend = exp.get("performance_trend") or {}
    conf = detail.get("current_confidence")
    score = detail.get("current_score")

    pdf.ln(4)
    y = pdf.get_y()
    pdf.set_fill_color(*LIGHT)
    pdf.rect(15, y, 180, 22, style="F")
    pdf.set_xy(19, y + 3)
    pdf.set_font(FONT, "", 7.5)
    pdf.set_text_color(*GREY)
    for label, x in (("SYSTEM SUGGESTION", 19), ("SCORE", 85), ("CONFIDENCE", 120), ("TREND", 155)):
        pdf.set_xy(x, y + 3)
        pdf.cell(30, 4, label)
    pdf.set_font(FONT, "B", 14)
    pdf.set_xy(19, y + 9)
    pdf.set_text_color(*SUG_COLOURS.get(sug, DARK))
    pdf.cell(60, 8, _safe(sug.upper()))
    pdf.set_text_color(*DARK)
    pdf.set_xy(85, y + 9)
    pdf.cell(30, 8, f"{score:.1f}/100" if isinstance(score, (int, float)) else "-")
    pdf.set_xy(120, y + 9)
    pdf.cell(30, 8, f"{conf:.0f}%" if isinstance(conf, (int, float)) else "-")
    pdf.set_xy(155, y + 9)
    pdf.set_font(FONT, "B", 11)
    pdf.cell(40, 8, _safe(trend.get("trend") or detail.get("current_trend") or "-"))
    pdf.set_xy(15, y + 25)

    if exp.get("recommendation"):
        pdf.set_font(FONT, "I", 9.5)
        pdf.set_text_color(*DARK)
        pdf.multi_cell(0, 5, _safe("Recommendation: " + exp["recommendation"]),
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    # ── explanation ──────────────────────────────────────────────────────────
    pdf.section("Key strengths")
    pdf.bullets(exp.get("key_strengths") or [])
    pdf.section("Risk factors")
    pdf.bullets(exp.get("risk_factors") or [], empty="No risk factors flagged")

    penalties = (exp.get("confidence_detail") or {}).get("penalties") or {}
    applied = [f"{_title(k)}: {v:+.0f}%" for k, v in penalties.items() if v]
    if applied:
        pdf.section("Why confidence is below 100%")
        pdf.bullets(applied)

    # ── history ──────────────────────────────────────────────────────────────
    history = detail.get("performance_history") or []
    if history:
        pdf.section("Monthly scores")
        pdf.score_bars(history)
        pdf.data_table(
            ["Month", "Score", "Attendance", "Change", "Role"],
            [
                [
                    h.get("month", ""),
                    f"{(h.get('score') or 0):.1f}",
                    f"{h.get('attendance', 0)}%",
                    _safe(h.get("trend_arrow", "")),
                    _title(h.get("role") or ""),
                ]
                for h in history[-12:]
            ],
            [35, 25, 30, 25, 65],
        )

    # ── decisions ────────────────────────────────────────────────────────────
    decisions = detail.get("decisions") or []
    pdf.section("Decision log")
    if decisions:
        pdf.data_table(
            ["Date", "System said", "Owner decided", "Reason"],
            [
                [
                    _fmt_date(d.get("created_at")),
                    d.get("system_suggestion") or "-",
                    d.get("final_decision") + (" (override)" if d.get("is_override") else ""),
                    d.get("reason") or "",
                ]
                for d in decisions[:10]
            ],
            [25, 30, 40, 85],
        )
    else:
        pdf.bullets([], empty="No decision recorded yet")

    notes = detail.get("owner_notes") or []
    if notes:
        pdf.section("Owner notes")
        pdf.bullets([f"{_fmt_date(n.get('created_at'))}: {n.get('note')}" for n in notes[:8]])

    return bytes(pdf.output())


def _fmt_date(value: Any) -> str:
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y")
    if isinstance(value, str) and len(value) >= 10:
        try:
            return datetime.fromisoformat(value[:10]).strftime("%d %b %Y")
        except ValueError:
            pass
    return _safe(value)
