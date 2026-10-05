from __future__ import annotations

import copy
from dataclasses import replace
from unittest.mock import Mock

import pytest

from core.recovery_drill import backup as backups
from core.recovery_drill import inventory
from core.recovery_drill.contracts import MAX_ROWS, DrillError, Failure, canonical, digest
from core.recovery_drill.inventory import CATALOG, TABLES, Snapshot, require_authority_equal, tagged
from tests.test_recovery_drill import summary


def snapshot() -> Snapshot:
    return Snapshot(summary(), {"public.alembic_version": []}, {name: [] for name in CATALOG})


def mismatch_notes(source: Snapshot, restored: Snapshot) -> list[str]:
    with pytest.raises(DrillError, match="(?m)^AUTHORITY_MISMATCH$") as caught:
        require_authority_equal(source, restored)
    assert caught.value.code is Failure.AUTHORITY
    assert str(caught.value) == "AUTHORITY_MISMATCH"
    notes = caught.value.__notes__
    assert len(notes) <= inventory.MAX_AUTHORITY_DIAGNOSTIC_NOTES
    assert all(
        len(note.encode()) <= inventory.MAX_AUTHORITY_DIAGNOSTIC_NOTE_BYTES for note in notes
    )
    assert sum(len(note.encode()) + 1 for note in notes) <= inventory.MAX_AUTHORITY_DIAGNOSTIC_BYTES
    return notes


def test_equal_authority_has_no_diagnostic_work(monkeypatch) -> None:
    source = snapshot()
    diagnostics = Mock(side_effect=AssertionError("No diagnostic work on equality"))
    monkeypatch.setattr(inventory, "_authority_diagnostic_notes", diagnostics)
    require_authority_equal(source, copy.deepcopy(source))
    diagnostics.assert_not_called()


@pytest.mark.parametrize(
    "field,label,value",
    [
        ("domain_digest", "DOMAIN_DIGEST", "a" * 64),
        ("operations_digest", "OPERATIONS_DIGEST", "b" * 64),
        ("catalog_digest", "CATALOG_DIGEST", "c" * 64),
        ("revision", "REVISION", "PRIVATE_UNSUPPORTED_REVISION"),
    ],
)
def test_digest_and_revision_mismatch_stays_authority_failure(field, label, value) -> None:
    source = snapshot()
    # Revision is normally rejected by capture/contract validation before comparison.
    restored = replace(source, summary=source.summary.model_copy(update={field: value}))
    notes = mismatch_notes(source, restored)
    assert notes == [
        f"AUTHORITY_{item}_MATCH={str(item != label).lower()}"
        for item in ("DOMAIN_DIGEST", "OPERATIONS_DIGEST", "CATALOG_DIGEST", "REVISION")
    ]
    assert value not in "\n".join(notes)


@pytest.mark.parametrize("change", [{"row_count": 1}, {"sha256": "e" * 64}])
def test_single_table_mismatch_reports_counts_and_hash_match_only(change) -> None:
    source = snapshot()
    tables = list(source.summary.tables)
    table = "market_data.raw_artifacts"
    index = TABLES.index(table)
    tables[index] = tables[index].model_copy(update=change)
    restored = replace(source, summary=source.summary.model_copy(update={"tables": tuple(tables)}))
    notes = mismatch_notes(source, restored)
    assert notes[4:] == [
        f"AUTHORITY_TABLE_MISMATCH table={table}; source_row_count=0; "
        f"restored_row_count={change.get('row_count', 0)}; "
        f"hash_match={str('sha256' not in change).lower()}"
    ]
    assert source.summary.tables[index].sha256 not in "\n".join(notes)
    assert tables[index].sha256 not in "\n".join(notes)


@pytest.mark.parametrize("collection", list(CATALOG))
def test_catalog_collection_mismatch_reports_exact_tagged_canonical_digests(collection) -> None:
    source = snapshot()
    catalog = copy.deepcopy(source.catalog)
    catalog[collection] = [{"private_definition": "PRIVATE_CATALOG_VALUE"}]
    restored = replace(
        source,
        catalog=catalog,
        summary=source.summary.model_copy(
            update={"catalog_digest": digest(canonical(tagged(catalog)))}
        ),
    )
    notes = mismatch_notes(source, restored)
    assert "AUTHORITY_CATALOG_DIGEST_MATCH=false" in notes
    assert notes[4:] == [
        f"AUTHORITY_CATALOG_MISMATCH collection={collection}; "
        f"source_digest={digest(canonical(tagged([])))}; "
        f"restored_digest={digest(canonical(tagged(catalog[collection])))}"
    ]
    assert "PRIVATE_CATALOG_VALUE" not in "\n".join(notes)


