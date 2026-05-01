"""Assemble TimeEntry rows into a clean, email-ready docket."""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from typing import Iterable

from jinja2 import Template

from db import Matter, TimeEntry, get_matter


@dataclass
class DocketEntry:
    matter: Matter
    entry: TimeEntry


@dataclass
class DocketGroup:
    matter: Matter
    entries: list[TimeEntry]

    @property
    def subtotal(self) -> float:
        return round(sum(e.duration_hours for e in self.entries), 2)


@dataclass
class Docket:
    title: str
    lawyer_name: str
    start_date: date
    end_date: date
    groups: list[DocketGroup]

    @property
    def total_hours(self) -> float:
        return round(sum(g.subtotal for g in self.groups), 2)


def build_docket(
    entries: Iterable[TimeEntry],
    lawyer_name: str,
    start_date: date,
    end_date: date,
) -> Docket:
    by_matter: dict[int, list[TimeEntry]] = defaultdict(list)
    for e in entries:
        by_matter[e.matter_id].append(e)

    groups: list[DocketGroup] = []
    for matter_id, es in by_matter.items():
        m = get_matter(matter_id)
        if m is None:
            continue
        es_sorted = sorted(es, key=lambda x: (x.entry_date, x.created_at))
        groups.append(DocketGroup(matter=m, entries=es_sorted))

    groups.sort(key=lambda g: (g.matter.client_name, g.matter.matter_name))

    if start_date == end_date:
        title = f"Daily Time Docket — {start_date.strftime('%B %d, %Y')}"
    else:
        title = (
            f"Time Docket — {start_date.strftime('%B %d, %Y')} "
            f"to {end_date.strftime('%B %d, %Y')}"
        )

    return Docket(
        title=title,
        lawyer_name=lawyer_name,
        start_date=start_date,
        end_date=end_date,
        groups=groups,
    )


# --- Plain text rendering ---------------------------------------------------

_TEXT_TEMPLATE = Template(
    """{{ d.title }}{% if d.lawyer_name %}
{{ d.lawyer_name }}{% endif %}
{{ '=' * d.title|length }}

{% for g in d.groups %}Matter: {{ g.matter.client_name }} / {{ g.matter.matter_name }}{% if g.matter.matter_number %} ({{ g.matter.matter_number }}){% endif %}
{% for e in g.entries %}  {{ '%-5.2f' | format(e.duration_hours) }}  {{ e.entry_date.strftime('%m/%d') }}  {{ e.final_text or e.polished_draft or e.raw_notes }}
{% endfor %}  Subtotal: {{ '%.2f' | format(g.subtotal) }} hrs

{% endfor %}Total: {{ '%.2f' | format(d.total_hours) }} hrs
"""
)


def render_text(d: Docket) -> str:
    return _TEXT_TEMPLATE.render(d=d)


# --- HTML rendering ---------------------------------------------------------

_HTML_TEMPLATE = Template(
    """<!doctype html>
<html><head><meta charset="utf-8"><title>{{ d.title }}</title>
<style>
  body { font-family: Georgia, 'Times New Roman', serif; color: #222;
         max-width: 720px; margin: 1.5em auto; padding: 0 1em;
         line-height: 1.45; }
  h1 { font-size: 1.25em; margin: 0 0 0.2em 0; }
  .by { color: #555; margin-bottom: 1.2em; }
  .matter { margin: 1.2em 0; }
  .matter-head { font-weight: bold; border-bottom: 1px solid #ccc;
                 padding-bottom: 0.2em; margin-bottom: 0.4em; }
  table.entries { width: 100%; border-collapse: collapse; }
  table.entries td { padding: 0.25em 0.5em; vertical-align: top; }
  td.hours { width: 4em; text-align: right; font-variant-numeric: tabular-nums; }
  td.dt { width: 4.5em; color: #666; font-variant-numeric: tabular-nums; }
  .subtotal { text-align: right; font-style: italic; color: #555;
              padding-top: 0.3em; }
  .total { margin-top: 1.5em; padding-top: 0.6em;
           border-top: 2px solid #333; text-align: right;
           font-weight: bold; font-size: 1.05em; }
</style></head><body>
<h1>{{ d.title }}</h1>
{% if d.lawyer_name %}<div class="by">{{ d.lawyer_name }}</div>{% endif %}

{% for g in d.groups %}
<div class="matter">
  <div class="matter-head">
    {{ g.matter.client_name }} / {{ g.matter.matter_name }}{% if g.matter.matter_number %}
    &nbsp;<span style="color:#888;">({{ g.matter.matter_number }})</span>{% endif %}
  </div>
  <table class="entries">
    {% for e in g.entries %}
    <tr>
      <td class="dt">{{ e.entry_date.strftime('%m/%d') }}</td>
      <td>{{ e.final_text or e.polished_draft or e.raw_notes }}</td>
      <td class="hours">{{ '%.2f' | format(e.duration_hours) }}</td>
    </tr>
    {% endfor %}
    <tr><td colspan="3" class="subtotal">Subtotal: {{ '%.2f' | format(g.subtotal) }} hrs</td></tr>
  </table>
</div>
{% endfor %}

<div class="total">Total: {{ '%.2f' | format(d.total_hours) }} hrs</div>
</body></html>
"""
)


def render_html(d: Docket) -> str:
    return _HTML_TEMPLATE.render(d=d)


# --- CSV export -------------------------------------------------------------


def render_csv(entries: Iterable[TimeEntry]) -> str:
    """Flat CSV across whatever entries are passed in."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "date",
            "client",
            "matter",
            "matter_number",
            "duration_hours",
            "narrative",
            "raw_notes",
            "polished_draft",
            "rating",
            "status",
        ]
    )
    for e in entries:
        m = get_matter(e.matter_id)
        if m is None:
            continue
        w.writerow(
            [
                e.entry_date.isoformat(),
                m.client_name,
                m.matter_name,
                m.matter_number,
                f"{e.duration_hours:.2f}",
                e.final_text or e.polished_draft or e.raw_notes,
                e.raw_notes,
                e.polished_draft,
                e.rating if e.rating is not None else "",
                e.status,
            ]
        )
    return buf.getvalue()
