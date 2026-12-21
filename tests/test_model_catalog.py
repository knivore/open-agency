from app.services.models import CURATED_MODEL_OPTIONS


def test_gpt_5_6_family_is_available_for_openai_and_codex() -> None:
    expected = {"gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"}

    for provider in ("openai", "openai_codex"):
        available = {option["id"] for option in CURATED_MODEL_OPTIONS[provider]}
        assert expected.issubset(available)