def test_diagnostics_preserve_catalog_array_order_null_and_explicit_acl_distinctions() -> None:
    source = snapshot()
    source.catalog["tables"] = [{"acl": None}, {"acl": "{HARNESS_OWNER=arwdDxtm/HARNESS_OWNER}"}]
    catalog = copy.deepcopy(source.catalog)
    catalog["tables"].reverse()
    restored = replace(
        source,
        catalog=catalog,
        summary=source.summary.model_copy(update={"catalog_digest": "a" * 64}),
    )
    notes = mismatch_notes(source, restored)
    assert any("collection=tables;" in note for note in notes)
    catalog["tables"] = [{"acl": None}, {"acl": None}]
    assert any("collection=tables;" in note for note in mismatch_notes(source, restored))


def test_all_mismatches_are_bounded_and_no_private_names_values_or_payloads_escape() -> None:
    secrets = (
        "PRIVATE_DATABASE_NAME",
        "PRIVATE_OWNERSHIP_TOKEN",
        "postgresql://private_user:private_password@private_host/private_db",
        "PRIVATE_RAW_PAYLOAD",
        "PRIVATE_CANONICAL_BYTEA",
    )
    source = snapshot()
    source.rows["market_data.raw_artifacts"] = [{"raw": secrets[3], "bytea": secrets[4].encode()}]
    for name in CATALOG:
        source.catalog[name] = [{"definition": value} for value in secrets]
    tables = tuple(
        t.model_copy(update={"row_count": 1, "sha256": "a" * 64}) for t in source.summary.tables
    )
    restored = replace(
        snapshot(),
        summary=source.summary.model_copy(
            update={"tables": tables, "domain_digest": "a" * 64, "catalog_digest": "b" * 64}
        ),
    )
    # Unrecognized keys must never become diagnostic labels, even in a forged snapshot.
    source.catalog[secrets[0]] = [{"token": secrets[1]}]
    notes = mismatch_notes(source, restored)
    assert len(notes) == 4 + len(TABLES) + len(CATALOG)
    assert not any("INCOMPLETE" in note for note in notes)
    rendered = "\n".join(notes) + repr(source) + repr(restored)
    for secret in secrets:
        assert secret not in rendered and secret.encode().hex() not in rendered


@pytest.mark.parametrize(
    "limit,value",
    [
        ("MAX_AUTHORITY_DIAGNOSTIC_NOTES", 5),
        ("MAX_AUTHORITY_DIAGNOSTIC_BYTES", 200),
        ("MAX_AUTHORITY_DIAGNOSTIC_NOTE_BYTES", 64),
    ],
)
def test_note_count_and_byte_limits_truncate_without_changing_failure(
    monkeypatch, limit, value
) -> None:
    source = snapshot()
    tables = tuple(t.model_copy(update={"row_count": 1}) for t in source.summary.tables)
    restored = replace(source, summary=source.summary.model_copy(update={"tables": tables}))
    monkeypatch.setattr(inventory, limit, value)
    notes = mismatch_notes(source, restored)
    assert notes[-1] == "AUTHORITY_DIAGNOSTIC_INCOMPLETE=true"


def test_invalid_diagnostic_input_keeps_authority_error_and_does_not_render_values() -> None:
    source = snapshot()
    restored = replace(
        source, summary=source.summary.model_copy(update={"catalog_digest": "a" * 64})
    )
    source.catalog["schemas"] = [{"private": object()}]
    notes = mismatch_notes(source, restored)
    assert notes[-1] == "AUTHORITY_DIAGNOSTIC_INCOMPLETE=true"


def test_forged_table_names_and_counts_cannot_expand_or_inject_notes() -> None:
    source = snapshot()
    tables = list(source.summary.tables)
    tables[0] = tables[0].model_copy(update={"table": "PRIVATE_NAME\nFORGED_NOTE=true"})
    tables[1] = tables[1].model_copy(update={"row_count": MAX_ROWS + 1})
    restored = replace(source, summary=source.summary.model_copy(update={"tables": tuple(tables)}))
    notes = mismatch_notes(source, restored)
    assert "restored_row_count=MISSING" in notes[4]
    assert "restored_row_count=OUT_OF_BOUND" in notes[5]
    assert "PRIVATE_NAME" not in "\n".join(notes) and "FORGED_NOTE" not in "\n".join(notes)


