"""Tests für den Arelle-Adapter."""

from decimal import Decimal
from pathlib import Path

import pytest

from simpleob.exporter.xbrl_export import XbrlExporter
from simpleob.taxonomy import arelle_adapter as arelle_adapter_module
from simpleob.taxonomy.arelle_adapter import ArelleAdapter
from simpleob.taxonomy.calculation import (
    TaxonomyCalculationRelation,
)
from simpleob.taxonomy.calculation_set import (
    TaxonomyCalculationSet,
)
from simpleob.taxonomy.concept import (
    TaxonomyBalance,
    TaxonomyPeriodType,
)
from simpleob.taxonomy.concept_set import TaxonomyConceptSet
from simpleob.taxonomy.entry_point import TaxonomyEntryPoint
from simpleob.taxonomy.label import (
    TaxonomyLabelRole,
)
from simpleob.taxonomy.label_set import TaxonomyLabelSet
from simpleob.taxonomy.model import TaxonomyModel
from simpleob.taxonomy.presentation_set import (
    TaxonomyPresentationSet,
)
from tests.taxonomy_resources import taxonomy_entry_point

INVALID_INSTANCE = Path(
    "tests/fixtures/invalid_xbrl_instance.xbrl"
)


def test_arelle_adapter_loads_taxonomy() -> None:
    """Der Adapter lädt eine Taxonomie über Arelle."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        taxonomy = adapter.load_taxonomy(
            ENTRY_POINT
        )

        assert taxonomy.concept_count == 3531

        assert (
            "http://www.xbrl.de/taxonomies/"
            "de-gaap-ci-2024-04-01"
            in taxonomy.namespaces
        )

    finally:
        adapter.close()


def test_arelle_adapter_validates_taxonomy() -> None:
    """Der Adapter validiert eine Taxonomie über Arelle."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        result = adapter.validate(
            ENTRY_POINT
        )

        assert result.is_valid
        assert result.errors == ()

    finally:
        adapter.close()


@pytest.mark.parametrize(
    "xml_base",
    (None, "https://example.invalid/xbrl/"),
    ids=("without-xml-base", "with-xml-base"),
)
def test_arelle_adapter_validates_local_schema_ref_with_spaces(
    tmp_path: Path,
    monkeypatch,
    xml_base: str | None,
) -> None:
    """Lokale file-URIs mit codierten Leerzeichen werden temporär umgeschrieben."""

    taxonomy_root = tmp_path / "taxonomy with spaces"
    taxonomy_root.mkdir()
    schema_path = taxonomy_root / "minimal.xsd"
    schema_path.write_text(
        (
            '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" '
            'targetNamespace="urn:simpleob:test" '
            'xmlns="urn:simpleob:test"/>'
        ),
        encoding="utf-8",
    )

    entry_point = TaxonomyEntryPoint(
        path=schema_path,
        namespace="urn:simpleob:test",
        schema_imports=(),
        schema_ref=schema_path.as_uri(),
    )
    original_xml = XbrlExporter().export(
        contexts={},
        units={},
        facts=(),
        taxonomy_namespace="urn:simpleob:test",
        entry_points=(entry_point,),
    )
    if xml_base is not None:
        original_xml = original_xml.replace(
            "<xbrli:xbrl ",
            f'<xbrli:xbrl xml:base="{xml_base}" ',
            1,
        )
    assert "%20" in schema_path.as_uri()
    original_bytes = original_xml.encode("utf-8")
    instance_path = tmp_path / "instance.xbrl"
    instance_path.write_bytes(original_bytes)

    real_temporary_directory = arelle_adapter_module.TemporaryDirectory
    temporary_directories = []

    def track_temporary_directory(*args, **kwargs):
        temporary_directory = real_temporary_directory(*args, **kwargs)
        temporary_directories.append(Path(temporary_directory.name))
        return temporary_directory

    monkeypatch.setattr(
        arelle_adapter_module,
        "TemporaryDirectory",
        track_temporary_directory,
    )

    adapter = ArelleAdapter()

    try:
        result = adapter.validate(instance_path)
    finally:
        adapter.close()

    assert result.is_valid
    assert result.errors == ()
    assert instance_path.read_bytes() == original_bytes
    assert len(temporary_directories) == 1
    assert not temporary_directories[0].exists()


