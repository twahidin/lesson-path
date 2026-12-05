"""Step types. `REGISTRY` is the one place a type is defined: add a module here and the
lesson editor, validation and dashboard summaries all pick it up."""

from app.modules.base import LessonContext, Module
from app.modules.slides import SlidesModule

REGISTRY: dict[str, Module] = {m.type: m for m in (SlidesModule(),)}


def get(type: str) -> Module:  # noqa: A002 - the step's own field name
    try:
        return REGISTRY[type]
    except KeyError:
        raise ValueError("Unknown step type") from None


__all__ = ["LessonContext", "Module", "REGISTRY", "get"]
