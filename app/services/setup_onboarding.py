"""Backend-owned onboarding helpers for the local-first setup flow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.domain import ModelProfileDefinition, ModelProviderDefinition, ModelProviderType, ProviderEndpointDefinition
from app.services.main_agent_setup.prompt_doc import extract_prompt_from_doc
from app.services.main_agent_setup import DEFAULT_MAIN_AGENT_NAME, MainAgentSetupConfig, MainAgentSetupService

if TYPE_CHECKING:
    from app.api.context import ApiContext


@dataclass(slots=True)
class RecommendedAgentSetupResult:
    coder_agent_id: str | None
    embedding_agent_id: str | None
    embedding_model_profile_id: str | None
    evaluation_agent_id: str | None


LOCAL_PROVIDER_IDS = {
    "openai": "setup-provider-openai",
    "ollama": "setup-provider-ollama",
}


@dataclass(slots=True)
class SetupOnboardingService:
    context: ApiContext

    async def ensure_model_profile(
            self,
            *,
            provider_key: str,
            model_name: str,
            api_key: str | None = None,
            base_url: str | None = None,
    ) -> ModelProfileDefinition:
        normalized_provider = provider_key.strip().lower()
        normalized_model = model_name.strip()
        if not normalized_provider:
            raise ValueError("Provider is required.")
        if not normalized_model:
            raise ValueError("Model name is required.")

        if normalized_provider == "openai":
            if not api_key or not api_key.strip():
                raise ValueError("OpenAI setup requires an API key.")
            provider = await self._upsert_provider(
                provider_id=LOCAL_PROVIDER_IDS["openai"],
                name="OpenAI",
                provider_type=ModelProviderType.OPENAI,
                base_url=base_url or "https://api.openai.com/v1",
                description="Created from the local setup flow.",
                config={},
            )
            profile = ModelProfileDefinition(
                id="setup-profile-openai",
                name="OpenAI Main",
                provider=provider.id,
                model=normalized_model,
                base_url=provider.endpoint.base_url if provider.endpoint else base_url,
                api_key_ref=api_key.strip(),
                temperature=0.2,
                max_tokens=400,
                supports_tools=True,
                supports_structured_output=True,
                supports_streaming=True,
            )
            return await self.context.model_profile_repo.save(profile)

        if normalized_provider == "ollama":
            provider = await self._upsert_provider(
                provider_id=LOCAL_PROVIDER_IDS["ollama"],
                name="Ollama",
                provider_type=ModelProviderType.OLLAMA,
                base_url=base_url or "http://localhost:11434",
                description="Created from the local setup flow.",
                config={},
            )
            profile = ModelProfileDefinition(
                id="setup-profile-ollama",
                name="Ollama Main",
                provider=provider.id,
                model=normalized_model,
                base_url=provider.endpoint.base_url if provider.endpoint else base_url,
                temperature=0.2,
                max_tokens=400,
                supports_tools=True,
                supports_structured_output=False,
                supports_streaming=True,
            )
            return await self.context.model_profile_repo.save(profile)

        raise ValueError(f"Unsupported setup provider '{provider_key}'.")

    async def ensure_main_agent(
            self,
            *,
            model_profile_id: str,
            agent_name: str = DEFAULT_MAIN_AGENT_NAME,
    ):
        service = MainAgentSetupService(self.context)
        existing = await service.get_active_main_agent_profile()
        if existing is not None:
            if existing.default_model_profile_id != model_profile_id:
                return await service.update_active_main_agent_profile(
                    default_model_profile_id=model_profile_id,
                )
            return existing

        # Chat and wake phrases read the profile name, while the agent directory reads the agent.
        name = agent_name.strip() or DEFAULT_MAIN_AGENT_NAME
        return await service.create_main_agent(
            MainAgentSetupConfig(
                agent_name=name,
                profile_name=name,
                agent_description="Default conversational orchestrator for this local install.",
                agent_instructions=extract_prompt_from_doc(),
                model_profile_id=model_profile_id,
                profile_id="main-agent-profile",
            )
        )

    async def ensure_recommended_agents(
            self,
            *,
            include_coder: bool = True,
            include_embedding: bool = True,
            include_evaluation: bool = True,
            configure_review: bool = True,
    ) -> RecommendedAgentSetupResult:
        # Reuse the canonical setup routines that already keep these agent
        # profiles aligned with the prompt docs. This lets browser and terminal
        # onboarding deprecate the old aggregate setup command without forking
        # another provisioning implementation.
        from scripts import setup as setup_script

        from app.llm.model_access import local
        from app.services import agent_improvements, review_models
        from app.services.improvement_rules import state
        from app.services.main_agent_graph import save_metadata

        ctx = self.context
        profile = await MainAgentSetupService(ctx).get_active_main_agent_profile()
        fresh = bool(profile and profile.metadata.get("supervised_setup_id"))
        primary = await ctx.model_profile_repo.get(profile.default_model_profile_id) if fresh else None
        local_main = primary and local(ctx.llm_provider_registry, primary)

        # Setup may be retried after a partial install. Never reset a renamed,
        # disabled or user-managed agent, or claim a similarly named main agent.
        primary_ids = {p.agent_id for p in await ctx.main_agent_profile_repo.list(include_deleted=True)}
        agents = [a for a in await ctx.agent_repo.list(include_deleted=True) if a.id not in primary_ids]

        def existing(role):
            if role in primary_ids:
                raise ValueError("A Main Agent already owns this supporting agent ID.")
            return next((a for a in agents if a.id == role or a.name.strip().lower() == role), None)

        coder = existing("coder") if include_coder else None
        if include_coder and not coder:
            coder = await setup_script.setup_coder_agent(
                context=ctx, model_profile_id=primary.id if local_main else None)
        embedding = existing("embedding") if include_embedding else None
        if include_embedding and not embedding:
            embedding = (await setup_script.setup_embedding_agent(context=ctx)).agent
        evaluation = existing("evaluation") if include_evaluation else None
        if include_evaluation and not evaluation:
            evaluation = (await setup_script.setup_evaluation_agent(context=ctx, local_only=bool(fresh))).agent

        # Use the graph's own validation and conditional save. A legacy installation
        # or an owner's existing manual policy must never acquire delegation on restart.
        if (configure_review and local_main and coder and evaluation and not state(profile)
                and coder.id == "coder" and evaluation.id == "evaluation"
                and coder.metadata.get("agent_kind") == "coder"
                and evaluation.metadata.get("agent_kind") == "evaluation"
                and profile.agent_id not in {coder.id, evaluation.id}):
            preset = "assigned" if evaluation.model_profile_id else "gemma"
            if preset == "assigned" or primary.model != review_models.GEMMA:
                policy = agent_improvements.Policy(level="supervised", coder=coder.id, reviewer=evaluation.id,
                                                   review_model=preset)
                try:
                    profile = await agent_improvements.change(ctx, profile, agent_improvements.Improvement(
                        action="configure", profile_id=profile.id, version=0, policy=policy), "setup")
                except ValueError:
                    # Incompatible endpoints or disabled team members leave changes manual.
                    pass
        if configure_review and profile and profile.metadata.get("pending_supporting_agents"):
            metadata = dict(profile.metadata)
            del metadata["pending_supporting_agents"]
            await save_metadata(ctx.main_agent_profile_repo, profile, metadata)
        return RecommendedAgentSetupResult(
            coder_agent_id=coder.id if coder is not None else None,
            embedding_agent_id=embedding.id if embedding is not None else None,
            embedding_model_profile_id=embedding.model_profile_id if embedding is not None else None,
            evaluation_agent_id=evaluation.id if evaluation is not None else None,
        )

    async def _upsert_provider(
            self,
            *,
            provider_id: str,
            name: str,
            provider_type: ModelProviderType,
            base_url: str,
            description: str,
            config: dict,
    ) -> ModelProviderDefinition:
        provider = ModelProviderDefinition(
            id=provider_id,
            name=name,
            provider_type=provider_type,
            description=description,
            endpoint=ProviderEndpointDefinition(base_url=base_url),
            config=config,
        )
        return await self.context.model_provider_repo.save(provider)