def test_restore_mismatch_emits_notes_and_prevents_success_verification(monkeypatch) -> None:
    source = snapshot()
    restored = replace(
        source, summary=source.summary.model_copy(update={"operations_digest": "a" * 64})
    )
    backup = Mock(before=source)
    backup.manifest.external_members = ()
    harness, target, objects = Mock(), Mock(), Mock()
    objects.inventory.return_value = ()
    monkeypatch.setattr(backups, "verify_backup", Mock(return_value=b"PGDMP"))
    monkeypatch.setattr(backups, "verify_archive_toc", Mock())
    monkeypatch.setattr(backups, "TemporaryLocalArtifactStore", Mock())
    monkeypatch.setattr(backups, "capture", Mock(return_value=restored))
    external = Mock(side_effect=AssertionError("No success path after authority mismatch"))
    monkeypatch.setattr(backups, "external_inventory", external)
    with pytest.raises(DrillError, match="(?m)^AUTHORITY_MISMATCH$") as caught:
        backups.restore_backup(harness, backup, target, objects)
    assert "AUTHORITY_OPERATIONS_DIGEST_MATCH=false" in caught.value.__notes__
    external.assert_not_called()
    harness.validate.assert_not_called()


def catalog_row(collection: str, name: str) -> dict:
    row = {"nspname": name, "owner": "HARNESS_OWNER", "acl": None}
    if collection == "tables":
        schema, table = name.split(".")
        row.update(
            nspname=schema,
            relname=table,
            relkind="r",
            relrowsecurity=True,
            relforcerowsecurity=False,
            reloptions=None,
        )
    return row


def catalog_pair(collection: str, name: str, change: dict) -> tuple[Snapshot, Snapshot]:
    source = snapshot()
    source.catalog[collection] = [catalog_row(collection, name)]
    catalog = copy.deepcopy(source.catalog)
    catalog[collection][0].update(change)
    restored = replace(
        source,
        catalog=catalog,
        summary=source.summary.model_copy(
            update={"catalog_digest": digest(canonical(tagged(catalog)))}
        ),
    )
    return source, restored


@pytest.mark.parametrize("name", ["market_data", "operations", "public"])
def test_schema_acl_field_note_uses_fixed_identity_and_null_shapes_only(name) -> None:
    source, restored = catalog_pair(
        "schemas", name, {"acl": "{PRIVATE_GRANTEE=UC/PRIVATE_GRANTOR}"}
    )
    notes = mismatch_notes(source, restored)
    assert notes[4].startswith("AUTHORITY_CATALOG_MISMATCH collection=schemas;")
    assert notes[5:] == [
        f"AUTHORITY_CATALOG_ROW_MISMATCH collection=schemas; object={name}; fields=acl; "
        "acl_source_null=true; acl_restored_null=false"
    ]
    assert "PRIVATE_GRANTEE" not in "\n".join(notes) and "PRIVATE_GRANTOR" not in "\n".join(notes)


@pytest.mark.parametrize(
    "name", ["market_data.raw_artifacts", "operations.worker_audit", "public.alembic_version"]
)
def test_table_acl_field_note_uses_fixed_table_identity(name) -> None:
    source, restored = catalog_pair("tables", name, {"acl": "PRIVATE_ACL_VALUE"})
    notes = mismatch_notes(source, restored)
    assert notes[5:] == [
        f"AUTHORITY_CATALOG_ROW_MISMATCH collection=tables; object={name}; fields=acl; "
        "acl_source_null=true; acl_restored_null=false"
    ]
    assert "PRIVATE_ACL_VALUE" not in "\n".join(notes)


@pytest.mark.parametrize("collection,name", [("schemas", "market_data"), ("tables", TABLES[0])])
def test_catalog_owner_mismatch_emits_boolean_without_owner_value(collection, name) -> None:
    source, restored = catalog_pair(collection, name, {"owner": "PRIVATE_OWNER\nFORGED=true"})
    notes = mismatch_notes(source, restored)
    assert notes[5:] == [
        f"AUTHORITY_CATALOG_ROW_MISMATCH collection={collection}; object={name}; "
        "fields=owner; owner_match=false"
    ]
    assert "PRIVATE_OWNER" not in "\n".join(notes) and "FORGED" not in "\n".join(notes)


