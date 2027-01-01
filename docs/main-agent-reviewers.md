# Main Agent model access and reviewer tests

Open **Workflows → Main Agent → Design → Autonomy and approvals** as an administrator. Save the policy to apply access to new model requests through the backend registry. The panel lists the profiles that can leave the machine.

| Mode | Access |
| --- | --- |
| Local only (default) | Local Ollama and compatible local model servers. No hosted evaluation. |
| Hybrid | Keep the Main Agent local. Explicitly select remote profiles for Coder or other agents. |
| Cloud enabled | Select approved remote profiles, including a hosted Main Agent if needed. |

A profile grant is shared by agents using that exact profile. Changes to a model, provider or endpoint require a new grant. Changing the connectivity controls in Design clears automatic activation. If a cloud assignment prevents saving Local only, select a local model or change the autonomy level to Manual to pause delegation.

The default applies to installations without saved connectivity settings, including upgrades. Review cloud profiles after upgrading. The model gate covers registered model clients, including fallback construction. It does not block web tools, connectors, external processes, or upstream services used by a local proxy. Use a trusted local server. Run the standard single backend process. Restart other workers after changing the policy and allow existing requests to drain.

## Review choices

- **Agent default** uses the assigned review agent's model.
- **Gemma 4 12B** requires `gemma4:12b` installed on local Ollama. It uses a short context and releases the model after each call. It does not change the agent's ordinary chat profile.
- **Nemotron 3.5 Super** is optional. [NVIDIA's hosted endpoint](https://build.nvidia.com/nvidia/nemotron-3.5-super-vl-120b-a12b) offers developer access for prototyping. Check account limits and terms before use. Supply your own `NVIDIA_API_KEY` to the backend via the operator's environment or untracked Compose environment file. Recreate the backend to apply environment changes. Never put the key in the workflow, a prompt, or a commit.

In Hybrid or Cloud enabled, check **Allow NVIDIA hosted reviews** and save. This allows comparisons while keeping Gemma selected. Select Nemotron separately if it should handle built-in reviews. The NVIDIA preset sends only built-in example text, expected and actual matches, and validated vocabulary. No free-form drafts, chat, page captures or repository contents go to the preset. Ordinary cloud agents such as Coder receive their task content according to their own profile grants.

## Before turning on automatic activation

Leave activation off and open **Improve → Weather benchmark**. Run Gemma alone or compare both reviewers on identical cases. A correct judgement must accept the valid rule and reject the rule that misses a forecast, identifying the first failing case. Inspect the decisions, time and reported tokens. The test is narrow and does not prove broader coding ability.

A timeout, unavailable local model, missing key or invalid vote cannot approve a rule. There is no silent fallback. A benchmark never replaces a live candidate or enables activation. A successful test of the selected preset is required before enabling its automatic activation. Hosted review also requires a completed local comparison. Start a fresh supervised review and inspect the replay evidence. Uncheck NVIDIA consent to stop future hosted reviews.
