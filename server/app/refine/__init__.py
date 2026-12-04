"""Refinement of dictated text, selected by APP_REFINE_LEVEL."""

from ..config import Settings
from .base import NoRefiner, Refinement, Refiner

__all__ = ["NoRefiner", "Refinement", "Refiner", "create_refiner"]

LEVELS = ("off", "light", "smart")


def create_refiner(settings: Settings) -> Refiner:
    level = settings.refine_level
    if level == "off":
        return NoRefiner()
    if level not in LEVELS:
        raise ValueError(f"Unknown APP_REFINE_LEVEL '{level}'. Known: {', '.join(LEVELS)}")
    # Imported here so a server without refinement does not need the libraries.
    from .light import LightRefiner, S1Refiner
    from .llm import OllamaModel
    from .rules import Dictionary
    from .s1mini import STYLINGS, S1Mini, is_s1_mini

    url, limit = settings.ollama_url, settings.refine_timeout_s
    dictionary = Dictionary.load(settings.refine_dictionary)
    if level == "smart":
        from .smart import SmartRefiner

        # The "light" level, with the same settings, is the fallback.
        light = create_refiner(settings.model_copy(update={"refine_level": "light"}))
        smart_limit = settings.refine_smart_timeout_s
        models: dict[str, OllamaModel] = {}

        def model(name: str) -> OllamaModel:
            name = name or settings.refine_smart_model
            return models.setdefault(name, OllamaModel(name, url, smart_limit))

        return SmartRefiner(
            model(""), light, dictionary, smart_limit,
            reviewer=model(settings.refine_review_model) if settings.refine_review else None)
    if is_s1_mini(settings.refine_model):
        styling = settings.refine_s1_styling
        if styling not in STYLINGS:
            raise ValueError(
                f"Unknown APP_REFINE_S1_STYLING '{styling}'. Known: {', '.join(STYLINGS)}")
        return S1Refiner(S1Mini(url, limit, styling), dictionary, limit)
    return LightRefiner(OllamaModel(settings.refine_model, url, limit), dictionary, limit)