@pytest.mark.parametrize(
    "collection,name,default_acl",
    [
        ("schemas", "market_data", "{HARNESS_OWNER=UC/HARNESS_OWNER}"),
        ("tables", "public.alembic_version", "{HARNESS_OWNER=arwdDxtm/HARNESS_OWNER}"),
    ],
)
def test_canonical_nonnull_acl_difference_keeps_digest_failure_and_safe_notes(
    collection, name, default_acl
) -> None:
    # These are already-captured ACLs. PostgreSQL alone resolves NULL defaults;
    # diagnostics must neither reinterpret them nor reveal explicit ACL values.
    changed_acl = default_acl[:-1] + ",PRIVATE_GRANTEE=r*/PRIVATE_GRANTOR}"
    source, restored = catalog_pair(collection, name, {"acl": changed_acl})
    source.catalog[collection][0]["acl"] = default_acl
    source = replace(
        source,
        summary=source.summary.model_copy(
            update={"catalog_digest": digest(canonical(tagged(source.catalog)))}
        ),
    )
    assert source.summary.catalog_digest != restored.summary.catalog_digest
    notes = mismatch_notes(source, restored)
    assert "AUTHORITY_CATALOG_DIGEST_MATCH=false" in notes
    assert notes[5:] == [
        f"AUTHORITY_CATALOG_ROW_MISMATCH collection={collection}; object={name}; fields=acl; "
        "acl_source_null=false; acl_restored_null=false"
    ]
    rendered = "\n".join(notes)
    assert default_acl not in rendered and changed_acl not in rendered
    assert "PRIVATE_" not in rendered


@pytest.mark.parametrize("reverse", [False, True])
def test_reloptions_mismatch_emits_only_null_shapes(reverse) -> None:
    source, restored = catalog_pair(
        "tables", TABLES[0], {"reloptions": ["PRIVATE_RELOPTION_VALUE"]}
    )
    if reverse:
        source, restored = restored, source
    notes = mismatch_notes(source, restored)
    assert notes[5:] == [
        f"AUTHORITY_CATALOG_ROW_MISMATCH collection=tables; object={TABLES[0]}; "
        f"fields=reloptions; reloptions_source_null={str(not reverse).lower()}; "
        f"reloptions_restored_null={str(reverse).lower()}"
    ]
    assert "PRIVATE_RELOPTION_VALUE" not in "\n".join(notes)


def test_multiple_fields_are_sorted_and_long_shape_notes_split_within_bound() -> None:
    name = max(TABLES, key=len)
    change = {
        "relrowsecurity": False,
        "reloptions": ["PRIVATE_OPTION"],
        "relkind": "PRIVATE_KIND",
        "relforcerowsecurity": True,
        "owner": "PRIVATE_OWNER",
        "acl": "PRIVATE_ACL",
    }
    source, restored = catalog_pair("tables", name, change)
    original = copy.deepcopy((source.catalog, restored.catalog))
    notes = mismatch_notes(source, restored)
    assert notes[5].startswith(
        f"AUTHORITY_CATALOG_ROW_MISMATCH collection=tables; object={name}; "
        "fields=acl,owner,relforcerowsecurity,relkind,reloptions,relrowsecurity;"
    )
    assert any(n.startswith("AUTHORITY_CATALOG_ROW_SHAPE ") for n in notes)
    for expected in (
        "owner_match=false",
        "acl_source_null=true; acl_restored_null=false",
        "reloptions_source_null=true; reloptions_restored_null=false",
    ):
        assert any(expected in n for n in notes)
    assert "PRIVATE_" not in "\n".join(notes)
    assert not any("INCOMPLETE" in n for n in notes)
    assert (source.catalog, restored.catalog) == original
    restored.catalog["tables"][0] = dict(reversed(list(restored.catalog["tables"][0].items())))
    assert mismatch_notes(source, restored) == notes


