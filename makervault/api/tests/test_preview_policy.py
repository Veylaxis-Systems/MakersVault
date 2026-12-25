import pytest

from preview_policy import (
    automatic_preview_disposition,
    card_preview_state,
    preview_policy_payload,
    validate_preview_state,
)


def test_automatic_policy_is_separate_from_upload_limit() -> None:
    policy = preview_policy_payload()
    assert automatic_preview_disposition("small.stl", policy["automatic_max_bytes"])[0] == "pending"
    assert automatic_preview_disposition("large.stl", policy["automatic_max_bytes"] + 1) == (
        "skipped_policy",
        "file_too_large",
    )
    assert policy["automatic_step_enabled"] is True
    assert automatic_preview_disposition("assembly.step", 1024) == ("pending", None)
    assert automatic_preview_disposition("laser-project.lbrn2", 1024) == ("pending", None)
    assert automatic_preview_disposition("large.stl", policy["automatic_max_bytes"] + 1, True) == (
        "ready",
        None,
    )


@pytest.mark.parametrize("ext", [
    "STEP", "stp", "gtl", "gbl", "gbs", "gts", "gto", "gbo", "g1", "g32",
    "gtp", "gbp", "gm1", "gko", "gbr", "GBRJOB", "drl", "xln", "kicad_mod",
    "kicad_sym", "kicad_pro", "kicad_prl", "kicad_sch", "kicad_pcb",
])
def test_card_format_upgrade_uses_existing_limits_and_preserves_failures(ext):
    from models import Asset
    asset = Asset(filename=f"design.{ext}", size=500, mime="application/octet-stream",
                  preview_status="skipped_policy", preview_reason=(
                      "step_manual_only" if ext.lower() in {"step", "stp"} else "unsupported_type"))
    assert automatic_preview_disposition(asset.filename, asset.size) == ("pending", None)
    assert card_preview_state(asset, False) == ("pending", None)
    assert card_preview_state(asset, True) == ("ready", None)
    assert asset.preview_status == "skipped_policy"  # no startup or listing writes
    asset.size = preview_policy_payload()["automatic_max_bytes"] + 1
    assert card_preview_state(asset, False) == ("skipped_policy", "file_too_large")
    asset.preview_status, asset.preview_reason = "failed", "timeout"
    assert card_preview_state(asset, False) == ("failed", "timeout")
    assert automatic_preview_disposition("unrelated.txt", 100) == ("skipped_policy", "unsupported_type")


def test_preview_state_validation_requires_safe_reason_codes() -> None:
    assert validate_preview_state("failed", "malformed_stl") == ("failed", "malformed_stl")
    assert validate_preview_state("pending", "timeout") == ("pending", None)
    with pytest.raises(ValueError, match="requires a reason"):
        validate_preview_state("failed", None)
    with pytest.raises(ValueError, match="Unknown preview reason"):
        validate_preview_state("failed", "raw parser stack")


@pytest.mark.parametrize("reason", [
    "file_too_large", "too_many_triangles", "archive_entries", "archive_expanded", "memory_budget",
])
def test_second_pass_outcomes_are_distinct_and_stable(reason):
    from models import Asset

    outcome = f"deferred_{reason}"
    state = validate_preview_state("skipped_policy", outcome)
    asset = Asset(filename="assembly.3mf", size=500, mime="model/3mf",
                  preview_status=state[0], preview_reason=state[1])
    assert card_preview_state(asset, False) == ("skipped_policy", outcome)
    assert card_preview_state(asset, True) == ("ready", None)
    with pytest.raises(ValueError, match="Unknown preview reason"):
        validate_preview_state("skipped_policy", "deferred_malformed_3mf")


def test_deferred_previews_follow_operator_setting(monkeypatch):
    import preview_policy
    from schemas import PreviewPolicyOut

    for enabled in (True, False):
        monkeypatch.setattr(preview_policy, "PREVIEW_DEFERRED_MODELS", enabled)
        policy = PreviewPolicyOut(**preview_policy_payload())
        assert policy.deferred_model_previews is enabled
        assert policy.active_jobs == 1
