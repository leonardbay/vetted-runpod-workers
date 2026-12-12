from src.models import (
    FORBIDDEN_WEIGHT_PATHS,
    assert_specs_skip_unused,
    download_specs,
    hunyuan_spec,
    siglip_spec,
    snapshot_kwargs_for_tests,
    transformer_spec,
)
from src.paths import (
    F1_TRANSFORMER_ID,
    F1_TRANSFORMER_REVISION,
    HUNYUAN_ID,
    HUNYUAN_REVISION,
    ORIGINAL_TRANSFORMER_ID,
    SIGLIP_ID,
    SIGLIP_REVISION,
    VARIANT_F1,
    VARIANT_ORIGINAL,
)


def test_f1_and_original_use_different_transformer_repos():
    f1 = transformer_spec(VARIANT_F1)
    orig = transformer_spec(VARIANT_ORIGINAL)
    assert f1.repo_id == F1_TRANSFORMER_ID
    assert f1.revision == F1_TRANSFORMER_REVISION
    assert f1.dtype == "bfloat16"
    assert orig.repo_id == ORIGINAL_TRANSFORMER_ID
    assert orig.dtype == "bfloat16"
    assert f1.repo_id != orig.repo_id


def test_specs_skip_unused_hunyuan_transformer_and_flux_embedder():
    specs = download_specs(VARIANT_F1)
    assert_specs_skip_unused(specs)
    by_name = {s.name: s for s in specs}
    hunyuan = by_name["hunyuan_components"]
    siglip = by_name["siglip"]
    assert hunyuan.repo_id == HUNYUAN_ID
    assert hunyuan.revision == HUNYUAN_REVISION
    allowed = hunyuan.allow_patterns or ()
    assert any(p.startswith("text_encoder") for p in allowed)
    assert any(p.startswith("vae") for p in allowed)
    assert not any(p.split("/")[0] == "transformer" for p in allowed)
    assert any(p.startswith("transformer") for p in (hunyuan.ignore_patterns or ()))
    assert siglip.repo_id == SIGLIP_ID
    assert siglip.revision == SIGLIP_REVISION
    sig_allowed = siglip.allow_patterns or ()
    assert "feature_extractor/*" in sig_allowed
    assert "image_encoder/*" in sig_allowed
    assert not any(p.split("/")[0] == "image_embedder" for p in sig_allowed)
    assert any("image_embedder" in p for p in (siglip.ignore_patterns or ()))


def test_snapshot_kwargs_never_request_forbidden_paths():
    for variant in (VARIANT_F1, VARIANT_ORIGINAL):
        for kw in snapshot_kwargs_for_tests(variant):
            blob = " ".join(str(v) for v in kw.values())
            allow = kw.get("allow_patterns") or []
            ignore = kw.get("ignore_patterns") or []
            repo = kw["repo_id"]
            if "HunyuanVideo" in repo:
                assert not any(p.startswith("transformer") for p in allow)
                assert any(p.startswith("transformer") for p in ignore)
            if "flux_redux" in repo:
                assert not any("image_embedder" in p for p in allow)
                assert any("image_embedder" in p for p in ignore)
            # The kwargs themselves must not list the unused folders as allow hits.
            for bad in FORBIDDEN_WEIGHT_PATHS:
                if allow:
                    assert bad not in allow and bad.rstrip("/") not in {p.split("/")[0] for p in allow}


def test_helper_constructors_match_pins():
    assert hunyuan_spec().allow_patterns
    assert siglip_spec().ignore_patterns
