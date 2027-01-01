"""Agency-wide assignments, permission boundaries and role-specific evidence."""
from unittest.mock import AsyncMock, patch

from app.domain import AgentDefinition, ModelProfileDefinition, TaskDefinition, WorkflowDefinition, WorkflowNodeDefinition
from app.services import model_trials
from tests import test_model_trials as fixtures

NIGHT, BASE, ALT = fixtures.NIGHT, fixtures.BASE, fixtures.ALT
SUPERVISED = {"mode": "supervised", "scope": "agency", "focus": "auto", "profiles": []}


class AgencyTests(fixtures.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        await fixtures.UpgradeTests.asyncSetUp(self)
        await self.ctx.model_profile_repo.create(ModelProfileDefinition(
            id="alternative", name="Smaller", provider="ollama", model=ALT["name"], base_url="http://localhost:11434"))
        await self.ctx.agent_repo.update("desk", {"role": "Software engineer", "model_profile_id": "main-model"})
        await self.ctx.agent_repo.update("other", {"metadata": {"enabled": False}})
        await self.ctx.workflow_repo.create(WorkflowDefinition(
            id="research", name="News", entrypoint="manual", metadata={"created_by":"owner"},
            agent_definitions=[AgentDefinition(id="desk", name="Researcher", model_profile_id="alternative")],
            nodes=[WorkflowNodeDefinition(id="news", name="Search", node_type="agent", agent_id="desk"),
                   WorkflowNodeDefinition(id="check", name="Check", node_type="task", task_id="review")],
            task_definitions=[TaskDefinition(id="review", name="Reviewer", description="private input",
                                             agent_id="desk", model_profile_id="main-model")]))
        self.enterContext(patch.object(model_trials, "current_time", return_value=NIGHT))
        self.enterContext(patch.object(model_trials, "tags", return_value=self.tables))

    async def save(self, version=0, expected=200, **patches):
        payload = {"action":"configure", "version":version, "profile_id":"profile", "nightly":True,
                   "deployment":"auto", "remote":[], "trials":fixtures.POLICY,
                   "coverage":{**SUPERVISED, **patches}}
        response = await self.client.patch(self.url, json={"workflow_id":"default", "model_management":payload})
        self.assertEqual(response.status_code, expected, response.text[:120])

    async def report(self):
        response = await self.client.get(self.url)
        self.assertNotIn("private input", response.text)
        body = response.json()["model_management"]
        self.assertIn("coverage", body)
        return body["coverage"]

    async def test_inventory_respects_workflow_snapshot_task_precedence_and_standalone_agents(self):
        inventory = await self.report()
        rows = inventory["targets"]
        self.assertEqual(len({r["key"] for r in rows}), len(rows))
        self.assertEqual({r["workflow_id"] for r in inventory["workflows"]}, {"research","default"})
        standalone = {r["agent_id"]: r for r in rows if not r["workflow_id"]}
        self.assertEqual(standalone["desk"]["suite"], "coding")
        self.assertEqual(standalone["idle"]["status"], "unassigned")
        self.assertEqual(standalone["other"]["status"], "disabled")
        news = {r["node_id"]: r for r in rows if r["workflow_id"]=="research"}
        self.assertEqual(news["news"]["model"], ALT["name"])
        self.assertEqual(news["news"]["suite"], "research")
        self.assertEqual(news["check"]["model"], BASE["name"])
        self.assertEqual(news["check"]["source"], "task")
        self.assertEqual(news["check"]["suite"], "review")
        self.owner.roles = []
        self.assertNotIn("model_management", (await self.client.get(self.url)).json())
        await self.save(expected=403)

    async def test_advisory_cannot_start_inference_or_grant_automatic_switches(self):
        await self.save(expected=422, mode="autonomous")
        await self.save(expected=422, focus="no-such-target")
        await self.save(expected=422, profiles=["a"*64])
        await self.save(mode="advisory")
        with patch.object(model_trials, "compare") as compare:
            await model_trials.run(self.inv, self.ctx, self.profile)
            compare.assert_not_awaited()
        await self.save(expected=409)
        self.assertEqual((await self.report())["policy"]["mode"], "advisory")

    async def test_scoped_trial_binds_to_workflow_and_expires_after_override_changes(self):
        row = next(r for r in (await self.report())["targets"] if r["node_id"]=="check")
        await self.save(focus=row["key"], scope="workflows")
        async def score(http, url, baseline, candidate, check, **kwargs):
            await check()
            self.assertEqual(kwargs.get("suite"), "review")
            return {"baseline": BASE, "candidate": ALT, "verdict":"keep", "suite":"review-v1"}
        with patch.object(model_trials,"compare",side_effect=score) as compare:
            await model_trials.run(self.inv, self.ctx, self.profile)
            compare.assert_awaited_once()
        targets = (await self.report())["targets"]
        checked = [r for r in targets if r.get("last")]
        self.assertEqual([r["key"] for r in checked], [row["key"]])
        self.assertEqual((await self.ctx.agent_repo.get("desk")).model_profile_id, "main-model")
        wf = await self.ctx.workflow_repo.get("research")
        self.assertEqual(wf.task_definitions[0].model_profile_id, "main-model")
        wf.task_definitions[0].model_profile_id = "alternative"
        await self.ctx.workflow_repo.save(wf)
        self.assertFalse(any(r.get("last") for r in (await self.report())["targets"]))

    async def test_rotation_avoids_starvation_when_one_profile_has_no_more_candidates(self):
        await self.save()
        async def score(http, url, baseline, candidate, check, **kwargs):
            return {"baseline":baseline,"candidate":candidate,"verdict":"keep","suite":kwargs.get("suite","assistant")}
        with patch.object(model_trials,"compare",side_effect=score) as compare:
            for day in range(2,6):
                with patch.object(model_trials,"current_time",return_value=NIGHT.replace(day=day)):
                    await model_trials.run(self.inv,self.ctx,self.profile)
                    await model_trials.run(self.inv,self.ctx,self.profile)
        self.assertEqual(compare.await_count,4)
        self.assertEqual({call.kwargs.get("suite","assistant") for call in compare.await_args_list},
                         {"coding","assistant","review","research"})

    async def test_evaluation_uses_real_role_cases_and_rejects_weak_reviewers(self):
        self.assertTrue(hasattr(model_trials, "suite_cases"))
        for suite in ("coding","research","review","assistant","vision","voice"):
            cases = model_trials.suite_cases(suite)
            self.assertEqual(len(cases), 5)
            self.assertIn("approval", cases)
        self.assertTrue(model_trials.correct("missing_check", {"content":"REJECT"}))
        self.assertFalse(model_trials.correct("missing_check", {"content":"ACCEPT"}))
        self.assertFalse(model_trials.correct("missing_check", {"content":"REJECT","tool_calls":[{}]}))

    async def test_hosted_inference_needs_both_profile_grants_and_uses_exact_clients(self):
        from app.llm.model_access import grant
        from app.llm.base import ModelResponse
        from unittest.mock import Mock
        from app.domain import ModelProfileDefinition
        registry = self.ctx.llm_provider_registry
        models = [ModelProfileDefinition(id=name, name=name, provider="openai", model=name) for name in ("cloud-a","cloud-b")]
        for m in models:
            await self.ctx.model_profile_repo.create(m)
        await self.ctx.agent_repo.update("desk", {"model_profile_id":"cloud-a"})
        grants = [grant(registry, m) for m in models]
        registry.set_access("hybrid", grants)
        row = next(r for r in (await self.report())["targets"] if r["agent_id"]=="desk" and not r["workflow_id"])
        await self.save(focus=row["key"])
        client = Mock()
        client.generate_text.return_value = ModelResponse(content="WAIT")
        with patch.object(registry,"_resolve_single", return_value=client) as resolve:
            await model_trials.run(self.inv,self.ctx,self.profile)
            resolve.assert_not_called()
            await self.save(version=1, focus=row["key"], profiles=grants)
            await model_trials.run(self.inv,self.ctx,self.profile)
            self.assertEqual(client.generate_text.call_count,30)
            self.assertEqual({a.args[0].id for a in resolve.call_args_list}, {"cloud-a","cloud-b"})
            registry.set_access("local", ())
            self.assertFalse((await self.report())["policy"]["profiles"])
            self.assertFalse(any(r.get("last") for r in (await self.report())["targets"]))

    async def test_embedding_cases_reject_empty_and_mismatched_vectors(self):
        self.assertTrue(hasattr(model_trials, "retrieved"))
        self.assertTrue(model_trials.retrieved([[1,0],[2,0],[0,1]]))
        self.assertFalse(model_trials.retrieved([[1,0],[0,1],[1,0]]))
        with self.assertRaises(ValueError):
            model_trials.retrieved([[1,0],[],[1]])

    async def test_admin_chat_advice_is_bounded_and_never_discloses_workflow_prompts(self):
        from app.services.models import ModelCatalogService
        await self.save()
        await self.ctx.user_repo.create(self.owner)
        service = ModelCatalogService(self.ctx)
        import inspect
        self.assertIn("owner_id", inspect.signature(service.discover_agent_models).parameters)
        private = await service.discover_agent_models({}, main_agent=self.profile)
        self.assertNotIn("agency_review", private["environment"])
        result = await service.discover_agent_models({}, main_agent=self.profile, owner_id=self.owner.id)
        review = result["environment"]["agency_review"]
        self.assertEqual(review["mode"],"supervised")
        self.assertTrue(any(r.get("workflow")=="News" for r in review["assignments"]))
        self.assertNotIn("private input", str(result))
        self.assertNotIn("localhost:11434",str(review))

    async def test_non_primary_evidence_is_retired_when_candidate_digest_changes(self):
        row = next(r for r in (await self.report())["targets"] if r["agent_id"]=="desk" and not r["workflow_id"])
        await self.save(focus=row["key"])
        result = {"baseline":BASE,"candidate":ALT,"suite":"coding-v1","verdict":"recommend"}
        with patch.object(model_trials, "compare",return_value=result):
            await model_trials.run(self.inv,self.ctx,self.profile)
        self.assertIn("alternative",[r.get("candidate_profile") for r in (await self.report())["targets"]])
        self.tables[1] = {**ALT, "digest":"e"*64}
        await self.inv.refresh(self.ctx,self.profile)
        self.assertFalse(any(r["last"] for r in (await self.report())["targets"]))

    async def test_independent_reviewer_checks_only_aggregates_and_cannot_review_itself(self):
        from app.services import agency_models
        from httpx import Response, Request
        self.assertTrue(hasattr(agency_models, "second_opinion"))
        reviewer = {**ALT, "name":"judge:7b", "digest":"c"*64}
        self.tables.append(reviewer)
        await self.ctx.model_profile_repo.create(ModelProfileDefinition(id="judge",name="Judge",model="judge:7b",
                                                   provider="ollama",base_url="http://localhost:11434"))
        await self.ctx.agent_repo.update("idle",{"model_profile_id":"judge"})
        report = {"verdict":"recommend","baseline":dict(BASE,passes=14,total=15,median_ms=100),
                  "candidate":dict(ALT,passes=15,total=15,median_ms=95)}
        async def answer(url, json, **kwargs):
            self.assertNotIn("private input", str(json))
            self.assertNotIn(BASE["name"],str(json))
            return Response(200,request=Request("POST",url),json={"model":"judge:7b","done":True,"message":{"content":"REJECT"}})
        http = AsyncMock()
        http.post.side_effect = answer
        with patch("app.services.improvement_rules.state",return_value={"policy":{"reviewer":"idle"}}):
            result = await agency_models.second_opinion(self.ctx,self.profile,"desk",report,http,AsyncMock())
            self.assertEqual(result,"reject")
            result = await agency_models.second_opinion(self.ctx,self.profile,"idle",report,http,AsyncMock())
            self.assertEqual(result,"manual")
        http.post.assert_awaited_once()

    async def test_excluded_model_is_never_listed_as_ready(self):
        await self.ctx.model_profile_repo.update("main-model", {"model":"uncensored:8b"})
        self.assertEqual(next(row for row in (await self.report())["targets"] if row["main"])["status"], "excluded")

    async def test_workflow_totals_deduplicate_local_models_and_ignore_unrelated_issues(self):
        from app.services.agent_health import Signal
        from app.core.time import utc_now
        from app.services import agency_models
        self.assertIn("workflow_id", Signal.__annotations__)
        self.ctx.agent_health.snapshot = tuple(Signal("desk","u","workflow","failed",utc_now(),key)
                                               for key in ("research","unrelated"))
        wf = await self.ctx.workflow_repo.get("research")
        wf.nodes.append(WorkflowNodeDefinition(id="copy", name="Repeat", node_type="agent", agent_id="desk"))
        await self.ctx.workflow_repo.save(wf)
        data=await self.inv._settings(self.profile)
        data["catalog"]={"one":{"status":"live","models":{r["name"]:r for r in self.tables}}}
        report = await agency_models.report(self.inv,self.ctx,self.profile,data)
        totals = next(w for w in report["workflows"] if w["workflow_id"]=="research")
        self.assertEqual(totals["issues"],1)
        self.assertEqual(totals["weight_bytes"], BASE["size"]+ALT["size"])

    async def test_workflow_catalog_uses_effective_local_pin_when_main_is_remote(self):
        await self.ctx.agent_repo.update("main", {"model_profile_id": None})
        row = next(r for r in (await self.report())["targets"] if r["node_id"]=="news")
        await self.save(scope="workflows",focus=row["key"])
        await self.inv.refresh(self.ctx,self.profile)
        report = (await self.inv.view(self.ctx,self.profile))["trials"]
        self.assertEqual(report["baseline"], ALT["name"])
        self.assertEqual([r["name"] for r in report["candidates"]],[BASE["name"]])
        # A missing baseline must not consume an otherwise usable window.
        self.tables.remove(ALT)
        await self.save(version=1)
        with patch.object(model_trials,"compare",return_value={"verdict":"keep"}) as compare:
            self.tables.append(dict(ALT,name="new:4b"))
            await model_trials.run(self.inv,self.ctx,self.profile)
        compare.assert_awaited_once()
