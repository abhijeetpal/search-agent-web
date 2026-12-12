"""LLM package — exports."""

from src.llm.client import GenerationResult, LLMClient

__all__ = [
    "LLMClient",
    "GenerationResult",
]
