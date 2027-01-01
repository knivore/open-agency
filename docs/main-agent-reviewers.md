# Main Agent model access and reviewer tests

Open **Workflows → Main Agent → Design → Autonomy and approvals** as an administrator. Save the policy to apply access to new model requests through the backend registry. The panel lists the profiles that can leave the machine.

| Mode | Access |
| --- | --- |
| Local only (default) | Local Ollama and compatible local model servers. No hosted evaluation. |
| Hybrid | Keep the Main Agent local. Explicitly select remote profiles for Coder or other agents. |
| Cloud enabled | Select approved remote profiles, including a hosted Main Agent if needed. |

A profile grant is shared by agents using that exact profile. Changes to a model, provider or endpoint require a new grant. Changing the connectivity controls in Design clears automatic activation. If a cloud assignment prevents saving Local only, select a local model or change the autonomy level to Manual to pause delegation.

The default applies to installations without saved connectivity settings, including upgrades. Review cloud profiles after upgrading. The model gate covers registered model clients, including fallback construction. It does not block web tools, connectors, external processes, or upstream services used by a local proxy. Use a trusted local server. Run the standard single backend process. Restart other workers after changing the policy and allow existing requests to drain.

## Model management across deployments

Open **Main Agent → Design → Model management** as an administrator. Choose **Check now** after a move. The backend refreshes its resource measurements and checks model lists. The Model management node shows the Main Agent, Coder and Reviewer assignments, including reviewer overrides. JARVIS can inspect the same deployment through its model list tool.

- **Automatic** reports observable configuration. For a laptop, private server or cloud service, choose **Personal computer**, **Dedicated server** or **Cloud deployment** when the environment needs clarification. This label never grants network access.
- The native backend reports OS, architecture, available memory capacity and visible NVIDIA or Apple silicon hardware. In Docker, the Windows and Unix launchers report host hardware separately at startup for a local Docker engine. Direct Compose starts and remote Docker engines may leave the host unknown. A host device does not guarantee GPU access inside a container.
- Dedicated model servers and hosted APIs use their own hardware. The harness never probes cloud metadata endpoints or sizes those models against the backend GPU. For local Ollama models, size warnings compare the model file with one visible accelerator, or with the launcher's reported capacity for host Ollama. Allow additional memory for context and concurrent workloads. Always test before switching.

Nightly discovery runs with the Main Agent monitor at the daily review time and time zone. A late start catches up once. The **Check** boxes authorize individual remote connections for these inventory checks in Hybrid or Cloud enabled. Local only blocks remote discovery. Saving discovery settings never authorizes inference. The Models page still performs its own on-demand refreshes when open.

The standard single backend stores model names, sizes, revisions, last verified results and discovery preferences on the backend data volume. A failed refresh retains the last verified list. **No longer listed** can indicate a permissions change. Check the provider before retiring a preset. The initial check establishes a baseline. Later checks show changes since the preceding successful lookup. Installed models and provider listings do not imply a public release is the newest one.

Open **Models → Available models** for the live catalog. Choose a saved preset deliberately and test changes. Scheduled checks never pull weights, send inference prompts, start paid benchmarks or change an assignment.

## Review choices

