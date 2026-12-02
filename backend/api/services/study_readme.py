"""The README of a study: what its published files hold, and how to cite and
reuse them (docs/259-study-page-details-and-readme.md)."""

from api.models.catalog import Study


def study_readme(study: Study) -> str:
    """Markdown built from the catalog. The study must come with its
    contributors and datasets loaded. A section without a value is left out."""
    lines = [f"# {study.name or study.identifier}", ""]
    if study.description:
        lines += [study.description, ""]
    if study.website:
        lines += [f"Website: {study.website}", ""]

    lines += [
        "## Files",
        "",
        "- `study.json`: the metadata of the study, with its contributors,"
        " buildings, spaces, instruments, datasets and variables.",
        "- `files/<dataset>/`: one folder per dataset, with the data files that"
        " the contributors uploaded.",
        "",
    ]

    if study.datasets:
        lines += ["## Datasets", ""]
        for dataset in sorted(study.datasets, key=lambda d: d.id):
            lines += [f"### {dataset.name}", "", dataset.description, ""]

    if study.data_processing:
        lines += ["## Data processing", "", study.data_processing, ""]

    if study.citation or study.doi:
        lines += ["## How to cite", ""]
        if study.citation:
            lines += [study.citation, ""]
        if study.doi:
            lines += [f"DOI: {study.doi}", ""]

    for title, text in (
        ("License", study.license),
        ("Funding", study.funding),
        ("Ethics", study.ethics),
    ):
        if text:
            lines += [f"## {title}", "", text, ""]

    if study.contributors:
        lines += ["## Contributors", ""]
        for person in sorted(study.contributors, key=lambda p: p.id):
            # the email only when the contributor made it public
            parts = [person.name, person.institution]
            if person.email_public:
                parts.append(person.email)
            lines.append("- " + ", ".join(part for part in parts if part))
        lines.append("")

    return "\n".join(lines)