def test_arelle_adapter_uses_absolute_path_when_relative_path_is_unavailable(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Bei nicht vergleichbaren Laufwerken wird ein absoluter Pfad verwendet."""

    schema_path = tmp_path / "taxonomy with spaces" / "minimal.xsd"
    schema_path.parent.mkdir()
    schema_path.write_text(
        '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"/>',
        encoding="utf-8",
    )
    entry_point = TaxonomyEntryPoint(
        path=schema_path,
        namespace="urn:simpleob:test",
        schema_imports=(),
        schema_ref=schema_path.as_uri(),
    )
    original_xml = XbrlExporter().export(
        contexts={},
        units={},
        facts=(),
        taxonomy_namespace="urn:simpleob:test",
        entry_points=(entry_point,),
    )
    instance_path = tmp_path / "instance.xbrl"
    instance_path.write_text(original_xml, encoding="utf-8")

    def reject_relative_path(*_args) -> str:
        raise ValueError("Paths are on different drives")

    monkeypatch.setattr(
        arelle_adapter_module.os.path,
        "relpath",
        reject_relative_path,
    )

    with ArelleAdapter._validation_entry_point(instance_path) as validation_copy:
        copied_document = arelle_adapter_module.etree.parse(str(validation_copy))
        schema_ref = next(
            copied_document.iter(
                "{http://www.xbrl.org/2003/linkbase}schemaRef"
            )
        )
        href = schema_ref.get("{http://www.w3.org/1999/xlink}href")

        assert href == schema_path.resolve().as_posix()

    assert not validation_copy.exists()
    assert instance_path.read_text(encoding="utf-8") == original_xml


def test_arelle_adapter_reports_validation_errors() -> None:
    """Der Adapter gibt Arelle-Validierungsfehler zurück."""

    adapter = ArelleAdapter()

    try:
        result = adapter.validate(
            INVALID_INSTANCE
        )

        assert not result.is_valid
        assert result.errors

    finally:
        adapter.close()

def test_arelle_adapter_returns_taxonomy_concept() -> None:
    """Der Adapter überführt ein Arelle-Concept ins Openbilanz-Modell."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        concept = adapter.concept(
            ENTRY_POINT,
            "bs.ass.fixAss",
        )

        assert concept is not None

        assert concept.name == "bs.ass.fixAss"
        assert concept.concept_id == "de-gaap-ci_bs.ass.fixAss"

        assert (
            concept.type_name
            == "xbrli:monetaryItemType"
        )

        assert (
            concept.period_type
            is TaxonomyPeriodType.INSTANT
        )

        assert (
            concept.balance
            is TaxonomyBalance.DEBIT
        )

        assert not concept.abstract
        assert concept.nillable
        assert concept.is_numeric

    finally:
        adapter.close()


def test_arelle_adapter_returns_none_for_unknown_concept() -> None:
    """Ein unbekanntes Concept wird nicht gefunden."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        concept = adapter.concept(
            ENTRY_POINT,
            "does.not.exist",
        )

        assert concept is None

    finally:
        adapter.close()

def test_arelle_adapter_returns_concept_set() -> None:
    """Der Adapter überführt Arelle-Concepts in ein ConceptSet."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        concepts = adapter.concepts(
            ENTRY_POINT
        )

        assert isinstance(
            concepts,
            TaxonomyConceptSet,
        )

        concept = concepts.by_id(
            "de-gaap-ci_bs.ass.fixAss"
        )

        assert concept is not None
        assert concept.name == "bs.ass.fixAss"

        assert (
            concept.type_name
            == "xbrli:monetaryItemType"
        )

        assert (
            concept.period_type
            is TaxonomyPeriodType.INSTANT
        )

        assert (
            concept.balance
            is TaxonomyBalance.DEBIT
        )

        assert concept.is_numeric

    finally:
        adapter.close()

def test_arelle_adapter_concept_set_contains_valid_concepts() -> None:
    """Das ConceptSet enthält nur berichtbare XBRL-Items mit ID."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        concepts = adapter.concepts(
            ENTRY_POINT
        )

        assert concepts.concepts

        assert all(
            concept.concept_id is not None
            for concept in concepts.concepts
        )

        assert len(concepts.concepts) == len(
            {
                concept.concept_id
                for concept in concepts.concepts
            }
        )

        print()
        print(
            "BERICHTBARE CONCEPTS:",
            len(concepts.concepts),
        )

    finally:
        adapter.close()

def test_arelle_adapter_returns_standard_label() -> None:
    """Der Adapter liefert das deutsche Standardlabel eines Concepts."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        label = adapter.label(
            ENTRY_POINT,
            "bs.ass.fixAss",
            language="de",
        )

        assert label is not None

        assert label.concept_id == (
            "de-gaap-ci_bs.ass.fixAss"
        )

        assert label.text

        assert (
            label.role
            is TaxonomyLabelRole.LABEL
        )

        assert (
            label.role_uri
            == "http://www.xbrl.org/2003/role/label"
        )

        assert label.language == "de"

        print()
        print("LABEL:")
        print(label.text)

    finally:
        adapter.close()