- **Agent default** uses the assigned review agent's model.
- **Gemma 4 12B** requires `gemma4:12b` installed on local Ollama. It uses a short context and releases the model after each call. It does not change the agent's ordinary chat profile.
- **Nemotron 3.5 Super** is optional. [NVIDIA's hosted endpoint](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b) offers developer access for prototyping. Check account limits and terms before use.

## Connect NVIDIA from the graph

1. As an administrator, open **Design → Autonomy and approvals → Model access** over HTTPS or on localhost. Select **Hybrid** and click **Save policy** if the saved mode is Local only.
2. Under **NVIDIA Nemotron**, click **Get an NVIDIA key**. Sign in to NVIDIA, select **Generate API Key** and copy the new key.
3. Paste it into **NVIDIA API key** and click **Test and connect**. The server makes one request using built-in weather cases. It saves the key only after a valid response. The test may use NVIDIA credits. It does not authorize reviews, assess accuracy or activate changes.
4. To check an existing connection, click **Test connection**. To remove the installation’s key, uncheck **Allow NVIDIA hosted reviews**, save, then click **Disconnect → Remove key**. Removing it works offline. Revoke the key separately at NVIDIA if needed.

The key is shared by this installation, encrypted on the backend and never returned in the graph. Protect the backend data volume and backups. By default, the local encryption key and encrypted credential share the backend’s private directory on the module data volume. Set `AGENCY_RUNTIME_SECRET_KEY` before connecting to manage encryption separately. A server-provided `NVIDIA_API_KEY` takes precedence and can only be changed by the operator. Never paste a key in a chat, workflow field or source file.

## Allow hosted reviews

In Hybrid or Cloud enabled, check **Allow NVIDIA hosted reviews** and save. This allows comparisons while keeping Gemma selected. Select Nemotron separately if it should handle built-in reviews. The NVIDIA preset sends only built-in example text, expected and actual matches, and validated vocabulary. No free-form drafts, chat, page captures or repository contents go to the preset. Ordinary cloud agents such as Coder receive their task content according to their own profile grants.

## Before turning on automatic activation

Leave activation off and open **Improve → Weather benchmark**. Run Gemma alone or compare both reviewers on identical cases. A correct judgement must accept the valid rule and reject the rule that misses a forecast, identifying the first failing case. Inspect the decisions, time and reported tokens. The test is narrow and does not prove broader coding ability.

A timeout, unavailable local model, missing key or invalid vote cannot approve a rule. There is no silent fallback. A benchmark never replaces a live candidate or enables activation. A successful test of the selected preset is required before enabling its automatic activation. Hosted review also requires a completed local comparison. Start a fresh supervised review and inspect the replay evidence. Uncheck NVIDIA consent to stop future hosted reviews.

## Overnight model comparisons

Go to **Main Agent → Design → Model management → Model upgrades**. Administrators can enable **Benchmark overnight**, choose the local start hour and duration, cap model size, and select one candidate or leave selection automatic. Save discovery settings. **Check now** refreshes metadata only. **Live** shows progress and the last comparison. The monitor and Ollama need to be running during the window. No catch-up inference runs outside it.

Public search and testing start off. Local only uses installed models. With Hybrid or Cloud access, **Search Hugging Face** checks recent permissively licensed GGUF listings from Qwen, unsloth and bartowski when the catalog refreshes. Only MIT, Apache 2.0 and BSD 2/3 clause tags qualify. Metadata and license tags do not guarantee safety, full open-source availability or tool support. Check the model card before allowing third-party downloads. No prompts, hardware details or provider credentials go to the Hub.

The total download allowance starts at zero. Increasing it lets Ollama fetch matching Q4_K_M weights automatically. Each attempt reserves its declared layer sizes, including failed attempts. The amount carries over on this profile. It estimates weights, not exact network or disk usage. Lowering it stops further attempts over the limit. Manage existing files in Ollama. Hub tags require a verified download through this workflow.

Each local comparison uses the Ollama model assigned to the selected agent or workflow step. A hosted Main Agent can still oversee local comparisons for other assignments. Endpoint tests require separate approval as described below. The estimate caps weights at 70% of one accelerator’s memory or 35% of system RAM on CPU, subject to your limit. Unknown runner capacity pauses trials. Automatic selection prefers eligible new releases within the remaining allowance, then installed models. A failed candidate yields to the next untested model. Foreground chats take priority. One comparison runs per idle window.

For general assistants, JARVIS checks weather tool selection, a yes/no follow-up, arithmetic, code and approval handling three times each using synthetic inputs. No tools execute. A recommendation requires 15/15 with improved accuracy and at most 25% extra median latency, or equal perfect scores and at least 15% lower median latency. Times exclude loading. Review the evidence in the graph before changing the assignment. This small test does not certify general model quality. It cannot switch agents or enable automatic activation.

## Supervised agency model management

Open **Main Agent → Design → Model management → Agency model coverage**. Choose **Supervised → All agents and workflows** and save. Older installations retain the Main Agent scope until an administrator broadens it. Advisory mode pauses inference and downloads. Off also stops upgrade discovery. The catalog schedule is separate. No mode in this feature writes assignments or enables automatic activation.

Use **Inspect assignments** to distinguish catalog agents, the review preset, saved workflow copies and task overrides. The native task model overrides the embedded workflow default. Independent agents, disabled entries, unassigned steps and workflows without direct model calls remain visible. The queue rotates through eligible assignments, or an administrator can focus on one. The schedule allows one comparison per night across the entire agency. An exhausted shortlist yields to the next assignment. Results stay attached to the tested assignment, model identity, destination and suite. Changing the profile or hardware, or refreshing after a tag changes, retires stale local recommendations.

The local runner uses five synthetic cases repeated three times. Coding covers boundaries, copying and regressions. Review checks correct and incorrect proposals. Research tests attribution, uncertainty and recency. Vision uses a generated color fixture. Embedding trials compare retrieval and check dimensions. A new embedding model still requires reindexing. Live voice, external camera runtimes and unassigned agents need manual review. These checks do not validate every workflow end to end. Recent issues are context, not proof the model caused a failure.

**Endpoint tests** are optional and may cost money. Explicitly select at least two already permitted remote chat profiles. Each comparison runs 15 requests per profile using synthetic inputs only. Both use their own provider clients with no model fallback. The scheduler reserves the entire night before starting a paid attempt. An already submitted provider request can finish after interruption. Change connectivity or clear the selections to prevent future calls. Endpoint timings include network latency.

The configured independent local reviewer can veto proposed upgrades using anonymized aggregate results. A missing, hosted, unavailable or overlapping reviewer leaves the decision to a human. Automated activation is unavailable. Review the evidence in Live, open the agent or workflow editor and choose **Get model advice**. **Use in draft** is reversible. Confirm the existing Save action only after checking the scope. A task override belongs to its workflow. Changing a catalog agent leaves saved workflow copies alone. Reassign the previous profile through the same editor to revert a saved choice.