def test_arbitrary_row_identity_and_key_cannot_inject_diagnostic_labels() -> None:
    source, restored = catalog_pair(
        "tables", TABLES[0], {"PRIVATE_KEY\nFORGED=true": "PRIVATE_VALUE"}
    )
    restored.catalog["schemas"] = [{"nspname": "PRIVATE_SCHEMA\nFORGED=true", "acl": "PRIVATE_ACL"}]
    restored.catalog["tables"].extend(
        [
            {
                "nspname": "market_data",
                "relname": "PRIVATE_TABLE\nFORGED=true",
                "owner": "PRIVATE_ROLE",
            },
            {"nspname": "PRIVATE_SCHEMA", "relname": "raw_artifacts", "acl": "PRIVATE_ACL"},
        ]
    )
    notes = mismatch_notes(source, restored)
    assert len(notes) == 6  # Four flags plus two collection digests; no known field changed.
    assert not any("AUTHORITY_CATALOG_ROW_" in n for n in notes)
    assert "PRIVATE_" not in "\n".join(notes) and "FORGED" not in "\n".join(notes)


@pytest.mark.parametrize("shape", ["missing", "duplicate", "malformed", "oversized"])
def test_ambiguous_catalog_rows_keep_digest_failure_without_guessing_identity(shape) -> None:
    source, restored = catalog_pair("tables", TABLES[0], {"acl": "PRIVATE_ACL"})
    rows = restored.catalog["tables"]
    if shape == "missing":
        rows.clear()
    elif shape == "duplicate":
        rows.append(dict(rows[0]))
    elif shape == "malformed":
        restored.catalog["tables"] = {"PRIVATE_KEY": "PRIVATE_VALUE"}
    else:
        restored.catalog["tables"] = rows * (MAX_ROWS + 1)
    notes = mismatch_notes(source, restored)
    assert len(notes) == 5 and notes[4].startswith("AUTHORITY_CATALOG_MISMATCH collection=tables;")
    assert "PRIVATE_" not in "\n".join(notes)


def test_field_comparison_keeps_type_tags_and_acl_representation() -> None:
    source, restored = catalog_pair("tables", TABLES[0], {"relrowsecurity": 1})
    assert mismatch_notes(source, restored)[5].endswith("fields=relrowsecurity")
    source, restored = catalog_pair(
        "schemas", "market_data", {"acl": "{HARNESS_OWNER=UC/HARNESS_OWNER}"}
    )
    assert (
        "fields=acl; acl_source_null=true; acl_restored_null=false"
        in mismatch_notes(source, restored)[5]
    )
    source.catalog["schemas"][0]["acl"] = "{PRIVATE_A=U/PRIVATE_B,PRIVATE_C=U/PRIVATE_B}"
    restored.catalog["schemas"][0]["acl"] = "{PRIVATE_C=U/PRIVATE_B,PRIVATE_A=U/PRIVATE_B}"
    note = mismatch_notes(source, restored)[5]
    assert note.endswith("fields=acl; acl_source_null=false; acl_restored_null=false")
    assert "PRIVATE_" not in note


@pytest.mark.parametrize("many_fields", [False, True])
def test_all_allowed_objects_retain_collection_notes_and_existing_output_bounds(
    many_fields,
) -> None:
    source = snapshot()
    for collection, names in (
        ("schemas", ("market_data", "operations", "public")),
        ("tables", TABLES),
    ):
        source.catalog[collection] = [catalog_row(collection, name) for name in names]
    catalog = copy.deepcopy(source.catalog)
    for collection in ("schemas", "tables"):
        for row in catalog[collection]:
            row["acl"] = "PRIVATE_ACL"
            if many_fields:
                row["owner"] = "PRIVATE_OWNER"
                if collection == "tables":
                    row.update(
                        relkind="PRIVATE_KIND",
                        relrowsecurity=False,
                        relforcerowsecurity=True,
                        reloptions=["PRIVATE_OPTION"],
                    )
    restored = replace(
        source,
        catalog=catalog,
        summary=source.summary.model_copy(update={"catalog_digest": "a" * 64}),
    )
    notes = mismatch_notes(source, restored)
    assert notes[4].startswith("AUTHORITY_CATALOG_MISMATCH collection=schemas;")
    assert notes[5].startswith("AUTHORITY_CATALOG_MISMATCH collection=tables;")
    if many_fields:
        assert len(notes) == 64 and notes[-1] == "AUTHORITY_DIAGNOSTIC_INCOMPLETE=true"
    else:
        assert len(notes) == 48  # Both collections, all 3 schemas and all 39 tables fit.
        assert not any("INCOMPLETE" in n for n in notes)
    assert "PRIVATE_" not in "\n".join(notes)
