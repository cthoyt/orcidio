#!/usr/bin/env -S uv run --script

# /// script
# requires-python = ">=3.14"
# dependencies = [
#     "robot-obo-tool",
#     "click",
#     "funowl",
#     "rdflib",
#     "requests",
# ]
# ///

"""Create a slim OWL of ORCID."""

import datetime
import itertools as itt
import json
import logging
import time
from collections.abc import Iterable
from pathlib import Path

import click
import requests
import robot_obo_tool
from funowl import (
    Annotation,
    AnnotationAssertion,
    Class,
    ClassAssertion,
    NamedIndividual,
    Ontology,
    OntologyDocument,
)
from rdflib import DCTERMS, OWL, RDFS, Literal, Namespace, URIRef

logger = logging.getLogger(__name__)

HERE = Path(__file__).parent.resolve()
OFN_PATH = HERE.joinpath("orcidio.ofn")
OWL_PATH = HERE.joinpath("orcidio.owl")
ORCIDS_PATH = HERE.joinpath("extra_orcids.txt")
ORCID = Namespace("https://orcid.org/")
URI = "https://w3id.org/orcidio/orcidio.owl"
OBO = Namespace("http://purl.obolibrary.org/obo/")
WIKIDATA = Namespace("http://www.wikidata.org/entity/")

PARENT = "http://purl.obolibrary.org/obo/NCBITaxon_9606"

RENAMES = json.loads(HERE.joinpath("renames.json").read_text())

#: A SPARQL query that gets ORCIDs for all people who have been annotated to have contributed to an OBO ontology
OBO_SPARQL = """\
    SELECT DISTINCT ?orcid ?contributor ?contributorLabel ?contributorDescription
    WHERE {
      wd:Q4117183 ^wdt:P361/wdt:P767 ?contributor .
      ?contributor wdt:P496 ?orcid .
      SERVICE wikibase:label { bd:serviceParam wikibase:language "[AUTO_LANGUAGE],mul,en". }
    }
    ORDER BY ?orcid
""".rstrip()

CUSTOM_SPARQL_FMT = """\
    SELECT DISTINCT ?orcid ?contributor ?contributorLabel ?contributorDescription
    WHERE {
        VALUES ?orcid { %s }
        ?contributor wdt:P496 ?orcid .
        SERVICE wikibase:label { bd:serviceParam wikibase:language "[AUTO_LANGUAGE],mul,en". }
    }
    ORDER BY ?orcid
""".rstrip()


def format_custom_sparql(orcids: Iterable[str]) -> str:
    """Format a custom sparql query for the given ORCIDs."""
    return CUSTOM_SPARQL_FMT % " ".join(f'"{orcid}"' for orcid in orcids)


WikidataRecord = dict[str, any]


def get_records() -> Iterable[WikidataRecord]:
    """Get records from the OBO-centric ORCIDs and custom ORCID list."""
    custom_orcids = {line.strip() for line in ORCIDS_PATH.read_text().splitlines()}
    custom_sparql = format_custom_sparql(custom_orcids)

    return itt.chain(
        get_wikidata_records(OBO_SPARQL), get_wikidata_records(custom_sparql)
    )


def get_wikidata_records(sparql: str) -> list[WikidataRecord]:
    """Query the Wikidata SPARQL endpoint and unpack the records."""
    start_time = time.time()
    logger.info("running sparql:\n%s", sparql)
    res = requests.get(
        "https://query.wikidata.org/sparql",
        params={"query": sparql, "format": "json"},
        headers={
            "User-Agent": "wikidata-orcid-ontology/1.0",
            "Accept": "application/sparql-results+json",
        },
    )
    res.raise_for_status()
    rv = [
        {key: value["value"] for key, value in record.items()}
        for record in res.json()["results"]["bindings"]
    ]
    elapsed = time.time() - start_time
    logger.info(f"retrieved {len(rv):,} records in {elapsed:.2f} seconds")
    return rv


@click.command()
def main()-> None:
    """Query the Wikidata SPARQL endpoint and return JSON."""
    today = datetime.date.today().strftime("%Y-%m-%d")

    ontology_iri = URIRef(URI)
    charlie_iri = ORCID["0000-0003-4423-4370"]
    ontology = Ontology(iri=ontology_iri)
    ontology.annotations.extend(
        (
            Annotation(DCTERMS.title, "ORCID in OWL"),
            Annotation(DCTERMS.creator, charlie_iri),
            Annotation(
                DCTERMS.license, "https://creativecommons.org/publicdomain/zero/1.0/"
            ),
            Annotation(RDFS.seeAlso, "https://github.com/cthoyt/orcidio"),
            Annotation(OWL.versionInfo, today),
        )
    )

    human = OBO["NCBITaxon_9606"]
    ontology.declarations(Class(human))
    ontology.annotations.append(AnnotationAssertion(RDFS.label, human, "Homo sapiens"))

    for record in get_records():
        orcid_luid = record["orcid"]
        orcid = ORCID[orcid_luid]
        name = RENAMES.get(orcid_luid) or record["contributorLabel"]
        description = record.get("contributorDescription")
        wikidata = record["contributor"]

        ontology.declarations(NamedIndividual(orcid))
        ontology.annotations.extend(
            [
                AnnotationAssertion(
                    RDFS.label,
                    orcid,
                    Literal(name),
                    [Annotation(DCTERMS.source, wikidata)],
                ),
                ClassAssertion(human, orcid),
            ]
        )
        if description:
            ontology.annotations.append(
                AnnotationAssertion(
                    DCTERMS.description,
                    orcid,
                    description,
                    [Annotation(DCTERMS.source, wikidata)],
                )
            )

    doc = OntologyDocument(
        ontology=ontology,
        orcid=ORCID,
        wikidata=WIKIDATA,
        obo=OBO,
        dcterms=DCTERMS,
        owl=OWL,
    )
    click.echo(f"writing to {OFN_PATH}")
    OFN_PATH.write_text(f"{doc}\n")

    robot_obo_tool.convert(OFN_PATH, OWL_PATH)


if __name__ == "__main__":
    main()
