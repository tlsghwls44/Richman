"""Bounded systemd SHOW fixtures; these never claim actual Linux acceptance."""

from dataclasses import replace
from pathlib import Path, PurePosixPath
from unittest.mock import Mock

import pytest

import core.managed_runtime.ownership as ownership
from core.managed_runtime.contracts import (
    Code,
    ManagedError,
    PolicyPredicate,
    PolicyRole,
    PolicyStage,
    digest,
    require,
)
from core.managed_runtime.ownership import OwnedPath, OwnedUnit, SystemdHarness
from core.managed_runtime.systemd import directives, render
from tests.managed_runtime_support import ROOT, profile


@pytest.mark.parametrize("role", ["worker", "observer", "timer"])
def test_identity_is_independent_and_service_dynamic_fields_share_policy_query(monkeypatch, role):
    p = profile("worker" if role == "worker" else "observer")
    h = SystemdHarness(p.run_id, "123")
    name = p.unit_name.replace(".service", ".timer") if role == "timer" else p.unit_name
    execute = Mock(return_value=b"")
    monkeypatch.setattr(ownership, "command", execute)
    h.show_name(name, role=role)
    identity = execute.call_args.args[0][3].removeprefix("--property=").split(",")
    assert set(identity) == {
        "Id",
        "Names",
        "LoadState",
        "FragmentPath",
        "DropInPaths",
        "ActiveState",
        "SubState",
    }
    h.show_name(name, role=role, policy=True)
    policy = execute.call_args.args[0][3].removeprefix("--property=").split(",")
    assert set(policy) & set(identity) == (
        set() if role == "timer" else {"ActiveState", "SubState"}
    )
    assert "TimersMonotonic" not in policy
    if role == "timer":
        assert set(policy) == {"Triggers", "Persistent", "RandomizedDelayUSec", "AccuracyUSec"}
    else:
        assert {"ExecStart", "ExecStartPre", "ProtectSystem", "SocketBindDeny"} <= set(policy)
        assert not set(policy) & set(ownership.TIMER_PROPERTIES)
        assert ("RestartPreventExitStatus" in policy) == (role == "worker")
        assert ("RemainAfterExit" in policy) == (role == "observer")


@pytest.mark.parametrize(
    "raw,predicate",
    [
        (b"Persistent\n", PolicyPredicate.SHOW_MISSING_SEPARATOR),
        (b"PRIVATE_KEY=PRIVATE_VALUE\n", PolicyPredicate.SHOW_UNKNOWN_PROPERTY),
        (b"User=root\n", PolicyPredicate.SHOW_UNKNOWN_PROPERTY),
        (b"Persistent=no\nPersistent=no\n", PolicyPredicate.SHOW_DUPLICATE_PROPERTY),
        (b"Triggers=owned\nTriggers=foreign\n", PolicyPredicate.SHOW_DUPLICATE_PROPERTY),
        (
            b"RandomizedDelayUSec=0\nRandomizedDelayUSec=1s\n",
            PolicyPredicate.SHOW_DUPLICATE_PROPERTY,
        ),
    ],
)
def test_timer_show_rejects_malformed_unknown_and_duplicate_fields(
    monkeypatch, capsys, raw, predicate
):
    p = profile()
    h = SystemdHarness(p.run_id, "123")
    monkeypatch.setattr(ownership, "command", lambda *_: raw)
    with pytest.raises(ManagedError) as rejected:
        h.show_name(p.unit_name.replace(".service", ".timer"), role="timer", policy=True)
    detail = rejected.value.policy_attribution
    assert (detail.role, detail.stage, detail.predicate) == (
        PolicyRole.TIMER,
        PolicyStage.SHOW,
        predicate,
    )
    assert str(rejected.value) == Code.POLICY.value
    assert "PRIVATE" not in detail.model_dump_json()
    assert capsys.readouterr() == ("", "")


@pytest.fixture
def owned_timer_show(tmp_path, monkeypatch):
    p = profile()
    h = SystemdHarness(p.run_id, "123")
    h.prefix = p.unit_name.removesuffix("-observer.service")
    h.root = PurePosixPath(p.root)
    monkeypatch.setattr(h, "owner", lambda: None)
    monkeypatch.setattr(h, "validate_account", lambda: None)
    content = render(p, timer=True)
    backing = tmp_path / "owned.timer"
    backing.write_bytes(content.encode())
    backing_cap = h.remember(backing)
    fragment = OwnedPath(
        h.pid,
        Path("/run/systemd/system") / p.unit_name.replace(".service", ".timer"),
        backing_cap.device,
        backing_cap.inode,
    )
    unit = OwnedUnit(
        h.pid, fragment.path.name, "timer", p, fragment, digest(content.encode()), content
    )
    h.units[unit.name] = unit
    real_validate_path = h.validate_path

    def validate_backing(cap):
        require(cap is fragment, Code.OWNERSHIP)
        real_validate_path(backing_cap)

    monkeypatch.setattr(h, "validate_path", validate_backing)

    def read_fragment(path, **_):
        assert path == fragment.path
        return backing.read_bytes()

    monkeypatch.setattr(ownership, "read_checked", read_fragment)
    real_unlink = Path.unlink

    def unlink_fragment(path, *args, **kwargs):
        return real_unlink(backing if path == fragment.path else path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink_fragment)
    values = {
        "Id": unit.name,
        "Names": unit.name,
        "LoadState": "loaded",
        "FragmentPath": str(fragment.path),
        "DropInPaths": "",
        "ActiveState": "inactive",
        "SubState": "dead",
        "Triggers": p.unit_name,
        "Persistent": "no",
        "RandomizedDelayUSec": "0",
        "AccuracyUSec": "100ms",
    }
    queries, actions = [], []
    corruption = {"policy": b""}

    def execute(argv, **_):
        if argv[:2] == ["systemctl", "show"]:
            assert argv[2] == unit.name
            selected = tuple(argv[3].removeprefix("--property=").split(","))
            queries.append(selected)
            if not backing.exists():
                return b"LoadState=not-found\n"
            output = b"".join(
                f"{key}={values[key]}\n".encode() for key in selected if key in values
            )
            if "TimersMonotonic" in selected:
                # v255.4 systemctl-show.c emits one line for each a(stt) entry.
                output += (
                    b"TimersMonotonic={ OnUnitInactiveUSec=5s ; next_elapse=0 }\n"
                    b"TimersMonotonic={ OnActiveUSec=0 ; next_elapse=0 }\n"
                )
            if "Persistent" in selected:
                output += corruption["policy"]
            return output
        actions.append(tuple(argv))
        return b""

    monkeypatch.setattr(ownership, "command", execute)
    monkeypatch.setattr(h, "empty_cgroup", Mock())
    return h, unit, backing, values, queries, actions, corruption


