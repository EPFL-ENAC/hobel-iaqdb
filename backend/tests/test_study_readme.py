"""The README of a study is built from the catalog (docs/259-...-readme.md)."""

from api.models.catalog import Person, Study
from tests.fixtures import make_catalog


async def test_study_readme_lists_the_files_datasets_and_citation(session, client):
    fx = await make_catalog(session)
    study = await session.get(Study, fx.study_id)
    study.description = "Indoor air in two offices."
    study.citation = "Doe J. (2024). Study A."
    study.doi = "10.1234/study-a"
    study.license = "CC-BY-4.0"
    session.add_all(
        [
            Person(
                name="Ann Public",
                email="ann@example.org",
                email_public=True,
                institution="EPFL",
                study_id=fx.study_id,
            ),
            Person(name="Bob Private", email="bob@example.org", study_id=fx.study_id),
        ]
    )
    await session.commit()

    res = await client.get(f"/catalog/study/{fx.study_id}/readme")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/markdown")
    text = res.text
    assert text.startswith("# Study A\n\nIndoor air in two offices.\n")
    assert "- `study.json`:" in text and "- `files/<dataset>/`:" in text
    assert text.index("### D1\n\nco2 and temperature") < text.index("### D2\n\npm2.5")
    assert "## How to cite\n\nDoe J. (2024). Study A.\n\nDOI: 10.1234/study-a" in text
    assert "## License\n\nCC-BY-4.0" in text
    assert "- Ann Public, EPFL, ann@example.org" in text
    assert "- Bob Private" in text and "bob@example.org" not in text
    # no value, no section
    assert "## Data processing" not in text and "## Funding" not in text


async def test_study_readme_by_identifier_and_unknown_study(session, client):
    await make_catalog(session)
    res = await client.get("/catalog/study/study-a/readme")
    assert res.status_code == 200 and res.text.startswith("# Study A\n")
    res = await client.get("/catalog/study/no-such-study/readme")
    assert res.status_code == 404
