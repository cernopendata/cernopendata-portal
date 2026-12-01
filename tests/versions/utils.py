"""Builders of the fixture data of the entries used in the version tests."""


def record_data(recid, **changes):
    """Build the fixture data of a record.

    The recid carries the experiment prefix, which is the value that the concept
    PID of the record gets.
    """
    data = {
        "recid": recid,
        "date_published": "2024",
        "experiment": ["ALICE"],
        "publisher": "CERN Open Data Portal",
        "title": f"Record {recid}",
        "type": {"primary": "Dataset", "secondary": ["Derived"]},
        "distribution": {"size": 0, "number_files": 0},
    }
    data.update(changes)
    return data


def doc_data(slug, directory, **changes):
    """Build the fixture data of a document, with the file holding its body."""
    body = f"{slug}.md"
    (directory / body).write_text(f"# {slug}\n")
    data = {
        "slug": slug,
        "title": f"Document {slug}",
        "date_published": "2024-01-01",
        "experiment": ["ALICE"],
        "body": {"content": body, "format": "md"},
        "type": {"primary": "News"},
    }
    data.update(changes)
    return data


def term_data(anchor, **changes):
    """Build the fixture data of a glossary term."""
    data = {
        "anchor": anchor,
        "term": [anchor],
        "category": "general",
        "definition": f"Definition of {anchor}",
    }
    data.update(changes)
    return data