def test_v255_timer_array_reproduces_old_query_failure_and_new_query_passes(
    owned_timer_show, monkeypatch
):
    h, unit, _, _, queries, _, _ = owned_timer_show
    settings = directives(unit.content, "Timer")
    assert settings["OnActiveSec"] == "0" and settings["OnUnitInactiveSec"] == "5s"
    with monkeypatch.context() as old:
        old.setitem(
            ownership.POLICY_PROPERTIES, "timer", (*ownership.TIMER_PROPERTIES, "TimersMonotonic")
        )
        with pytest.raises(ManagedError) as rejected:
            h.validate(unit)
        assert (
            rejected.value.policy_attribution.predicate == PolicyPredicate.SHOW_DUPLICATE_PROPERTY
        )
        assert not unit.verified
    h.validate(unit)
    assert unit.verified
    assert queries[-2:] == [ownership.IDENTITY_PROPERTIES, ownership.TIMER_PROPERTIES]


@pytest.mark.parametrize("field", ["Triggers", "Persistent", "RandomizedDelayUSec"])
@pytest.mark.parametrize("invalid", [None, "wrong"])
def test_required_timer_policy_still_fails_closed(owned_timer_show, field, invalid):
    h, unit, _, values, _, _, _ = owned_timer_show
    h.validate(unit)
    if invalid is None:
        del values[field]
    else:
        values[field] = invalid
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        h.validate(unit)
    assert not unit.verified


@pytest.mark.parametrize(
    "corruption", [b"Persistent=no\n", b"PRIVATE_KEY=PRIVATE_VALUE\n", b"bad-line\n"]
)
def test_policy_show_rejection_does_not_block_exact_owned_cleanup(owned_timer_show, corruption):
    h, unit, backing, _, queries, actions, injected = owned_timer_show
    injected["policy"] = corruption
    with pytest.raises(ManagedError, match=Code.POLICY.value):
        h.validate(unit)
    before_cleanup = len(queries)
    h.stop_all()
    unit.empty_verified = True  # The fixture's empty_cgroup stub stands in for this witness.
    h.remove()
    assert all(q == ownership.IDENTITY_PROPERTIES for q in queries[before_cleanup:])
    assert actions == [("systemctl", "stop", unit.name), ("systemctl", "daemon-reload")]
    assert not backing.exists() and not unit.verified


@pytest.mark.parametrize("field", ["Id", "Names", "LoadState", "FragmentPath", "DropInPaths"])
@pytest.mark.parametrize("operation", ["stop_all", "remove"])
def test_foreign_loaded_identity_blocks_cleanup_before_mutation(owned_timer_show, field, operation):
    h, _, backing, values, _, actions, _ = owned_timer_show
    values[field] = "foreign"
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        getattr(h, operation)()
    assert backing.exists() and actions == []


@pytest.mark.parametrize(
    "mutation", ["copied_unit", "copied_fragment", "replaced_inode", "changed_bytes"]
)
def test_unowned_or_replaced_fragment_blocks_cleanup(owned_timer_show, mutation):
    h, unit, backing, _, _, actions, _ = owned_timer_show
    if mutation == "copied_unit":
        h.units[unit.name] = replace(unit)
        with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
            h.validate_identity(unit)
        return
    if mutation == "copied_fragment":
        unit.fragment = replace(unit.fragment)
    elif mutation == "replaced_inode":
        backing.rename(backing.with_suffix(".old"))
        backing.write_bytes(unit.content.encode())
    else:
        backing.write_bytes(b"foreign")
    with pytest.raises(ManagedError, match=Code.OWNERSHIP.value):
        h.stop_all()
    assert backing.exists() and actions == []


def test_independent_observer_fixture_remains_required_before_long_acceptance():
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()
    marker = "Required independent Linux Guard gates A B C"
    assert workflow.index(marker) < workflow.index("Required actual systemd managed runtime")
    fixture = workflow.split(marker, 1)[1].split("- name:", 1)[0]
    assert "--observer-policy-fixture-only" in fixture
    assert "--expected-source-sha" in fixture and "--expected-bundle-digest" in fixture
    assert "continue-on-error" not in fixture and "if:" not in fixture
