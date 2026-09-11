# -*- coding: utf-8 -*-
#
# This file is part of CERN Open Data Portal.
# Copyright (C) 2026 CERN.
#
# CERN Open Data Portal is free software; you can redistribute it
# and/or modify it under the terms of the GNU General Public License as
# published by the Free Software Foundation; either version 2 of the
# License, or (at your option) any later version.
#
# CERN Open Data Portal is distributed in the hope that it will be
# useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with CERN Open Data Portal; if not, write to the
# Free Software Foundation, Inc., 59 Temple Place, Suite 330, Boston,
# MA 02111-1307, USA.
#
# In applying this license, CERN does not
# waive the privileges and immunities granted to it by virtue of its status
# as an Intergovernmental Organization or submit itself to any jurisdiction.

"""Tests for clean_latex_title utility."""

from cernopendata.modules.records.latex import clean_latex_title
from cernopendata.modules.records.utils import (
    doc_metadata_view,
    record_metadata_view,
)


def test_clean_latex_title_empty_or_none():
    assert clean_latex_title(None) is None
    assert clean_latex_title("") == ""
    assert clean_latex_title("   ") == ""


def test_clean_latex_title_plain_text():
    assert clean_latex_title("Normal Title") == "Normal Title"
    assert clean_latex_title("CMS Run 2016 Data") == "CMS Run 2016 Data"


def test_clean_latex_title_sqrt():
    assert clean_latex_title(r"$\sqrt{s} = 13$ TeV") == "√(s) = 13 TeV"


def test_clean_latex_title_decay_and_greek():
    raw = r"[$\Omega_c^0 \to \Xi_c^+ (\to K^- p \pi^+) K^-$]CC Ntuples 4413"
    expected = "[Ω_c^0 → Ξ_c^+ (→ K^- p π^+) K^-]CC Ntuples 4413"
    assert clean_latex_title(raw) == expected


def test_clean_latex_title_subscripts_superscripts():
    assert clean_latex_title(r"$B^0 \to K^{*0} \mu^+ \mu^-$") == "B^0 → K^*0 μ^+ μ^-"


def test_clean_latex_title_only_math_is_parsed():
    assert clean_latex_title(r"Price & 50% #1 {x} \ok") == r"Price & 50% #1 {x} \ok"
    assert clean_latex_title(r"R_{AA} of $\pi^0$ & #1") == "R_{AA} of π^0 & #1"


def test_clean_latex_title_falls_back_on_error(monkeypatch):
    class Broken:
        def latex_to_text(self, _):
            raise ValueError("boom")

    monkeypatch.setattr("cernopendata.modules.records.latex.LatexNodes2Text", Broken)
    assert clean_latex_title(r" $\pi$ title ") == r"$\pi$ title"


def test_record_and_doc_metadata_view_clean_latex_title(app, monkeypatch):
    """Ensure record and doc detail views pass cleaned titles to render_template."""
    captured = []

    def fake_render_template(templates, **kwargs):
        captured.append(kwargs["title"])
        return ""

    monkeypatch.setattr(
        "cernopendata.modules.records.utils.render_template",
        fake_render_template,
    )

    with app.test_request_context("/"):
        record_metadata_view("1", {"title": r"Study of $\pi^0$"})
        doc_metadata_view("doc-1", {"title": r"$\sqrt{s} = 13$ TeV Guide"})

    assert captured == [
        "Study of π^0 | CERN Open Data Portal",
        "√(s) = 13 TeV Guide | CERN Open Data Portal",
    ]