def test_arelle_adapter_returns_label_set() -> None:
    """Der Adapter überführt deutsche Standardlabels in ein LabelSet."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        labels = adapter.labels(
            ENTRY_POINT
        )

        assert isinstance(
            labels,
            TaxonomyLabelSet,
        )

        concept_labels = labels.for_concept(
            "de-gaap-ci_bs.ass.fixAss",
            language="de",
            role=TaxonomyLabelRole.LABEL,
        )

        assert concept_labels

        assert any(
            label.text == "Anlagevermögen"
            for label in concept_labels
        )

    finally:
        adapter.close()


def test_arelle_adapter_returns_presentation_set() -> None:
    """Der Adapter überführt Presentation-Beziehungen in ein PresentationSet."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        presentation = adapter.presentation(
            ENTRY_POINT
        )

        assert isinstance(
            presentation,
            TaxonomyPresentationSet,
        )

        assert presentation.relations

        assert all(
            relation.parent_concept_id
            for relation in presentation.relations
        )

        assert all(
            relation.child_concept_id
            for relation in presentation.relations
        )

        assert all(
            relation.role_uri
            for relation in presentation.relations
        )

        print()
        print(
            "PRESENTATION-BEZIEHUNGEN:",
            len(presentation.relations),
        )

    finally:
        adapter.close()

def test_arelle_adapter_returns_calculation_set() -> None:
    """Der Adapter überführt Calculation-Beziehungen in ein CalculationSet."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        calculation = adapter.calculation(
            ENTRY_POINT
        )

        assert isinstance(
            calculation,
            TaxonomyCalculationSet,
        )

        assert calculation.relations

        assert all(
            relation.parent_concept_id
            for relation in calculation.relations
        )

        assert all(
            relation.child_concept_id
            for relation in calculation.relations
        )

        assert all(
            relation.role_uri
            for relation in calculation.relations
        )

        print()
        print(
            "CALCULATION-BEZIEHUNGEN:",
            len(calculation.relations),
        )

    finally:
        adapter.close()


def test_arelle_adapter_returns_taxonomy_model() -> None:
    """Der Adapter baut ein vollständiges TaxonomyModel aus Arelle-Daten."""
    ENTRY_POINT = taxonomy_entry_point("6.8", kind="gaap-ci")


    adapter = ArelleAdapter()

    try:
        model = adapter.model(
            ENTRY_POINT
        )

        assert isinstance(
            model,
            TaxonomyModel,
        )

        concept = model.concepts.by_id(
            "de-gaap-ci_bs.ass.fixAss"
        )

        assert concept is not None
        assert concept.name == "bs.ass.fixAss"

        assert (
            model.label_for(
                "de-gaap-ci_bs.ass.fixAss"
            )
            == "Anlagevermögen"
        )

        assert model.presentation.relations
        assert model.calculation.relations

    finally:
        adapter.close()

def test_calculation_set_returns_parents_for_role() -> None:
    calculation = TaxonomyCalculationSet(
        relations=(
            TaxonomyCalculationRelation(
                parent_concept_id="parent-a",
                child_concept_id="child",
                order=Decimal("2"),
                weight=Decimal("1"),
                role_uri="role-a",
            ),
            TaxonomyCalculationRelation(
                parent_concept_id="parent-b",
                child_concept_id="child",
                order=Decimal("1"),
                weight=Decimal("-1"),
                role_uri="role-a",
            ),
            TaxonomyCalculationRelation(
                parent_concept_id="parent-other-role",
                child_concept_id="child",
                order=Decimal("1"),
                weight=Decimal("1"),
                role_uri="role-b",
            ),
        )
    )

    parents = calculation.parents_of(
        "child",
        role_uri="role-a",
    )

    assert tuple(
        relation.parent_concept_id
        for relation in parents
    ) == (
        "parent-a",
        "parent-b",
    )
