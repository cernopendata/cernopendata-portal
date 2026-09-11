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

"""LaTeX utility functions for CERN Open Data Portal."""

import re

from pylatexenc.latex2text import LatexNodes2Text

# Matches an inline math segment delimited by single dollar signs.
MATH_SEGMENT = re.compile(r"\$([^$]+)\$")
# A control word followed by whitespace: LaTeX swallows that whitespace.
MACRO_SPACE = re.compile(r"(\\[A-Za-z]+)(\s+)")


def _math_to_text(match):
    """Convert one math segment (without the dollar signs) to plain text."""
    # Keep the space that follows a control word, e.g. ``\to \Xi``.
    math = MACRO_SPACE.sub(r"\1{}\2", match.group(1))
    return LatexNodes2Text().latex_to_text(math)


def clean_latex_title(text):
    """Convert LaTeX math in titles to plain unicode text for browser tab display.

    Only the parts between ``$`` signs are parsed as LaTeX, the rest of the
    title is left untouched.
    """
    if not text:
        return text
    try:
        cleaned = MATH_SEGMENT.sub(_math_to_text, str(text))
        return re.sub(r"\s+", " ", cleaned).strip()
    except Exception:
        return str(text).strip()
